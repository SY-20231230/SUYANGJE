"""Fixed vocabularies. Program verdicts, run states and AI states never share an enum."""

from enum import StrEnum


class Verdict(StrEnum):
    PASS = "PASS"
    FINDING = "FINDING"
    INCONCLUSIVE = "INCONCLUSIVE"
    SKIPPED = "SKIPPED"
    ERROR = "ERROR"


class RunState(StrEnum):
    REQUESTED = "REQUESTED"
    REJECTED = "REJECTED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    LIMIT_REACHED = "LIMIT_REACHED"
    FAILED = "FAILED"


ACTIVE_STATES = frozenset({RunState.REQUESTED, RunState.RUNNING})
REVIEWABLE_STATES = frozenset(
    {RunState.COMPLETED, RunState.CANCELLED, RunState.LIMIT_REACHED, RunState.FAILED}
)


class AgentId(StrEnum):
    YANGGWANG = "YANGGWANG"
    MAEKCHEOLJANG = "MAEKCHEOLJANG"
    UMUNSUL = "UMUNSUL"
    BAEGU = "BAEGU"
    GOKSAJEONG = "GOKSAJEONG"
    NAEHOA = "NAEHOA"
    UJUNGMUN = "UJUNGMUN"


class Phase(StrEnum):
    ASSIGN = "ASSIGN"
    REVIEW = "REVIEW"
    INITIAL = "INITIAL"
    CROSS_REVIEW = "CROSS_REVIEW"
    DECIDE = "DECIDE"
    REPORT = "REPORT"


class TaskState(StrEnum):
    """Display states. Only COMPLETED, FAILED and HELD are ever stored."""

    NOT_CALLED = "NOT_CALLED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    HELD = "HELD"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    UNSUPPORTED = "UNSUPPORTED"


class SourceType(StrEnum):
    ACTUAL = "ACTUAL"
    MANUAL = "MANUAL"
    SIMULATED = "SIMULATED"


class AssessmentStatus(StrEnum):
    SUPPORTED = "SUPPORTED"
    UNVERIFIED = "UNVERIFIED"
    DISPUTED = "DISPUTED"


class Consistency(StrEnum):
    CONSISTENT = "CONSISTENT"
    UNVERIFIED = "UNVERIFIED"
    DISPUTED = "DISPUTED"


class ProposedStatus(StrEnum):
    PROPOSE_CONTINUE = "PROPOSE_CONTINUE"
    HOLD = "HOLD"
    PROPOSE_REPORT = "PROPOSE_REPORT"
    STOP = "STOP"
    NEED_APPROVAL = "NEED_APPROVAL"
