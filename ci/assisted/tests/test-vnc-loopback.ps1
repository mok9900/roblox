$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_OS -ne 'Windows') {
    throw 'VNC_SMOKE_REQUIRES_GITHUB_HOSTED_WINDOWS'
}
./ci/assisted/install-vnc.ps1
if (-not $env:VNC_SERVER_EXE -or -not (Test-Path -LiteralPath $env:VNC_SERVER_EXE -PathType Leaf)) {
    throw 'VNC_SERVER_EXE_MISSING'
}
python .\ci\assisted\vnc_session.py --local-loopback-test
if ($LASTEXITCODE -ne 0) { throw 'VNC_LOOPBACK_RFB_TEST_FAILED' }
$leftover = @(Get-Process tvnserver -ErrorAction SilentlyContinue)
if ($leftover.Count -ne 0) { throw 'VNC_PROCESS_NOT_CLEANED_UP' }
if (Test-Path 'HKCU:\Software\TightVNC\Server') { throw 'VNC_REGISTRY_NOT_CLEANED_UP' }
Write-Host 'VNC_LOOPBACK_SMOKE_AND_CLEANUP_OK'
