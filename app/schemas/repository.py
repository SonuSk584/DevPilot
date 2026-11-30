from pydantic import BaseModel, Field, field_validator


class RepositoryAnalysis(BaseModel):
    relevant_files: list[str] = Field(
        default_factory=list,
        description="Up to 8 paths from the inventory that matter for this task",
    )
    where_to_change: list[str] = Field(
        default_factory=list,
        description="Up to 6 entries: file and function/location to modify or extend",
    )
    conventions: list[str] = Field(
        default_factory=list,
        description="Up to 5 short items: framework, import style, naming, patterns to follow",
    )
    constraints: list[str] = Field(
        default_factory=list,
        description="Up to 5 short items: things in the code that could break existing behavior",
    )
    missing_context: list[str] = Field(
        default_factory=list,
        description="Up to 4 short items: what could not be seen. Empty if nothing.",
    )

    @field_validator("relevant_files", mode="after")
    @classmethod
    def _trim_relevant_files(cls, v):
        return v[:8]

    @field_validator("where_to_change", mode="after")
    @classmethod
    def _trim_where_to_change(cls, v):
        return v[:6]

    @field_validator("conventions", "constraints", mode="after")
    @classmethod
    def _trim_five(cls, v):
        return v[:5]

    @field_validator("missing_context", mode="after")
    @classmethod
    def _trim_missing_context(cls, v):
        return v[:4]


class repositoryAnalysisRequest(BaseModel):
    task: str = Field(
        min_length=5,
        max_length=5000,
        description="Software engineering task"
    )
    repository_context: str = Field(
        min_length=10,
        max_length=30000,
        description="Repository files and code snippet"
    )


class RepositoryTaskRequest(BaseModel):
    repository_name: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[a-zA-Z0-9_-]+$"
    )

    task: str = Field(
        min_length=5,
        max_length=2000
    )