<#
Finishes an update that Syami prepared (application/updates.py), after Syami has closed. It runs as <Syami>\.update\apply.ps1.

It swaps the program's files for the new version's, checks that the new version starts, and puts the old files back if
anything fails. What it moves is what the package holds: src\syami, the search model and the single files, and .venv when
the components changed. Files you added to the Syami folder stay, and Syami's data is never opened.

- `swapping` lists each part before it is moved. While it exists the update is not finished: -Recover puts everything back.
  Removing it is the moment the update counts as done.
- If the computer stops in between, Windows runs -Recover at the next sign-in (RunOnce); starting Syami does so too.
- Only one runs at a time (`lock`). `result.json` tells Syami how it ended.

    -Relaunch   open Syami's window again afterwards      -Wait   seconds to wait for Syami to close
Exit codes: 0 updated, or nothing to recover; 1 not updated (the old version is in place; it says why).
#>
param(
    [switch]$Recover, [switch]$Relaunch, [int]$Wait = 20,
    [string]$AppsKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\Syami Desktop',
    [string]$RunOnceKey = 'Software\Microsoft\Windows\CurrentVersion\RunOnce'
)
$ErrorActionPreference = 'Stop'
$Work = $PSScriptRoot
$Root = Split-Path -Parent $Work
$New = Join-Path $Work 'new'
$Old = Join-Path $Work 'old'
$Marker = Join-Path $Work 'swapping'
$Folders = 'src\syami', 'models\all-minilm-l6-v2'  # moved whole; everything else file by file

function Move-Patiently([string]$From, [string]$To) {
    # A virus scanner or the search indexer may hold a file for a moment.
    $null = [IO.Directory]::CreateDirectory((Split-Path -Parent $To))
    for ($try = 1; ; $try++) {
        try {
            if ([IO.Directory]::Exists($From)) { [IO.Directory]::Move($From, $To) } else { [IO.File]::Move($From, $To) }
            return
        } catch { if ($try -ge 40) { throw }; Start-Sleep -Milliseconds 250 }
    }
}

function Test-Any([string]$Path) { return [IO.File]::Exists($Path) -or [IO.Directory]::Exists($Path) }

function Remove-Quietly([string]$Path) {
    # The .NET of Windows PowerShell and Remove-Item stop at 260 characters, which files in $New and $Old can pass.
    if ([IO.File]::Exists($Path)) { try { [IO.File]::Delete($Path) } catch { } }
    elseif ([IO.Directory]::Exists($Path)) { $env:SYAMI_REMOVE = "\\?\$Path"; cmd /d /v:on /c 'rd /s /q "!SYAMI_REMOVE!"' 2>&1 | Out-Null }
}

function Get-Parts {
    $files = Get-ChildItem -LiteralPath $New -Recurse -File -Force | ForEach-Object { $_.FullName.Substring($New.Length + 1) } |
        Where-Object { $name = $_; -not (@($Folders) + '.venv' | Where-Object { $name.StartsWith("$_\", 'OrdinalIgnoreCase') }) }
    $folders = $Folders | Where-Object { [IO.Directory]::Exists((Join-Path $New $_)) }
    $last = 'RELEASE.txt'  # says which version this is
    $environment = if ($plan.uv) { '.venv' }
    return @(@($folders) + @($files | Where-Object { $_ -ne $last }) + $environment + $last | Where-Object { $_ })
}

function Install-Parts {
    Remove-Quietly $Old
    if (Test-Any $Old) { throw 'Files of an earlier update are still in use. Restart the computer and try again.' }
    [IO.File]::WriteAllText($Marker, '')
    foreach ($part in Get-Parts) {
        $here = Join-Path $Root $part
        $had = Test-Any $here
        [IO.File]::AppendAllText($Marker, $(if ($had) { '=' } else { '+' }) + $part + "`n")
        if ($had) { Move-Patiently $here (Join-Path $Old $part) }
        Move-Patiently (Join-Path $New $part) $here
    }
}

function Restore-Parts {
    # Any point in Install-Parts can have been the last one reached.
    $lines = @([IO.File]::ReadAllLines($Marker) | Where-Object { $_.Length -gt 1 })
    [array]::Reverse($lines)
    foreach ($line in $lines) {
        $part = $line.Substring(1)
        $here = Join-Path $Root $part
        $before = Join-Path $Old $part
        $had = $line[0] -eq '='
        if ($had -and -not (Test-Any $before)) { continue }  # it was never moved
        if ((Test-Any $here) -and ($had -or -not (Test-Any (Join-Path $New $part)))) {
            Move-Patiently $here (Join-Path $Work "undone\$([guid]::NewGuid().ToString('N'))")
        }
        if ($had) { Move-Patiently $before $here }
    }
    [IO.File]::Delete($Marker)
}

function Set-RunOnce([bool]$On) {
    $command = 'powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}" -Recover' -f (Join-Path $Work 'apply.ps1')
    try {
        $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($RunOnceKey)
        try {
            if (-not $On) { $key.DeleteValue('SyamiUpdate', $false) }
            elseif ($command.Length -le 260) { $key.SetValue('SyamiUpdate', $command) }  # Windows reads no longer ones
        } finally { $key.Close() }
    } catch { }  # starting Syami recovers too
}

function Wait-Closed {
    $until = (Get-Date).AddSeconds($Wait)
    while ($true) {
        $open = Get-Process | Where-Object { $file = try { $_.Path } catch { $null }; $file -and $file.StartsWith("$Root\.venv\", 'OrdinalIgnoreCase') }
        if (-not $open) { return }
        if ((Get-Date) -ge $until) {
            throw 'Syami is still open in another window, or still reading files in the background. Close it and update again.'
        }
        Start-Sleep -Milliseconds 300
    }
}

function Invoke-Quietly([string[]]$Command, [string]$Folder) {
    # Programs may write to the error stream without failing; only their exit code counts.
    $ErrorActionPreference = 'Continue'
    Push-Location -LiteralPath $Folder
    try { & $Command[0] @($Command | Select-Object -Skip 1) *>> (Join-Path $Work 'apply.log'); return $LASTEXITCODE } finally { Pop-Location }
}

function Test-NewVersion {
    $code = 'import sys, syami.interface.cli, syami.application.updates as u; h = u.installation(); sys.exit(not h or h.version != sys.argv[1])'
    if (Invoke-Quietly @((Join-Path $Root '.venv\Scripts\python.exe'), '-B', '-c', $code, $plan.to) $env:SystemRoot) { throw 'The new version did not start.' }
}

function Write-Result([bool]$Ok, [string]$Why) {
    $result = @{ ok = $Ok; from = $plan.from; to = $plan.to; why = $Why } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText((Join-Path $Work 'result.json'), $result, (New-Object Text.UTF8Encoding $false))
}

function Update-AppsEntry {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($AppsKey, $true)
    if (-not $key) { return }
    try { if ([string]$key.GetValue('InstallLocation') -eq $Root) { $key.SetValue('DisplayVersion', $plan.to) } } finally { $key.Close() }
}

function Open-Window {
    if ($Relaunch) { Start-Process -FilePath (Join-Path $Root '.venv\Scripts\pythonw.exe') -ArgumentList '-m', 'syami.interface.desktop' -WorkingDirectory $Root }
}

if ($Recover -and -not (Test-Path -LiteralPath $Marker)) { exit 0 }
try { $lock = [IO.File]::Open((Join-Path $Work 'lock'), 'OpenOrCreate', 'ReadWrite', 'None') }
catch { Write-Host 'An update of Syami is being installed. Try again in a minute.'; exit 1 }
$code = 1
try {
    $plan = [IO.File]::ReadAllText((Join-Path $Work 'plan.json')) | ConvertFrom-Json
    if ($Recover -or (Test-Path -LiteralPath $Marker)) {
        Restore-Parts
        Set-RunOnce $false
        Write-Result $false "The update to $($plan.to) was interrupted."
        Write-Host "The update was interrupted. Syami $($plan.from) is back as it was."
        if ($Recover) { $code = 0 }
    } else {
        Wait-Closed
        Write-Host "Installing Syami $($plan.to)..."
        Set-RunOnce $true
        try {
            Install-Parts
            if ($plan.uv) {  # the new .venv still names the folder it was made in
                $sync = @($plan.uv) + 'sync', '--frozen', '--no-dev', '--inexact', '--reinstall-package', 'syami'
                if ((Invoke-Quietly ($sync + '--offline') $Root) -and (Invoke-Quietly $sync $Root)) { throw 'Its components could not be installed.' }
            }
            Test-NewVersion
            Write-Result $true ''
            [IO.File]::Delete($Marker)  # done
        } catch {
            $why = $_.Exception.Message
            if (Test-Path -LiteralPath $Marker) { Restore-Parts }
            throw $why
        } finally { if (-not (Test-Path -LiteralPath $Marker)) { Set-RunOnce $false } }
        try { Update-AppsEntry } catch { }
        Write-Host "Syami was updated from $($plan.from) to $($plan.to). Your workspaces, index, settings and models are as they were."
        $code = 0
    }
} catch {
    $why = $_.Exception.Message
    if (Test-Path -LiteralPath $Marker) {
        Write-Host "The update stopped and the old files could not all be put back: $why"
        Write-Host 'Restart the computer: Syami is put back at the next sign-in. Your data was not touched.'
    } else {
        if ($plan) { try { Write-Result $false $why } catch { } }
        Write-Host "Syami was not updated: $why"
        Write-Host 'The version you had is in place, and your data was not touched.'
    }
}
if (-not (Test-Path -LiteralPath $Marker)) {
    foreach ($name in 'old', 'new', 'undone') { Remove-Quietly (Join-Path $Work $name) }
    if ($code -eq 0) { Get-ChildItem -LiteralPath $Work -Filter '*.zip*' | ForEach-Object { Remove-Quietly $_.FullName } }
    Open-Window
}
$lock.Close()
exit $code
