from typing import Literal
from pydantic import BaseModel, Field


class Edit(BaseModel):
    find: str = Field(description="Exact existing text to replace. Must appear exactly once in the file. Include EVERY line you want replaced or removed.")
    replace: str = Field(description="Replacement text.")


class FileEdit(BaseModel):
    file_path: str
    change_type: Literal["modify", "create", "delete"] | None = Field(
        default=None,
        description="'modify' for edits, 'create' for a new file, 'delete' to remove a file.",
    )
    edits: list[Edit] = Field(default_factory=list, description="Anchored edits for an existing file.")
    content: str = Field(default="", description="Full file content, for a new file or a full rewrite of a small file.")
    explanation: str = ""


class CoderOutput(BaseModel):
    summary: str = ""
    changes: list[FileEdit]
    tests_to_run: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)