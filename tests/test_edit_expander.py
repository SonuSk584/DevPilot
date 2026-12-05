import pytest

from app.schemas.coder_edits import CoderOutput, Edit, FileEdit
from app.service.edit_expander import expand_edits

BASE = "x = 1\n\n\ndef f():\n    return 1\n"


@pytest.fixture
def ws(tmp_path):
    (tmp_path / "main.py").write_text(BASE)
    return str(tmp_path)


def out(*changes, tests=None):
    return CoderOutput(
        summary="s", changes=list(changes), tests_to_run=tests or ["python -m pytest -q"]
    )


def test_modify_applies_an_anchored_edit(ws):
    change = FileEdit(
        file_path="main.py", change_type="modify",
        edits=[Edit(find="return 1", replace="return 2")],
    )
    proposal = expand_edits(out(change), ws)

    result = proposal.changes[0]
    assert result.change_type == "modify"
    assert "return 2" in result.proposed_content
    assert "x = 1" in result.proposed_content          # the rest is untouched


def test_change_type_is_inferred_from_edits(ws):
    change = FileEdit(file_path="main.py", edits=[Edit(find="return 1", replace="return 3")])
    assert expand_edits(out(change), ws).changes[0].change_type == "modify"


def test_change_type_is_inferred_from_content(ws):
    existing = FileEdit(file_path="main.py", content="y = 2\n")
    new = FileEdit(file_path="new.py", content="z = 3\n")
    proposal = expand_edits(out(existing, new), ws)
    assert [c.change_type for c in proposal.changes] == ["modify", "create"]


def test_missing_anchor_raises_with_a_clear_message(ws):
    change = FileEdit(
        file_path="main.py", change_type="modify",
        edits=[Edit(find="not in the file", replace="x")],
    )
    with pytest.raises(ValueError, match="matched 0 times"):
        expand_edits(out(change), ws)


def test_ambiguous_anchor_is_rejected(ws):
    change = FileEdit(
        file_path="main.py", change_type="modify",
        edits=[Edit(find="1", replace="9")],    # appears twice
    )
    with pytest.raises(ValueError, match="matched 2 times"):
        expand_edits(out(change), ws)


def test_empty_anchor_is_rejected(ws):
    change = FileEdit(
        file_path="main.py", change_type="modify",
        edits=[Edit(find="", replace="x")],
    )
    with pytest.raises(ValueError, match="matched 0 times"):
        expand_edits(out(change), ws)


def test_edits_that_break_python_syntax_are_rejected(ws):
    change = FileEdit(
        file_path="main.py", change_type="modify",
        edits=[Edit(find="return 1", replace="return (")],
    )
    with pytest.raises(ValueError, match="not valid Python"):
        expand_edits(out(change), ws)


def test_syntax_is_only_checked_for_python_files(tmp_path):
    (tmp_path / "notes.md").write_text("hello\n")
    change = FileEdit(
        file_path="notes.md", change_type="modify",
        edits=[Edit(find="hello", replace="def ((( not python")],
    )
    proposal = expand_edits(out(change), str(tmp_path))
    assert "not python" in proposal.changes[0].proposed_content


def test_create_needs_content(ws):
    with pytest.raises(ValueError, match="needs content"):
        expand_edits(out(FileEdit(file_path="new.py", change_type="create", content="")), ws)


def test_create_uses_the_given_content(ws):
    proposal = expand_edits(
        out(FileEdit(file_path="new.py", change_type="create", content="a = 1\n")), ws
    )
    assert proposal.changes[0].proposed_content == "a = 1\n"


def test_delete_has_no_content(ws):
    proposal = expand_edits(out(FileEdit(file_path="main.py", change_type="delete")), ws)
    assert proposal.changes[0].change_type == "delete"
    assert proposal.changes[0].proposed_content is None


def test_modify_of_a_missing_file_is_rejected(ws):
    change = FileEdit(
        file_path="nope.py", change_type="modify", edits=[Edit(find="a", replace="b")]
    )
    with pytest.raises(ValueError, match="does not exist"):
        expand_edits(out(change), ws)


def test_modify_without_edits_or_content_is_rejected(ws):
    with pytest.raises(ValueError, match="needs edits or content"):
        expand_edits(out(FileEdit(file_path="main.py", change_type="modify")), ws)


def test_change_with_nothing_in_it_is_rejected(ws):
    with pytest.raises(ValueError, match="no edits and no content"):
        expand_edits(out(FileEdit(file_path="main.py")), ws)


def test_defaults_fill_in_summary_and_test_command(ws):
    raw = CoderOutput(
        summary="", tests_to_run=[],
        changes=[FileEdit(file_path="new.py", change_type="create", content="a = 1\n")],
    )
    proposal = expand_edits(raw, ws)
    assert proposal.summary == "Proposed changes."
    assert proposal.tests_to_run == ["python -m pytest -q"]


def test_edits_apply_to_the_committed_baseline_not_the_disk(tmp_path, git):
    """Every attempt is a full change set built from git HEAD, not from a half-edited file."""
    (tmp_path / "main.py").write_text(BASE)
    git("init", "-q", cwd=tmp_path)
    git("add", "-A", cwd=tmp_path)
    git("commit", "-qm", "base", cwd=tmp_path)

    (tmp_path / "main.py").write_text("garbage = True\n")   # a previous attempt's leftovers

    change = FileEdit(
        file_path="main.py", change_type="modify",
        edits=[Edit(find="return 1", replace="return 5")],
    )
    proposal = expand_edits(out(change), str(tmp_path))

    content = proposal.changes[0].proposed_content
    assert "return 5" in content
    assert "garbage" not in content
