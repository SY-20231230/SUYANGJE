"""Strict models for the fixed catalog, scenarios and local target profiles."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CheckDef(Strict):
    check_id: str
    name: str
    stage: int = Field(ge=1, le=4)
    purpose: str
    expected_behavior: str
    recommendation_id: str | None


class Recommendation(Strict):
    recommendation_id: str
    check_id: str
    condition: Literal["FINDING"]
    description: str


class Catalog(Strict):
    catalog_version: str
    checks: list[CheckDef]
    recommendations: list[Recommendation]


class Scenario(Strict):
    scenario_id: str
    version: str
    catalog_version: str  # when its checks were last defined; new checks for other scenarios leave it alone
    name: str
    target_ids: list[str]
    check_ids: list[str]


class ScenarioFile(Strict):
    scenarios: list[Scenario]


class ServicePolicy(Strict):
    path: str
    expected_status: int
    verify_configuration: bool


class HeaderRule(Strict):
    policy_id: str
    name: str
    expected: str


class HeaderPolicy(Strict):
    path: str
    required_headers: list[HeaderRule] = Field(min_length=1)


class DiagnosticPolicy(Strict):
    path: str
    expected_status: int
    marker_id: str
    marker: str


class InputCase(Strict):
    case_id: str
    value: str = Field(pattern=r"^\d{1,3}$")  # harmless integers only
    expected: Literal["ACCEPT", "REJECT"]


class InputPolicy(Strict):
    path: str
    parameter: str
    cases: list[InputCase] = Field(min_length=1, max_length=5)


class AccessPolicy(Strict):
    path: str
    policy_id: str
    denied_status: int
    marker_id: str
    marker: str


class CompositeHeaderPolicy(Strict):
    """The same headers on one normal and one error response of the same path."""
    path: str
    parameter: str
    normal_value: str = Field(pattern=r"^\d{1,3}$")
    normal_status: int
    error_value: str = Field(pattern=r"^\d{1,3}$")
    error_status: int
    required_headers: list[HeaderRule] = Field(min_length=1)


class CompositeAccessPolicy(Strict):
    """A protected path asked once plainly and once with a fixed value outside the documented range."""
    path: str
    parameter: str
    error_value: str = Field(pattern=r"^\d{1,3}$")
    policy_id: str
    denied_status: int
    marker_id: str
    marker: str


class RepeatPolicy(Strict):
    """One status request sent five times in a row. The count is part of the approved check, not a setting."""
    path: str
    count: Literal[5]
    expected_status: int


class AfterInputPolicy(Strict):
    """One fixed boundary input, then one look at the service status."""
    path: str
    parameter: str
    value: str = Field(pattern=r"^\d{1,3}$")
    status_path: str
    expected_status: int


class Policies(Strict):
    service: ServicePolicy = Field(alias="CHECK-001")
    headers: HeaderPolicy | None = Field(default=None, alias="CHECK-002")
    diagnostics: DiagnosticPolicy | None = Field(default=None, alias="CHECK-003")
    inputs: InputPolicy | None = Field(default=None, alias="CHECK-004")
    access: AccessPolicy | None = Field(default=None, alias="CHECK-005")
    composite_headers: CompositeHeaderPolicy | None = Field(default=None, alias="CHECK-006")
    composite_access: CompositeAccessPolicy | None = Field(default=None, alias="CHECK-007")
    repeat: RepeatPolicy | None = Field(default=None, alias="CHECK-008")
    after_input: AfterInputPolicy | None = Field(default=None, alias="CHECK-009")

    def paths(self) -> set[str]:
        declared = (self.service, self.headers, self.diagnostics, self.inputs, self.access, self.composite_headers, self.composite_access, self.repeat, self.after_input)
        return {p.path for p in declared if p is not None} | ({self.after_input.status_path} if self.after_input else set())


class TargetProfile(Strict):
    target_id: str
    name: str
    base_url: str
    configuration_version: str
    enabled: bool
    scope_summary: str
    policies: Policies
    policy_version: str | None = Field(default=None, min_length=1, max_length=40)  # a label the administrator maintains


class TargetFile(Strict):
    targets: list[TargetProfile]
