# 업데이트 안내

v0.1.0을 쓰고 있는 사용자가 검증 기록과 설정을 유지하면서 v0.1.1로 바꾸는 방법입니다. 처음 설치한다면 [설치 안내](INSTALLATION.md)를 보세요.

| 항목 | 업데이트하면 |
|---|---|
| 검증 이력, AI 분석 기록 | 그대로 유지. DB는 자동으로 백업한 뒤 업그레이드 |
| `config/target_profiles.json` | 그대로 유지. 덮어쓰지 않음 |
| Python, 화면 패키지 | 새 버전에 맞게 다시 설치 |
| Docker 이미지 | 바뀌지 않음 |

## 1. 종료하고 백업하기

`SUYANGJE` 폴더에서 PowerShell을 열고 실행합니다.

```powershell
Set-ExecutionPolicy -Scope Process RemoteSigned
.\stop.ps1 -Lab
Copy-Item runtime "$HOME\suyangje-runtime-backup" -Recurse
Copy-Item config\target_profiles.json "$HOME\suyangje-target_profiles.json"
```

DB는 업데이트 중에 자동으로 백업되지만, 문제가 생겼을 때를 위해 `runtime/` 전체를 따로 복사해 두는 것을 권합니다. 이 폴더에는 검증 기록이 있으니 공개하지 마세요.

## 2. 직접 바꾼 파일이 있는지 확인하기

```powershell
git status --short
git branch --show-current
```

- 첫 명령에 아무것도 나오지 않으면 바꾼 파일이 없습니다. `runtime/`과 `config/target_profiles.json`은 Git이 관리하지 않으므로 여기에 나오지 않으며, 새 버전을 받아도 바뀌지 않습니다.
- 파일이 나오면 필요한 변경인지 확인하고 다른 곳에 복사하거나 커밋해 두세요.
- 두 번째 명령은 `main`이어야 합니다. 다른 이름이거나 비어 있으면 `git switch main`을 실행합니다.

## 3. 새 버전 받고 설치하기

```powershell
git pull --ff-only
.\setup.ps1
```

`git pull`이 충돌이나 로컬 변경을 이유로 멈추면 2단계로 돌아가세요. 강제로 덮어쓰지 마세요.

**DB는 이때 업그레이드됩니다.** `git pull`은 파일만 받고 DB를 건드리지 않습니다. `setup.ps1`의 마지막 단계(5/5)에서 백업과 업그레이드가 실행되고 다음과 비슷한 줄이 나옵니다.

```text
database upgraded; the previous version was kept in runtime/backups/suyangje-schema0-....sqlite3
설치를 마쳤습니다. 다음: .\start.ps1 -Lab
```

"예시 파일과 다릅니다"라는 경고는 오류가 아닙니다. 기존 설정을 덮어쓰지 않았다는 안내입니다.

### DB 업그레이드 과정

1. `runtime/backups/`에 사본을 만들고 원본과 같은지 대조합니다. 다르면 업그레이드하지 않습니다.
2. 정책 이력을 저장할 표 하나를 추가합니다. 기존 표와 기록은 바꾸지 않습니다.
3. 도중에 오류가 나면 전체를 취소합니다. 프로그램은 시작되지 않고 DB는 이전 상태로 남습니다.

이전 실행에 적용한 정책은 추측해 채우지 않고 "정책 이력 미기록"으로 표시합니다. 업그레이드는 DB마다 한 번만 실행됩니다.

`setup.ps1`을 건너뛰고 새 버전을 `start.ps1`로 시작하면 백엔드가 시작될 때 같은 과정으로 업그레이드됩니다. 그러면 화면과 패키지가 이전 버전으로 남을 수 있으니 `setup.ps1`을 먼저 실행하세요. 안내 문구는 `runtime\backend.err.log`에 기록됩니다.

## 4. 확인하기

```powershell
.\start.ps1 -Lab
Invoke-RestMethod http://127.0.0.1:5173/api/v1/health
```

| 확인할 것 | 정상 |
|---|---|
| 위 명령의 결과 | `status`는 `ok`, `version`은 `0.1.1` |
| 화면 오른쪽 위 | `v0.1.1` |
| [검증 이력](http://127.0.0.1:5173/history) | 이전 실행이 모두 보임. 정책은 "미기록" |
| 이전 실행의 **에이전트 관제** 탭 | 이전 AI 분석과 호출 기록이 그대로 보임 |
| [통합 보고서](http://127.0.0.1:5173/reports) | 대상별 최근 실행이 보임 |

이전 실행끼리의 비교는 "비교 근거 부족", 개선 확인율은 `N/A`로 나옵니다. 정상입니다. 보완 전을 새로 실행하고 보완 후로 재검증하면 비교할 수 있습니다.

## 5. 대상 프로필 갱신 (선택)

기존 `target_profiles.json`을 그대로 써도 v0.1.1은 정상 동작합니다. 새 예시 파일에는 정책 이름을 붙이는 `policy_version` 항목만 추가됐고, 없으면 "버전 미선언"으로 표시됩니다. 비교에 쓰는 해시는 이 항목과 관계없이 기록됩니다.

이름을 표시하고 싶다면 [대상 프로필 갱신](INSTALLATION.md#대상-프로필-갱신)을 따라 하세요.

## 업그레이드가 실패했을 때

DB는 업그레이드 전 상태로 남아 있습니다. [문제 해결](TROUBLESHOOTING.md#db-업그레이드-오류)에서 메시지별 원인을 확인하고 `.\setup.ps1`을 다시 실행하세요.

### 백업으로 되돌리기

DB를 업그레이드 전으로 되돌려야 할 때만 사용합니다. 백업 이후의 기록은 현재 DB에만 있으므로 지우지 말고 이름을 바꿔 보관합니다.

```powershell
.\stop.ps1
Get-ChildItem runtime\backups
Rename-Item runtime\suyangje.sqlite3 suyangje-after-upgrade.sqlite3
Copy-Item "runtime\backups\여기에-백업-파일-이름" runtime\suyangje.sqlite3
```

v0.1.1을 다시 시작하면 되돌린 DB도 새로 백업된 뒤 업그레이드됩니다.

### v0.1.0으로 돌아가기

권장하지 않습니다. **v0.1.0으로 되돌린 뒤 새 검증을 실행하는 동작은 확인하지 않았습니다.** 업그레이드한 DB를 v0.1.0에서 조회하는 것만 사본으로 확인했습니다. 또한 v0.1.0은 `policy_version`이 있는 대상 프로필을 읽지 못합니다.

## 확인한 범위

- 실행 25건이 있는 v0.1.0 DB로 확인했습니다. 업데이트 후 기존 표 12개의 모든 행이 같았습니다.
- 별도 폴더에 v0.1.0을 설치하고 v0.1.1 파일로 바꾼 뒤 `setup.ps1`과 백업 복구 명령을 그대로 실행해 확인했습니다. 이때 `git pull` 대신 파일을 복사했습니다.
- Windows 11 PC 한 대에서만 확인했습니다.
