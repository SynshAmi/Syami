<#
Offers to install Python 3.12.10 (64-bit) for the current user. setup.cmd runs it only when it finds no
64-bit Python 3.12; nothing happens without a typed yes.

    powershell -NoProfile -ExecutionPolicy Bypass -File tools\install_python.ps1 [-Log <file>]

Exit codes: 0 installed and verified (setup.cmd then finds it in $TargetDir); 2 declined; 1 not installed
(the reason is printed). setup.cmd shows the manual instructions for 1 and 2.

What it does after a yes, and nothing else:
- downloads python-3.12.10-amd64.exe from python.org into a new temporary folder;
- checks it: the SHA-256 pinned below (the file python.org publishes, MD5 5eddb0b6f12c852725de071ae681dde4,
  signed by the Python Software Foundation) AND a valid Authenticode signature by the Python Software Foundation;
  a file failing either check is deleted, never run;
- runs it for this user only (no administrator rights), into %LOCALAPPDATA%\Programs\Python\Python312, with
  PATH, the py launcher and file associations left unchanged, so other Python versions and tools are unaffected;
- checks the installed python.exe starts and is 64-bit 3.12, and deletes the download.
It never upgrades, repairs or removes another Python: if a Python 3.12 is already registered or its folder exists,
it stops and says so.
#>
param([string]$Log = "")

$ErrorActionPreference = 'Stop'
$Version = '3.12.10'
$Url = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
$Sha256 = '67B5635E80EA51072B87941312D00EC8927C4DB9BA18938F7AD2D27B328B95FB'
$SignerPattern = 'CN=Python Software Foundation,*'
$TargetDir = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312'
$ManualHint = 'Python 3.12 was not installed.'

function Say([string]$Text = '') {
    Write-Host $Text
    if ($Log) { try { Add-Content -LiteralPath $Log -Value $Text -Encoding UTF8 } catch { } }
}

function Read-Answer([string]$Prompt) {
    # Read from standard input, so a closed or redirected input counts as "no" instead of waiting.
    Write-Host -NoNewline $Prompt
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { Write-Host ''; return '' }
    return $line.Trim().ToLowerInvariant()
}

function Get-RegisteredPython312 {
    # An existing 64-bit Python 3.12 registration (PEP 514) or folder: the installer would repair or change it.
    foreach ($key in 'HKCU:\Software\Python\PythonCore\3.12', 'HKLM:\Software\Python\PythonCore\3.12') {
        if (Test-Path -LiteralPath $key) { return $key }
    }
    if (Test-Path -LiteralPath $TargetDir) { return $TargetDir }
    return $null
}

function Save-Installer([string]$Destination) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = 'SilentlyContinue'  # Windows PowerShell's progress bar slows downloads many times over
    Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing -TimeoutSec 600
}

function Test-Installer([string]$File) {
    # Returns $null when the file is the pinned, PSF-signed installer; otherwise the reason it is not.
    $hash = (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash
    if ($hash -ne $Sha256) { return "its SHA-256 ($hash) is not the published installer's" }
    $signature = Get-AuthenticodeSignature -LiteralPath $File
    if ($signature.Status -ne 'Valid') { return "its digital signature is not valid ($($signature.Status))" }
    if (-not $signature.SignerCertificate -or $signature.SignerCertificate.Subject -notlike $SignerPattern) {
        return "it is not signed by the Python Software Foundation"
    }
    return $null
}

function Get-InstallerArguments([string]$InstallLog) {
    return @('/passive', 'InstallAllUsers=0', "TargetDir=`"$TargetDir`"", 'PrependPath=0', 'Include_launcher=0',
             'InstallLauncherAllUsers=0', 'AssociateFiles=0', 'Include_test=0', '/log', "`"$InstallLog`"")
}

function Invoke-PythonInstaller([string]$File, [string[]]$Arguments) {
    $process = Start-Process -FilePath $File -ArgumentList $Arguments -Wait -PassThru
    return $process.ExitCode
}

function Test-Python312([string]$Python) {
    if (-not (Test-Path -LiteralPath $Python)) { return $false }
    & $Python -c "import struct,sys; sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)" 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Invoke-Main {
    Say ''
    $existing = Get-RegisteredPython312
    if ($existing) {
        Say "A Python 3.12 is already registered on this computer ($existing), but setup could not start it as"
        Say 'a 64-bit Python 3.12. Setup will not change an existing Python. Repair or reinstall it yourself'
        Say '(Settings > Apps), or install it as described below.'
        return 1
    }
    Say "Syami needs Python $Version (64-bit), and it was not found. Setup can install it for you now:"
    Say "  - downloaded from python.org (about 26 MB) and checked: its published SHA-256 and the Python Software"
    Say '    Foundation''s digital signature; a file that fails either check is deleted, never run;'
    Say "  - installed for your user only, in $TargetDir, without administrator rights;"
    Say '  - not added to PATH or file associations, so other Python versions and tools stay as they are.'
    Say '  You can remove it later in Settings > Apps ("Python 3.12.10 (64-bit)").'
    $answer = Read-Answer '  Install Python 3.12.10 now? Type yes to install, anything else to skip: '
    if ($answer -ne 'yes') {
        Say '  skipped: Python was not installed.'
        return 2
    }

    $work = Join-Path ([IO.Path]::GetTempPath()) ("syami-python-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $work | Out-Null
    $installer = Join-Path $work 'python-3.12.10-amd64.exe'
    $installLog = Join-Path $work 'python-install.log'
    $keep = $false
    try {
        Say '  downloading from python.org...'
        try { Save-Installer $installer }
        catch {
            Say "  The download didn't work ($($_.Exception.Message)). Check the connection and run setup.cmd again."
            return 1
        }
        $problem = Test-Installer $installer
        if ($problem) {
            Say "  The downloaded file was deleted and not run: $problem."
            Say '  Run setup.cmd again; if it happens again, install Python yourself as described below.'
            return 1
        }
        Say '  checked: the published installer, signed by the Python Software Foundation'
        Say '  installing (a Python window shows the progress)...'
        $code = Invoke-PythonInstaller $installer (Get-InstallerArguments $installLog)
        if ($code -eq 1602) {
            Say '  The Python installation was cancelled; nothing else was changed.'
            return 1
        }
        if ($code -ne 0 -and $code -ne 3010) {
            $keep = $true
            Say "  The Python installer stopped with code $code. Its log: $installLog"
            return 1
        }
        if (-not (Test-Python312 (Join-Path $TargetDir 'python.exe'))) {
            $keep = $true
            Say "  Python was installed but $TargetDir\python.exe does not start as 64-bit Python 3.12."
            Say "  The installer's log: $installLog"
            return 1
        }
        Say "  installed and checked: Python $Version (64-bit) in $TargetDir"
        return 0
    }
    finally {
        if (-not $keep) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    $code = 1
    try { $code = Invoke-Main }
    catch { Say "  Python was not installed: $($_.Exception.Message)" }
    exit $code
}
