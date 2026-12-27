$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_OS -ne 'Windows' -or
    $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or -not $env:RUNNER_TEMP) {
    throw 'EDGE_REQUIRES_GITHUB_HOSTED_WINDOWS'
}
$base = Join-Path $env:RUNNER_TEMP 'RobloxMCP'
$profile = Join-Path $base 'BrowserProfile'
foreach ($dir in @($base,$profile,(Join-Path $base 'State'),(Join-Path $base 'Checkpoint'),(Join-Path $base 'Logs'))) {
    $item = [IO.Directory]::CreateDirectory($dir)
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'EDGE_PROFILE_REDIRECTION_DENIED' }
}
$edgePaths = @(
  "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
  "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
)
$edge = $edgePaths | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
if (-not $edge) { throw 'EDGE_EXE_NOT_FOUND' }

# Pin both explicitly launched Edge and Windows URL activations to this job.
# Never open, read, export or back up profile contents.
$key = 'HKCU:\SOFTWARE\Policies\Microsoft\Edge'
if (-not (Test-Path -LiteralPath $key)) { New-Item -Path $key -Force | Out-Null }
foreach ($location in @('HKLM:\SOFTWARE\Policies\Microsoft\Edge',$key)) {
    $old = (Get-ItemProperty -LiteralPath $location -ErrorAction SilentlyContinue).UserDataDir
    if ($old -and $old -ne $profile) { throw 'EDGE_PROFILE_POLICY_CONFLICT' }
}
New-ItemProperty -Path $key -Name UserDataDir -PropertyType String -Value $profile -Force | Out-Null
if ((Get-ItemPropertyValue -LiteralPath $key -Name UserDataDir) -ne $profile) { throw 'EDGE_PROFILE_POLICY_FAILED' }
$lease = [IO.File]::Open((Join-Path $base 'State\edge.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    function Get-SessionEdgeRoot {
        @(Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object {
            $_.ExecutablePath -eq $edge -and $_.CommandLine -notmatch '--type=' -and
            $_.CommandLine -match ('--user-data-dir="?'+[regex]::Escape($profile)+'"?(?:\s|$)')
        })
    }
    $roots = @(Get-SessionEdgeRoot)
    if ($roots.Count -gt 1) { throw 'EDGE_PROFILE_AMBIGUOUS' }
    if ($roots.Count -eq 0) {
        $argsList = @("--user-data-dir=`"$profile`"", '--no-first-run','--force-renderer-accessibility','--new-window','about:blank')
        Start-Process -FilePath $edge -ArgumentList $argsList | Out-Null
        $deadline = [DateTime]::UtcNow.AddSeconds(35)
        do {
            Start-Sleep -Seconds 1
            $roots = @(Get-SessionEdgeRoot)
        } while (($roots.Count -ne 1 -or -not (Test-Path -LiteralPath (Join-Path $profile 'Default'))) -and [DateTime]::UtcNow -lt $deadline)
        if ($roots.Count -ne 1 -or -not (Test-Path -LiteralPath (Join-Path $profile 'Default'))) { throw 'EDGE_PROFILE_START_FAILED' }
        Write-Host 'EDGE_SESSION_PROFILE_STARTED'
    } else {
        Write-Host 'EDGE_SESSION_PROFILE_REUSED'
    }
    $env:RS_EDGE_SESSION_PID = [string]$roots[0].ProcessId
} finally {
    $lease.Dispose()
}
