# E19 margin experiment (docs/spikes/E19_MARGIN_PROTOCOL.md): create and attach the disposable test VHDX.
#
# Runs ELEVATED, by the owner, once. Adapted from spikes/m1/xdrive/vhd_setup.ps1 (M1 round 2) with the same
# safeguards: the disk is always resolved from the VHDX file path (Get-DiskImage -> Get-Disk) and re-checked
# before every change; never by number or letter alone; disk 0, boot and system disks are refused; disks,
# partitions and volumes are snapshotted before, and the teardown snapshots them after.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File vhd_setup_e19.ps1 -Root <empty %TEMP%\syami_e19_vhd dir>
#
# Layout (GPT, dynamically expanding VHDX, 4 GB maximum), one volume (reduced protocol):
#   c1 SYAMI_E19_C1 NTFS 1536 MB, 4 KB clusters (Windows' default bin capacity, about 153 MB)
# Writes <Root>\identity.json and <Root>\setup.log. The experiment then runs UNELEVATED (run_e19_margin.py).
# If setup fails after creating the VHDX, it detaches the disk it attached (found from the VHDX path, identity
# re-checked) and leaves the file; vhd_teardown_e19.ps1 then deletes it, with or without identity.json.
param([Parameter(Mandatory = $true)][string]$Root)
$ErrorActionPreference = 'Stop'
# Checked before anything is written: the dedicated, existing, EMPTY folder (nothing in it is overwritten)
$Root = (Resolve-Path -LiteralPath $Root -ErrorAction SilentlyContinue).Path
if (-not $Root -or -not (Test-Path -LiteralPath $Root -PathType Container)) { Write-Output "SETUP FAILED: Root folder does not exist"; exit 1 }
if ((Split-Path -Leaf $Root) -ne 'syami_e19_vhd') { Write-Output "SETUP FAILED: Root must be the dedicated syami_e19_vhd folder"; exit 1 }
if (@(Get-ChildItem -LiteralPath $Root -Force).Count -gt 0) { Write-Output "SETUP FAILED: $Root is not empty; nothing was changed"; exit 1 }
Start-Transcript -Path (Join-Path $Root 'setup.log') | Out-Null
$exit = 1
$vhdx = Join-Path $Root 'syami_e19_test.vhdx'
try {
    $free = (Get-Volume -DriveLetter C).SizeRemaining
    if ($free -lt 8GB) { throw "Refusing: less than 8 GB free on C: ($free)" }

    function Snapshot {
        [ordered]@{
            disks      = @(Get-Disk | Sort-Object Number | ForEach-Object { [ordered]@{ Number = $_.Number; FriendlyName = $_.FriendlyName; BusType = "$($_.BusType)"; Size = $_.Size; Guid = $_.Guid; PartitionStyle = "$($_.PartitionStyle)"; Location = $_.Location } })
            partitions = @(Get-Partition | Sort-Object DiskNumber, PartitionNumber | ForEach-Object { [ordered]@{ DiskNumber = $_.DiskNumber; PartitionNumber = $_.PartitionNumber; DriveLetter = "$($_.DriveLetter)"; Size = $_.Size; Offset = $_.Offset; Guid = $_.Guid } })
            volumes    = @(Get-Volume | Sort-Object UniqueId | ForEach-Object { [ordered]@{ DriveLetter = "$($_.DriveLetter)"; Label = $_.FileSystemLabel; FileSystem = $_.FileSystem; Size = $_.Size; UniqueId = $_.UniqueId } })
        }
    }
    $before = Snapshot

    # Free drive letters: not used by any volume, PSDrive or network mapping
    $used = @((Get-Volume).DriveLetter) + @((Get-PSDrive -PSProvider FileSystem).Name) + @((Get-SmbMapping -ErrorAction SilentlyContinue).LocalPath | ForEach-Object { "$_"[0] })
    $letters = @('P', 'Q', 'R', 'S', 'T', 'U', 'V', 'W') | Where-Object { $used -notcontains $_ } | Select-Object -First 1
    if ($letters.Count -lt 1) { throw "No free drive letter among P-W" }

    # 1. Create the VHDX (diskpart works on Windows Home; New-VHD needs Hyper-V)
    $dp = Join-Path $Root 'create_vdisk.txt'
    "create vdisk file=`"$vhdx`" maximum=4096 type=expandable" | Set-Content -LiteralPath $dp -Encoding ascii
    $out = & diskpart.exe /s $dp
    $out | Write-Output
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $vhdx)) { throw "diskpart create vdisk failed ($LASTEXITCODE)" }

    # 2. Attach without a drive letter, then identify the disk FROM THE FILE
    Mount-DiskImage -ImagePath $vhdx -StorageType VHDX -NoDriveLetter | Out-Null
    function Get-TestDisk {
        $d = Get-DiskImage -ImagePath $vhdx | Get-Disk
        if (-not $d) { throw "Test disk not found from its image path" }
        if ($d.Location -ine $vhdx) { throw "Identity check failed: Location '$($d.Location)'" }
        if ("$($d.BusType)" -notmatch 'File Backed Virtual') { throw "Identity check failed: BusType '$($d.BusType)'" }
        if ($d.Size -ne 4GB) { throw "Identity check failed: Size $($d.Size)" }
        if ($d.IsBoot -or $d.IsSystem -or $d.Number -eq 0) { throw "Identity check failed: boot/system/disk 0" }
        if ($before.disks.Number -contains $d.Number) { throw "Identity check failed: disk number $($d.Number) existed before attach" }
        return $d
    }
    $disk = Get-TestDisk
    if ("$($disk.PartitionStyle)" -ne 'RAW') { throw "Refusing: new disk is not RAW" }
    $disk | Initialize-Disk -PartitionStyle GPT
    $disk = Get-TestDisk
    $diskGuid = $disk.Guid
    function Assert-SameDisk { $d = Get-TestDisk; if ($d.Guid -ne $diskGuid) { throw "Disk GUID changed" }; return $d }

    # 3. Partitions and file systems, each on the re-verified disk
    $plan = @(
        @{ Label = 'SYAMI_E19_C1'; Size = 1536MB; Fs = 'NTFS'; Unit = 4096; Role = 'c1' }
    )
    $vols = @()
    for ($i = 0; $i -lt $plan.Count; $i++) {
        $d = Assert-SameDisk
        $p = New-Partition -DiskNumber $d.Number -Size $plan[$i].Size -DriveLetter $letters[$i]
        $v = $p | Format-Volume -FileSystem $plan[$i].Fs -AllocationUnitSize $plan[$i].Unit -NewFileSystemLabel $plan[$i].Label -Confirm:$false
        $p = Get-Partition -DiskNumber $d.Number -PartitionNumber $p.PartitionNumber
        $vols += [ordered]@{ role = $plan[$i].Role; letter = "$($letters[$i])"; label = $plan[$i].Label; filesystem = $plan[$i].Fs; allocation_unit = $plan[$i].Unit
            size = $v.Size; partition_guid = $p.Guid; partition_number = $p.PartitionNumber; volume_unique_id = $v.UniqueId }
    }
    $disk = Assert-SameDisk
    $identity = [ordered]@{
        created = (Get-Date).ToString('o'); vhdx = $vhdx; vhdx_max_bytes = 4GB
        disk = [ordered]@{ number = $disk.Number; guid = $disk.Guid; unique_id = $disk.UniqueId; location = $disk.Location; bus_type = "$($disk.BusType)"; size = $disk.Size; friendly_name = $disk.FriendlyName }
        volumes = $vols
        before = $before
        after_setup = Snapshot
    }
    $identity | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $Root 'identity.json') -Encoding utf8
    Write-Output "SETUP OK disk=$($disk.Number) guid=$($disk.Guid) letters=$($letters -join ',')"
    $exit = 0
}
catch {
    Write-Output "SETUP FAILED: $_"
    # Recovery: detach only the disk resolved from THIS VHDX path, after the same identity checks
    try {
        $img = Get-DiskImage -ImagePath $vhdx -ErrorAction SilentlyContinue
        if ($img -and $img.Attached) {
            $d = $img | Get-Disk
            if ($d -and ($d.Location -ine $vhdx -or "$($d.BusType)" -notmatch 'File Backed Virtual' -or $d.Number -eq 0 -or $d.IsBoot -or $d.IsSystem)) {
                throw "attached disk failed the identity check; not detaching it"
            }
            Dismount-DiskImage -ImagePath $vhdx | Out-Null
            Write-Output "RECOVERY: the test VHDX was detached."
        }
    }
    catch { Write-Output "RECOVERY FAILED: $_ . Do not use Disk Management on other disks; report this output." }
    if (Test-Path -LiteralPath $vhdx) { Write-Output "Next: run vhd_teardown_e19.ps1 -Root $Root (it deletes $vhdx; identity.json is not needed)." }
    else { Write-Output "No VHDX was created; nothing to clean up (the folder holds only setup.log)." }
}
finally {
    Stop-Transcript | Out-Null
}
exit $exit
