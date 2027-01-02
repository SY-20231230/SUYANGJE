"""Strict contracts for agent output (.claude/agents/*.md). Unknown fields are refused."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .enums import AgentId, AssessmentStatus, Consistency, Phase, ProposedStatus, SourceType, Verdict

SCHEMA_VERSION = "0.1.0"
Text = Annotated[str, Field(min_length=1, max_length=2000)]
LongText = Annotated[str, Field(min_length=1, max_length=4000)]  # one text that covers every check of a run
MAX_CHECKS = 9  # a run holds at most every approved check once
Ref = Annotated[str, Field(min_length=1, max_length=80)]
CheckId = Annotated[str, Field(pattern=r"^CHECK-\d{3}$")]
Refs = Annotated[list[Ref], Field(max_length=60)]
CheckIds = Annotated[list[CheckId], Field(max_length=10)]
Rate = Annotated[float, Field(ge=0, le=1)] | None
Count = Annotated[int, Field(ge=0)] | None


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Assignment(Strict):
    agent_id: AgentId
    phase: Phase
    check_ids: CheckIds
    input_kind: Literal["STAGE_RECORDS", "ORIGINAL_ONLY", "AUDIT_COMPARISON", "VERIFIED_SUMMARY"]
    reason: Text


class SkippedRole(Strict):
    agent_id: AgentId
    reason: Text


class AssignPayload(Strict):
    assignments: Annotated[list[Assignment], Field(max_length=10)]
    skipped_roles: Annotated[list[SkippedRole], Field(max_length=7)]
    blockers: Annotated[list[Text], Field(max_length=10)]
    approval_required: bool


class AssessmentItem(Strict):
    assessment_id: None
    check_id: CheckId
    original_verdict: Verdict
    assessment_summary: Text
    evidence_refs: Refs
    unknowns: Annotated[list[Text], Field(max_length=10)]
    status: AssessmentStatus
    confidence_basis: Text
    recommendation_ids: Refs


class ReviewPayload(Strict):
    assessments: Annotated[list[AssessmentItem], Field(max_length=5)]
    missing_check_ids: CheckIds
    review_required: bool


class AuditItem(Strict):
    check_id: CheckId
    original_verdict: Verdict
    consistency_status: Consistency
    discrepancy_reason: Text | None
    evidence_refs: Refs


class AuditPayload(Strict):
    audit_id: None
    initial_review_id: Ref | None
    referenced_assessments: Refs
    consistency_status: Consistency
    discrepancy_reason: Text | None
    evidence_refs: Refs
    reviewed_items: Annotated[list[AuditItem], Field(max_length=MAX_CHECKS)]
    manual_review_required: bool
    independence_limit: Text


class DecisionPayload(Strict):
    decision_id: None
    proposed_status: ProposedStatus
    reason: LongText
    source_audit_refs: Refs
    evidence_refs: Refs
    disputed_check_ids: CheckIds
    unverified_check_ids: CheckIds
    pending_approved_check_ids: CheckIds
    approval_required: bool


class OriginalItem(Strict):
    check_id: CheckId
    original_verdict: Verdict
    evidence_refs: Refs
    reason: Text


class ConfirmedItem(Strict):
    check_id: CheckId
    claim: Text
    evidence_refs: Annotated[list[Ref], Field(min_length=1, max_length=60)]
    audit_refs: Annotated[list[Ref], Field(min_length=1, max_length=60)]


class OpinionItem(Strict):
    check_id: CheckId
    assessment_refs: Refs
    interpretation: Text
    evidence_refs: Refs


class DisputedItem(Strict):
    check_id: CheckId
    discrepancy_reason: Text
    evidence_refs: Refs
    audit_refs: Refs


class UnverifiedItem(Strict):
    check_id: CheckId
    reason: Text
    evidence_refs: Refs


class RecommendationItem(Strict):
    check_id: CheckId
    recommendation_id: Ref
    description: Text
    evidence_refs: Refs


class ComparisonItem(Strict):
    previous_run_id: Ref
    comparable: bool
    confirmed_improvements: CheckIds
    unresolved_check_ids: CheckIds
    reason: Text | None


class Counts(Strict):
    planned: Count
    # "pass" is a Python keyword, hence the alias.
    passed: Count = Field(alias="pass")
    finding: Count
    inconclusive: Count
    skipped: Count
    error: Count
    completion_rate: Rate
    pass_rate: Rate


class ReportPayload(Strict):
    report_id: None
    summary: LongText
    decision_ref: Ref | None
    decision_status: ProposedStatus | None
    original_items: Annotated[list[OriginalItem], Field(max_length=MAX_CHECKS)]
    confirmed_items: Annotated[list[ConfirmedItem], Field(max_length=10)]
    ai_opinions: Annotated[list[OpinionItem], Field(max_length=20)]
    disputed_items: Annotated[list[DisputedItem], Field(max_length=10)]
    skipped_or_error_items: Annotated[list[OriginalItem], Field(max_length=MAX_CHECKS)]
    unverified_items: Annotated[list[UnverifiedItem], Field(max_length=20)]
    recommendations: Annotated[list[RecommendationItem], Field(max_length=10)]
    comparison: ComparisonItem | None
    counts: Counts
    source_refs: Refs
    caveats: Annotated[list[Text], Field(max_length=20)]


PAYLOADS: dict[tuple[AgentId, Phase], type[Strict]] = {
    (AgentId.YANGGWANG, Phase.ASSIGN): AssignPayload,
    (AgentId.MAEKCHEOLJANG, Phase.REVIEW): ReviewPayload,
    (AgentId.UMUNSUL, Phase.REVIEW): ReviewPayload,
    (AgentId.NAEHOA, Phase.REVIEW): ReviewPayload,
    (AgentId.UJUNGMUN, Phase.REVIEW): ReviewPayload,
    (AgentId.BAEGU, Phase.INITIAL): AuditPayload,
    (AgentId.BAEGU, Phase.CROSS_REVIEW): AuditPayload,
    (AgentId.YANGGWANG, Phase.DECIDE): DecisionPayload,
    (AgentId.GOKSAJEONG, Phase.REPORT): ReportPayload,
}


class AgentOutput(Strict):
    analysis_schema_version: Literal["0.1.0"]
    task_id: Ref
    run_id: Ref
    scenario_id: Ref
    scenario_version: Ref
    catalog_version: Ref
    input_snapshot_digest: Ref
    agent_id: AgentId
    role: Ref
    phase: Phase
    status: Literal["COMPLETED", "PARTIAL", "BLOCKED"]
    payload: dict[str, Any] | None
    limitations: Annotated[list[Text], Field(max_length=20)]


class TaskMeta(Strict):
    """Recorded by whoever observed the call, never by the agent itself."""

    task_id: Ref
    agent_id: AgentId
    phase: Phase
    source_type: SourceType
    invocation_ref: Ref | None = None
    started_at: Ref | None = None
    finished_at: Ref | None = None
    model_label: Ref | None = None
    usage: dict[str, int | float | None] | None = None
    input_snapshot_digest: Ref
    error_reason: Annotated[str, Field(max_length=300)] | None = None


class AnalysisImport(Strict):
    task: TaskMeta
    output: AgentOutput | None
