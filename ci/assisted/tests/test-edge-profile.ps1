$ErrorActionPreference = 'Stop'
$prime = Join-Path $PSScriptRoot '..\prime-edge.ps1'
& $prime
$first = $env:RS_EDGE_SESSION_PID
if (-not $first) { throw 'PROFILE_OWNER_MISSING' }
& $prime
if ($env:RS_EDGE_SESSION_PID -ne $first) { throw 'SECOND_BROWSER_STARTED' }
$dir = Join-Path $env:RUNNER_TEMP 'RobloxMCP\BrowserProfile'
if (-not (Test-Path -LiteralPath (Join-Path $dir 'Default') -PathType Container)) { throw 'PROFILE_MISSING' }
# No account, network login or cookie access. Close only this smoke-test process.
Stop-Process -Id ([int]$first) -Force -ErrorAction Stop
Wait-Process -Id ([int]$first) -Timeout 15 -ErrorAction SilentlyContinue
Start-Sleep -Seconds 3
& $prime
if (-not $env:RS_EDGE_SESSION_PID -or $env:RS_EDGE_SESSION_PID -eq $first) { throw 'BROWSER_NOT_RELAUNCHED' }
if ((Get-ItemPropertyValue 'HKCU:\SOFTWARE\Policies\Microsoft\Edge' -Name UserDataDir) -ne $dir) { throw 'PROFILE_CHANGED' }
Write-Host 'EDGE_SAME_JOB_REUSE_AND_RELAUNCH_OK'
