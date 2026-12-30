<#
Removes this copy of Syami after a typed yes (run through uninstall.cmd). Windows PowerShell only: it must not
need the Python environment it removes.

What it can remove, and nothing else:
- the program: the files listed in $ProgramItems (what the release ZIP and setup.cmd put in this folder);
- this folder's `bin` entry in your user PATH (the `syami` command);
- the Start menu and desktop shortcuts Syami, if they open this copy, and this copy's entry in Settings > Apps;
- after a second yes, Syami's data in %LOCALAPPDATA%\Syami: the names in $DataItems.
It deletes by these lists, never "the whole folder": a file it doesn't know stays where it is and is named at
the end, and a folder is removed only once it is empty. Links and junctions are never followed.
It refuses to run in a git checkout, and changes nothing while Syami is running. In an unzipped Syami Desktop download,
which is not the installed program, it changes nothing either and says how to remove the installed one.

Exit codes: 0 removed; 2 not confirmed, nothing changed; 1 refused, or something could not be removed (it says what).
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$DataFolder = Join-Path $env:LOCALAPPDATA 'Syami'
$EnvironmentKey = 'Environment'  # under HKEY_CURRENT_USER
$StartMenu = [Environment]::GetFolderPath('Programs')  # the user's own
$DesktopIcons = [Environment]::GetFolderPath('Desktop')
$AppsKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\Syami Desktop'  # written by tools\setup_desktop.py

$RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run'  # written by Syami (hotkey.py)

# Matches INCLUDE in tools\build_release.py, plus what setup.cmd creates. $LastItems go last, so an uninstall that
# was interrupted can be run again.
$ProgramItems = '.venv', 'src\syami', 'src\syami.egg-info', 'models\all-minilm-l6-v2', 'tools\__pycache__',
    'bin\syami.cmd', 'docs\SETUP.md', 'docs\USER_GUIDE.md', 'tools\setup_syami.py', 'tools\install_python.ps1',
    'tools\install_desktop.ps1', 'tools\apply_update.ps1', 'tools\setup_desktop.py', 'install-desktop.cmd', 'setup.cmd', 'syami.cmd', 'syami-desktop.cmd', 'setup.log', 'pyproject.toml', 'uv.lock', 'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'RELEASE_NOTES.md',
    'QUERY_CAPABILITIES.md'
$LastItems = '.update', 'RELEASE.txt', 'uninstall.cmd', 'tools\uninstall.ps1'
$ProgramFolders = 'bin', 'docs', 'src', 'tools', 'models'  # removed only when empty
$DataItems = 'syami.db*', 'lancedb*', 'models', 'downloads', 'logs', 'settings.json', 'settings.json.tmp',
    'settings.lock', 'desktop.json', 'desktop.json.new', 'desktop-themes.json', 'desktop-themes.json.new', 'desktop-window', 'update-check.json', 'update-check.json.*.new',
    'index.lock', 'tasks.lock'

function Say([string]$Text = '') { Write-Host $Text }

function Read-Answer([string]$Prompt) {
    # From standard input, so a closed or redirected input counts as "no" instead of waiting.
    Write-Host -NoNewline $Prompt
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { Write-Host ''; return '' }
    return $line.Trim().ToLowerInvariant()
}

# --- the syami command (user PATH) ---------------------------------------------------------------------------
function Test-SameFolder([string]$Entry, [string]$Folder) {
    $plain = [Environment]::ExpandEnvironmentVariables($Entry.Trim().Trim('"')).TrimEnd('\', '/')
    return ($plain -ne '') -and ($plain -eq $Folder.TrimEnd('\'))
}

function Get-UserPath {
    # Unexpanded, with its registry type, so %VARIABLES% in other entries survive being written back.
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($EnvironmentKey)
    if (-not $key) { return $null }
    try {
        $value = $key.GetValue('Path', $null, 'DoNotExpandEnvironmentNames')
        if ($null -eq $value) { return $null }
        return @{ Value = [string]$value; Kind = $key.GetValueKind('Path') }
    } finally { $key.Close() }
}

function Test-Command {
    $path = Get-UserPath
    return [bool]($path -and ($path.Value -split ';' | Where-Object { Test-SameFolder $_ (Join-Path $Root 'bin') }))
}

function Remove-Command {
    $path = Get-UserPath
    $kept = $path.Value -split ';' | Where-Object { $_.Trim() -and -not (Test-SameFolder $_ (Join-Path $Root 'bin')) }
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($EnvironmentKey, $true)
    try { $key.SetValue('Path', ($kept -join ';'), $path.Kind) } finally { $key.Close() }
    # Clearing a variable that doesn't exist changes nothing but tells Windows the environment changed.
    [Environment]::SetEnvironmentVariable('SyamiUninstallNotice', $null, 'User')
}

# --- the Start menu shortcut ----------------------------------------------------------------------------------
function Test-Shortcut([string]$Folder = $StartMenu) {
    # Only a shortcut that opens this copy; another copy's, or anything else called Syami, stays.
    if (-not (Test-Path -LiteralPath (Join-Path $Folder 'Syami.lnk'))) { return $false }
    try {
        $link = (New-Object -ComObject Shell.Application).NameSpace($Folder).ParseName('Syami.lnk').GetLink
        return $link.Path -eq (Join-Path $Root '.venv\Scripts\pythonw.exe')
    } catch { return $false }
}

# --- starting with Windows, when that was chosen in Settings -----------------------------------------------------
function Test-StartsWithWindows {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($RunKey)
    if (-not $key) { return $false }
    try { return ([string]$key.GetValue('Syami')).StartsWith('"' + (Join-Path $Root '.venv') + '\', 'OrdinalIgnoreCase') } finally { $key.Close() }
}

function Remove-StartsWithWindows {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($RunKey, $true)
    try { $key.DeleteValue('Syami', $false) } finally { $key.Close() }
}

function Test-AppsEntry {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($AppsKey)
    if (-not $key) { return $false }
    try { return Test-SameFolder ([string]$key.GetValue('InstallLocation')) $Root } finally { $key.Close() }
}

function Get-OtherDesktop {
    # Where Syami Desktop is installed, when that is another folder than this one. Nothing if it isn't, or if its
    # entry is left over from a folder that was deleted by hand.
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($AppsKey)
    if (-not $key) { return }
    try { $folder = [string]$key.GetValue('InstallLocation') } finally { $key.Close() }
    if ($folder -and -not (Test-SameFolder $folder $Root) -and (Test-Path -LiteralPath (Join-Path $folder 'uninstall.cmd'))) { $folder }
}

function Test-Download {
    # The Desktop package as it was unzipped. Its installer copies the program to another folder and sets it up there, so
    # only that copy has components (.venv) and the entry in Settings > Apps, which an interrupted uninstall still has.
    return ((Get-Content -LiteralPath (Join-Path $Root 'RELEASE.txt')) -contains 'Package: desktop') -and
        -not (Test-Path -LiteralPath (Join-Path $Root '.venv')) -and -not (Test-AppsEntry)
}

function Show-HowToRemoveDesktop {
    Say '  1. Close Syami.'
    Say '  2. Open Windows Settings > Apps > Installed apps (on Windows 10: Apps & features).'
    Say '  3. Find Syami Desktop and choose Uninstall.'
}

# --- finding and deleting ------------------------------------------------------------------------------------
function Get-Present([string]$Folder, [string[]]$Names) {
    foreach ($name in $Names) {
        if ($name.Contains('\') -and (Test-Link (Join-Path $Folder ($name -split '\\')[0]))) { continue }  # src, models... linked elsewhere
        if ($name.Contains('*')) {
            if (Test-Path -LiteralPath $Folder) { [IO.Directory]::GetFileSystemEntries($Folder, $name) }
        } else {
            $path = Join-Path $Folder $name
            if (Test-Path -LiteralPath $path) { $path }
        }
    }
}

function Test-Link([string]$Path) {
    # OneDrive folders are reparse points too, but not links.
    $attributes = try { [IO.File]::GetAttributes($Path) } catch { return $false }  # not there
    if (-not ($attributes -band [IO.FileAttributes]::ReparsePoint)) { return $false }
    return (Get-Item -LiteralPath ($Path -replace '^\\\\\?\\', '') -Force).LinkType -in 'Junction', 'SymbolicLink'
}

function Remove-Folder([string]$Path) {
    # An empty folder, or a link itself. Windows refuses to delete a read-only one, so that is cleared first.
    $attributes = [IO.File]::GetAttributes($Path)
    if ($attributes -band [IO.FileAttributes]::ReadOnly) {
        [IO.File]::SetAttributes($Path, $attributes -band -bnot [IO.FileAttributes]::ReadOnly)
    }
    [IO.Directory]::Delete($Path, $false)
}

function Remove-Tree([string]$Path) {
    # Deletes one file or folder tree, given as \\?\C:\... so paths of 260 characters or more work.
    # A link is removed itself; what it points to is not touched.
    try {
        $attributes = [IO.File]::GetAttributes($Path)
        if ($attributes -band [IO.FileAttributes]::Directory) {
            if (-not (Test-Link $Path)) {
                foreach ($entry in [IO.Directory]::GetFileSystemEntries($Path)) { Remove-Tree $entry }
            }
            Remove-Folder $Path
        } else {
            if ($attributes -band [IO.FileAttributes]::ReadOnly) { [IO.File]::SetAttributes($Path, 'Normal') }
            [IO.File]::Delete($Path)
        }
    } catch { $script:Failed.Add($Path) }
}

function Remove-IfEmpty([string]$Folder) {
    if (-not (Test-Path -LiteralPath $Folder)) { return $true }
    if ([IO.Directory]::GetFileSystemEntries($Folder).Count) { return $false }
    try { Remove-Folder $Folder; return $true } catch { return $false }
}

$CloseWait = 15  # seconds: Syami needs a moment to close after its window or its icon has gone

function Test-StaysOpen {
    $until = (Get-Date).AddSeconds($CloseWait)
    $said = $false
    while (Get-RunningSyami) {
        if ((Get-Date) -ge $until) { return $true }
        if (-not $said) { Say 'Waiting for Syami to close...'; $said = $true }
        Start-Sleep -Milliseconds 300
    }
    return $false
}

function Get-RunningSyami {
    # A Syami program running from this folder or its data, or any window (this copy or another) using the data.
    foreach ($process in Get-Process) {
        $file = try { $process.Path } catch { $null }
        foreach ($folder in $Root, $DataFolder) {
            if ($file -and $file.StartsWith($folder.TrimEnd('\') + '\', 'OrdinalIgnoreCase')) { return $true }
        }
    }
    foreach ($name in 'syami.db', 'index.lock', 'tasks.lock') {
        $file = Join-Path $DataFolder $name
        if (Test-Path -LiteralPath $file) {
            try { [IO.File]::Open($file, 'Open', 'Read', 'None').Close() } catch { return $true }
        }
    }
    return $false
}

# --- the uninstall -------------------------------------------------------------------------------------------
function Invoke-Main {
    $script:Failed = New-Object System.Collections.Generic.List[string]
    Say 'Syami uninstall'
    Say
    if ((Test-Path -LiteralPath (Join-Path $Root '.git')) -or -not (Test-Path -LiteralPath (Join-Path $Root 'RELEASE.txt'))) {
        Say "$Root is not a Syami folder unzipped from a release (it may be a development copy)."
        Say 'Nothing was changed. To remove it by hand, see section 9 of docs\SETUP.md.'
        return 1
    }
    $otherDesktop = Get-OtherDesktop
    if (Test-Download) {
        Say 'This folder is the unzipped download, not the installed Syami Desktop. Nothing was changed.'
        Say
        if ($otherDesktop) {
            Say 'Syami Desktop is still installed, in'
            Say "  $otherDesktop"
            Say
            Say 'To uninstall it:'
            Show-HowToRemoveDesktop
            Say 'It then asks whether to keep or delete the data Syami saved.'
        } else {
            Say 'Syami Desktop is not installed for your Windows account, so there is nothing to uninstall.'
            if (Test-Path -LiteralPath $DataFolder) {
                Say "The data Syami saved is still in $DataFolder"
                Say 'The Command Line version uses it too, if you have it.'
            }
        }
        Say
        Say 'You can delete this unzipped folder and the ZIP yourself, like any other files.'
        return 1
    }
    if (Test-StaysOpen) {
        Say 'Syami is running. Close every Syami window (type /quit in it), then run uninstall.cmd again.'
        Say 'If its icon is by the clock, click that with the right button and choose Quit.'
        Say 'Nothing was changed.'
        return 1
    }
    $hasCommand = Test-Command
    $hasShortcut = Test-Shortcut
    $hasIcon = Test-Shortcut $DesktopIcons
    $hasStart = Test-StartsWithWindows
    $hasEntry = Test-AppsEntry
    $dataIsLink = (Test-Path -LiteralPath $DataFolder) -and (Test-Link $DataFolder)
    $data = if ($dataIsLink) { @() } else { @(Get-Present $DataFolder $DataItems) }

    Say 'This removes:'
    Say "  - the Syami program in $Root"
    if ($hasCommand) { Say '  - the syami command from your terminals (one entry in your user PATH)' }
    if ($hasShortcut) { Say '  - Syami from your Start menu' }
    if ($hasIcon) { Say '  - the Syami icon from your desktop' }
    if ($hasStart) { Say '  - starting Syami with Windows' }
    Say
    Say 'Your own files are not touched, and neither are the folders you added to Syami.'
    Say 'Files you added to the Syami folder stay there, except inside the folders Syami made (such as .venv).'
    Say
    if ((Read-Answer 'Uninstall Syami? Type yes to continue, anything else to stop: ') -ne 'yes') {
        Say 'Stopped. Nothing was changed.'
        return 2
    }
    $removeData = $false
    if ($data.Count) {
        Say
        $isDesktop = (Get-Content -LiteralPath (Join-Path $Root 'RELEASE.txt')) -contains 'Package: desktop'
        $other = if ($isDesktop) { 'Command Line' } else { 'Desktop' }
        Say 'Delete Syami application data?'
        Say
        Say 'This is what Syami saved while you used it, not your own files. The Desktop and Command Line versions'
        Say "share it. It is in $DataFolder"
        Say
        Say "  Keep it:   only this version is removed. The $other version, if you have it, goes on working as before,"
        Say '             and so does Syami if you install it again.'
        Say
        Say "  Delete it: all of this is permanently deleted, for the $other version too:"
        Say '             - your workspaces: which folders you added (the folders themselves stay)'
        Say '             - the search index: Syami has to read your files again before it can search them'
        Say '             - the models Syami downloaded: they have to be downloaded again'
        Say '             - the history: /undo can no longer reverse changes Syami made'
        Say '             - your settings, and the logs'
        Say
        Say 'Your own files and folders are not touched, whichever you choose.'
        Say
        Say 'What would you like to do?'
        $removeData = (Read-Answer 'Type yes to delete the data, or press Enter to keep it: ') -eq 'yes'
    }
    Say
    Say 'Removing Syami (this can take a minute)...'
    if ($hasStart) { Remove-StartsWithWindows; Say '  starting with Windows: removed' }
    if ($hasCommand) { Remove-Command; Say '  the syami command: removed' }
    if ($hasShortcut) { Remove-Tree "\\?\$(Join-Path $StartMenu 'Syami.lnk')"; if (-not $script:Failed.Count) { Say '  the Start menu shortcut: removed' } }
    if ($hasIcon) { Remove-Tree "\\?\$(Join-Path $DesktopIcons 'Syami.lnk')"; if (-not $script:Failed.Count) { Say '  the desktop icon: removed' } }
    if ($removeData) {
        foreach ($path in $data) { Remove-Tree "\\?\$path" }
        $gone = Remove-IfEmpty $DataFolder
        if (-not $script:Failed.Count) { Say '  the data: removed' }
    } elseif ($data.Count) { Say "  the data: kept in $DataFolder" }

    foreach ($path in @(Get-Present $Root $ProgramItems)) { Remove-Tree "\\?\$path" }
    if ($script:Failed.Count) {
        Say
        Say "$($script:Failed.Count) file(s) or folder(s) could not be removed, usually because a program has them open:"
        $script:Failed | Select-Object -First 5 | ForEach-Object { Say "  $($_.Substring(4))" }
        Say "Close other programs (or restart the computer) and run uninstall.cmd in $Root again."
        return 1
    }
    foreach ($path in @(Get-Present $Root $LastItems)) { Remove-Tree "\\?\$path" }
    if ($hasEntry) { [Microsoft.Win32.Registry]::CurrentUser.DeleteSubKeyTree($AppsKey, $false) }  # last: until here it can be run again from there
    foreach ($folder in $ProgramFolders) { $null = Remove-IfEmpty (Join-Path $Root $folder) }
    $rootGone = Remove-IfEmpty $Root
    Say '  the program: removed'

    $left = @()
    $links = @($ProgramFolders | ForEach-Object { Join-Path $Root $_ } | Where-Object { Test-Link $_ })
    foreach ($path in $script:Failed) { $left += "$($path.Substring(4)) could not be removed; delete it yourself." }
    if (-not $rootGone) {
        $names = @([IO.Directory]::GetFileSystemEntries($Root) | ForEach-Object { Split-Path -Leaf $_ })
        $left += if ($names.Count) { "$Root still holds files that are not Syami's: $($names -join ', ')" }
                 else { "The empty folder $Root is open in a window. Close that window, then delete the folder." }
    }
    if ($removeData -and -not $gone) { $left += "$DataFolder still holds files Syami doesn't recognise. Look inside before deleting it." }
    if ($dataIsLink) { $left += "$DataFolder is a link to another place, so Syami's data was left there." }
    foreach ($folder in $links) { $left += "$folder is a link to another place, so what it holds was left there." }
    if ($env:SYAMI_HOME -and -not (Test-SameFolder $env:SYAMI_HOME $DataFolder)) { $left += "SYAMI_HOME points to $env:SYAMI_HOME. Syami's data there was left alone." }
    Say
    if ($otherDesktop) {
        Say 'This copy of Syami is uninstalled. Syami Desktop is a separate program and is still installed, in'
        Say "  $otherDesktop"
        Say 'To uninstall that too:'
        Show-HowToRemoveDesktop
    } else { Say 'Syami is uninstalled.' }
    if ($left.Count) { Say; Say 'Left for you to check:'; $left | ForEach-Object { Say "  - $_" } }
    Say
    Say 'Also left, because other programs may use them:'
    Say '  - Python 3.12. If setup installed it only for Syami: Settings > Apps, "Python 3.12.10 (64-bit)".'
    Say '  - uv, the installer tool, and its download cache. Section 9 of the setup guide says how to remove them:'
    Say '    https://github.com/SynshAmi/Syami/blob/master/docs/SETUP.md'
    Say '  - Files Syami moved to the Recycle Bin. They stay there until you empty it.'
    return 0
}

if ($MyInvocation.InvocationName -ne '.') {
    $code = 1
    try { $code = Invoke-Main }
    catch { Say "The uninstall stopped: $($_.Exception.Message)"; Say 'Run uninstall.cmd again to continue.' }
    Say
    $null = Read-Answer 'Press Enter to close.'
    exit $code
}
