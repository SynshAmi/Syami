# M1 round 2 (disposable): create and attach a test VHDX for cross-volume filesystem tests.
#
# Runs ELEVATED (creating/attaching a VHDX needs administrator rights on Windows 11 Home).
# Touches nothing but the new VHDX: the disk is always resolved from the VHDX file path
# (Get-DiskImage -> Get-Disk) and re-checked before every change; never by number or letter alone.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File vhd_setup.ps1 -Root <empty temp dir>
#
# Layout (GPT, dynamically expanding VHDX, 10 GB maximum):
#   SRC  NTFS  1536 MB   source volume
#   DST  NTFS  1536 MB   destination volume (a different volume => a true cross-volume move)
#   FULL NTFS    64 MB   tiny volume for disk-full tests
#   EXF  exFAT  256 MB   non-NTFS volume (file ids, timestamps, Recycle Bin)
# Writes <Root>\identity.json and <Root>\setup.log; the caller reads them.
param([Parameter(Mandatory = $true)][string]$Root)
$ErrorActionPreference = 'Stop'
Start-Transcript -Path (Join-Path $Root 'setup.log') | Out-Null
$exit = 1
try {
    $vhdx = Join-Path $Root 'syami_m1_test.vhdx'
    if (-not (Test-Path -LiteralPath $Root -PathType Container)) { throw "Root folder does not exist: $Root" }
    if (Test-Path -LiteralPath $vhdx) { throw "Refusing: $vhdx already exists" }
    if ($Root -notmatch 'syami_m1_vhd') { throw "Refusing: Root must be the dedicated syami_m1_vhd folder" }
    $free = (Get-Volume -DriveLetter C).SizeRemaining
    if ($free -lt 20GB) { throw "Refusing: less than 20 GB free on C: ($free)" }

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
    $letters = @('P', 'Q', 'R', 'S', 'T', 'U', 'V', 'W') | Where-Object { $used -notcontains $_ } | Select-Object -First 4
    if ($letters.Count -lt 4) { throw "Not enough free drive letters" }

    # 1. Create the VHDX (diskpart works on Windows Home; New-VHD needs Hyper-V)
    $dp = Join-Path $Root 'create_vdisk.txt'
    "create vdisk file=`"$vhdx`" maximum=10240 type=expandable" | Set-Content -LiteralPath $dp -Encoding ascii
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
        if ($d.Size -ne 10GB) { throw "Identity check failed: Size $($d.Size)" }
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
        @{ Label = 'SYAMI_M1_SRC'; Size = 1536MB; Fs = 'NTFS'; Role = 'src' },
        @{ Label = 'SYAMI_M1_DST'; Size = 1536MB; Fs = 'NTFS'; Role = 'dst' },
        @{ Label = 'SYAMI_M1_FUL'; Size = 64MB; Fs = 'NTFS'; Role = 'full' },
        @{ Label = 'SYAMI_M1_EXF'; Size = 256MB; Fs = 'exFAT'; Role = 'exfat' }
    )
    $vols = @()
    for ($i = 0; $i -lt $plan.Count; $i++) {
        $d = Assert-SameDisk
        $p = New-Partition -DiskNumber $d.Number -Size $plan[$i].Size -DriveLetter $letters[$i]
        $v = $p | Format-Volume -FileSystem $plan[$i].Fs -NewFileSystemLabel $plan[$i].Label -Confirm:$false
        $p = Get-Partition -DiskNumber $d.Number -PartitionNumber $p.PartitionNumber
        $vols += [ordered]@{ role = $plan[$i].Role; letter = "$($letters[$i])"; label = $plan[$i].Label; filesystem = $plan[$i].Fs
            size = $v.Size; partition_guid = $p.Guid; partition_number = $p.PartitionNumber; volume_unique_id = $v.UniqueId }
    }
    $disk = Assert-SameDisk
    $identity = [ordered]@{
        created = (Get-Date).ToString('o'); vhdx = $vhdx; vhdx_max_bytes = 10GB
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
}
finally {
    Stop-Transcript | Out-Null
}
exit $exit
