<#
.SYNOPSIS
  SUYANGJE 개발 환경을 확인하고 프로젝트 폴더 안에 의존성을 설치합니다. 관리자 권한이 필요 없습니다.
.PARAMETER Yes
  설치 확인 질문을 건너뜁니다.
#>
param([switch]$Yes)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'

function Assert-LastExit([string]$Step) {
    if ($LASTEXITCODE -ne 0) { throw "$Step 단계가 실패했습니다 (종료 코드 $LASTEXITCODE)." }
}

Write-Host '[1/5] 환경 확인'
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Python Launcher(py)가 없습니다. python.org에서 Python 3.12를 설치하세요.' }
$installed = (& py -0p) -join "`n"
if ($installed -notmatch '3\.12') { throw 'Python 3.12가 필요합니다. python.org에서 설치한 뒤 다시 실행하세요.' }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js 22.12 이상이 필요합니다. nodejs.org에서 설치하세요.' }
$nodeVersion = [version]((& node --version).TrimStart('v'))
if ($nodeVersion -lt [version]'22.12.0') { throw "Node.js 22.12 이상이 필요합니다. 현재 버전: $nodeVersion" }
Write-Host "  Python 3.12, Node.js $nodeVersion 확인"
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Write-Warning 'Docker가 없습니다. 화면과 단위 테스트는 쓸 수 있지만 로컬 랩 검증은 할 수 없습니다.' }
if (-not (Get-Command claude -ErrorAction SilentlyContinue)) { Write-Warning 'Claude Code가 없습니다. 검증은 할 수 있지만 AI 역할 분석은 할 수 없습니다.' }

if (-not $Yes) {
    Write-Host '  .venv에 Python 패키지를, frontend\node_modules에 npm 패키지를 인터넷에서 내려받아 설치합니다.'
    if ((Read-Host '  계속할까요? (y/N)') -notmatch '^[yY]$') { Write-Host '취소했습니다.'; exit 1 }
}

Write-Host '[2/5] Python 패키지 설치'
if (-not (Test-Path $python)) { & py -3.12 -m venv (Join-Path $root '.venv'); Assert-LastExit 'venv 생성' }
& $python -m pip install --quiet --disable-pip-version-check -r (Join-Path $root 'backend\requirements.lock'); Assert-LastExit 'Python 패키지 설치'
& $python -m pip install --quiet --disable-pip-version-check --no-deps -e (Join-Path $root 'backend'); Assert-LastExit 'suyangje 설치'

Write-Host '[3/5] 화면 패키지 설치와 빌드'
Push-Location (Join-Path $root 'frontend')
try {
    & npm.cmd ci --no-fund --no-audit --loglevel=error; Assert-LastExit 'npm ci'
    & npm.cmd run build --silent; Assert-LastExit '화면 빌드'
} finally { Pop-Location }

Write-Host '[4/5] 로컬 대상 프로필'
$profiles = Join-Path $root 'config\target_profiles.json'
$example = Join-Path $root 'config\target_profiles.example.json'
if (-not (Test-Path $profiles)) { Copy-Item $example $profiles }
elseif ((Get-FileHash $profiles).Hash -ne (Get-FileHash $example).Hash) {
    Write-Warning 'config\target_profiles.json이 이 버전의 예시 파일과 다릅니다. 직접 바꾼 설정일 수 있어 덮어쓰지 않았습니다.'
    Write-Host '  반영 방법은 docs\INSTALLATION.md의 "대상 프로필 갱신"을 참고하세요.'
}

Write-Host '[5/5] 데이터베이스 준비'
& $python -c 'from suyangje.main import init_database; init_database()'; Assert-LastExit '데이터베이스 준비'
Write-Host '설치를 마쳤습니다. 다음: .\start.ps1 -Lab'
