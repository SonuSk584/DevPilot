import ast
import subprocess
from pathlib import Path

from app.schemas.coder_edits import CoderOutput
from app.schemas.coding import CodeProposal

# pyflakes is optional: when it is not installed the undefined-name check is
# skipped and everything else works as before.
try:
    from pyflakes import checker as _pyflakes_checker
    from pyflakes import messages as _pyflakes_messages
except ImportError:  # pragma: no cover
    _pyflakes_checker = None
    _pyflakes_messages = None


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


def _undefined_names(source: str | None, filename: str) -> set[str]:
    """Names that are used but never defined or imported (for example a missing import)."""
    if not source or _pyflakes_checker is None:
        return set()
    try:
        tree = ast.parse(source, filename)
    except SyntaxError:
        return set()
    found = _pyflakes_checker.Checker(tree, filename=filename)
    return {
        m.message_args[0]
        for m in found.messages
        if isinstance(m, _pyflakes_messages.UndefinedName)
    }


def _top_level_defs(source: str | None) -> set[str]:
    """Names of top-level functions and classes (endpoints and tests are functions)."""
    if not source:
        return set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    return {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }


def expand_edits(
    output: CoderOutput,
    workspace: str,
    previous: CodeProposal | None = None,
) -> CodeProposal:
    """Expand the Coder's anchored edits into full file contents.

    Edits are always applied to the git baseline, never to the previous attempt.
    When `previous` is given (an automated retry), two guards stop a retry from
    silently losing earlier work:

    * a definition added by the previous attempt must not disappear, and
    * a file changed by the previous attempt but omitted now is carried forward.

    Pass previous=None when a human asked for changes, so intentional removals
    are allowed.
    """
    changes = []
    previous_by_path = {c.file_path: c for c in previous.changes} if previous else {}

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
                            f"{fe.file_path}: edit {i} 'find' text matched {count} times (must be exactly 1). "
                            f"Current file starts with:\n{base[:1500]}"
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

            # A name that is used but never imported or defined. Names that were
            # already undefined in the baseline are not blamed on this change.
            new_undefined = (
                _undefined_names(content, fe.file_path)
                - _undefined_names(base, fe.file_path)
            )
            if new_undefined:
                raise ValueError(
                    f"{fe.file_path}: uses undefined name(s) {sorted(new_undefined)}. "
                    "Add the missing import or definition at the top of the file."
                )

            # A definition the previous attempt added must still be there.
            prev = previous_by_path.get(fe.file_path)
            if prev is not None and prev.proposed_content:
                added_before = (
                    _top_level_defs(prev.proposed_content) - _top_level_defs(base)
                )
                dropped = added_before - _top_level_defs(content)
                if dropped:
                    raise ValueError(
                        f"{fe.file_path}: your edits dropped {sorted(dropped)}, which "
                        "the previous attempt added. Edits apply to the ORIGINAL file, "
                        "so include every change from the previous attempt again, "
                        "plus the fix."
                    )

        changes.append({
            "file_path": fe.file_path,
            "change_type": kind,
            "proposed_content": content,
            "explanation": fe.explanation or f"{kind} {fe.file_path}",
        })

    # Carry forward files the previous attempt changed but this output omits.
    if previous is not None:
        present = {c["file_path"] for c in changes}
        for prev_change in previous.changes:
            if prev_change.file_path not in present:
                changes.append({
                    "file_path": prev_change.file_path,
                    "change_type": prev_change.change_type,
                    "proposed_content": prev_change.proposed_content,
                    "explanation": prev_change.explanation,
                })

    return CodeProposal.model_validate({
        "summary": output.summary or "Proposed changes.",
        "changes": changes,
        "tests_to_run": output.tests_to_run or ["python -m pytest -q"],
        "assumptions": output.assumptions,
    })