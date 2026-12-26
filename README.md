# SUYANGJE (수양제)

승인된 로컬 랩에서 고정된 보안 정책을 검증하고, 역할이 나뉜 AI 에이전트가 그 결과를 분석·감찰·보고하는 오픈소스 프레임워크입니다. 현재 버전은 v0.1.0이며, 개념을 확인하기 위한 PoC입니다.

![관제 현황 화면](docs/images/dashboard.png)

## 왜 만들었나

보안 조치를 적용했다는 사실만으로는 효과를 입증하기 어렵습니다. AI에게 결과 해석을 맡기면 근거 부족이나 과장이 섞일 수 있습니다. SUYANGJE는 검증과 해석을 나눕니다.

- **검증 프로그램**이 승인된 점검만 실행하고, 고정 규칙으로 판정하고, 최소 증거를 남깁니다.
- **AI 에이전트**는 끝난 기록만 읽습니다. 검증을 실행할 수 없고 원본 판정을 바꿀 수 없습니다.

> **사용 범위:** 이 저장소에 포함된 로컬 Docker 랩 3개만 검증합니다. 외부 주소나 실제 서비스는 입력할 수 없고 코드에서 차단됩니다. 결과는 5개 점검 항목에 대한 관측이며, 전체 보안 수준이나 침투 가능성을 뜻하지 않습니다.

## 주요 기능

- **승인 후 실행:** 관리자가 범위를 확인하고 승인해야 실행됩니다. 승인은 한 번만 쓸 수 있고 180초 뒤 만료됩니다.
- **안전 제어:** 동시 1건, 요청당 5초, 전체 30초, 최대 10건으로 제한하고 자동 재시도를 하지 않습니다. 승인한 뒤 랩 구성이 바뀌면 실행을 거부합니다.
- **보완 전후 비교:** 이전 기록을 그대로 두고 재검증해 항목별 변화를 보여 줍니다.
- **역할별 AI 분석:** 5개 역할을 각각 별도의 Claude Code 세션으로 호출합니다.
- **독립 감찰:** 감찰 역할은 다른 역할의 의견을 보기 전에 원본부터 검토합니다.
- **종합 보고서:** 사실, AI 의견, 미확인 사항을 나눠 표시하고 Markdown과 JSON으로 내보냅니다.

AI 분석은 선택 기능입니다. Claude Code가 없어도 검증, 재검증 비교, 보고서를 모두 쓸 수 있습니다.

## 빠른 시작

Windows 11 기준입니다. 처음 설치한다면 [설치 안내](docs/INSTALLATION.md)를 따라 하세요.

**준비물:** [Git](https://git-scm.com/downloads/win), [Python 3.12](https://www.python.org/downloads/release/python-31210/), [Node.js 22.12 이상](https://nodejs.org/en/download), [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)

Docker Desktop을 켠 뒤 PowerShell에서 실행합니다.

```powershell
git clone https://github.com/SY-20231230/SUYANGJE.git
cd SUYANGJE
Set-ExecutionPolicy -Scope Process RemoteSigned   # 현재 창에서만 스크립트 허용
.\setup.ps1                                       # 의존성 설치
.\start.ps1 -Lab                                  # 랩과 화면 시작
```

브라우저에서 <http://127.0.0.1:5173>이 열리면 **새 검증 실행 → LAB-CONTROL-A → 실행 범위 확인 → 승인하고 실행** 순서로 첫 검증을 해 보세요. 통과 1건과 정책 위반 4건이 나오면 정상입니다.

```powershell
.\stop.ps1 -Lab                                   # 화면과 랩 종료
```

## 문서

| 문서 | 내용 |
|---|---|
| [설치 안내](docs/INSTALLATION.md) | 준비물, 설치, 시작과 종료, 정상 설치 확인 |
| [사용 안내](docs/USER_GUIDE.md) | 검증, AI 분석, 재검증, 보고서 |
| [문제 해결](docs/TROUBLESHOOTING.md) | 오류별 원인과 조치 |
| [테스트 결과](docs/TEST_RESULTS.md) | 실측값, 실험 조건, 미검증 사항 |
| [변경 이력](CHANGELOG.md) | 버전별 변경 사항 |
| [요구사항](docs/REQUIREMENTS.md), [구조](docs/ARCHITECTURE.md), [에이전트 명세](docs/AGENT_SPEC.md) | 설계 기준 문서 |

## 검증 대상과 점검 항목

| 대상 | 설명 | 시나리오 |
|---|---|---|
| LAB-JUICE | OWASP Juice Shop v20.5.0 | SCN-001 |
| LAB-CONTROL-A | 자체 통제 앱, 정책 미적용 | SCN-002 |
| LAB-CONTROL-B | 같은 앱, 정책 강화 | SCN-002 |

| Check ID | 단계 | 내용 | SCN-001 | SCN-002 |
|---|---|---|---|---|
| CHECK-001 | LEVEL 1 | 서비스 상태 | 점검 | 점검 |
| CHECK-002 | LEVEL 1 | 보안 헤더 정책 | `SKIPPED` | 점검 |
| CHECK-003 | LEVEL 1 | 진단 정보 노출 정책 | `SKIPPED` | 점검 |
| CHECK-004 | LEVEL 2 | 입력 검증 정책 (무해한 경계값) | 없음 | 점검 |
| CHECK-005 | LEVEL 2 | 비인증 접근 정책 | 없음 | 점검 |

Juice Shop에는 선언된 헤더·진단 정책이 없어 CHECK-002와 003을 적용하지 않습니다.

## 지휘 체계와 에이전트

![에이전트 관제 화면](docs/images/agents.png)

| 이름 | 역할 | v0.1 |
|---|---|---|
| 양광 Yang Gwang | 총지휘. 분석 업무 배정, 진행·보류·보고 제안 | 지원 |
| 맥철장 Maek Cheoljang | LEVEL 1 결과 분석 | 지원 |
| 우문술 Umun Sul | LEVEL 2 결과 분석 | 지원 |
| 배구 Bae Gu | 최초 독립 감찰과 후속 대조 | 지원 |
| 곡사정 Goksa Jeong | 종합 보고와 개선 권고 | 지원 |
| 내호아 Nae Hoa, 우중문 U Jungmun | LEVEL 3, LEVEL 4 | 미지원 |

호출할 역할과 순서는 프로그램에 고정되어 있습니다. 양광의 업무 배정은 이 절차의 통과 조건입니다. 배정이 실패하면 후속 분석을 멈추고, 검증 결과와 중단 원인은 그대로 확인하고 내보낼 수 있습니다. 양광은 단계를 추가하거나, 분석과 감찰을 생략하거나, 검증을 실행할 수 없습니다.

각 역할은 저장소 밖 빈 폴더에서, 모든 도구를 제거한 Claude Code 세션으로 실행됩니다. 사용자가 로그인한 계정의 사용량을 소비하며, SUYANGJE에 API 키를 입력하는 곳은 없습니다.

## 시스템 구조

```mermaid
flowchart LR
  U[관리자] --> UI[React 화면] --> API[FastAPI]
  API --> P[범위·승인·실시간 랩 확인] --> E[검증 엔진]
  E -->|고정 GET 요청| L[격리된 Docker 랩]
  E --> DB[(SQLite)]
  API <--> DB
  DB -->|마스킹된 최소 자료| R[scripts/review.py]
  R <-->|역할별 세션| C[Claude Code]
  R -->|계약 검증 후 추가 저장| API
```

| 영역 | 기술 |
|---|---|
| 백엔드 | Python 3.12, FastAPI, Pydantic, HTTPX, SQLite |
| 화면 | React, TypeScript, Vite |
| 테스트·랩 | Pytest, Vitest, Docker Compose |
| AI (선택) | Claude Code |

| 폴더 | 내용 |
|---|---|
| `backend/` | API, 정책, 검증 엔진, 저장, 분석 결과 교환 |
| `frontend/` | 관제 화면 |
| `lab/` | 통제 앱, 고정 중계기, Compose 설정 |
| `config/` | 점검 카탈로그, 시나리오, 대상 프로필 |
| `scripts/` | 랩 관리, 역할 호출, 실험 |
| `.claude/agents/` | 5개 에이전트의 역할 정의 |
| `runtime/` | 로컬 DB와 기록. 설치할 때 생기며 Git에서 제외 |

## 검증 결과 (2026-12-27)

| 항목 | 결과 |
|---|---|
| 통제 앱 A/B 기대 판정 일치 | 각 3회 반복, 모두 5/5 |
| A→B 재검증 | 정책 위반 4건 모두 통과로 변경 |
| 승인 후 랩 변경 | 실제 컨테이너를 재시작하자 요청 0건으로 실행 거부 |
| 실제 AI 호출 (현재 절차) | LAB-CONTROL-A 1건, 7회 모두 재시도 없이 완료. 미확인 사항 8건이 보고서에 모두 표시됨 |
| 실제 AI 호출 (이전 절차) | 실행 3건에서 고정 절차의 20단계 모두 완료. 양광의 첫 배정 3건은 거부됨 |
| 자동 테스트 | 백엔드 213건, 화면 9건 통과 |
| 단일 AI와 5개 역할 비교 | 합성 사례 6건에서 **품질 차이 없음**. 5개 역할이 처리 시간 2.8배, 출력 토큰 2.7배 사용 |

작은 합성 표본을 한 번씩 비교한 결과라 일반화할 수 없습니다. 조건과 근거는 [테스트 결과](docs/TEST_RESULTS.md)에 있습니다.

## 알려진 한계

- Windows 11 PC 한 대에서만 확인했습니다. macOS와 Linux용 실행 스크립트는 없습니다.
- 현재 지휘 절차의 실제 AI 호출은 1건뿐입니다. 실제 AI의 배정이 실패하거나 보류되어 멈추는 경우는 합성 자료로만 시험했습니다.
- 랩 구성은 승인할 때와 실행 직전에 확인합니다. 실행 도중(최대 30초)의 변경은 감지하지 못합니다.
- 지원하지 않는 기능: 사용자 정의 시나리오(FR-004, P1), LEVEL 3·4, 종합 보안 등급, 자동 보완과 자동 패치, 외부 대상, 여러 사용자, 클라우드 배포

## 향후 계획

일정은 정해지지 않았습니다. 아래 기능은 현재 버전에 없습니다.

- 승인된 점검만 고르는 사용자 정의 시나리오
- 더 어려운 비교 자료와 반복 측정
- LEVEL 3·4의 정책과 안전성 설계
- 관리자 승인을 거치는 AI 보완 제안
- AEGIS 연동과 비교 검증

## 라이선스

[Apache License 2.0](LICENSE). 외부 구성 요소는 [제3자 고지](THIRD_PARTY_NOTICES.md)를 따릅니다.
