<#
Installs or updates Syami Desktop for this Windows user, from an unzipped release (run through install-desktop.cmd).
No administrator rights. A window says what will happen and asks; nothing changes before "Install".

What it changes, and nothing else:
- the program folder, %LOCALAPPDATA%\Programs\Syami Desktop, with its own Python packages (.venv);
- Python 3.12 (tools\install_python.ps1: from python.org, checked, for this user) and uv, only if they are missing;
- the search model in Syami's model folder, when it is not there yet;
- the chosen shortcuts, and one entry in Settings > Apps, from which it can be removed (uninstall.cmd).
It never touches the `syami` command, another copy of Syami, or Syami's index, history and settings, which every copy
shares (%LOCALAPPDATA%\Syami).

    -Quiet   do it without the window (the window runs this too). -StartMenu, -DesktopIcon: the shortcuts to add
    -Wait    seconds to wait for an open Syami to close
    -Target, -StartMenuFolder, -DesktopFolder, -AppsKey   other places, for tests
Exit codes with -Quiet: 0 installed; 1 not installed (it says why; it can be run again).
#>
param(
    [switch]$Quiet, [switch]$StartMenu, [switch]$DesktopIcon, [int]$Wait = 90,
    [string]$Target = (Join-Path $env:LOCALAPPDATA 'Programs\Syami Desktop'),
    [string]$StartMenuFolder = [Environment]::GetFolderPath('Programs'),
    [string]$DesktopFolder = [Environment]::GetFolderPath('Desktop'),
    [string]$AppsKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\Syami Desktop'
)
$ErrorActionPreference = 'Stop'
$Source = Split-Path -Parent $PSScriptRoot
$Target = [IO.Path]::GetFullPath($Target).TrimEnd('\')

function Find-Python {
    $try = 'import struct,sys; print(sys.executable if sys.version_info[:2]==(3,12) and struct.calcsize(chr(80))==8 else 0)'
    $places = @(@('py', '-3.12'), @('python'), @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"), @("$env:ProgramFiles\Python312\python.exe"))
    foreach ($place in $places) {
        if (-not (Get-Command $place[0] -ErrorAction SilentlyContinue)) { continue }
        $more = @($place | Select-Object -Skip 1)
        $found = try { & $place[0] @more -c $try 2>$null } catch { $null }
        if ($found -and (Test-Path -LiteralPath $found)) { return $found }
    }
}

function Copy-Program {
    # RELEASE.txt first: an installation that was interrupted is known as Syami's and can be continued.
    $null = New-Item -ItemType Directory -Force -Path $Target
    Copy-Item -LiteralPath (Join-Path $Source 'RELEASE.txt') -Destination $Target -Force
    $quietly = '/R:2', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NP'
    robocopy $Source $Target /E /XD .venv __pycache__ /XF setup.log @quietly | Out-Null
    if ($LASTEXITCODE -ge 8) { throw 'Its files could not be copied.' }
    robocopy "$Source\src\syami" "$Target\src\syami" /MIR /XD __pycache__ @quietly | Out-Null  # an older version's files go
    if ($LASTEXITCODE -ge 8) { throw 'Its files could not be copied.' }
}

function Test-Open {
    foreach ($process in Get-Process) {
        $file = try { $process.Path } catch { $null }
        if ($file -and $file.StartsWith("$Target\", 'OrdinalIgnoreCase')) { return $true }
    }
    return $false
}

function Wait-Closed {
    # Syami needs a moment to close, and 1.0.0 up to a minute after its window or its icon has gone.
    $until = (Get-Date).AddSeconds($Wait)
    $said = $false
    while (Test-Open) {
        if ((Get-Date) -ge $until) { throw 'Syami is still open. Close its window (or, if its icon is by the clock, click that with the right button and choose Quit) and try again.' }
        if (-not $said) { Write-Host 'Waiting for Syami to close'; $said = $true }
        Start-Sleep -Milliseconds 300
    }
}

function Install-Program {
    if (-not (Test-Path -LiteralPath (Join-Path $Source 'RELEASE.txt')) -or (Test-Path -LiteralPath (Join-Path $Source '.git'))) {
        throw 'This is not a folder unzipped from a Syami release.'
    }
    if ($Target -ne $Source) {
        if ((Test-Path -LiteralPath $Target) -and [IO.Directory]::GetFileSystemEntries($Target).Count -and
            -not (Test-Path -LiteralPath (Join-Path $Target 'RELEASE.txt'))) {
            throw "$Target already holds files that are not Syami's."
        }
        Wait-Closed
        Write-Host 'Copying the program'
        Copy-Program
    }
    $python = Find-Python
    if (-not $python) {
        Write-Host 'Installing Python 3.12'
        'yes' | powershell -NoProfile -ExecutionPolicy Bypass -File "$Target\tools\install_python.ps1" | Out-Host  # the window asked
        $python = Find-Python
        if (-not $python) { throw 'Python 3.12 could not be installed (the reason is above).' }
    }
    $arguments = @("$Target\tools\setup_desktop.py", '--apps-key', $AppsKey)
    if ($StartMenu) { $arguments += '--shortcut', $StartMenuFolder }
    if ($DesktopIcon) { $arguments += '--shortcut', $DesktopFolder }
    & $python -X utf8 -u @arguments
    if ($LASTEXITCODE) { throw 'The setup did not finish (the reason is above).' }
}

if ($Quiet) {
    [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
    try { Install-Program; exit 0 } catch { Write-Host "Not installed: $($_.Exception.Message)"; exit 1 }
}

# --- the window ------------------------------------------------------------------------------------------------
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -Namespace Syami -Name Screen -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
$null = [Syami.Screen]::SetProcessDPIAware()
[Windows.Forms.Application]::EnableVisualStyles()
$update = Test-Path -LiteralPath (Join-Path $Target 'RELEASE.txt')
$log = Join-Path ([IO.Path]::GetTempPath()) 'syami-desktop-install.log'
$form = New-Object Windows.Forms.Form -Property @{
    Text = 'Syami Desktop'; Font = New-Object Drawing.Font('Segoe UI', 10); StartPosition = 'CenterScreen'; AutoScaleMode = 'Font'
    FormBorderStyle = 'FixedDialog'; MaximizeBox = $false; AutoSize = $true; AutoSizeMode = 'GrowAndShrink'
    Icon = New-Object Drawing.Icon (Join-Path $Source 'src\syami\interface\desktop\web\assets\icon.ico')
}
$form.AutoScaleDimensions = New-Object Drawing.SizeF 7, 17
$rows = New-Object Windows.Forms.FlowLayoutPanel -Property @{ FlowDirection = 'TopDown'; WrapContents = $false; AutoSize = $true; Padding = 20 }
$wide = [int]($form.Font.Height * 27)
$say = New-Object Windows.Forms.Label -Property @{ AutoSize = $true; MaximumSize = New-Object Drawing.Size $wide, 0; MinimumSize = New-Object Drawing.Size $wide, 0 }
$say.Text = $(if ($update) { "Update Syami Desktop in`n$Target" } else { "Install Syami Desktop for your Windows account in`n$Target" }) +
    "`n`nIt needs about 3 GB of free space and the internet once, to download its components (about 0.5 GB on disk). " +
    'If Python 3.12 or uv is missing, it is installed for your account too.' +
    "`n`nYour files, and the workspaces, index and settings of a Syami you already use, stay as they are."
$menu = New-Object Windows.Forms.CheckBox -Property @{ Text = 'Add Syami to the Start menu'; Checked = $true; AutoSize = $true; Margin = '3,16,3,3' }
$icon = New-Object Windows.Forms.CheckBox -Property @{ Text = 'Add a Syami icon to the desktop'; AutoSize = $true }
$bar = New-Object Windows.Forms.ProgressBar -Property @{ Style = 'Marquee'; Width = $wide; Height = 8; Visible = $false; Margin = '3,16,3,3' }
$buttons = New-Object Windows.Forms.FlowLayoutPanel -Property @{ FlowDirection = 'RightToLeft'; Width = $wide; AutoSize = $true; Margin = '3,20,3,0' }
$close = New-Object Windows.Forms.Button -Property @{ Text = 'Cancel'; AutoSize = $true; Padding = '8,2,8,2' }
$go = New-Object Windows.Forms.Button -Property @{ Text = $(if ($update) { 'Update' } else { 'Install' }); AutoSize = $true; Padding = '8,2,8,2' }
$buttons.Controls.AddRange(@($close, $go))
$rows.Controls.AddRange(@($say, $menu, $icon, $bar, $buttons))
$form.Controls.Add($rows)
$form.AcceptButton = $go
$form.CancelButton = $close
$script:work = $null
$script:done = $false
$timer = New-Object Windows.Forms.Timer -Property @{ Interval = 500 }

function Read-Log {
    try {
        $stream = [IO.File]::Open($log, 'Open', 'Read', 'ReadWrite')
        try { return @((New-Object IO.StreamReader $stream).ReadToEnd() -split "`r?`n|`r" | Where-Object { $_.Trim() }) } finally { $stream.Close() }
    } catch { return @() }
}

$timer.Add_Tick({
    $lines = Read-Log
    if (-not $script:work.HasExited) {
        $step = $lines | Where-Object { $_ -match '^\S' } | Select-Object -Last 1
        if (-not $step) { return }
        $say.Text = "$step...`n`n" + $(if ($step -like 'Waiting for Syami*') {
            'If Syami is open, close its window. If its icon is by the clock, click that with the right button and choose Quit.' +
            "`n`nThe update then goes on by itself."
        } else { 'This takes a few minutes the first time. Please keep this window open.' })
        return
    }
    $timer.Stop()
    $bar.Visible = $false
    $close.Enabled = $true
    $close.Text = 'Close'
    $go.Visible = $true
    if ($script:work.ExitCode -eq 0) {
        $script:done = $true
        $notes = @($lines | Where-Object { $_ -match '^Note: ' })
        $say.Text = "Syami Desktop is ready.`n`n" + $(if ($notes) { ($notes -join "`n") + "`n`n" }) +
            'You can delete the unzipped folder and the ZIP. To remove Syami Desktop later: Settings > Apps.'
        $go.Text = 'Open Syami'
    } else {
        $say.Text = "Syami Desktop was not installed. Your files and Syami's data were not touched.`n`n" +
            (($lines | Select-Object -Last 4) -join "`n") + "`n`nTrying again continues where it stopped. Details: $log"
        $go.Text = 'Try again'
    }
})
$go.Add_Click({
    if ($script:done) {
        Start-Process -FilePath "$Target\.venv\Scripts\pythonw.exe" -ArgumentList '-m', 'syami.interface.desktop' -WorkingDirectory $Target
        $form.Close()
        return
    }
    $menu.Visible = $icon.Visible = $go.Visible = $close.Enabled = $false
    $bar.Visible = $true
    $say.Text = 'Starting...'
    $arguments = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -Quiet -Target "{1}" -StartMenuFolder "{2}" -DesktopFolder "{3}" -AppsKey "{4}"' -f
        $PSCommandPath, $Target, $StartMenuFolder, $DesktopFolder, $AppsKey
    if ($menu.Checked) { $arguments += ' -StartMenu' }
    if ($icon.Checked) { $arguments += ' -DesktopIcon' }
    $script:work = Start-Process powershell -ArgumentList $arguments -WindowStyle Hidden -PassThru -RedirectStandardOutput $log -RedirectStandardError "$log.errors"
    $null = $script:work.Handle  # kept, or its exit code cannot be read
    $timer.Start()
})
$close.Add_Click({ $form.Close() })
$form.Add_FormClosing({ if ($script:work -and -not $script:work.HasExited) { $_.Cancel = $true } })
$null = $form.ShowDialog()
