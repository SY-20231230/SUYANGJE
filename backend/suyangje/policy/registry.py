"""TargetRegistry and ScenarioCatalog: the only source of targets, checks and scenarios."""

import json
from pathlib import Path

from ..domain.catalog import Catalog, CheckDef, Scenario, ScenarioFile, TargetFile, TargetProfile
from ..domain.errors import PolicyRejected
from .scope import APPROVED_CHECKS, APPROVED_ORIGINS, assert_profile_in_scope


class TargetRegistry:
    def __init__(self, profiles: list[TargetProfile]):
        for profile in profiles:
            assert_profile_in_scope(profile)
        self._profiles = {p.target_id: p for p in profiles}
        if len(self._profiles) != len(profiles):
            raise PolicyRejected("DUPLICATE_TARGET", "대상 프로필에 중복된 Target ID가 있습니다.")

    @classmethod
    def load(cls, config_dir: Path) -> "TargetRegistry":
        local = config_dir / "target_profiles.json"
        path = local if local.exists() else config_dir / "target_profiles.example.json"
        return cls(TargetFile.model_validate_json(path.read_text("utf-8")).targets)

    def assert_current(self, target_id: str, config_dir: Path) -> None:
        """Refuse when the file no longer holds the policy this process loaded and would run."""
        try:
            on_disk = type(self).load(config_dir)._profiles.get(target_id)
        except (OSError, ValueError, PolicyRejected):
            on_disk = None
        if on_disk != self._profiles.get(target_id):
            raise PolicyRejected("POLICY_CHANGED", "설정 파일의 정책이 프로그램을 시작할 때 읽은 내용과 다르거나 읽을 수 없습니다. 프로그램을 다시 시작한 뒤 범위를 확인하고 다시 승인하세요. 요청을 전송하지 않았습니다.")

    def all(self) -> list[TargetProfile]:
        return list(self._profiles.values())

    def get(self, target_id: str) -> TargetProfile:
        profile = self._profiles.get(target_id)
        if profile is None or target_id not in APPROVED_ORIGINS:
            raise PolicyRejected("TARGET_NOT_REGISTERED", "등록되지 않은 대상입니다. 요청을 전송하지 않았습니다.")
        if not profile.enabled:
            raise PolicyRejected("TARGET_DISABLED", "비활성 상태인 대상입니다. 요청을 전송하지 않았습니다.")
        return profile


class ScenarioCatalog:
    def __init__(self, catalog: Catalog, scenarios: list[Scenario]):
        self.catalog = catalog
        self.checks: dict[str, CheckDef] = {c.check_id: c for c in catalog.checks}
        self.recommendations = {r.recommendation_id: r for r in catalog.recommendations}
        self.scenarios = {(s.scenario_id, s.version): s for s in scenarios}
        if set(self.checks) != APPROVED_CHECKS:
            raise PolicyRejected("CATALOG_OUT_OF_SCOPE", "카탈로그가 승인된 CHECK-001~005와 다릅니다.")
        for scenario in scenarios:
            stages = [self.check(c).stage for c in scenario.check_ids]
            if stages != sorted(stages) or not set(scenario.target_ids) <= set(APPROVED_ORIGINS):
                raise PolicyRejected("SCENARIO_OUT_OF_SCOPE", "승인 범위를 벗어난 시나리오입니다.")

    @classmethod
    def load(cls, config_dir: Path) -> "ScenarioCatalog":
        catalog = Catalog.model_validate(json.loads((config_dir / "catalog.json").read_text("utf-8")))
        scenarios = ScenarioFile.model_validate(json.loads((config_dir / "scenarios.json").read_text("utf-8")))
        return cls(catalog, scenarios.scenarios)

    def assert_current(self, config_dir: Path) -> None:
        try:
            on_disk = type(self).load(config_dir)
            same = on_disk.catalog == self.catalog and on_disk.scenarios == self.scenarios
        except (OSError, ValueError, PolicyRejected):
            same = False
        if not same:
            raise PolicyRejected("POLICY_CHANGED", "검증 항목 또는 시나리오 파일이 프로그램을 시작할 때와 다르거나 읽을 수 없습니다. 프로그램을 다시 시작한 뒤 다시 승인하세요. 요청을 전송하지 않았습니다.")

    @property
    def version(self) -> str:
        return self.catalog.catalog_version

    def check(self, check_id: str) -> CheckDef:
        if check_id not in self.checks:
            raise PolicyRejected("CHECK_NOT_APPROVED", "승인되지 않은 검증 항목입니다.")
        return self.checks[check_id]

    def get(self, scenario_id: str, version: str) -> Scenario:
        scenario = self.scenarios.get((scenario_id, version))
        if scenario is None:
            raise PolicyRejected(
                "SCENARIO_NOT_SUPPORTED",
                "지원하지 않는 시나리오 또는 버전입니다. LEVEL 3/4는 이번 버전에서 실행할 수 없습니다.",
            )
        return scenario
