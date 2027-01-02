# SUYANGJE v0.1 — 시스템 아키텍처 설계서

| 항목 | 내용 |
|---|---|
| 문서 ID | SY-ARCH-001 |
| 문서 버전 | v0.1 설계 초안 |
| 기준일 | 2026-12-27 |
| 기획·개발 책임 | 윤성용 |
| 상위 문서 | PROJECT_PLAN.md, REQUIREMENTS.md |
| 연관 문서 | AGENT_SPEC.md, VALIDATION_SCENARIOS.md, TEST_PLAN.md |
| 설계 목표 | 로컬 보안 검증 엔진과 Claude Code 기반 역할별 분석·지휘·감찰·보고의 분리 |
| 구현 상태 | 설계 단계. 설치, 구현 및 실행 결과는 미확인 |

## 1. 아키텍처 선택

v0.1은 단일 호스트에서 실행하는 모듈러 모놀리스와 별도의 Claude Code 분석 워크플로를 채택한다. 분산 서비스, 메시지 브로커, 클라우드 배포, 자동 공격 생성, 자동 보완 및 제품 내 모델 API는 이번 버전에서 제외한다.

**핵심 원칙:** 검증 엔진은 결정론적 정책 및 승인에 따라 고정 점검을 실행한다. AI 계층은 검증 기록을 읽고 역할별 평가를 수행한다. AI의 판단과 실제 요청 실행은 연결되지 않으며, 남은 승인된 점검을 제안하더라도 관리자가 별도의 실행을 승인해야 한다.

| 결정 | 선택 | 근거 |
|---|---|---|
| ADR-001 | 모듈러 모놀리스 | 4시간 초도 모델 및 7일 MVP에 맞춰 배포·디버깅 부담 절감 |
| ADR-002 | Python 3.12 우선, FastAPI + HTTPX | 익숙한 백엔드 환경 및 검증 모듈 분리. 실제 설치 호환성 확인 후 확정 |
| ADR-003 | SQLite + 표준 sqlite3 | 독립 DB 서버 없이 로컬 이력 저장, 트랜잭션 및 참조 무결성 |
| ADR-004 | React + Vite + TypeScript | 단계별 결과, 감찰, 보고 화면. 시간 부족 시 최소 로컬 UI로 대체 가능 |
| ADR-005 | Docker 기반 로컬 랩 | 운영 시스템과 구분되는 재현 가능한 검증 대상 |
| ADR-006 | Claude Code의 별도 세션 및 역할별 호출 | 제품 API 키 없이 개발 환경에서 실제 멀티 에이전트 PoC 확인 |
| ADR-007 | 구조화 파일 기반 결과 교환 | AI 세션과 엔진의 직접 호출·DB 쓰기 권한 분리 |
| ADR-008 | 순차 실행, 단일 실행 워커 | 초기 실행 제어와 중지, 결과 기록의 단순화 |

Python 버전, 패키지 고정 버전, Docker 및 Claude Code 지원 기능은 구현 환경에서 확인한다. 위 선택은 설계 제안이며 설치 완료 또는 호환성 검증을 의미하지 않는다.

## 2. 시스템 구성도

```mermaid
flowchart TB
  U[관리자 / 개발자]
  subgraph APP[SUYANGJE 로컬 프로그램]
    UI[React 대시보드]
    API[FastAPI 로컬 API]
    S[Run Service / 사용자 승인 확인]
    P[고정 대상·시나리오·실행 정책]
    E[Validation Engine / 순차 점검]
    J[판정 및 최소 증거 정규화]
    I[분석 결과 검증·가져오기]
    DB[(SQLite 원본 결과 / 별도 AI 기록)]
    X[마스킹된 분석용 스냅샷 내보내기]
    UI --> API --> S --> P --> E --> J --> DB
    API --> I --> DB
    DB --> X
    DB --> API
  end
  subgraph LAB[격리된 로컬 실험 환경]
    L1[LAB-JUICE]
    L2[LAB-CONTROL-A / B]
  end
  subgraph AI[별도 Claude Code 분석 환경]
    C1[양광: 업무 배정]
    M[맥철장: L1 결과]
    V[우문술: L2 결과]
    B1[배구: 원본 증거 독립 검토]
    B2[배구: 수행 보고 대조]
    C2[양광: 진행 제안 / 보류 판단]
    G[곡사정: 근거 기반 보고]
    C1 --> M
    C1 --> V
    C1 --> B1
    B1 --> B2
    M --> B2
    V --> B2
    M --> C2
    V --> C2
    B2 --> C2 --> G
  end
  U --> UI
  E -->|승인된 고정 로컬 점검만| L1
  E -->|승인된 고정 로컬 점검만| L2
  X -->|관리자가 전달한 최소 자료| C1
  G -->|관리자가 검토 후 가져오기| I
  C2 -. 추가 실행은 관리자 확인 .-> U
```

실제 점검을 수행하는 프로세스와 AI 분석 세션을 분리한다. 화살표는 논리적 정보 흐름이며 AI가 점검 엔진이나 Docker를 직접 제어한다는 뜻이 아니다. 패키지 설치·이미지 취득 과정과 검증 실행 단계의 네트워크 권한도 분리한다.

## 3. 개발 환경 및 기술 스택

| 계층 | 채택 기술 | 범위 |
|---|---|---|
| OS 및 IDE | Windows 11 / VS Code / Git | 개발 및 실행 |
| Backend | Python, FastAPI, Pydantic | API, 입력 계약, 실행 서비스 |
| HTTP 통신 | HTTPX | 사전 선언된 고정 로컬 점검 전용 |
| DB | SQLite, sqlite3 | 로컬 이력, 거래 단위 저장 |
| Frontend | React, TypeScript, Vite | 대시보드 및 결과 화면 |
| 테스트 | Pytest, 로컬 합성 fixture 및 모의 객체 | 정책, 판정, 기록, 오류, AI 결과 수용 검증 |
| 랩 | Docker, OWASP Juice Shop, 자체 통제 앱 | 인터넷에 공개하지 않는 개발자 관리 실험 환경 |
| AI | Claude Code CLI 또는 VS Code 확장 | 구분된 역할별 실제 호출 및 결과 분석 |
| 소스 관리 | Git / GitHub, Apache-2.0 | 공개 코드와 합성 예시만 공유 |

### 3.1 오픈소스 활용 방침

- OWASP Juice Shop: https://github.com/juice-shop/juice-shop — 설치 출처 확인과 로컬 연동 시험 목적. 외부 공개 사이트를 대상으로 하지 않는다.
- 참고 후보인 DVWA/crAPI는 이번 버전에 포함하지 않는다.
- 공식 패키지·이미지를 확인하고 실험 버전/이미지 식별자, 출처 및 라이선스를 기록한다. 임의 오픈소스의 에이전트 지침, 스크립트 또는 플러그인을 실행 권한과 함께 자동 도입하지 않는다.
- 타 프로젝트의 코드 복사는 필요성 및 라이선스를 검토한 뒤 결정한다. v0.1의 핵심 기능은 자체 코드로 구현하고 외부 도구의 출력은 그대로 신뢰하지 않는다.
- 개발 시작 전 Python, Node, Docker, Claude Code 실행 가능 여부와 실제 프로젝트 위치를 확인한다. 사용량 한도 문제는 AI 분석 상태에만 영향을 주며 점검 결과를 잃지 않는다.

## 4. 디렉터리 구조 (구현 목표)

```text
SUYANGJE/
├── README.md
├── LICENSE
├── .gitignore
├── CLAUDE.md                         # 4단계에서 작성
├── docs/
│   ├── PROJECT_PLAN.md
│   ├── REQUIREMENTS.md
│   ├── AGENT_SPEC.md
│   ├── VALIDATION_SCENARIOS.md
│   ├── ARCHITECTURE.md
│   ├── TEST_PLAN.md
│   └── TEST_RESULTS.md               # 실제 실험 이후 작성
├── .claude/
│   └── agents/                       # 5단계에서 역할 설정
│       ├── yanggwang.md
│       ├── maekcheoljang.md
│       ├── umunsul.md
│       ├── naehoa.md
│       ├── ujungmun.md
│       ├── baegu.md
│       └── goksajeong.md
├── backend/
│   ├── pyproject.toml
│   ├── suyangje/                     # Python 패키지
│   │   ├── main.py
│   │   ├── api/                      # targets, scenarios, runs, analysis, reports
│   │   ├── domain/                   # 상태, 데이터 계약, 식별자
│   │   ├── policy/                   # 승인 대상/항목, 실행 한도, 중지
│   │   ├── validation/               # 고정 체크, 판정, 최소 증거
│   │   ├── services/                 # 실행·재검증·조회·결과 가져오기
│   │   ├── persistence/              # SQLite, 스키마 및 트랜잭션
│   │   └── reporting/                # 규칙 기반 권고, 보고서 및 집계
│   └── tests/
│       ├── unit/
│       ├── integration/
│       ├── acceptance/              # 실제 호출 스크립트의 역할 호출과 권한 (T-014, T-028)
│       └── fixtures/                # 합성 데이터만
├── frontend/
│   ├── package.json
│   └── src/
│       ├── api/
│       ├── components/
│       ├── pages/
│       └── types/
├── lab/
│   ├── README.md
│   ├── compose.yaml
│   └── control_app/                 # 자체 로컬 정책 비교용 앱
├── config/
│   ├── catalog.json                 # 카탈로그 0.3.0
│   ├── scenarios.json               # 고정 시나리오
│   └── target_profiles.example.json # 실제 로컬 구성은 별도 관리
└── runtime/                         # 생성 파일, Git 제외
    ├── suyangje.sqlite3
    ├── backups/                     # DB 업그레이드 전 백업
    ├── observations/                # 역할 호출마다 관측한 기록
    ├── imports/                     # AI 출력 후보와 거부된 출력
    └── exp06/                       # 비교 실험의 회차별 결과
```

실제 Claude Code 분석은 소스·DB·실행 권한이 없는 별도 검토용 디렉터리에서 최소 자료만 제공하는 방식을 우선한다. runtime 디렉터리는 운영체제 권한으로 구분하고, 에이전트에 전체 디렉터리나 저장소를 읽도록 허용하지 않는다. 내호아(naehoa.md)와 우중문(ujungmun.md)의 설정 파일은 v0.2의 Phase 2와 Phase 3에서 추가했다.

## 5. 백엔드 모듈 및 책임

| 모듈 | 주요 책임 | 범위에서 제외 |
|---|---|---|
| API Router | 요청 스키마 검증, 조회, 명시적 실행 및 중지 입력 | 사용자 임의 주소·명령·코드 입력 |
| TargetRegistry | 승인된 Target ID 및 구성 버전 조회 | 자동 탐색, 외부 대상 자동 등록 |
| ScenarioCatalog | 고정 SCN/CHECK ID, 단계·적용 여부·판정 버전 관리 | AI 시나리오 실행 코드 생성 |
| ScopePolicy | 등록 프로필·점검 항목·명시적 실행 승인 검사, 허용 경계 강제 | AI의 권한 부여 |
| RunService | 새 Run ID, 실행 상태, 단일 워커, 취소 및 재검증 연결 | 무인 반복·자동 강도 증가 |
| ValidationEngine | 카탈로그의 승인된 점검을 순차 실행 | 임의 요청 및 고강도 시험 |
| VerdictEvaluator | 관측 요약과 고정 기대 정책 비교, 5개 판정 상태 반환 | AI의 원본 판정 수정 |
| EvidenceSanitizer | 구조화된 최소 관측·근거만 추출, 길이 제한·비밀형 값 제거 | 원문 응답 로그 및 저장 |
| Repository | 실행과 결과 저장·조회, 원본 종료 후 불변 유지 | AI 직접 DB 쓰기 |
| AnalysisExchange | 분석용 자료 생성, 검토 결과 계약·근거 검증 | 가져오기 결과로 새 요청 실행 |
| ReportingService | 규칙 기반 권고, 집계, 검증된 AI 요약 및 미확정 영역 표시 | 자동 패치·보안 등급 추정 |

모듈 사이 의존은 API → 서비스 → 도메인 정책/검증 및 저장 계층을 따른다. 판정 객체와 분석 객체는 분리하고, 대시보드는 백엔드의 읽기 모델을 사용한다.

## 6. 실행 상태 모델 및 안전 제어

### 6.1 실행 상태

```mermaid
stateDiagram-v2
  [*] --> REQUESTED
  REQUESTED --> REJECTED: 승인 또는 범위 불충족
  REQUESTED --> RUNNING: 유효한 승인 및 계획
  RUNNING --> COMPLETED: 계획 실행 종료
  RUNNING --> CANCELLED: 관리자 중지
  RUNNING --> LIMIT_REACHED: 시간 또는 요청 상한
  RUNNING --> FAILED: 엔진 오류
  COMPLETED --> [*]
  REJECTED --> [*]
  CANCELLED --> [*]
  LIMIT_REACHED --> [*]
  FAILED --> [*]
```

COMPLETED는 실행 프로세스 종료를 뜻하며 모든 항목의 PASS 또는 AI 검토 완료를 뜻하지 않는다. 종료 시 미실행 항목은 SKIPPED와 이유를 저장한다. 실행 오류는 해당 항목의 ERROR, 엔진 중단은 실행 FAILED 등으로 구분한다. 예기치 않은 서비스 재시작 시 미종료 실행은 FAILED 및 중단 원인으로 기록한다. 자동 재시작하지 않는다.

### 6.2 강제되는 정책

- 승인된 LAB-JUICE, LAB-CONTROL-A, LAB-CONTROL-B 및 고정 카탈로그만 지원한다.
- 서비스/UI/API와 실험 대상은 로컬 전용이다. LAN·인터넷에 열지 않는다.
- 호스트와 랩의 네트워크 경계, 등록 대상 프로필을 확인한다. 외부 통신, 리다이렉트 및 범위 밖 연결은 수행하지 않는다. 승인된 연결만 허용하는 실제 환경 통제가 필요하며 UI 검증만으로 신뢰하지 않는다.
- 요청별 5초, 전체 30초, 최대 10개 요청, 실행 동시성 1, 자동 재시도 없음(기존 시나리오 한도 유지). 대상에는 선언된 경로의 GET 요청만 보낸다. v0.2의 LEVEL 3/4에도 같은 한도를 적용한다. 예외는 v0.2.1의 SCN-ALL 하나로, 요청 상한만 20개다. `policy/limits.py`의 `limits_for`가 승인 전 검사, 승인 화면, 실행 엔진, 기록 표시에 같은 값을 제공하며 설정 파일로는 바꿀 수 없다.
- 실행 직전과 각 점검 시작 전 사용자 중지 및 한도를 검사한다. 진행 중인 요청의 취소/타임아웃과 함께 새로운 요청 시작 금지를 테스트한다.
- 전체 대상에 대한 임의 공격 생성, 인증 우회, 부하 증가, 대상 변경, 제3자 시스템이나 운영 데이터 처리 없음.
- 에이전트의 제안은 별도의 읽기 자료이며 등록된 실행 API 호출을 유발하지 않는다.

실제 네트워크 격리가 확인되지 않으면 실험을 실행하지 않는다. 개발·설치 과정의 외부 연결과 실제 점검 과정의 연결 통제를 구별한다.

## 7. 데이터 모델

ID는 UUID 문자열 또는 고정 카탈로그 ID를 사용한다. UTC ISO 8601 시각을 저장하고 UI에서 KST로 표시한다. 시간 측정은 단조 시계를 사용하며 경과 시간은 밀리초 정수로 기록한다. JSON 필드는 스키마 검증 후 제한된 구조만 저장한다.

| 테이블 | 주요 필드 (PK/FK 포함) |
|---|---|
| test_targets | target_id TEXT PK, name TEXT, configuration_version TEXT, scope_summary TEXT, enabled BOOL |
| scenarios | scenario_id TEXT + version TEXT 복합 PK, name TEXT, catalog_version TEXT |
| scenario_items | scenario_id + version FK, check_id TEXT, stage INT, position INT, expected_behavior TEXT; 복합 PK(scenario_id, version, position) |
| validation_runs | run_id TEXT PK, target_id FK, configuration_version TEXT, scenario_id + scenario_version FK, catalog_version TEXT, state TEXT, approved_scope_summary TEXT, approval_reference TEXT, planned_count INT, request_count INT, started_at TEXT, finished_at TEXT NULL, duration_ms INT NULL, previous_run_id FK NULL, stop_reason TEXT NULL |
| validation_results | result_id TEXT PK, run_id FK, check_id TEXT, stage INT, verdict TEXT, expected_behavior TEXT, observed_summary TEXT, reason TEXT, duration_ms INT, recommendation_id TEXT NULL; UNIQUE(run_id, check_id) |
| evidence | evidence_id TEXT PK, result_id FK, evidence_summary TEXT, evidence_digest TEXT NULL, created_at TEXT |
| recommendations | recommendation_id TEXT PK, check_id TEXT, condition TEXT, description TEXT, catalog_version TEXT |
| agent_tasks | task_id TEXT PK, run_id FK, agent_id TEXT, role TEXT, phase TEXT, state TEXT, source_type TEXT, invocation_ref TEXT NULL, input_snapshot_digest TEXT, started_at/finished_at TEXT NULL, model_label TEXT NULL, usage_json TEXT NULL, error_reason TEXT NULL |
| agent_assessments | assessment_id TEXT PK, task_id FK, run_id FK, check_id TEXT, assessment_summary TEXT, unknowns_json TEXT, evidence_refs_json TEXT, confidence_basis TEXT, status TEXT |
| audit_reviews | review_id TEXT PK, run_id FK, task_id FK, phase TEXT, initial_review_id FK NULL, referenced_assessments_json TEXT, consistency_status TEXT, discrepancy_reason TEXT NULL, evidence_refs_json TEXT |
| command_decisions | decision_id TEXT PK, run_id FK, task_id FK, proposed_status TEXT, reason TEXT, evidence_refs_json TEXT, source_audit_refs_json TEXT, approval_required BOOL, approval_status TEXT |
| reports | report_id TEXT PK, run_id FK, task_id FK NULL, source_type TEXT, source_refs_json TEXT, summary_json TEXT, caveats_json TEXT, created_at TEXT |
| run_policy_records (v0.1.1) | run_id TEXT PK/FK, policy_version TEXT NULL, criteria_hash TEXT, target_config_hash TEXT, policy_snapshot_json TEXT, expected_json TEXT, engine_version TEXT, created_at TEXT |

원본 ValidationResult와 Evidence는 검증 프로세스에서만 생성한다. ID 교차 참조, ENUM, 필수값, 허용 상태 전이는 서비스와 DB 제약으로 점검한다. 분석·감찰·보고는 별도 레코드를 추가하며 원본 결과를 덮어쓰지 않는다. 종료된 실행을 수정하지 않고 후속 실행 ID를 생성한다.

### 7.1 관계

```mermaid
erDiagram
  TEST_TARGETS ||--o{ VALIDATION_RUNS : targets
  SCENARIOS ||--o{ SCENARIO_ITEMS : contains
  SCENARIOS ||--o{ VALIDATION_RUNS : uses
  VALIDATION_RUNS ||--o{ VALIDATION_RESULTS : records
  VALIDATION_RESULTS ||--o{ EVIDENCE : supports
  VALIDATION_RUNS ||--o| RUN_POLICY_RECORDS : judged_by
  VALIDATION_RUNS ||--o{ AGENT_TASKS : reviewed_by
  AGENT_TASKS ||--o{ AGENT_ASSESSMENTS : produces
  AGENT_TASKS ||--o{ AUDIT_REVIEWS : audits
  AGENT_TASKS ||--o{ COMMAND_DECISIONS : proposes
  VALIDATION_RUNS ||--o{ REPORTS : summarized
  VALIDATION_RUNS o|--o{ VALIDATION_RUNS : previous
```

### 7.2 데이터 규칙

- SQLite 외래 키 활성화, 명시적 거래, 실패 시 롤백, 원본과 AI 결과의 별도 추가.
- 수동 재검증은 previous_run_id를 보유하며, 동일 카탈로그·시나리오 및 비교 가능 정책인지 검사한다.
- digest는 최소 자료의 무결성 대조에 사용하며 악의적 로컬 관리자에 대한 위변조 방지나 증거의 독립 수집을 보증하지 않는다.
- v0.1에서 삭제·수정 API, 실제 운영 데이터 또는 원문 로그 저장은 제공하지 않는다.
- index 후보: validation_runs(target_id, started_at), validation_results(run_id), agent_tasks(run_id, agent_id), audit_reviews(run_id), reports(run_id).
- 실제 DDL, 마이그레이션, 타입·검증 규칙은 구현 후 테스트로 확정한다.

### 7.3 정책 이력과 비교 (v0.1.1)

- 실행을 만드는 거래에서 정책 기록을 함께 저장한다. 수정·삭제와 이전 실행에 대한 추가는 DB 트리거가 거부한다.
- `criteria_hash`는 시나리오가 적용하는 판정 규칙, `target_config_hash`는 대상의 등록 구성 전체를 정규화한 SHA-256이다. `policy_version`은 이름일 뿐이며 해시에 포함하지 않는다.
- 스냅샷에 대상 주소를 넣지 않고 실험용 표식은 digest로 바꾼다. 비밀 형태의 값이 있으면 기록과 실행을 모두 거부한다.
- 승인할 때와 실행 직전에 설정 파일을 다시 읽는다. 시작 시점과 다르거나 읽을 수 없으면 요청 없이 거부한다.

| 비교 가능 여부 | 조건 | 개선 확인율 |
|---|---|---|
| COMPARABLE | 두 실행의 `criteria_hash`와 판정 엔진 버전이 같음 | 계산 |
| LIMITED | 정책 이력이 없거나 판정 엔진 버전이 다름 | N/A, 변화는 참고용 |
| NOT_COMPARABLE | `criteria_hash`가 다름 | N/A, 달라진 항목 표시 |

비교 가능 여부는 `previous_run_id`에 따른 실제 재검증 관계와 별도로 표시한다.

### 7.4 마이그레이션 (v0.1.1)

`PRAGMA user_version`으로 형식을 구분한다(v0.1.0은 0, v0.1.1은 1). 기존 DB는 `runtime/backups/`에 백업하고 무결성과 내용을 대조한 뒤 한 거래로 변경한다. 기존 표의 내용이 달라지거나 오류가 나면 전체를 취소하고 시작하지 않는다. 더 새로운 형식의 DB는 변경하지 않고 거부한다.

### 7.5 v0.2 데이터 설계 (Phase 1~3 구현)

- DB 형식은 2다. SQLite는 기존 CHECK 제약을 바로 바꿀 수 없으므로 `scenario_items`(stage 1~4)와 `agent_tasks`(agent_id 7개)를 한 거래 안에서 다시 만든다. 행, 순서, 색인, 트리거를 보존하고 7.4절의 백업을 그대로 적용한다. 완료하기 전에 기존 행, 색인·트리거 정의, 참조 무결성을 대조하고 하나라도 다르면 되돌린다.
- DB 제약, 카탈로그, 역할은 LEVEL 4까지 허용한다. 등록되지 않은 시나리오의 실행 거부는 정책 계층이 담당한다.
- 카탈로그 버전은 `config/scenarios.json`의 시나리오마다 `catalog_version`으로 선언한다. SCN-001/002는 0.1.0을 유지해 `criteria_hash`가 바뀌지 않고, SCN-003은 0.2.0, SCN-004와 SCN-ALL은 0.3.0을 쓴다. 나중에 추가한 항목은 대상에 선언된 경우에만 `target_config_hash`에 포함하므로, LAB-JUICE의 해시도 그대로다. 항목을 바꾸려면 시나리오 버전을 올려야 하며, 같은 버전의 계획이 저장된 것과 다르면 시작을 거부한다.
- 과거 실행은 현재 파일이 아니라 DB에 저장된 해당 버전의 계획으로 읽는다.
- `run_lab_rechecks`: run_id PK·FK, outcome(`MATCHED`, `CHANGED`, `UNKNOWN`), approved_fingerprint, observed_fingerprint, checked_at. 실행을 종료하기 전에 한 번 추가하며 이후 추가·수정·삭제는 트리거가 거부한다. 대상에 요청을 보내지 않고 원본 판정과 실행 시간에 포함하지 않는다. 이전 실행에는 행이 없고 만들지도 않는다.

## 8. API 설계 (로컬 전용)

아래 API는 SUYANGJE의 자체 관리 인터페이스다. 검증 대상의 API가 아니며 임의 주소나 명령을 전달하지 않는다.

| Method | Endpoint | 책임 | 우선순위 |
|---|---|---|---|
| GET | /api/v1/health | SUYANGJE 로컬 서비스 상태 | P0 |
| GET | /api/v1/targets | 등록·활성 대상 목록 | P0 |
| GET | /api/v1/scenarios | 고정 시나리오·버전 목록 | P0 |
| POST | /api/v1/runs | 관리자 승인에 따른 새 실행 요청 | P0 |
| GET | /api/v1/runs | 실행 목록 | P0 |
| GET | /api/v1/runs/{run_id} | 실행 상태·집계 | P0 |
| POST | /api/v1/runs/{run_id}/cancel | 해당 실행 중지 | P0 |
| GET | /api/v1/runs/{run_id}/results | 원본 결과·근거·권고 조회 | P0 |
| POST | /api/v1/runs/{run_id}/revalidate | 기존 기록 참조, 명시적 승인 후 새 실행 | P0 |
| GET | /api/v1/runs/{run_id}/analysis-input | 마스킹된 검토용 스냅샷 | P0 |
| POST | /api/v1/runs/{run_id}/analysis-import | 검토된 구조화 분석 결과의 추가 저장 | P0 |
| GET | /api/v1/runs/{run_id}/analysis | 에이전트 상태·감찰·지휘 제안 조회 | P0 |
| GET | /api/v1/runs/{run_id}/report | 결과 및 현재 보고 상태 조회 | P0 |
| GET | /api/v1/runs/{run_id}/comparison | 이전 실행과 비교 가능 항목 조회 | P1 |
| GET | /api/v1/runs/{run_id}/export | 마스킹된 요약 보고서 내보내기 | P1 |
| GET | /api/v1/reports/integrated | 대상별로 선택한 실행의 통합 보고서 조회 (v0.1.1). `scenario`로 보완 전후의 시나리오 선택 (v0.2, 기본 SCN-002) | P1 |
| GET | /api/v1/reports/integrated/export | 통합 보고서를 Markdown 또는 JSON으로 내보내기 (v0.1.1) | P1 |

통합 보고서는 저장된 기록만 읽는다. `basis`는 `latest`(최근 완료 실행) 또는 `analyzed`(실제 AI 분석을 마친 최근 실행)이고, `before`, `after`, `juice`로 Run ID를 직접 고를 수 있다. 서로 다른 실행의 AI 의견을 합치지 않으며 종합 점수를 만들지 않는다.

실행 요청 예시는 Target ID, Scenario ID, scenario_version만 포함하는 구조이며 명시적인 로컬 관리자 승인 참조를 요구한다. 실행 승인 정보는 서버에서 검증하며 JSON의 임의 approved=true 값만으로 실행을 허용하지 않는다. AI 결과 가져오기 API에는 실행 권한이 없다. UI와 API는 로컬 세션 제한 및 허용 출처를 적용한다. 네트워크 공개용 다중 사용자 서비스는 후속 설계다.

응답 분류: 정상 조회 200, 요청 수락 202, 검증 실패 422, 정책 거부 403, 찾을 수 없음 404, 중복 실행·상태 충돌 409. 에러 응답은 안정적인 error_code, message, 요청 참조를 반환하며 비밀·원문 응답·스택트레이스는 사용자에게 노출하지 않는다.

## 9. Claude Code 분석 계층

### 9.1 역할과 실제 호출

| 이름 | 내부 ID | 역할 | 적용 시나리오 |
|---|---|---|---|
| 양광 (Yang Gwang) | YANGGWANG | 검토 배정과 근거 기반 진행 제안 | SCN-001~004, SCN-ALL |
| 맥철장 (Maek Cheoljang) | MAEKCHEOLJANG | L1 결과 검토 | SCN-001~004, SCN-ALL |
| 우문술 (Umun Sul) | UMUNSUL | L2 결과 검토 | SCN-002, SCN-ALL |
| 배구 (Bae Gu) | BAEGU | 독립 검토 후 수행 의견 대조 | SCN-001~004, SCN-ALL |
| 곡사정 (Goksa Jeong) | GOKSAJEONG | 결과·감찰·결정·권고 종합 | SCN-001~004, SCN-ALL |
| 내호아 (Nae Hoa) | NAEHOA | L3 결과 검토 | SCN-003 (v0.2), SCN-ALL |
| 우중문 (U Jungmun) | UJUNGMUN | L4 결과 검토 | SCN-004 (v0.2), SCN-ALL |

v0.1은 실제 에이전트별 호출을 우선 검증한다. Claude Code 상위 세션에서 양광 역할의 업무 분배·결정 과정을 기록하고 각 역할을 분리 호출하는 것이 구현 목표다. 실제 지원되는 위임 방식 및 설정 문법은 설치 버전의 공식 문서를 확인한 후 4·5단계에서 확정한다. 하위 에이전트의 재위임 제한 등이 있으면 상위 세션/관리자가 양광의 배정 제안을 받아 역할별 호출을 중개한다. 하나의 대화에서 역할만 흉내 내면 SIMULATED로 분류하며 실제 호출 구현 성공과 구별한다.

### 9.2 자료 전달 및 독립 감찰

1. 관리자가 종료된 Run의 마스킹된 결과 스냅샷을 내보낸다. 전체 원문/DB/소스코드 대신 승인 범위 요약·카탈로그 버전·해당 Check ID·정규화 결과·최소 evidence_id만 포함한다.
2. 양광이 분석 업무를 분배한다. L1/L2 담당자는 해당 범위의 스냅샷만 제공받는다.
3. 배구의 초기 독립 검토는 수행 담당자의 요약을 받지 않는 별도 호출 또는 격리된 컨텍스트에서 진행한다. 초기 결과를 먼저 보존한다.
4. 배구의 대조 단계에서 초기 의견과 수행 담당자의 정제된 의견을 함께 검토한다. CONSISTENT/UNVERIFIED/DISPUTED를 기록한다.
5. 양광이 결과·감찰 및 실행 상태를 바탕으로 PROPOSE_CONTINUE/HOLD/PROPOSE_REPORT/STOP/NEED_APPROVAL을 제안한다. 사용자 승인과 실행 프로그램 정책은 이를 대신하지 않는다.
6. 곡사정이 원본 사실·AI 의견·감찰·보류·권고를 구분하여 보고한다.
7. 관리자가 출력 구조 및 근거를 검토하고 프로그램으로 가져온다. 기존 기록과 참조 불일치 또는 권한 외 명령은 수용하지 않는다.

### 9.3 분석 결과 수용 계약

| 항목 | 규칙 |
|---|---|
| 스키마 버전 | analysis_schema_version = 0.1.0 제안 |
| 업무 식별 | task_id, agent_id, role, phase, run_id |
| 출처 | source_type = ACTUAL / MANUAL / SIMULATED, 실제 확인 불가 시 ACTUAL 금지 |
| 실행 근거 | 실제 호출 참조, 시작·종료 시각, 모델 이름 및 사용량(확인 가능한 경우만) |
| 입력 연결 | input_snapshot_digest, 카탈로그/시나리오 버전 |
| 주장 | Check ID, 최소 evidence_id 참조, 제한사항, 상태 |
| 감찰 | INITIAL / CROSS_REVIEW 구분 및 초기 검토 참조 |
| 지휘 | 허용 제안 ENUM, 이유, 감찰 참조, 승인 필요 여부 |
| 보고 | 확인 사실, 의견, 미확정, 미검증, 권고, 근거 참조 |

가져오기 시 필수값/자료형/길이 제한, 해당 Run 소유 참조, 단계와 agent_id 일치, 실제 존재 근거, 스냅샷 버전 및 의도하지 않은 추가 필드를 검증한다. 역할·호출 상태와 실제 결과를 혼동하지 않는다. 잘 구성된 JSON이라는 사실만으로 실제 모델 호출 또는 정확한 해석임을 입증할 수 없으므로 관리자가 관측한 호출 기록을 별도로 확인한다. 호출 ID가 플랫폼에서 노출되지 않으면 확인 가능한 로컬 참조와 증명 수준을 기록하고 제공 불가 값을 만들지 않는다.

### 9.4 신뢰 경계

- 분석 세션에 임의 터미널 명령 실행, 파일 수정, 검증 대상 접근 또는 네트워크 도구를 부여하지 않는 것을 목표로 한다. 역할 프롬프트만으로 제한이 강제되었다고 주장하지 않는다.
- 실제 권한 제한 설정 및 작업공간 격리가 검증되기 전에는 합성 자료만으로 분석 시험을 수행한다.
- Claude 서비스와의 모델 통신에는 최소 마스킹 자료만 제공하며 외부 모델 처리에 대한 사용자의 확인을 받는다. 검증 대상 자체에는 AI가 연결하지 않는다.
- AI 출력은 미신뢰 데이터다. 코드·명령으로 해석하지 않으며 자동 실행 기능이나 임의 파일 쓰기를 제공하지 않는다.
- 모델 오류·한도·취소가 발생하면 이미 생성한 원본 점검 결과는 유지되고 AI 처리 상태만 미완료로 남는다.

## 10. 판정, 시각화 및 UI

| 화면 | 핵심 표시 |
|---|---|
| 실행 설정 | 등록 대상/시나리오 ID, 구성·카탈로그 버전, 고정 점검 목록, 실행 승인·중지 |
| 실행 상세 | 실행 상태, 단계별 결과, 계획 수, 5개 판정 수, 소요 시간 |
| 검증 결과 | Check ID, 기대 정책, 관측 요약, evidence_id, 권고 |
| 지휘/감찰 | 7개 이름 및 실제 상태, 적용 역할, 양광 제안, 배구의 독립/대조 상태 |
| 보고서 | 원본 판정/AI 해석/미확정·실패/권고의 분리 |
| 이력 및 재검증 | 이전·신규 Run ID, 구성 및 정책 버전, 비교 가능 여부 |
| 통합 보고서 (v0.1.1) | 대상별 선택 실행, 판정·AI 분석·감찰·결론 상태, 재검증 관계와 비교 가능 여부, 내보내기 |
| AI 분석 안내 (v0.1.1) | 전체 Run ID, 실행 명령과 복사, 예상 호출 수, 전송·사용량 고지. 화면에서 호출을 실행하지 않음 |

P0 화면은 하나의 실행 설정 및 결과 상세로 합쳐도 된다. 자동 보완 버튼, 임의 URL 입력, 미지원 단계 실행 버튼은 제공하지 않는다. 전체 보안 우수 등급이나 침투 성공률은 표시하지 않는다. 판정 완료율과 통과율은 별도 지표로 표시하며 분모가 0일 때 N/A로 처리한다. 에이전트 작업 상태와 프로그램 판정은 서로 다른 배지/열로 구분한다.

## 11. 보안·운영·공개 저장소 관리

| 위험 | 설계 대응 | 검증 |
|---|---|---|
| 미등록 대상 또는 범위 변경 | ScopePolicy 및 네트워크 제한, 명시적 승인 | T-001~003, T-011 |
| 중지 실패 및 요청 초과 | 단일 워커, 시간/요청 상한과 취소 검사 | T-006~007 |
| 비밀 정보 유출 | 최소 정규화 자료, 원문 미저장, 런타임 Git 제외 | T-008, T-021 |
| 원본 기록 변경 | 별도 분석 레코드, DB 직접 접근 금지, 스냅샷 검증 | T-009, T-019 |
| AI 환각 및 허위 호출 | 근거 검증, 출처 구분, 독립 감찰 및 보류 | T-013~018 |
| 모델 오류·한도 | 원본 보존 및 실패 상태 표시 | T-020 |
| 공급망/외부 데이터 지시 | 버전·라이선스 검토, 비신뢰 데이터로 처리 | T-022 |
| 예상치 못한 자동 실행 | AI 가져오기와 실행 계층 분리 | T-018, T-023 |

공개 GitHub에는 소스, 설계서, 합성 fixture, 마스킹된 예시만 포함한다. .gitignore와 커밋 전 변경 목록을 검사한다. 로컬 DB, 환경 변수 파일, 실제 세션 원문, 비밀키, 실험 응답 본문, 계정 정보는 제외한다. GitHub 푸시 전 사용자가 변경 내용을 확인한다.

## 12. 개발 순서 및 시간 계획

| 초도 모델 목표 시간 | 작업 | 완료 기준 |
|---|---|---|
| 0~30분 | 요구·설계 파일 배치, 기본 구조, 로컬 환경 확인 | 프로젝트 구성 및 실행 환경 확인 |
| 30~100분 | 대상·시나리오 카탈로그, 상태/정책, 검증 코어, SQLite | 범위 및 오류 테스트, 원본 기록 |
| 100~145분 | API와 최소 UI, 개선 권고, 재검증 연결 | 실행·조회·중지·이력 확인 |
| 145~180분 | 분석용 스냅샷 및 결과 수용 계약, 별도 역할 호출 준비 | 결과 교환, 원본/AI 분리 |
| 180~240분 | 필수 테스트 및 로컬 실험, 실제 역할별 호출 가능 시 수행 | 실측·한계·미완료 기록 |

4시간은 목표이지 완성을 보장하지 않는다. 역할 설정 작성과 실제 호출은 상위 문서 작성 이후 진행한다. 1주일 MVP에서 독립 감찰 기록, 실제 멀티 에이전트 비교 실험, UI 보완, 재현성 검사, 문서·라이선스 검토를 완성한다. 안전 제어가 확인되지 않은 경우 실제 실험을 보류한다.

## 13. 설계 인수 기준

- [ ] 기존 FR-001~024, NFR-001~013과 정합성이 확인된다.
- [ ] v0.1은 SCN-001/002 및 CHECK-001~005만 P0로 구현하며 임의 입력·확장 실행이 없다.
- [ ] 실행 정책 및 원본 기록·AI 분석 경계가 코드와 권한으로 분리된다.
- [ ] 활성 역할(v0.1은 5개, v0.2는 7개) 및 배구의 두 감찰 단계에 대한 실제 호출 근거가 확보되거나 미완료 상태가 표시된다.
- [ ] API/저장/화면/보고서에서 미판정, 실패, 감찰 갈등을 숨기지 않는다.
- [ ] 동일 조건 재검증은 새 기록으로 저장된다.
- [ ] 테스트 계획의 필수 안전·무결성 테스트를 통과하며 실제 로컬 실험과 모의 테스트를 구분한다.
- [ ] 제3자 구성 및 민감정보의 공개 커밋 방지 확인.
- [ ] 활성화되지 않은 L3/L4의 실행 거부 및 자동 보완 없음. 설치·구현·실측의 미확인 상태를 명확히 기록.

본 문서는 구현 파일의 목표 구조이며 실제 프로젝트에 코드를 작성하거나 Docker를 실행한 결과가 아니다.
