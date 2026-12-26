# 문제 해결

명령은 모두 `SUYANGJE` 폴더의 PowerShell에서 실행합니다. 안전 제어가 실행을 막았다면 설정을 바꿔 통과시키지 말고, 원인을 해결한 뒤 다시 확인하고 승인하세요.

- [설치와 PowerShell](#설치와-powershell)
- [업데이트와 데이터베이스](#업데이트와-데이터베이스)
- [시작, 종료, 포트](#시작-종료-포트)
- [Docker와 랩](#docker와-랩)
- [검증 승인과 실행](#검증-승인과-실행)
- [비교와 보고서](#비교와-보고서)
- [AI 분석](#ai-분석)
- [분석 결과 파일 가져오기](#분석-결과-파일-가져오기)
- [문의하기 전에](#문의하기-전에)

## 설치와 PowerShell

### "이 시스템에서 스크립트를 실행할 수 없으므로"

Windows의 기본 설정입니다. 현재 창에서만 허용한 뒤 다시 실행합니다. 새 창을 열 때마다 필요합니다.

```powershell
Set-ExecutionPolicy -Scope Process RemoteSigned
```

"디지털 서명되지 않았습니다"라고 나오면 ZIP으로 받은 파일일 가능성이 큽니다. `git clone`으로 다시 받으세요. 회사 정책이 막고 있다면 관리자에게 문의하세요.

### ".\setup.ps1 용어가 ... 인식되지 않습니다"

다른 폴더에서 실행했습니다. `cd`로 `SUYANGJE` 폴더로 이동하고 `dir`에 `setup.ps1`이 보이는지 확인하세요.

### Python 또는 Node.js를 찾지 못함

| 메시지 | 조치 |
|---|---|
| `Python Launcher(py)가 없습니다` | [Python 3.12](https://www.python.org/downloads/release/python-31210/)를 설치하면서 **py launcher**를 선택합니다. |
| `Python 3.12가 필요합니다` | 다른 버전만 있습니다. 3.12를 추가로 설치합니다. 기존 버전은 지우지 않아도 됩니다. |
| `Node.js 22.12 이상이 필요합니다` | [Node.js](https://nodejs.org/en/download)를 설치하거나 업데이트합니다. |

설치한 뒤에는 PowerShell을 새로 열어야 명령을 인식합니다. `py -0p`로 설치된 Python 목록을, `node --version`으로 Node.js 버전을 확인하세요.

### "Python 패키지 설치", "npm ci" 단계가 실패함

인터넷 연결이나 회사 프록시를 확인하고 `.\setup.ps1`을 다시 실행합니다. 프로그램이 실행 중이라면 먼저 `.\stop.ps1`로 종료하세요. 다시 실행해도 기존 기록은 지워지지 않습니다.

## 업데이트와 데이터베이스

순서는 [업데이트 안내](UPGRADE.md)에 있습니다.

### 업데이트한 뒤 화면이나 버전이 그대로임

`.\stop.ps1`, `.\setup.ps1`, `.\start.ps1 -Lab` 순서로 실행합니다. 화면은 `setup.ps1`이 다시 빌드합니다. 화면 오른쪽 위에서 버전을 확인할 수 있습니다.

### `git pull`이 멈춤

직접 바꾼 파일이 있거나 `main` 브랜치가 아닐 수 있습니다. `git status --short`로 확인하고, 필요한 변경은 다른 곳에 복사하거나 커밋해 두세요. 강제로 덮어쓰면 변경이 사라집니다.

### "config\target_profiles.json이 이 버전의 예시 파일과 다릅니다"

오류가 아닙니다. 기존 설정을 덮어쓰지 않았다는 안내이며, 그대로 써도 됩니다. 새 항목을 반영하려면 [대상 프로필 갱신](INSTALLATION.md#대상-프로필-갱신)을 보세요.

### DB 업그레이드 오류

어떤 경우에도 기존 기록은 업그레이드 전 상태로 남습니다. `setup.ps1`이 `데이터베이스 준비 단계가 실패했습니다`로 끝나면 그 위에 나온 메시지를 확인하세요.

| 메시지 | 조치 |
|---|---|
| `데이터베이스를 준비하지 못했습니다` | `.\stop.ps1`로 종료하고 디스크 공간을 확인한 뒤 `.\setup.ps1`을 다시 실행합니다. |
| `백업이 원본과 일치하지 않아`, `기존 기록이 달라져` | 변경을 취소하고 멈췄습니다. 반복되면 `runtime/`을 다른 곳에 복사해 두고 이슈로 알려 주세요. |
| `데이터베이스 형식(...)이 이 프로그램(...)보다 새롭습니다` | 더 새로운 버전에서 쓰던 DB입니다. 그 버전으로 실행합니다. |

업그레이드 전으로 되돌리려면 [백업으로 되돌리기](UPGRADE.md#백업으로-되돌리기)를 따라 하세요. DB 파일을 지우거나 직접 고치지 마세요.

## 시작, 종료, 포트

### "설치가 끝나지 않았습니다"

`.\setup.ps1`을 끝까지 실행한 뒤 다시 시작합니다.

### "포트 8010(또는 5173)이 이미 사용 중입니다"

1. SUYANGJE가 이미 실행 중일 수 있습니다. <http://127.0.0.1:5173>이 열리면 그대로 사용하면 됩니다.
2. 다시 시작하려면 `.\stop.ps1`을 실행한 뒤 `.\start.ps1 -Lab`을 실행합니다.
3. 계속되면 포트를 쓰는 프로그램을 확인하고, 그 프로그램에서 직접 종료하세요.

```powershell
Get-NetTCPConnection -State Listen -LocalPort 8010,5173 -ErrorAction SilentlyContinue |
  Select-Object LocalPort, OwningProcess, @{n='Name'; e={(Get-Process -Id $_.OwningProcess).ProcessName}}
```

포트 번호를 바꾸는 설정은 없습니다. 랩은 8101~8103을 사용하며, 겹치면 Docker가 `port is already allocated`와 비슷한 오류를 표시합니다.

### "백엔드에 연결할 수 없습니다"

```powershell
.\stop.ps1
.\start.ps1 -Lab
```

계속되면 로그의 끝부분을 확인합니다. 화면이 열리지 않으면 `frontend.err.log`를 보세요.

```powershell
Get-Content runtime\backend.err.log -Tail 30
```

### "start.ps1로 시작한 프로세스가 없습니다"

이미 종료된 상태입니다. PC를 재부팅했다면 Docker Desktop을 켜고 `.\start.ps1 -Lab`을 실행하세요.

### 스크립트 출력에 `NativeCommandError`가 나오고 멈춤

`.\stop.ps1 -Lab 2>&1`처럼 `2>&1`을 붙이면 Windows PowerShell 5.1이 Docker의 진행 메시지를 오류로 처리해 멈춥니다. `2>&1` 없이 같은 명령을 다시 실행하세요.

### 종료했는데 랩이 남아 있음

`.\stop.ps1`은 랩을 끄지 않습니다. `.\stop.ps1 -Lab`을 실행하세요. 다른 프로젝트의 컨테이너는 SUYANGJE가 관리하지 않습니다.

## Docker와 랩

### "로컬 랩을 준비하지 못했습니다"

1. Docker Desktop이 켜져 있고 엔진이 실행 중인지 확인합니다.
2. `docker version`에 `Server` 정보가 나오는지 확인합니다.
3. `.\start.ps1 -Lab`을 다시 실행합니다.

Docker Desktop 자체가 시작되지 않으면 [공식 설치 문서](https://docs.docker.com/desktop/setup/install/windows-install/)에서 WSL 2와 가상화 조건을 확인하세요. 첫 실행에서 이미지를 받지 못했다면 인터넷 연결을 확인하고 다시 실행합니다.

### "랩 서비스가 90초 안에 준비되지 않았습니다"

PC가 바쁘거나 메모리가 부족하면 Juice Shop의 시작이 늦어질 수 있습니다. 상태를 확인하고 다시 시작합니다.

```powershell
.\.venv\Scripts\python.exe scripts\lab.py status
.\.venv\Scripts\python.exe scripts\lab.py up
```

### "격리 미확인", "격리 확인 기록이 만료되었습니다"

격리 확인은 4시간 동안만 유효합니다. 다시 확인하고 화면을 새로고침합니다.

```powershell
.\.venv\Scripts\python.exe scripts\lab.py verify
```

화면에도 같은 명령과 복사 버튼이 나옵니다. PC의 기본 Python으로 실행하면 `No module named 'suyangje'` 오류가 납니다.

세 대상이 모두 `OK`여야 합니다. `FAIL`이면 이유가 함께 나옵니다. 랩을 새로 만들고 다시 확인하세요.

```powershell
.\.venv\Scripts\python.exe scripts\lab.py down
.\.venv\Scripts\python.exe scripts\lab.py up
```

그래도 `FAIL`이면 `lab/` 폴더의 파일을 수정했는지 확인하세요. 격리 조건을 충족하지 않은 랩은 실행할 수 없습니다.

### "격리를 확인한 뒤 랩 구성이 바뀌었습니다" (`LAB_CHANGED`)

컨테이너를 재시작하거나 랩 파일을 바꾸면 나타납니다. 의도한 변경인지 확인하고 `verify`를 실행한 뒤, 화면에서 범위를 확인하고 새로 승인하세요.

### "현재 랩 구성을 확인하지 못했습니다" (`LAB_STATE_UNKNOWN`)

백엔드가 Docker 상태를 읽지 못했습니다. Docker Desktop이 실행 중인지 확인한 뒤 다시 시도하세요.

## 검증 승인과 실행

| 증상 | 원인과 조치 |
|---|---|
| "승인이 만료되었습니다", "유효한 실행 승인이 없습니다" (`APPROVAL_INVALID`) | 180초가 지났거나 이미 사용한 승인입니다. **취소**를 누르고 **실행 범위 확인**부터 다시 합니다. 백엔드를 재시작해도 이전 승인은 사라집니다. |
| "승인한 범위와 실행 요청이 다릅니다" (`APPROVAL_SCOPE_MISMATCH`) | 대상을 다시 고르고 새로 승인합니다. |
| "다른 검증이 실행 중입니다" (`RUN_IN_PROGRESS`) | 한 번에 1건만 실행합니다. 끝날 때까지 기다리거나 그 실행을 중지합니다. |
| "설정 파일의 정책이 ... 다르거나" (`POLICY_CHANGED`) | 프로그램을 시작한 뒤 `config/` 파일이 바뀌었거나 읽을 수 없습니다. 요청은 보내지 않았습니다. 의도한 변경인지 확인하고 `.\stop.ps1`, `.\start.ps1`로 다시 시작한 뒤 새로 승인합니다. |
| "민감한 형태의 값이 있어" (`POLICY_CONTAINS_SECRET`) | 대상 프로필에 비밀번호, 토큰, 이메일 형태의 값이 있습니다. 해당 값을 제거합니다. |
| **실행 범위 확인** 버튼이 눌리지 않음 | 대상을 골랐는지, **격리 확인** 표시가 있는지 확인합니다. |
| 판정이 `ERROR` | 연결 실패나 시간 초과이며 취약점이 아닙니다. 랩 상태를 확인하고 새로 실행합니다. |
| Juice Shop의 두 항목이 미실행 | 정상입니다. 헤더와 오류 응답 정책이 정의되어 있지 않습니다. |
| 보완 전에 정책 위반 4건 | 정상입니다. 정책을 일부러 적용하지 않은 대상입니다. |
| 재검증 대상에 다른 대상이 없음 | 같은 대상 또는 A에서 B로의 전환만 허용합니다. |

## 비교와 보고서

| 증상 | 원인과 조치 |
|---|---|
| "정책 이력 미기록" | v0.1.0에서 만든 실행입니다. 정상이며, 당시 정책을 추측해 채우지 않습니다. |
| "비교 근거 부족", 개선 확인율 `N/A` | 두 실행 중 하나에 정책 이력이 없거나 판정 엔진 버전이 다릅니다. 보완 전을 새로 실행하고 보완 후로 재검증하세요. |
| "비교 불가" | 두 실행의 정책이 다릅니다. 화면에 달라진 항목이 나옵니다. 같은 정책으로 두 대상을 다시 실행해야 비교할 수 있습니다. |
| "재검증 관계 아님" | 통합 보고서에서 서로 연결되지 않은 두 실행을 골랐습니다. **자동 선택**으로 바꾸거나, 보완 전 실행에서 **재검증**을 눌러 만든 실행을 고르세요. |
| "버전 미선언" | 대상 프로필에 `policy_version`이 없습니다. 비교에는 영향이 없습니다. |
| "조건에 맞는 실행 없음" | 그 대상을 아직 실행하지 않았거나, 선택 기준에 맞는 실행이 없습니다. |
| Juice Shop의 결론이 보류됨 | 정상입니다. 정책이 없는 두 항목의 근거가 부족하기 때문입니다. |

## AI 분석

### "AI 분석 미실행"

오류가 아닙니다. AI 분석은 자동으로 시작되지 않습니다. 실행의 **AI 분석 실행 안내**에서 **명령어 복사**를 누르고, `SUYANGJE` 폴더에서 연 PowerShell에 붙여 넣으세요. 계정 사용량을 소비합니다.

- 복사되지 않으면 화면의 명령을 마우스로 선택해 복사합니다.
- `.\.venv\Scripts\python.exe`가 인식되지 않는다고 나오면 다른 폴더에서 실행한 것입니다. `cd`로 `SUYANGJE` 폴더로 이동합니다.
- 다른 실행을 분석했다면 그 결과는 이 실행에 표시되지 않습니다. 통합 보고서에서 **최근 AI 분석 완료 실행**을 고르세요.

### 호출이 실패했을 때

호출이 실패해도 프로그램의 검증 결과는 그대로이며 보고서도 내보낼 수 있습니다. 실패 이유는 PowerShell 출력과 **에이전트 관제**의 **호출 기록**에 남습니다. 자동으로 다시 호출하지 않으며, **같은 명령을 다시 실행하면 사용량을 더 소비합니다.** 원인을 해결한 뒤 실행하세요.

### Claude Code 설치와 로그인

| 증상 | 조치 |
|---|---|
| `Claude Code를 찾을 수 없습니다` | [공식 문서](https://code.claude.com/docs/en/setup)에 따라 설치하고 PowerShell을 새로 엽니다. `claude --version`으로 확인합니다. |
| 로그인이 필요함 | `claude auth status`로 확인하고 `claude auth login`으로 로그인합니다. |
| 구독이 아니라 API 요금이 청구됨 | `ANTHROPIC_API_KEY` 환경 변수가 설정되어 있는지 확인합니다. [인증 문서](https://code.claude.com/docs/en/authentication)를 참고하세요. |
| 로그인했는데 실패함 | `claude`를 직접 실행해 안내 메시지를 확인합니다. [공식 문제 해결](https://code.claude.com/docs/en/troubleshoot-install)도 참고하세요. |

### 사용량 한도

`claude`를 실행하고 `/usage`를 입력하면 사용량을 볼 수 있습니다. 한도에 도달했다면 초기화된 뒤 같은 명령을 다시 실행하세요. 완료된 단계는 다시 호출하지 않습니다. 실제로 한도에 도달한 상황은 아직 시험하지 못했습니다.

### 실패 이유 코드

| 코드 | 뜻과 조치 |
|---|---|
| `MODEL_`로 시작 | Claude Code가 오류를 돌려줌. 로그인과 사용량 한도를 확인합니다. |
| `MODEL_SUCCESS` | v0.1.0에서 기록된 실패입니다. 성공이라는 뜻이 아닙니다. v0.1.1부터는 `MODEL_ERROR_RESULT`로 기록합니다. |
| `CLI_EXIT_숫자`, `NO_RESULT` | Claude Code가 결과 없이 종료됨. `claude --version`과 로그인 상태를 확인합니다. |
| `CALL_TIMEOUT` | 240초 안에 끝나지 않음. 네트워크와 서비스 상태를 확인합니다. |
| `OUTPUT_NOT_JSON`, `OUTPUT_NOT_OBJECT`, `OUTPUT_CONTRACT_INVALID` | AI의 답이 정해진 형식이 아님. 저장하지 않고 실패로 기록합니다. |
| `CONTRACT_REJECTED: ...` | 형식은 맞지만 내용이 계약이나 원본 기록과 맞지 않아 서버가 거부함 |
| `ISOLATION_NOT_CONFIRMED` | 도구가 없는 세션임을 확인하지 못해 결과를 버림. 2.1.358이 아닌 Claude Code라면 버전 차이일 수 있으니 이슈로 알려 주세요. |

### 양광의 업무 배정 실패

```text
중단      양광의 업무 배정이 통과하지 않아 후속 역할을 호출하지 않습니다.
```

배정이 계약을 충족하지 못하면 안전하게 멈추는 정상 동작입니다. **에이전트 관제**의 **업무 배정과 기본 절차**에서 원인을 확인하세요.

| 원인 | 뜻 | 조치 |
|---|---|---|
| `PAYLOAD_INVALID` | 없는 단계 이름을 쓰거나 필드를 빠뜨림 | 같은 명령을 다시 실행하면 배정부터 1회씩 다시 호출합니다. |
| `REFERENCE_INVALID` | 필수 분석·감찰 단계나 점검 항목을 빠뜨림 | 위와 같음 |
| 상태가 **보류** | 양광이 관리자 판단을 요청함 | 표시된 이유를 검토한 뒤 다시 실행할지 결정합니다. |

같은 실패가 반복되면 계속 호출하지 말고 이슈로 알려 주세요. 이전 실패 기록은 지워지지 않습니다.

### 그 밖의 메시지

| 메시지 | 조치 |
|---|---|
| `백엔드가 실행 중이 아닙니다`, `백엔드에 연결할 수 없습니다` | `.\start.ps1`을 먼저 실행합니다. |
| `RUN_NOT_FOUND` | 8자리 축약 ID가 아닌 전체 Run ID를 넣었는지 확인합니다. |
| `RUN_NOT_REVIEWABLE` | 실행이 끝난 뒤 분석합니다. |
| `ASSIGNMENT_REQUIRED` | 양광의 배정이 먼저 통과해야 합니다. `review.py run`을 사용하면 순서대로 진행합니다. |
| `건너뜀 BAEGU CROSS_REVIEW` | 최초 감찰이 실패해 대조할 수 없습니다. 다시 실행하면 최초 감찰부터 호출합니다. |
| `소비합니다` 안내만 나오고 끝남 | 정상입니다. 실제로 호출하려면 `--confirm-send`를 붙입니다. |

## 분석 결과 파일 가져오기

`review.py run`의 결과는 자동으로 저장되므로 따로 가져올 필요가 없습니다.

| 메시지 | 원인과 조치 |
|---|---|
| "JSON 파일을 읽을 수 없습니다" | JSON 문법이 잘못되었습니다. UTF-8로 저장했는지도 확인합니다. |
| `REQUEST_INVALID` | `task`와 `output` 구조가 [`AnalysisImport`](../backend/suyangje/domain/contracts.py)와 다릅니다. |
| `DUPLICATE_TASK`, `REVIEW_ALREADY_COMPLETED` | 이미 저장된 작업이거나 완료된 단계입니다. |
| `SNAPSHOT_MISMATCH`, `HEADER_MISMATCH` | 다른 실행의 분석 결과입니다. Run ID를 확인합니다. |
| `PAYLOAD_INVALID`, `REFERENCE_INVALID` | 표시된 필드나 참조를 원본 기록과 맞춥니다. |
| `ACTUAL_UNPROVEN` | 관측된 호출 기록이 없습니다. 직접 작성한 결과는 `MANUAL`로 표시해야 합니다. |
| `SECRET_IN_ANALYSIS` | 이메일이나 토큰 형태의 값이 있습니다. 해당 값을 제거합니다. |

## 문의하기 전에

해결되지 않으면 [GitHub Issues](https://github.com/SY-20231230/SUYANGJE/issues)에 다음 내용을 남겨 주세요.

- 실행한 명령과 화면에 나온 오류 코드
- Windows, Python, Node.js, Docker 버전. AI 분석 문제라면 Claude Code 버전도 포함

`runtime/` 폴더, DB 파일, `session.token`, 계정 정보는 올리지 마세요. 로그에는 PC의 사용자 이름이 들어간 경로가 있을 수 있으니 확인하고 지운 뒤 공유하세요.
