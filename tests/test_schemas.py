import pytest
from pydantic import ValidationError

from app.schemas.coder_edits import CoderOutput
from app.schemas.coding import CodeProposal, Filechange
from app.schemas.plan import TaskPlan
from app.schemas.repository import RepositoryAnalysis
from app.schemas.review import ReviewFinding, ReviewResult


def _walk(node):
    """Yield every dict inside a JSON schema."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


@pytest.mark.parametrize("model", [TaskPlan, RepositoryAnalysis, CoderOutput, ReviewResult, CodeProposal])
def test_llm_schemas_have_no_list_size_limits(model):
    """Groq turns max_length into maxItems and rejects the whole call when it is exceeded.
    Sizes must be trimmed in code instead."""
    for node in _walk(model.model_json_schema()):
        assert "maxItems" not in node, f"{model.__name__} has maxItems"
        assert "minItems" not in node, f"{model.__name__} has minItems"


def test_repository_analysis_trims_long_lists_instead_of_failing():
    analysis = RepositoryAnalysis(
        relevant_files=[f"f{i}" for i in range(20)],
        where_to_change=[f"w{i}" for i in range(20)],
        conventions=[f"c{i}" for i in range(20)],
        constraints=[f"k{i}" for i in range(20)],
        missing_context=[f"m{i}" for i in range(20)],
    )
    assert len(analysis.relevant_files) == 8
    assert len(analysis.where_to_change) == 6
    assert len(analysis.conventions) == 5
    assert len(analysis.constraints) == 5
    assert len(analysis.missing_context) == 4
    assert analysis.conventions == ["c0", "c1", "c2", "c3", "c4"]   # keeps the first items


def test_repository_analysis_fields_all_default_to_empty():
    assert RepositoryAnalysis().conventions == []


def test_task_plan_trims_steps_and_risks():
    plan = TaskPlan(
        task_summary="x",
        steps=[f"s{i}" for i in range(10)],
        risks=[f"r{i}" for i in range(10)],
    )
    assert len(plan.steps) == 6
    assert len(plan.risks) == 3


def test_a_blocker_plan_is_valid_with_only_a_summary():
    plan = TaskPlan(task_summary="BLOCKER: there is no UserService in this repository")
    assert plan.allowed_files == []
    assert plan.steps == []
    assert plan.verification == "none"
    assert plan.task_summary.startswith("BLOCKER:")


def test_filechange_requires_content_for_create_and_modify():
    for kind in ("create", "modify"):
        with pytest.raises(ValidationError):
            Filechange(file_path="a.py", change_type=kind, explanation="x")


def test_filechange_delete_must_not_carry_content():
    with pytest.raises(ValidationError):
        Filechange(file_path="a.py", change_type="delete", proposed_content="x", explanation="x")
    assert Filechange(file_path="a.py", change_type="delete", explanation="x").proposed_content is None


def test_filechange_rejects_unknown_operations():
    with pytest.raises(ValidationError):
        Filechange(file_path="a.py", change_type="rename", proposed_content="x", explanation="x")


def test_review_result_roundtrip():
    result = ReviewResult(
        approved=True, summary="ok",
        findings=[ReviewFinding(severity="low", issue="nit", suggestion="fix")],
        required_changes=[], tests_to_run=["python -m pytest -q"],
    )
    again = ReviewResult.model_validate(result.model_dump())
    assert again == result


def test_review_finding_severity_is_restricted():
    with pytest.raises(ValidationError):
        ReviewFinding(severity="catastrophic", issue="x", suggestion="y")
