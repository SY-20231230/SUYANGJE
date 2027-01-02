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
$taskkill = "$env:SystemRoot\System32\taskkill.exe"

# 번호와 시작 시각을 함께 기억합니다. 종료된 뒤 같은 번호를 다른 프로그램이 쓸 수 있습니다.
function Get-Tree([int]$Id) {
    $all = @(Get-CimInstance Win32_Process -Property ProcessId, ParentProcessId)
    $ids = @($Id)
    for ($i = 0; $i -lt $ids.Count; $i++) {
        $parent = $ids[$i]
        $ids += @($all | Where-Object { $_.ParentProcessId -eq $parent -and $ids -notcontains $_.ProcessId } | ForEach-Object { [int]$_.ProcessId })
    }
    foreach ($one in $ids) {
        $p = Get-Process -Id $one -ErrorAction SilentlyContinue
        if ($p -and $p.StartTime) { [pscustomobject]@{ id = $one; started = $p.StartTime.ToFileTimeUtc() } }
    }
}
function Test-Alive($Item) {
    $p = Get-Process -Id $Item.id -ErrorAction SilentlyContinue
    return [bool]($p -and $p.StartTime -and $p.StartTime.ToFileTimeUtc() -eq $Item.started)
}

$failed = @()
if (Test-Path $pidFile) {
    foreach ($part in @(Get-Content $pidFile -Raw -Encoding UTF8 | ConvertFrom-Json | ForEach-Object { $_ })) {
        if (-not (Test-Alive $part)) { Write-Host "$($part.name) 이미 종료됨"; continue }
        # 기록한 프로세스와 그 자식(실제 서버)만 함께 종료합니다. 자식이 먼저 끝나면 taskkill이 오류를 낼 수 있어,
        # 종료 코드 대신 실제로 남은 프로세스가 있는지로 판단합니다.
        $tree = @(Get-Tree $part.id | Where-Object { $_.started -ge $part.started })
        $ErrorActionPreference = 'Continue'
        & $taskkill /PID $part.id /T /F 2>$null | Out-Null
        $ErrorActionPreference = 'Stop'
        foreach ($i in 1..20) {
            $left = @($tree | Where-Object { Test-Alive $_ })
            if ($left.Count -eq 0) { break }
            Start-Sleep -Milliseconds 250
        }
        if ($left.Count -eq 0) { Write-Host "$($part.name) 종료" }
        else { $failed += "$($part.name)(PID $($left.id -join ', '))" }
    }
    # 남은 것이 있으면 기록을 지우지 않아 다시 실행할 수 있게 합니다.
    if ($failed.Count -eq 0) { Remove-Item $pidFile -Confirm:$false }
} else { Write-Host 'start.ps1로 시작한 프로세스가 없습니다.' }

if ($Lab) {
    & (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $root 'scripts\lab.py') down
    if ($LASTEXITCODE -ne 0) { $failed += '로컬 랩' }
}
if ($failed.Count -gt 0) { throw "종료하지 못했습니다: $($failed -join ', ')" }
