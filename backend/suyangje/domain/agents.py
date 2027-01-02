"""Agent registry: who may do what, in which phase, for which checks."""

from dataclasses import dataclass

from .enums import AgentId, Phase


@dataclass(frozen=True)
class AgentSpec:
    agent_id: AgentId
    name: str
    romanized: str
    role: str
    duty: str
    phases: tuple[Phase, ...]
    stage: int | None = None  # limits the role to one level's checks
    supported: bool = True


LEVEL_NAMES = {1: "정찰대", 2: "선발대", 3: "본대", 4: "별동대"}

AGENTS: dict[AgentId, AgentSpec] = {
    spec.agent_id: spec
    for spec in (
        AgentSpec(AgentId.YANGGWANG, "양광", "Yang Gwang", "COMMANDER", "총지휘 · 업무 배정과 진행 제안", (Phase.ASSIGN, Phase.DECIDE)),
        AgentSpec(AgentId.MAEKCHEOLJANG, "맥철장", "Maek Cheoljang", "SCOUT", "LEVEL 1 정찰대 결과 분석", (Phase.REVIEW,), 1),
        AgentSpec(AgentId.UMUNSUL, "우문술", "Umun Sul", "VANGUARD", "LEVEL 2 선발대 결과 분석", (Phase.REVIEW,), 2),
        AgentSpec(AgentId.NAEHOA, "내호아", "Nae Hoa", "MAIN_FORCE", "LEVEL 3 본대 결과 분석", (Phase.REVIEW,), 3),
        AgentSpec(AgentId.UJUNGMUN, "우중문", "U Jungmun", "SPECIAL_FORCE", "LEVEL 4 별동대 결과 분석", (Phase.REVIEW,), 4),
        AgentSpec(AgentId.BAEGU, "배구", "Bae Gu", "AUDITOR", "독립 감찰과 후속 대조", (Phase.INITIAL, Phase.CROSS_REVIEW)),
        AgentSpec(AgentId.GOKSAJEONG, "곡사정", "Goksa Jeong", "REPORTER", "종합 보고와 개선 권고", (Phase.REPORT,)),
    )
}

# Order in which a run is reviewed. BAEGU's INITIAL audit precedes the reviewers.
WORKFLOW: tuple[tuple[AgentId, Phase], ...] = (
    (AgentId.YANGGWANG, Phase.ASSIGN),
    (AgentId.BAEGU, Phase.INITIAL),
    (AgentId.MAEKCHEOLJANG, Phase.REVIEW),
    (AgentId.UMUNSUL, Phase.REVIEW),
    (AgentId.NAEHOA, Phase.REVIEW),
    (AgentId.UJUNGMUN, Phase.REVIEW),
    (AgentId.BAEGU, Phase.CROSS_REVIEW),
    (AgentId.YANGGWANG, Phase.DECIDE),
    (AgentId.GOKSAJEONG, Phase.REPORT),
)


# Steps the commander must assign before any later step may run. An assignment can
# neither add a step to WORKFLOW nor drop the analysis or the independent audit.
REQUIRED_PHASES = frozenset({Phase.INITIAL, Phase.REVIEW, Phase.CROSS_REVIEW})
COMMAND_GATE = "assignment-required"  # stored with every task accepted under this rule


def workflow_for(stages: set[int]) -> list[tuple[AgentId, Phase]]:
    """Steps that apply to a run whose plan covers the given levels."""
    return [
        step for step in WORKFLOW
        if AGENTS[step[0]].stage is None or AGENTS[step[0]].stage in stages
    ]
