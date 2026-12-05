# E19 margin experiment: detach and delete the test VHDX created by vhd_setup_e19.ps1.
#
# Runs ELEVATED, by the owner, after run_e19_margin.py. Adapted from spikes/m1/xdrive/vhd_teardown.ps1:
# resolves the disk from the VHDX path, checks its GUID against identity.json, detaches it, verifies it is
# gone, deletes the VHDX file, verifies that, and writes a disk/partition/volume snapshot (after_teardown.json)
# to compare with identity.json's "before". It never touches any other disk or the host Recycle Bin.
# (The runner already deleted the per-user BitBucket keys it created; this script does not edit the registry.)
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File vhd_teardown_e19.ps1 -Root <syami_e19_vhd dir>
#
# Also the recovery path when setup failed before writing identity.json: the VHDX is then the fixed
# <Root>\syami_e19_test.vhdx, and the attached disk must pass the same path/bus/size/not-boot checks.
param([Parameter(Mandatory = $true)][string]$Root)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path -LiteralPath $Root -ErrorAction SilentlyContinue).Path
if (-not $Root -or (Split-Path -Leaf $Root) -ne 'syami_e19_vhd') { Write-Output "TEARDOWN FAILED: Root must be the existing syami_e19_vhd folder"; exit 1 }
Start-Transcript -Path (Join-Path $Root 'teardown.log') | Out-Null
$exit = 1
try {
    $vhdx = Join-Path $Root 'syami_e19_test.vhdx'
    $idFile = Join-Path $Root 'identity.json'
    $identity = $null
    if (Test-Path -LiteralPath $idFile) {
        $identity = Get-Content -LiteralPath $idFile -Raw | ConvertFrom-Json
        if ($identity.vhdx -ine $vhdx) { throw "Refusing: identity.json names $($identity.vhdx), expected $vhdx" }
    }
    else { Write-Output "No identity.json: recovery mode (the disk is identified from $vhdx alone)." }
    if (-not (Test-Path -LiteralPath $vhdx)) { throw "No VHDX at $vhdx; nothing to tear down" }

    $img = Get-DiskImage -ImagePath $vhdx -ErrorAction SilentlyContinue
    if ($img -and $img.Attached) {
        $disk = $img | Get-Disk
        if ($disk) {
            if ($identity -and $disk.Guid -ne $identity.disk.guid) { throw "Refusing: attached disk GUID $($disk.Guid) does not match recorded $($identity.disk.guid)" }
            if ($disk.Location -ine $vhdx -or "$($disk.BusType)" -notmatch 'File Backed Virtual') { throw "Refusing: identity mismatch" }
            if ($disk.Size -ne 4GB) { throw "Refusing: size $($disk.Size) is not the test disk's 4 GB" }
            if ($disk.Number -eq 0 -or $disk.IsBoot -or $disk.IsSystem) { throw "Refusing: boot/system/disk 0" }
        }
        Dismount-DiskImage -ImagePath $vhdx | Out-Null
    }
    $img = Get-DiskImage -ImagePath $vhdx -ErrorAction SilentlyContinue
    if ($img -and $img.Attached) { throw "Still attached after Dismount-DiskImage" }
    $leftover = Get-Disk | Where-Object { $_.Location -ieq $vhdx -or ($identity -and $_.Guid -eq $identity.disk.guid) }
    if ($leftover) { throw "A disk with the test identity is still present" }
    Write-Output "DETACHED"

    Remove-Item -LiteralPath $vhdx -Force
    if (Test-Path -LiteralPath $vhdx) { throw "VHDX still exists after deletion" }
    Write-Output "VHDX DELETED: $(-not (Test-Path -LiteralPath $vhdx))"

    $after = [ordered]@{
        disks      = @(Get-Disk | Sort-Object Number | ForEach-Object { [ordered]@{ Number = $_.Number; FriendlyName = $_.FriendlyName; BusType = "$($_.BusType)"; Size = $_.Size; Guid = $_.Guid; PartitionStyle = "$($_.PartitionStyle)"; Location = $_.Location } })
        partitions = @(Get-Partition | Sort-Object DiskNumber, PartitionNumber | ForEach-Object { [ordered]@{ DiskNumber = $_.DiskNumber; PartitionNumber = $_.PartitionNumber; DriveLetter = "$($_.DriveLetter)"; Size = $_.Size; Offset = $_.Offset; Guid = $_.Guid } })
        volumes    = @(Get-Volume | Sort-Object UniqueId | ForEach-Object { [ordered]@{ DriveLetter = "$($_.DriveLetter)"; Label = $_.FileSystemLabel; FileSystem = $_.FileSystem; Size = $_.Size; UniqueId = $_.UniqueId } })
    }
    $after | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Root 'after_teardown.json') -Encoding utf8
    Write-Output "TEARDOWN OK"
    $exit = 0
}
catch {
    Write-Output "TEARDOWN FAILED: $_"
}
finally {
    Stop-Transcript | Out-Null
}
exit $exit
