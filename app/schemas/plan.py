
from pydantic import BaseModel, Field, field_validator


class TaskPlan(BaseModel):
    task_summary: str = Field(
        description="One-sentence summary of the task. If the task names "
                    "entities that do not exist in the repository, start "
                    "with 'BLOCKER:' and explain what is missing."
    )
    constraints: list[str] = Field(
        default_factory=list,
        description="Explicit user constraints, copied verbatim. Empty if none."
    )
    allowed_files: list[str] = Field(
        default_factory=list,
        description="Files that may be created or modified. Existing files "
                    "must come from the inventory. Empty for a BLOCKER plan."
    )
    steps: list[str] = Field(
        default_factory=list,
        description="At most 6 ordered steps; each names the file and the "
                    "change. Empty for a BLOCKER plan."
    )
    risks: list[str] = Field(
        default_factory=list,
        description="At most 3 risks specific to this repository. "
                    "Empty if none."
    )
    verification: str = Field(
        default="none",
        description="Test command to run, or 'no tests allowed' if the "
                    "constraints forbid test files. Use 'none' for a "
                    "BLOCKER plan."
    )

    @field_validator("steps", mode="after")
    @classmethod
    def _trim_steps(cls, v):
        return v[:6]

    @field_validator("risks", mode="after")
    @classmethod
    def _trim_risks(cls, v):
        return v[:3]


class PlanRequest(BaseModel):
    task: str = Field(
        min_length=5,
        max_length=5000,
        description="Software engineering task to plan"
    )