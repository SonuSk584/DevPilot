import pytest

from app.schemas.coder_edits import CoderOutput, Edit, FileEdit
from app.service.edit_expander import expand_edits

BASE = "x = 1\n\n\ndef f():\n    return 1\n"


@pytest.fixture
def ws(tmp_path):
    (tmp_path / "main.py").write_text(BASE)
    return str(tmp_path)


def out(*changes):
    return CoderOutput(
        summary="s", changes=list(changes), tests_to_run=["python -m pytest -q"]
    )


def add_g():
    """Edit that adds a new function g() after f()."""
    return Edit(find="return 1", replace="return 1\n\n\ndef g():\n    return 2")


# ---------- undefined names ----------

def test_undefined_name_is_rejected(ws):
    change = FileEdit(
        file_path="main.py",
        edits=[Edit(find="return 1", replace="raise HTTPException(404)")],
    )
    with pytest.raises(ValueError, match="undefined name.*HTTPException"):
        expand_edits(out(change), ws)


def test_added_import_makes_the_same_code_valid(ws):
    change = FileEdit(
        file_path="main.py",
        edits=[
            Edit(find="x = 1", replace="from fastapi import HTTPException\nx = 1"),
            Edit(find="return 1", replace="raise HTTPException(404)"),
        ],
    )
    proposal = expand_edits(out(change), ws)
    assert "from fastapi import HTTPException" in proposal.changes[0].proposed_content


def test_undefined_name_in_a_new_file_is_rejected(ws):
    change = FileEdit(file_path="new.py", content="value = missing_name + 1\n")
    with pytest.raises(ValueError, match="missing_name"):
        expand_edits(out(change), ws)


def test_names_already_undefined_in_the_baseline_are_not_blamed(tmp_path):
    (tmp_path / "legacy.py").write_text("y = already_broken()\n")
    change = FileEdit(
        file_path="legacy.py",
        edits=[Edit(find="y = already_broken()", replace="y = already_broken()\nz = 2")],
    )
    proposal = expand_edits(out(change), str(tmp_path))
    assert "z = 2" in proposal.changes[0].proposed_content


# ---------- retries must not lose earlier work ----------

def test_retry_that_drops_a_new_function_is_rejected(ws):
    first = expand_edits(out(FileEdit(file_path="main.py", edits=[add_g()])), ws)

    only_the_fix = FileEdit(
        file_path="main.py", edits=[Edit(find="x = 1", replace="x = 5")]
    )
    with pytest.raises(ValueError, match="dropped.*g"):
        expand_edits(out(only_the_fix), ws, previous=first)


def test_retry_that_repeats_earlier_work_plus_the_fix_is_accepted(ws):
    first = expand_edits(out(FileEdit(file_path="main.py", edits=[add_g()])), ws)

    complete = FileEdit(
        file_path="main.py",
        edits=[Edit(find="x = 1", replace="x = 5"), add_g()],
    )
    proposal = expand_edits(out(complete), ws, previous=first)
    content = proposal.changes[0].proposed_content
    assert "def g()" in content and "x = 5" in content


def test_files_omitted_on_a_retry_are_carried_forward(ws):
    first = expand_edits(
        out(
            FileEdit(file_path="main.py", edits=[add_g()]),
            FileEdit(file_path="test_main.py", content="def test_g():\n    assert True\n"),
        ),
        ws,
    )

    retry = FileEdit(file_path="main.py", edits=[add_g()])
    proposal = expand_edits(out(retry), ws, previous=first)

    assert {c.file_path for c in proposal.changes} == {"main.py", "test_main.py"}
    carried = next(c for c in proposal.changes if c.file_path == "test_main.py")
    assert "def test_g" in carried.proposed_content


def test_without_previous_nothing_is_carried_or_checked(ws):
    only_the_fix = FileEdit(
        file_path="main.py", edits=[Edit(find="x = 1", replace="x = 5")]
    )
    proposal = expand_edits(out(only_the_fix), ws)
    assert [c.file_path for c in proposal.changes] == ["main.py"]