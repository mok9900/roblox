$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_OS -ne 'Windows' -or
    $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or -not $env:RUNNER_TEMP) {
    throw 'VNC_REQUIRES_GITHUB_HOSTED_WINDOWS'
}

$vncVersion = '2.8.85'
$msiUrl = "https://www.tightvnc.com/download/$vncVersion/tightvnc-$vncVersion-gpl-setup-64bit.msi"
$expectedSha256 = 'D8FBED7B27EBAB86DF6F780F6E86F723668F3715CEE521CCAA4568812AEF5F3E'

$root = Join-Path $env:RUNNER_TEMP 'RobloxMCP\TightVNC'
$msiPath = Join-Path $root "tightvnc-$vncVersion-gpl-setup-64bit.msi"
$extractDir = Join-Path $root 'extracted'
$serverExe = Join-Path $extractDir 'PFiles\TightVNC\tvnserver.exe'

$rootItem = [IO.Directory]::CreateDirectory($root)
if ($rootItem.Attributes -band [IO.FileAttributes]::ReparsePoint) {
    throw 'VNC_DIR_REDIRECTION_DENIED'
}

if (-not (Test-Path -LiteralPath $serverExe -PathType Leaf)) {
    if (-not (Test-Path -LiteralPath $msiPath -PathType Leaf)) {
        Write-Host "VNC_INSTALL_DOWNLOADING: TightVNC $vncVersion (64-bit MSI)"
        Invoke-WebRequest -Uri $msiUrl -OutFile $msiPath -UseBasicParsing -TimeoutSec 60
    }
    $actualHash = (Get-FileHash -LiteralPath $msiPath -Algorithm SHA256).Hash.ToUpperInvariant()
    if ($actualHash -ne $expectedSha256) {
        Remove-Item -LiteralPath $msiPath -Force -ErrorAction SilentlyContinue
        throw "VNC_MSI_SHA256_MISMATCH: expected=$expectedSha256 actual=$actualHash"
    }
    $msiSig = Get-AuthenticodeSignature -LiteralPath $msiPath
    if ($msiSig.Status -ne 'Valid' -or -not ($msiSig.SignerCertificate.Subject -match 'GlavSoft')) {
        Remove-Item -LiteralPath $msiPath -Force -ErrorAction SilentlyContinue
        throw "VNC_MSI_SIGNATURE_INVALID: status=$($msiSig.Status)"
    }
    if (Test-Path -LiteralPath $extractDir) {
        Remove-Item -LiteralPath $extractDir -Recurse -Force
    }
    $proc = Start-Process -FilePath 'msiexec.exe' -ArgumentList @('/a', $msiPath, '/qn', "TARGETDIR=$extractDir") -Wait -PassThru
    if ($proc.ExitCode -ne 0) {
        throw "VNC_MSI_EXTRACT_FAILED: exit=$($proc.ExitCode)"
    }
}

if (-not (Test-Path -LiteralPath $serverExe -PathType Leaf)) {
    throw 'VNC_SERVER_EXE_MISSING_AFTER_EXTRACT'
}
$exeSig = Get-AuthenticodeSignature -LiteralPath $serverExe
if ($exeSig.Status -ne 'Valid' -or -not ($exeSig.SignerCertificate.Subject -match 'GlavSoft')) {
    throw "VNC_SERVER_EXE_SIGNATURE_INVALID: status=$($exeSig.Status)"
}

$env:VNC_SERVER_EXE = $serverExe
if ($env:GITHUB_ENV) {
    "VNC_SERVER_EXE=$serverExe" | Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append
}
Write-Host "VNC_SERVER_READY: version=$vncVersion sha256_verified=true signature=Valid"
