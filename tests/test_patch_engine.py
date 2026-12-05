import os

import pytest

from app.schemas.coding import CodeProposal, Filechange
from app.service import patch_engine as pe


def change(path, kind, content=None):
    return Filechange(
        file_path=path, change_type=kind, proposed_content=content, explanation="test"
    )


def proposal(*changes):
    return CodeProposal(
        summary="s", changes=list(changes), tests_to_run=[], assumptions=[]
    )


def test_create_modify_and_delete(tmp_path):
    (tmp_path / "old.py").write_text("old")
    (tmp_path / "gone.py").write_text("bye")

    results = pe.apply_code_proposal(
        str(tmp_path),
        proposal(
            change("pkg/new.py", "create", "new"),
            change("old.py", "modify", "updated"),
            change("gone.py", "delete"),
        ),
    )

    assert (tmp_path / "pkg" / "new.py").read_text() == "new"      # parent folder is created
    assert (tmp_path / "old.py").read_text() == "updated"
    assert not (tmp_path / "gone.py").exists()
    assert [r["operation"] for r in results] == ["create", "modify", "delete"]
    assert all(r["status"] == "success" for r in results)


def test_create_refuses_to_overwrite(tmp_path):
    (tmp_path / "a.py").write_text("keep")
    with pytest.raises(FileExistsError):
        pe.apply_code_proposal(str(tmp_path), proposal(change("a.py", "create", "x")))
    assert (tmp_path / "a.py").read_text() == "keep"


@pytest.mark.parametrize("kind,content", [("modify", "x"), ("delete", None)])
def test_modify_and_delete_need_an_existing_file(tmp_path, kind, content):
    with pytest.raises(FileNotFoundError):
        pe.apply_code_proposal(str(tmp_path), proposal(change("missing.py", kind, content)))


@pytest.mark.parametrize("bad_path", ["../evil.py", "a/../../evil.py", "/etc/passwd", "   "])
def test_unsafe_paths_are_rejected(tmp_path, bad_path):
    with pytest.raises(ValueError):
        pe.apply_code_proposal(str(tmp_path), proposal(change(bad_path, "create", "x")))


def test_duplicate_paths_are_rejected(tmp_path):
    with pytest.raises(ValueError, match="Duplicate"):
        pe.apply_code_proposal(
            str(tmp_path),
            proposal(change("a.py", "create", "1"), change("a.py", "create", "2")),
        )


@pytest.mark.skipif(os.name == "nt", reason="symlinks need extra privileges on Windows")
def test_symlinks_are_rejected(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "link").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="Symbolic links"):
        pe.apply_code_proposal(str(workspace), proposal(change("link/x.py", "create", "x")))
    assert not (outside / "x.py").exists()


def test_size_limit_is_enforced(tmp_path, monkeypatch):
    monkeypatch.setattr(pe, "MAX_FILE_SIZE", 10)
    with pytest.raises(ValueError, match="size limit"):
        pe.apply_code_proposal(str(tmp_path), proposal(change("big.py", "create", "x" * 11)))


def test_missing_workspace_is_rejected(tmp_path):
    with pytest.raises(FileNotFoundError):
        pe.apply_code_proposal(str(tmp_path / "nope"), proposal(change("a.py", "create", "x")))


def test_validation_failure_changes_nothing(tmp_path):
    """The whole proposal is validated first, so a bad second change leaves the first untouched."""
    (tmp_path / "a.py").write_text("orig")
    with pytest.raises(ValueError):
        pe.apply_code_proposal(
            str(tmp_path),
            proposal(change("a.py", "modify", "new"), change("../evil.py", "create", "x")),
        )
    assert (tmp_path / "a.py").read_text() == "orig"


def test_failure_midway_rolls_everything_back(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("orig")
    real = pe.apply_file_change
    calls = {"n": 0}

    def flaky(workspace, change_):
        calls["n"] += 1
        result = real(workspace, change_)
        if calls["n"] == 2:
            raise RuntimeError("boom")          # fails AFTER the second file was written
        return result

    monkeypatch.setattr(pe, "apply_file_change", flaky)

    with pytest.raises(RuntimeError, match="boom"):
        pe.apply_code_proposal(
            str(tmp_path),
            proposal(change("a.py", "modify", "changed"), change("b.py", "create", "new")),
        )

    assert (tmp_path / "a.py").read_text() == "orig"    # modification undone
    assert not (tmp_path / "b.py").exists()             # creation undone
