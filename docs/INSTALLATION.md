# 설치 안내

Windows 11에서 처음 설치하는 사용자를 위한 문서입니다. 오류가 나면 [문제 해결](TROUBLESHOOTING.md)을 보세요.

> Windows 11 PC 한 대에서만 확인했습니다. Windows 10, macOS, Linux에서는 검증하지 않았고, macOS와 Linux용 실행 스크립트는 없습니다.

## 1. 필요한 프로그램

| 프로그램 | 필요 버전 | 확인한 버전 | 필수 여부 | 용도 |
|---|---|---|---|---|
| [Git](https://git-scm.com/downloads/win) | 제한 없음 | | 필수 | 저장소 내려받기 |
| [Python](https://www.python.org/downloads/release/python-31210/) | 3.12 | 3.12.5 | 필수 | 백엔드 |
| [Node.js](https://nodejs.org/en/download) | 22.12 이상 | 22.14.0 | 필수 | 관제 화면 |
| [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) | Compose v2 포함 | Engine 29.0.1, Compose 2.40.3 | 검증 실행에 필수 | 로컬 랩 |
| [Claude Code](https://code.claude.com/docs/en/setup) | | 2.1.358 | 선택 | AI 분석 |

- **Python:** 3.13 등 다른 버전이 있어도 3.12가 따로 필요합니다. 위 링크에서 "Windows installer (64-bit)"를 받고, 설치할 때 **py launcher**를 함께 선택하세요. `setup.ps1`이 `py` 명령으로 3.12를 찾습니다.
- **Docker Desktop:** 하드웨어 가상화와 WSL 2가 필요합니다. 설치 조건은 위 공식 문서를 확인하세요. 조직 규모에 따라 유료 구독이 필요할 수 있으니 [이용 약관](https://www.docker.com/legal/docker-subscription-service-agreement/)도 확인하세요.

설치를 마치면 **PowerShell을 새로 열고** 확인합니다.

```powershell
git --version
py -3.12 --version
node --version
docker compose version
```

네 명령이 모두 버전을 출력하면 됩니다.

## 2. 저장소 내려받기

시작 메뉴에서 **PowerShell**을 열고, 프로젝트를 둘 폴더로 이동한 뒤 실행합니다. 관리자 권한으로 열 필요는 없습니다.

```powershell
git clone https://github.com/SY-20231230/SUYANGJE.git
cd SUYANGJE
```

이후 모든 명령은 이 `SUYANGJE` 폴더에서 실행합니다. `dir`을 입력했을 때 `setup.ps1`이 보이면 맞는 위치입니다.

ZIP으로 받으면 Windows가 스크립트를 인터넷에서 받은 파일로 표시해 실행을 막을 수 있으므로 `git clone`을 권장합니다.

## 3. 설치

Windows는 기본적으로 스크립트 실행을 막습니다. 현재 PowerShell 창에서만 허용한 뒤 설치합니다.

```powershell
Set-ExecutionPolicy -Scope Process RemoteSigned
.\setup.ps1
```

허용 설정은 창을 닫으면 사라지므로, 새 창을 열 때마다 첫 줄을 다시 실행하세요. 확인 질문이 나오면 `Y`를 입력합니다.

`setup.ps1`은 다음을 수행합니다. 패키지를 받으므로 인터넷 연결이 필요하고, 관리자 권한은 필요 없습니다.

| 단계 | 내용 |
|---|---|
| 1/5 환경 확인 | Python 3.12와 Node.js 버전 확인. Docker나 Claude Code가 없으면 경고만 하고 계속함 |
| 확인 질문 | `계속할까요? (y/N)`에 `y`를 입력. `.\setup.ps1 -Yes`로 실행하면 묻지 않음 |
| 2/5 Python 패키지 | 프로젝트 안에 가상환경 `.venv`를 만들고 `backend/requirements.lock`에 고정된 버전 설치 |
| 3/5 화면 패키지 | `frontend/package-lock.json`에 고정된 버전을 `frontend/node_modules`에 설치하고 화면 빌드 |
| 4/5 대상 프로필 | `config/target_profiles.json`이 없으면 예시 파일을 복사. 있으면 그대로 두고, 예시와 다르면 알림 |
| 5/5 데이터베이스 | `runtime/suyangje.sqlite3` 준비. 이전 버전의 DB는 백업한 뒤 업그레이드 |

`설치를 마쳤습니다.`가 나오면 성공입니다. 다시 실행해도 기존 검증 기록은 지워지지 않습니다.

`.venv`를 활성화할 필요는 없습니다. 제공된 스크립트와 이 문서의 명령은 `.venv` 안의 Python을 직접 사용합니다. PC에 설치된 다른 Python 환경은 바뀌지 않습니다.

## 4. 시작

1. **Docker Desktop**을 켜고 엔진이 실행 중(Engine running)이 될 때까지 기다립니다.
2. 랩과 프로그램을 시작합니다.

```powershell
.\start.ps1 -Lab
```

첫 실행에서는 Docker 이미지 두 개를 내려받으므로 시간이 더 걸립니다. 정상이라면 마지막에 다음과 같이 출력되고 브라우저가 열립니다.

```text
OK   LAB-JUICE
OK   LAB-CONTROL-A
OK   LAB-CONTROL-B
SUYANGJE 실행 중: http://127.0.0.1:5173
종료: .\stop.ps1 (랩까지 종료: .\stop.ps1 -Lab)
```

| 명령 | 동작 |
|---|---|
| `.\start.ps1 -Lab` | 랩을 시작하고 격리를 확인한 뒤 백엔드와 화면 실행 |
| `.\start.ps1` | 백엔드와 화면만 실행 |
| `.\start.ps1 -Lab -NoBrowser` | 브라우저를 열지 않음 |

서버는 뒤에서 실행되므로 PowerShell 창을 닫아도 계속 동작합니다.

| 주소 | 용도 |
|---|---|
| <http://127.0.0.1:5173> | 관제 화면. 사용자는 이 주소만 사용 |
| `127.0.0.1:8010` | 백엔드 API |
| `127.0.0.1:8101`~`8103` | 로컬 랩 |

모두 이 PC에서만 접속할 수 있습니다.

## 5. 정상 설치 확인

1. 상태를 확인합니다. `status`가 `ok`로 나와야 합니다.

   ```powershell
   Invoke-RestMethod http://127.0.0.1:5173/api/v1/health
   ```

2. 화면의 **검증 실행**에서 대상 3개에 모두 **격리 확인**이 표시되는지 봅니다.
3. [사용 안내](USER_GUIDE.md#2-검증-실행)를 따라 **보완 전**을 실행합니다. **통과 1건, 정책 위반 4건**이 나오면 정상입니다. 이 대상은 일부러 정책을 적용하지 않아 위반이 나와야 맞습니다.

## 6. 종료

| 명령 | 동작 |
|---|---|
| `.\stop.ps1 -Lab` | 백엔드, 화면, SUYANGJE 랩 컨테이너 종료 |
| `.\stop.ps1` | 백엔드와 화면만 종료 |

`start.ps1`이 시작한 프로세스와 SUYANGJE의 컨테이너만 종료합니다. Docker Desktop과 다른 컨테이너는 그대로 둡니다. 검증 기록은 `runtime/`에 남아 다음에 시작할 때 다시 볼 수 있습니다.

PC를 다시 켰다면 Docker Desktop을 켜고 `.\start.ps1 -Lab`을 실행하세요. 랩은 자동으로 시작되지 않습니다.

## 7. 설치한 프로그램별로 쓸 수 있는 기능

| 기능 | Docker 없음 | Docker 있음 | Docker와 Claude Code 있음 |
|---|---|---|---|
| 화면, 저장된 이력과 보고서 조회·내보내기 | 가능 | 가능 | 가능 |
| 자동 테스트 | 가능 | 가능 | 가능 |
| 검증, 재검증, A/B 비교 | 불가 | 가능 | 가능 |
| AI 분석과 독립 감찰 | 불가 | 불가 | 가능 |

Claude Code가 없으면 보고서의 결론은 "프로그램 판정만 있음"으로 표시됩니다.

## 8. AI 분석 준비 (선택)

1. [공식 설치 문서](https://code.claude.com/docs/en/setup)에 따라 Claude Code를 설치합니다.
2. PowerShell을 새로 열고 로그인합니다. 브라우저에서 계정을 확인합니다.

   ```powershell
   claude --version
   claude auth login
   claude auth status
   ```

- Claude Code를 쓸 수 있는 유료 구독이나 Claude Console 계정이 필요합니다. 무료 요금제로는 사용할 수 없습니다. 최신 조건은 공식 문서를 확인하세요.
- SUYANGJE에는 API 키를 입력하는 곳이 없습니다. 다만 `ANTHROPIC_API_KEY` 환경 변수가 설정되어 있으면 Claude Code가 구독 대신 그 키를 사용해 요금이 청구될 수 있습니다. 자세한 내용은 [인증 문서](https://code.claude.com/docs/en/authentication)를 보세요.

실행 방법은 [사용 안내의 AI 분석](USER_GUIDE.md#4-ai-분석-선택)에 있습니다.

## v0.1.0에서 업그레이드

기존 기록은 그대로 남습니다. 저장소를 `git clone`으로 받은 경우의 순서입니다.

```powershell
.\stop.ps1                                        # 1. 프로그램 종료
Copy-Item runtime "$HOME\suyangje-runtime-backup" -Recurse   # 2. 직접 백업 (권장)
git pull                                          # 3. 새 버전 받기
Set-ExecutionPolicy -Scope Process RemoteSigned
.\setup.ps1                                       # 4. 의존성과 DB 갱신
.\start.ps1 -Lab                                  # 5. 시작
```

DB는 `setup.ps1`이나 새 버전의 첫 시작 때 한 번 업그레이드됩니다.

- 먼저 `runtime/backups/`에 사본을 만들고 원본과 대조합니다. 사본이 다르면 업그레이드하지 않습니다.
- 정책 기록용 표 하나를 추가합니다. 기존 표와 기록은 바꾸지 않습니다.
- 도중에 실패하면 전체를 취소합니다. 프로그램은 시작되지 않고 DB는 이전 상태로 남습니다.
- 이전 실행에는 정책을 추측해 채우지 않습니다. "정책 이력 미기록"으로 표시됩니다.

**백업으로 되돌리기:** `.\stop.ps1`로 종료하고, 현재 DB를 다른 이름으로 바꾼 뒤 백업을 복사합니다. 백업 이후에 만든 기록은 현재 DB에만 있으므로 지우지 마세요.

```powershell
Get-ChildItem runtime\backups
Rename-Item runtime\suyangje.sqlite3 suyangje-after-upgrade.sqlite3
Copy-Item "runtime\backups\여기에-백업-파일-이름" runtime\suyangje.sqlite3
```

v0.1.1을 그대로 쓰면 다음 시작 때 다시 업그레이드됩니다. v0.1.0으로 돌아가려면 코드도 v0.1.0으로 바꾸고, 대상 프로필에서 `policy_version` 줄을 지워야 합니다. v0.1.0은 이 항목이 있는 파일을 읽지 못합니다.

> 실행 25건이 있는 실제 v0.1.0 DB 한 개의 업그레이드를 확인했습니다. 업그레이드한 DB를 v0.1.0에서 조회하는 것은 사본으로 확인했고, v0.1.0에서 새로 실행하는 것은 확인하지 않았습니다.

## 대상 프로필 갱신

`config/target_profiles.json`은 이 PC에서 쓰는 대상과 정책 설정입니다. 직접 바꾼 내용일 수 있어 `setup.ps1`은 이 파일을 **절대 덮어쓰지 않습니다.** 예시 파일과 다르면 경고만 표시합니다.

1. 프로그램을 종료하고 차이를 확인합니다.

   ```powershell
   .\stop.ps1
   git diff --no-index config\target_profiles.json config\target_profiles.example.json
   ```

2. 파일을 바꾼 적이 없다면 기존 파일을 보관하고 예시로 교체합니다. 바꾼 적이 있다면 필요한 줄만 직접 옮깁니다.

   ```powershell
   Copy-Item config\target_profiles.json runtime\target_profiles.before-update.json
   Copy-Item config\target_profiles.example.json config\target_profiles.json
   ```

3. `.\start.ps1 -Lab`으로 다시 시작합니다. 설정은 시작할 때만 읽습니다.

v0.1.0과 v0.1.1의 예시는 `policy_version` 항목만 다릅니다. 이 항목은 정책에 붙이는 이름이며 없어도 됩니다. 없으면 화면에 "버전 미선언"으로 표시되고, 비교에 쓰는 해시는 똑같이 기록됩니다. 정책을 바꿨다면 이름도 함께 바꾸세요.

정책 내용을 바꾸면 그 전후의 실행은 직접 비교할 수 없습니다.

## 랩만 관리하기

```powershell
.\.venv\Scripts\python.exe scripts\lab.py up       # 시작하고 격리 확인
.\.venv\Scripts\python.exe scripts\lab.py verify   # 격리만 다시 확인
.\.venv\Scripts\python.exe scripts\lab.py status   # 컨테이너 상태
.\.venv\Scripts\python.exe scripts\lab.py down     # 종료
```

격리 확인은 최대 4시간 동안 유효합니다. 백엔드는 승인할 때와 실행 직전에 Docker를 다시 조회합니다. 컨테이너, 이미지, 네트워크, 포트, 마운트, 랩 코드가 확인 당시와 다르면 승인을 무효로 하고 요청을 보내지 않습니다. 정책 파일도 같은 시점에 다시 확인합니다.

백엔드가 사용하는 Docker 명령은 `docker ps`, `docker container inspect`, `docker network inspect` 세 가지로 고정되어 있고, 모두 읽기 전용입니다. 랩의 구성은 [랩 문서](../lab/README.md)를 보세요.

## 자동 테스트 (개발자용)

프로젝트 폴더에서 실행합니다. 테스트는 외부, 랩, Claude에 연결하지 않습니다.

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest
cd ..\frontend
npm.cmd test
cd ..
```

## 제거

`.\stop.ps1 -Lab`으로 종료한 뒤 `SUYANGJE` 폴더를 삭제합니다. **검증 기록도 `runtime/`과 함께 삭제되므로** 필요한 보고서는 먼저 내보내세요. 내려받은 Docker 이미지는 Docker Desktop의 Images 화면에서 지울 수 있습니다.
