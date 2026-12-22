"""Contracts for draft-only V2 template task mutations."""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.template_mutation_schemas import StrictTemplateMutationRequest


ScheduleClassification = Literal["pre_activation", "execution"]
MAX_SUBTASKS = 50
MAX_SUBTASK_LENGTH = 300
MAX_TASK_MATERIALS = 30


class TemplateTaskMaterialIn(BaseModel):
    """A material the task needs. `vendor_id` is the preferred vendor; left
    out, the material's usual vendor is used when the draft order is made."""
    material_id: uuid.UUID
    # The size or type, for a material that comes in several.
    variant: str | None = Field(default=None, max_length=60)
    quantity: Decimal = Field(gt=0, le=1_000_000, max_digits=12, decimal_places=2)
    vendor_id: uuid.UUID | None = None


def clean_subtasks(values: list[str]) -> list[str]:
    """Trim, drop blanks, and keep each subtask title to a sensible length."""
    cleaned = [value.strip() for value in values if isinstance(value, str) and value.strip()]
    for value in cleaned:
        if len(value) > MAX_SUBTASK_LENGTH:
            raise ValueError(f"A subtask can be at most {MAX_SUBTASK_LENGTH} characters.")
    return cleaned
TaskApplicability = Literal["mandatory", "conditional"]


class TemplateTaskCreateRequest(StrictTemplateMutationRequest):
    code: str = Field(min_length=1, max_length=80)
    sequence_no: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    schedule_classification: ScheduleClassification
    planned_start_day: int | None = Field(default=None, ge=1)
    planned_end_day: int | None = Field(default=None, ge=1)
    phase: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=200)
    applicability: TaskApplicability = "mandatory"
    task_class: str | None = Field(default=None, max_length=120)
    task_kind: str | None = Field(default=None, max_length=120)
    evidence_required: bool = False
    evidence_instructions: str | None = Field(default=None, max_length=2000)
    duration_days: int | None = Field(default=None, gt=0)
    subtasks: list[str] = Field(default_factory=list, max_length=MAX_SUBTASKS)
    materials: list[TemplateTaskMaterialIn] = Field(default_factory=list, max_length=MAX_TASK_MATERIALS)
    revision_token: str = Field(min_length=1, max_length=100)

    @field_validator("subtasks")
    @classmethod
    def normalize_subtasks(cls, value: list[str]) -> list[str]:
        return clean_subtasks(value)

    @field_validator("code", "title")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank.")
        return value

    @field_validator("description", "phase", "category", "task_class", "task_kind", "evidence_instructions")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class TemplateTaskUpdateRequest(StrictTemplateMutationRequest):
    revision_token: str = Field(min_length=1, max_length=100)
    code: str | None = Field(default=None, max_length=80)
    sequence_no: int | None = Field(default=None, gt=0)
    title: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    schedule_classification: ScheduleClassification | None = None
    planned_start_day: int | None = Field(default=None, ge=1)
    planned_end_day: int | None = Field(default=None, ge=1)
    phase: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=200)
    applicability: TaskApplicability | None = None
    task_class: str | None = Field(default=None, max_length=120)
    task_kind: str | None = Field(default=None, max_length=120)
    evidence_required: bool | None = None
    evidence_instructions: str | None = Field(default=None, max_length=2000)
    duration_days: int | None = Field(default=None, gt=0)
    subtasks: list[str] | None = Field(default=None, max_length=MAX_SUBTASKS)
    materials: list[TemplateTaskMaterialIn] | None = Field(default=None, max_length=MAX_TASK_MATERIALS)

    @field_validator("subtasks")
    @classmethod
    def normalize_subtasks(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else clean_subtasks(value)

    @field_validator("code", "title")
    @classmethod
    def normalize_optional_required_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank.")
        return value

    @field_validator("description", "phase", "category", "task_class", "task_kind", "evidence_instructions")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @model_validator(mode="after")
    def require_change(self) -> "TemplateTaskUpdateRequest":
        if not (self.model_fields_set - {"revision_token"}):
            raise ValueError("At least one task field must be supplied.")
        return self


class TemplateTaskReorderItem(BaseModel):
    task_id: uuid.UUID
    sequence_no: int = Field(gt=0)


class TemplateTaskReorderRequest(StrictTemplateMutationRequest):
    revision_token: str = Field(min_length=1, max_length=100)
    items: list[TemplateTaskReorderItem] = Field(min_length=1)


class TemplateTaskMutationItem(BaseModel):
    id: uuid.UUID
    template_version_id: uuid.UUID
    code: str
    sequence_no: int
    title: str
    description: str | None
    schedule_classification: str
    planned_start_day: int | None
    planned_end_day: int | None
    phase: str | None
    category: str | None
    applicability: str
    task_class: str | None
    task_kind: str | None
    evidence_required: bool
    evidence_instructions: str | None = None
    duration_days: int | None
    subtasks: list[str] = Field(default_factory=list)
    materials: list[dict] = Field(default_factory=list)


class TemplateTaskMutationResponse(BaseModel):
    task: TemplateTaskMutationItem
    revision_token: str


class TemplateTaskDeleteResponse(BaseModel):
    task_id: uuid.UUID
    deleted: bool = True
    revision_token: str
    # Filled only when the task was deleted together with its links.
    removed_dependency_ids: list[uuid.UUID] = []
    removed_gate_mapping_ids: list[uuid.UUID] = []


class TemplateTaskReorderResult(BaseModel):
    task_id: uuid.UUID
    code: str
    sequence_no: int


class TemplateTaskReorderResponse(BaseModel):
    items: list[TemplateTaskReorderResult]
    revision_token: str