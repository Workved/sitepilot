from datetime import date
import uuid

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class ProjectCreateIn(BaseModel):
    """Create a draft project anchored to one published V2 template version.

    The validation aliases retain compatibility with the existing Phase 2 field
    names while making the Phase 3 API vocabulary explicit.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    code: str | None = None
    name: str = Field(validation_alias=AliasChoices("name", "project_name"))
    client_name: str = Field(validation_alias=AliasChoices("client_name", "client"))
    site_address: str = Field(validation_alias=AliasChoices("site_address", "location"))
    description: str | None = None
    start_date: date = Field(validation_alias=AliasChoices("start_date", "proposed_start_date"))
    target_handover_date: date | None = None
    # A project can have any number of PMs and Supervisors. Send the lists;
    # the single fields are kept for older callers. Both are merged, in
    # order, with duplicates dropped - see `project_manager_ids`.
    project_manager_user_id: uuid.UUID | None = Field(
        default=None, validation_alias=AliasChoices("project_manager_user_id", "pm_user_id")
    )
    supervisor_user_id: uuid.UUID | None = None
    project_manager_user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    supervisor_user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    template_version_id: uuid.UUID
    assignment_reason: str | None = None

    @staticmethod
    def _merged(single: uuid.UUID | None, many: list[uuid.UUID]) -> list[uuid.UUID]:
        return list(dict.fromkeys(([single] if single else []) + list(many)))

    @property
    def project_manager_ids(self) -> list[uuid.UUID]:
        return self._merged(self.project_manager_user_id, self.project_manager_user_ids)

    @property
    def supervisor_ids(self) -> list[uuid.UUID]:
        return self._merged(self.supervisor_user_id, self.supervisor_user_ids)


class ProjectUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    client_name: str | None = None
    site_address: str | None = None
    description: str | None = None
    start_date: date | None = None
    target_handover_date: date | None = None
    template_version_id: uuid.UUID | None = None
    clear_target_handover_date: bool = False
    reason: str = Field(min_length=4)


class ProjectMembershipIn(BaseModel):
    employee_id: uuid.UUID
    project_role: str
    reason: str = Field(min_length=4)


class ProjectMembershipEndIn(BaseModel):
    reason: str = Field(min_length=4)


class ProjectStatusIn(BaseModel):
    status: str
    reason: str = Field(min_length=4)


class ProjectDeleteIn(BaseModel):
    confirmation: str
    reason: str = Field(min_length=4)


class ProjectRestoreIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=4)


class ProjectActivateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=4)


class ProjectTeamUpdateIn(BaseModel):
    project_manager_employee_id: uuid.UUID | None = None
    supervisor_employee_id: uuid.UUID | None = None
    reason: str = Field(min_length=4)


class ProjectRoleChangeRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_type: str
    # None for change_type="vacate" (empty the seat now, fill it later) -
    # required for "replacement". See ProjectRoleChangeService.request_role_change.
    replacement_employee_id: uuid.UUID | None = None
    # Which current holder is replaced or removed. Needed once a role has
    # more than one person; with exactly one holder it may be left out.
    previous_membership_id: uuid.UUID | None = None
    change_type: str = "replacement"
    reason: str = Field(min_length=4)


class ProjectRoleChangeRejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=4)
