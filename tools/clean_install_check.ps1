<#
.SYNOPSIS
  Syami clean-install test (docs/CLEAN_INSTALL_TEST.md), automated where it can be (D-128).

.DESCRIPTION
  Run it in a NEW Windows account or a fresh VM that never had Syami, uv or its model caches, with the release ZIP
  and its .sha256 next to this script. It runs the automatic steps itself, walks you through the steps that need
  a person at a terminal, asks pass or fail for each, and writes a report (Markdown) next to the ZIP.

  Start it in PowerShell (the policy change applies to this one process only):
      powershell -ExecutionPolicy Bypass -File .\clean_install_check.ps1 -Zip .\Syami-v<version>-Windows.zip

  -Rehearsal is for the developer: it skips the clean-machine preconditions, uses -Target, answers "no" to setup's
  questions, and skips the steps that need a person. It is not a clean-install test.

  The script never deletes anything outside the folder it unzips (and, at the uninstall step, only what you
  confirm), never changes system settings, and does not touch any other account.
#>
param(
    [Parameter(Mandatory = $true)][string]$Zip,
    [string]$Target = (Join-Path $env:USERPROFILE "Documents\My Apps"),
    [switch]$Rehearsal
)
$ErrorActionPreference = "Stop"
if ($Rehearsal -and -not $PSBoundParameters.ContainsKey("Target")) {
    throw "-Rehearsal needs an explicit -Target outside your own folders (for example C:\SyamiRehearsal)."
}
$Zip = (Resolve-Path $Zip).Path
$Results = New-Object System.Collections.Generic.List[object]
$Started = Get-Date
$machine = ""
$folder = ""
$script:setupSeconds = 0

function Add-Result([string]$Step, [string]$What, [bool]$Ok, [string]$Note = "", [switch]$Skipped) {
    $result = if ($Skipped) { "skipped" } elseif ($Ok) { "pass" } else { "FAIL" }
    $Results.Add([pscustomobject]@{ Step = $Step; What = $What; Result = $result; Note = $Note })
    $mark = if ($Skipped) { "skip" } elseif ($Ok) { "ok  " } else { "FAIL" }
    Write-Host ("[{0}] {1,-4} {2}  {3}" -f $mark, $Step, $What, $Note)
}

function Ask-Person([string]$Step, [string]$Instruction, [string]$Expected) {
    if ($Rehearsal) { Add-Result $Step $Instruction $true "needs a person" -Skipped; return }
    Write-Host ""
    Write-Host "STEP $Step - do this now:" -ForegroundColor Cyan
    Write-Host "  $Instruction"
    Write-Host "  Expected: $Expected"
    $answer = Read-Host "  Did it work as expected? (y/n)"
    $note = Read-Host "  Anything confusing or wrong? (Enter for nothing)"
    Add-Result $Step $Instruction ($answer -match '^(y|yes)$') $note
}

function Run-Captured([string]$File, [string[]]$Arguments, [string]$Feed = "") {
    # A native program's stderr must not stop the script (Windows PowerShell 5.1 turns it into errors).
    $ErrorActionPreference = "Continue"
    $out = $Feed | & $File @Arguments 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}

function Write-Report([string]$Ending) {
    # Written on every ending (complete, or stopped early), named by it, next to the ZIP.
    $failed = @($Results | Where-Object { $_.Result -eq "FAIL" }).Count
    $skipped = @($Results | Where-Object { $_.Result -eq "skipped" }).Count
    $setup = if ($script:setupSeconds) { "$($script:setupSeconds) s" } else { "not reached" }
    $outcome = switch ($Ending) {
        "setup-failed" { "stopped: setup did not finish (step 6)" }
        "not-clean" { "stopped: the account is not clean" }
        default { if ($failed) { "$failed step(s) failed" } elseif ($skipped) { "no failure; $skipped step(s) skipped" } else { "every step passed" } }
    }
    $report = Join-Path (Split-Path $Zip) ("syami_clean_install_{0:yyyyMMdd_HHmm}_{1}.md" -f $Started, $Ending)
    $lines = @("# Syami clean-install test", "", "| | |", "|---|---|",
        "| Date | $($Started.ToString('yyyy-MM-dd HH:mm')) |", "| Build | $([IO.Path]::GetFileName($Zip)) |",
        "| Machine | $machine |", "| Kind | $(if ($Rehearsal) { 'REHEARSAL (not a clean test)' } else { 'clean account or machine' }) |",
        "| Setup time | $setup |", "| Result | $outcome |", "",
        "| Step | What | Result | Note |", "|---|---|---|---|")
    $lines += $Results | ForEach-Object { "| $($_.Step) | $($_.What) | $($_.Result) | $($_.Note -replace '\|', '/') |" }
    Set-Content -Encoding UTF8 $report $lines
    Write-Host ""
    Write-Host "Report: $report"
    Write-Host $outcome
    if ($Rehearsal -and (Test-Path $folder)) { Write-Host "Rehearsal folder left for inspection: $folder" }
}

# --- 0. the machine ---------------------------------------------------------------------------------------
$os = Get-CimInstance Win32_OperatingSystem
$machine = "{0} {1}; {2:N1} GB RAM; {3}; {4:N0} GB free on {5}" -f $os.Caption, $os.Version,
    ((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB), (Get-CimInstance Win32_Processor | Select-Object -First 1).Name,
    ((Get-PSDrive ($env:SystemDrive.TrimEnd(':'))).Free / 1GB), $env:SystemDrive
Write-Host "Machine: $machine"
if (-not $Rehearsal) {
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    $hfRoot = Join-Path $env:USERPROFILE ".cache\huggingface"
    $hf = (Test-Path $hfRoot) -and [bool](Get-ChildItem -LiteralPath $hfRoot -Force -Recurse -ErrorAction SilentlyContinue | Where-Object {
        ($_.PSIsContainer -and $_.Name -like "models--*") -or
        (-not $_.PSIsContainer -and $_.Extension -in @(".safetensors", ".bin", ".onnx", ".gguf", ".pt", ".pth", ".h5", ".msgpack")) -or
        (-not $_.PSIsContainer -and $_.Name -in @("config.json", "tokenizer.json", "model_index.json"))
    } | Select-Object -First 1)
    $data = Test-Path (Join-Path $env:LOCALAPPDATA "Syami")
    $clean = (-not $uv) -and (-not $hf) -and (-not $data)
    Add-Result "0" "a clean account: no uv, no Hugging Face cache, no Syami data" $clean `
        ("uv: {0}; HF cache: {1}; Syami data: {2}" -f [bool]$uv, $hf, $data)
    if (-not $clean) {
        # Stop: on an account that already has Syami, step 15 (delete %LOCALAPPDATA%\Syami) would remove real data.
        Write-Host "This account is not clean (it has uv, a model cache or Syami data). Stopping: run this in a new Windows account or a VM." -ForegroundColor Yellow
        Write-Report "not-clean"
        return
    }
}

# --- 1-2. hash and unzip ----------------------------------------------------------------------------------
$shaFile = "$Zip.sha256"
if (Test-Path $shaFile) {
    $want = ((Get-Content $shaFile -Raw).Trim() -split '\s+')[0].ToLower()
    $got = (Get-FileHash -Algorithm SHA256 $Zip).Hash.ToLower()
    Add-Result "1" "the ZIP's SHA-256 matches its .sha256 file" ($want -eq $got) $got.Substring(0, 12)
} else {
    Add-Result "1" "the ZIP's SHA-256 matches its .sha256 file" $false "no $shaFile next to the ZIP"
}
New-Item -ItemType Directory -Force $Target | Out-Null
# The ZIP holds one folder, syami-<version>, whatever the ZIP itself is called.
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::OpenRead($Zip)
try { $top = ($archive.Entries[0].FullName -split '[\\/]')[0] } finally { $archive.Dispose() }
$folder = Join-Path $Target $top
if (Test-Path $folder) { throw "$folder already exists: remove it or choose another -Target." }
Expand-Archive -LiteralPath $Zip -DestinationPath $Target
$expected = "setup.cmd", "syami.cmd", "syami-desktop.cmd", "uninstall.cmd", "bin", "src", "docs", "RELEASE.txt"
$missing = $expected | Where-Object { -not (Test-Path (Join-Path $folder $_)) }
Add-Result "2" "unzipped to a path with a space; the expected contents are there" (-not $missing) `
    $(if ($missing) { "missing: $($missing -join ', ')" } else { $folder })

# --- 3. syami.cmd before setup ----------------------------------------------------------------------------
$r = Run-Captured (Join-Path $folder "syami.cmd") @() "`n"
Add-Result "3" "syami.cmd before setup says to run setup.cmd" (($r.Code -ne 0) -and ($r.Out -match "not set up")) "exit $($r.Code)"

# --- 4-6. Python and setup --------------------------------------------------------------------------------
# The places setup.cmd looks in, so "it was missing" is only reported when setup really had to install it.
$py = $null
foreach ($try in @("py", "-3.12"), @("python"), @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"), @("$env:ProgramFiles\Python312\python.exe")) {
    $first = @($try | Select-Object -Skip 1) + @("-c", "import sys; print(sys.version_info[:2] == (3, 12))")
    try { if (-not $py -and ((& $try[0] @first 2>$null) -eq "True")) { $py = $try -join " " } } catch { }
}
if ($py) { Add-Result "4-5" "setup.cmd installs Python 3.12 when it is missing" $true "already installed here ($py)" -Skipped }
Write-Host ""
Write-Host "STEP 6 - setup.cmd runs now. Answer its questions as a new user would (type yes to install Python and uv if asked, yes for the syami command; for the optional language model and visual search, yes tests a one-step install with a download, Enter skips)." -ForegroundColor Cyan
$t = Get-Date
if ($Rehearsal) { $r = Run-Captured (Join-Path $folder "setup.cmd") @() "no`n"; $code = $r.Code }
else { $ErrorActionPreference = "Continue"; & (Join-Path $folder "setup.cmd"); $code = $LASTEXITCODE; $ErrorActionPreference = "Stop" }  # interactive, exactly as a new user runs it
$script:setupSeconds = [int]((Get-Date) - $t).TotalSeconds
$python = Join-Path $folder ".venv\Scripts\python.exe"
if (-not $py) { Add-Result "4-5" "setup.cmd installs Python 3.12 when it is missing" (Test-Path $python) "it was not installed before" }
Add-Result "6" "setup.cmd completes" ($code -eq 0) "exit $code; $($script:setupSeconds) s"
if ($code -ne 0) { Write-Report "setup-failed"; return }

# --- 7-8. check online and offline; setup again -------------------------------------------------------------
$r = Run-Captured (Join-Path $folder "setup.cmd") @("--check")
Add-Result "7a" "setup.cmd --check, online" (($r.Code -eq 0) -and ($r.Out -match "Everything is in place")) "exit $($r.Code)"
if ($Rehearsal) { Add-Result "7b" "setup.cmd --check with the network off" $true "needs a person" -Skipped }
else {
    Read-Host "STEP 7b - turn the network off now (Wi-Fi off or cable out), then press Enter" | Out-Null
    $r = Run-Captured (Join-Path $folder "setup.cmd") @("--check")
    Add-Result "7b" "setup.cmd --check with the network off" (($r.Code -eq 0) -and ($r.Out -match "Everything is in place")) "exit $($r.Code)"
    Read-Host "Turn the network back on, then press Enter" | Out-Null
}
$t = Get-Date
$r = Run-Captured (Join-Path $folder "setup.cmd") @() "no`n"
Add-Result "8" "setup.cmd again: quick, nothing broken" (($r.Code -eq 0) -and ($r.Out -match "Setup complete")) "exit $($r.Code); $([int]((Get-Date) - $t).TotalSeconds) s"

# --- automatic use of the installed copy (a scratch data folder: the real first run stays fresh) ------------
$scratch = Join-Path (Split-Path $Target) "SyamiInstallCheck"
if (Test-Path $scratch) { throw "$scratch already exists: remove it first." }
$files = Join-Path $scratch "files"
New-Item -ItemType Directory -Force (Join-Path $files "Target") | Out-Null
Set-Content -Encoding UTF8 (Join-Path $files "robotics_notes.txt") "Kalman filters estimate the hidden state of a noisy system from measurements over time."
Set-Content -Encoding UTF8 (Join-Path $files "budget_plan.txt") "Quarterly grocery budget: rent, utilities, food and savings goals for the household."
Set-Content -Encoding UTF8 (Join-Path $files "cake.txt") "The recipe needs flour, butter, eggs and sugar; bake for forty minutes."
$walk = @'
import io, os, sys, time
def main():
    scratch, files = sys.argv[1], sys.argv[2]
    os.environ["SYAMI_HOME"] = os.path.join(scratch, "home")
    installed_models = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Syami", "models")
    scratch_models = os.path.join(scratch, "home", "models")
    if os.path.isdir(installed_models) and not os.path.exists(scratch_models):
        import shutil
        shutil.copytree(installed_models, scratch_models)
    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.interface.console import make_console
    from syami.interface.render import render
    from syami.interface.repl import execute
    configure_logging()
    from syami.domain.request import RequestKind
    from syami.infrastructure.filesystem import recycle_bin
    def never(*_a, **_k):
        raise RuntimeError("the install check never uses the real Recycle Bin")
    recycle_bin.WindowsRecycleBin.recycle = never
    recycle_bin.WindowsRecycleBin.restore = never
    # A picture and a scanned PDF (an image-only page). Their names say nothing, so only OCR can find them.
    from PIL import Image, ImageDraw, ImageFont
    scans = {"IMG_2031.png": "Boarding pass Gate 42 Flight AI 101", "doc0001.pdf": "Warranty certificate Zephyr washing machine"}
    for name, words in scans.items():
        image = Image.new("RGB", (1000, 200), "white")
        ImageDraw.Draw(image).text((30, 60), words, fill="black", font=ImageFont.truetype("arial.ttf", 40))
        image.save(os.path.join(files, name))
    root = os.path.normcase(os.path.realpath(scratch))
    def safe(c):
        # approve only a file task whose every path is inside this check's own scratch folder
        if c.pending_confirmation() != "task":
            return False
        with c._lock:
            plan = c._confirm[1].preview.plan
        for op in plan.operations:
            if getattr(op.kind, "value", op.kind) in ("recycle", "restore") or op.cross_volume:
                return False
            for p in (op.source, op.destination):
                if p and os.path.commonpath([root, os.path.normcase(os.path.realpath(p))]) != root:
                    return False
        return True
    def run(lines, create):
        c = SessionCoordinator(); c.start()
        if create:
            c.create_workspace("Install check", [files])
        t = time.time()
        while time.time() - t < 600 and not (c.pending_work() == 0 and c.lane.snapshot().state.value == "idle"):
            time.sleep(0.5)
        con = make_console(file=io.StringIO(), width=120, color_system=None)
        kinds = []
        for line in lines:
            request = c.route(line.format(target=os.path.join(files, "Target")))
            if request is not None and request.kind is RequestKind.APPROVE and not safe(c):
                request = c.route("no")
                print("GUARD refused an approval outside the check's folder")
            out = execute(con, c, request)
            if out is not None:
                render(con, out)
            kinds.append(type(out).__name__)
        c.shutdown(timeout=60)
        return round(time.time() - t, 1), kinds, con.file.getvalue()
    names = [*scans, "robotics_notes.txt", "budget_plan.txt", "cake.txt"]
    def first_listed(text):  # unrelated files may not be listed at all (D-132)
        return min((n for n in names if n in text), key=text.find, default="")
    ready, kinds, text = run(["how to track a robot position with noisy sensors", "move 1 to {target}", "yes", "/undo", "yes"], True)
    print("READY", ready)
    print("SEARCH", first_listed(text) == "robotics_notes.txt")
    print("TASK", kinds[1:] == ["TaskPreviewOutcome", "TaskReportOutcome", "TaskPreviewOutcome", "TaskReportOutcome"])
    print("BACK", os.path.exists(os.path.join(files, "robotics_notes.txt")))
    _, _, text = run(["cake recipe with eggs"], False)
    print("RESTART", "cake.txt" in text)
    from syami.infrastructure.ocr import windows_ocr
    try:
        windows_ocr._engine()
        print("OCRENGINE ready")
    except Exception as error:  # says which: the bindings are missing (a bad build) or Windows has no OCR language
        print("OCRENGINE", error)
    for name, query in (("IMG_2031.png", "boarding pass gate"), ("doc0001.pdf", "zephyr warranty")):
        _, _, text = run([query, "details 1"], False)
        print("OCR", name, first_listed(text) == name and "Passage (OCR)" in text)
if __name__ == "__main__":
    main()
'@
$walkFile = Join-Path $scratch "walk.py"
Set-Content -Encoding UTF8 $walkFile $walk
$ErrorActionPreference = "Continue"  # the model loader writes progress to stderr
$out = & $python $walkFile $scratch $files 2>$null | Out-String
$ErrorActionPreference = "Stop"
Add-Result "auto" "the installed copy indexes a test folder" ($out -match "READY") (($out -split "`n" | Where-Object { $_ -match "^READY" }) -join "")
Add-Result "auto" "a search by meaning finds the right file first" ($out -match "SEARCH True") ""
Add-Result "auto" "move, yes, /undo, yes: previewed, done, undone" (($out -match "TASK True") -and ($out -match "BACK True")) ""
Add-Result "auto" "after a restart the workspace is restored and searchable" ($out -match "RESTART True") ""
$engine = (($out -split "`n" | Where-Object { $_ -match "^OCRENGINE" }) -join "").Trim()
Add-Result "auto" "text in a picture is read and found (OCR)" ($out -match "OCR IMG_2031.png True") $engine
Add-Result "auto" "text in a scanned PDF is read and found (OCR)" ($out -match "OCR doc0001.pdf True") $engine
Remove-Item -Recurse -Force $scratch

# --- 9-15: a person at a terminal ---------------------------------------------------------------------------
Ask-Person "9" "Open a NEW terminal, cd `$HOME, type: syami lockin. Choose 'Specific folders' and pick a small folder of your own test files (copy a few documents, PDFs and pictures into a new folder first), name it, then type yes." "Enter alone does not start it; after yes: 'Workspace ... created. Preparing N files for search'"
Ask-Person "10" "Wait a minute, then type /status" "Searchable counts the files 'by their contents'; Progress says all files are ready; Search by meaning is available"
Ask-Person "11" "Search for one of the files by what it is about, not by its exact words" "The right file among the first results"
Ask-Person "12" "move <a result number> to <another folder, full path>, type yes, then /undo and yes" "A preview, done; an undo preview, undone"
Ask-Person "13" "/quit, then double-click syami.cmd in $folder" "Welcome back, the restored workspace; a search works at once"
Ask-Person "13b" "Run setup.cmd again if you did not add Syami to the Start menu. Then open the Start menu, type Syami and open it" "A window without a terminal, with the same workspace; a search works; both can be open at once"
Ask-Person "14" "Add a bigger folder (/folders add <path>), and while /status shows files waiting, close the window with the X. Start Syami again" "It continues; /status shows no error"
Ask-Person "15" "Close all Syami windows and any Explorer window or terminal in $folder. Double-click uninstall.cmd there and type yes to both questions" "It lists what it removes before asking; a new terminal no longer knows 'syami'; your test files are still there"
if (-not $Rehearsal) {
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    Add-Result "15v" "the syami command is gone from the user PATH" (-not ($userPath -match [regex]::Escape($folder))) ""
    Add-Result "15v" "Syami is gone from the Start menu" (-not (Test-Path (Join-Path ([Environment]::GetFolderPath('Programs')) 'Syami.lnk'))) ""
    Add-Result "15v" "Syami's data folder and program folder are gone" (-not (Test-Path (Join-Path $env:LOCALAPPDATA "Syami")) -and -not (Test-Path $folder)) ""
}

Write-Report "complete"
