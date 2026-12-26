<#
.SYNOPSIS
  start.ps1이 시작한 프로세스만 종료합니다.
.PARAMETER Lab
  SUYANGJE 로컬 랩 컨테이너도 종료합니다. 다른 컨테이너와 Docker Desktop은 그대로 둡니다.
#>
param([switch]$Lab)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$pidFile = Join-Path $root 'runtime\processes.json'

if (Test-Path $pidFile) {
    foreach ($part in @(Get-Content $pidFile -Raw -Encoding UTF8 | ConvertFrom-Json | ForEach-Object { $_ })) {
        $p = Get-Process -Id $part.id -ErrorAction SilentlyContinue
        # 종료된 뒤 같은 번호를 다른 프로그램이 쓸 수 있으므로 시작 시각까지 대조합니다.
        if ($p -and $p.StartTime.ToFileTimeUtc() -eq $part.started) {
            # 기록한 프로세스와 그 자식(실제 서버)만 함께 종료합니다.
            & "$env:SystemRoot\System32\taskkill.exe" /PID $p.Id /T /F | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "$($part.name)을(를) 종료하지 못했습니다." }
            Write-Host "$($part.name) 종료"
        } else { Write-Host "$($part.name) 이미 종료됨" }
    }
    Remove-Item $pidFile -Confirm:$false
} else { Write-Host 'start.ps1로 시작한 프로세스가 없습니다.' }

if ($Lab) {
    & (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $root 'scripts\lab.py') down
    if ($LASTEXITCODE -ne 0) { throw '로컬 랩을 종료하지 못했습니다.' }
}
