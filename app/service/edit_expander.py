import ast
import subprocess
from pathlib import Path

from app.schemas.coder_edits import CoderOutput
from app.schemas.coding import CodeProposal


def _baseline(workspace: str, file_path: str) -> str | None:
    """Committed version of the file, else the file on disk, else None."""
    result = subprocess.run(
        ["git", "-C", workspace, "show", f"HEAD:{file_path}"],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        return result.stdout
    path = Path(workspace) / file_path
    return path.read_text(encoding="utf-8") if path.is_file() else None


def expand_edits(output: CoderOutput, workspace: str) -> CodeProposal:
    changes = []

    for fe in output.changes:
        base = _baseline(workspace, fe.file_path)
        kind = fe.change_type

        # Infer the type when the model omitted it.
        if kind is None:
            if fe.edits:
                kind = "modify"
            elif fe.content:
                kind = "modify" if base is not None else "create"
            else:
                raise ValueError(f"{fe.file_path}: no edits and no content.")

        if kind == "modify":
            if base is None:
                raise ValueError(
                    f"{fe.file_path} does not exist. Use 'create' with full content."
                )
            if fe.edits:
                text = base
                for i, edit in enumerate(fe.edits, start=1):
                    count = text.count(edit.find) if edit.find else 0
                    if count != 1:
                        raise ValueError(
                            f"{fe.file_path}: edit {i} 'find' text matched {count} "
                            "times (must be exactly 1). Copy the anchor text "
                            "exactly from the repository context; never invent "
                            "anchors such as comments that are not in the file."
                        )
                    text = text.replace(edit.find, edit.replace, 1)
                content = text
            elif fe.content:
                content = fe.content          # full rewrite of a small file
            else:
                raise ValueError(f"{fe.file_path}: 'modify' needs edits or content.")
        elif kind == "create":
            if not fe.content:
                raise ValueError(f"{fe.file_path}: 'create' needs content.")
            content = fe.content
        else:
            content = None                    # delete

        if content is not None and fe.file_path.endswith(".py"):
            try:
                ast.parse(content)
            except SyntaxError as exc:
                raise ValueError(
                    f"{fe.file_path}: result is not valid Python "
                    f"(line {exc.lineno}: {exc.msg}). Check that each 'find' "
                    "covers the full text being replaced."
                )

        changes.append({
            "file_path": fe.file_path,
            "change_type": kind,
            "proposed_content": content,
            "explanation": fe.explanation or f"{kind} {fe.file_path}",
        })

    return CodeProposal.model_validate({
        "summary": output.summary or "Proposed changes.",
        "changes": changes,
        "tests_to_run": output.tests_to_run or ["python -m pytest -q"],
        "assumptions": output.assumptions,
    })