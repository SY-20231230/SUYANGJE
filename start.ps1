<#
.SYNOPSIS
  SUYANGJE 백엔드와 관제 화면을 이 컴퓨터에서만 접근할 수 있게 실행합니다.
.PARAMETER Lab
  Docker 로컬 랩도 시작하고 격리를 확인합니다.
.PARAMETER NoBrowser
  브라우저를 열지 않습니다.
#>
param([switch]$Lab, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$runtime = Join-Path $root 'runtime'
$python = Join-Path $root '.venv\Scripts\python.exe'
$vite = Join-Path $root 'frontend\node_modules\vite\bin\vite.js'
$pidFile = Join-Path $runtime 'processes.json'

if (-not (Test-Path $python) -or -not (Test-Path $vite) -or -not (Test-Path (Join-Path $root 'frontend\dist\index.html'))) {
    throw '설치가 끝나지 않았습니다. 먼저 .\setup.ps1을 실행하세요.'
}
foreach ($port in 8010, 5173) {
    if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
        throw "포트 $port 이(가) 이미 사용 중입니다. SUYANGJE가 실행 중이면 .\stop.ps1을 먼저 실행하세요."
    }
}
New-Item -ItemType Directory -Force $runtime | Out-Null

if ($Lab) {
    & $python (Join-Path $root 'scripts\lab.py') up
    if ($LASTEXITCODE -ne 0) { throw '로컬 랩을 준비하지 못했습니다. Docker Desktop이 실행 중인지 확인하세요.' }
}

# Start-Process의 -Redirect 옵션을 쓰면 서버가 호출자의 출력 파이프를 물려받아, 파이프로 실행한 명령이 끝나지 않습니다.
# 핸들을 물려주지 않는 방식으로 숨김 cmd를 띄우고, 로그 기록은 cmd가 맡습니다.
function Start-Part([string]$Name, [string]$CommandLine, [string]$Folder) {
    $out = Join-Path $runtime "$Name.out.log"
    $err = Join-Path $runtime "$Name.err.log"
    $p = Start-Process -FilePath $env:ComSpec -ArgumentList "/d /s /c `"$CommandLine > `"$out`" 2> `"$err`"`"" -WorkingDirectory $Folder -WindowStyle Hidden -PassThru
    [pscustomobject]@{ name = $Name; id = $p.Id; started = $p.StartTime.ToFileTimeUtc() }
}
function Wait-Url([string]$Url, [string]$Name) {
    foreach ($i in 1..60) {
        try { if ((Invoke-WebRequest $Url -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { return } } catch { }
        Start-Sleep -Milliseconds 500
    }
    & (Join-Path $root 'stop.ps1')
    throw "$Name 이(가) 응답하지 않습니다. runtime 폴더의 로그를 확인하세요."
}

$parts = @(Start-Part 'backend' "`"$python`" -m suyangje.main" $root)
ConvertTo-Json $parts | Set-Content $pidFile -Encoding UTF8
$parts += Start-Part 'frontend' "`"$((Get-Command node).Source)`" `"$vite`" preview" (Join-Path $root 'frontend')
ConvertTo-Json $parts | Set-Content $pidFile -Encoding UTF8
Wait-Url 'http://127.0.0.1:8010/api/v1/health' '백엔드'
Wait-Url 'http://127.0.0.1:5173/' '관제 화면'

Write-Host 'SUYANGJE 실행 중: http://127.0.0.1:5173'
Write-Host '종료: .\stop.ps1 (랩까지 종료: .\stop.ps1 -Lab)'
if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:5173' }
