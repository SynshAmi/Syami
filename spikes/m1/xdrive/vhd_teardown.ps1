# M1 round 2 (disposable): detach and delete the test VHDX created by vhd_setup.ps1.
#
# Runs ELEVATED. Resolves the disk from the VHDX path, checks its GUID against identity.json,
# detaches it, verifies it is gone from the system, deletes the VHDX file, verifies that,
# and records a snapshot of disks/partitions/volumes for comparison with the pre-test snapshot.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File vhd_teardown.ps1 -Root <syami_m1_vhd dir>
param([Parameter(Mandatory = $true)][string]$Root)
$ErrorActionPreference = 'Stop'
Start-Transcript -Path (Join-Path $Root 'teardown.log') | Out-Null
$exit = 1
try {
    $identity = Get-Content -LiteralPath (Join-Path $Root 'identity.json') -Raw | ConvertFrom-Json
    $vhdx = $identity.vhdx
    if ($vhdx -notmatch 'syami_m1_vhd\\syami_m1_test\.vhdx$') { throw "Refusing: unexpected VHDX path $vhdx" }

    $img = Get-DiskImage -ImagePath $vhdx -ErrorAction SilentlyContinue
    if ($img -and $img.Attached) {
        $disk = $img | Get-Disk
        if ($disk.Guid -ne $identity.disk.guid) { throw "Refusing: attached disk GUID $($disk.Guid) does not match recorded $($identity.disk.guid)" }
        if ($disk.Location -ine $vhdx -or "$($disk.BusType)" -notmatch 'File Backed Virtual') { throw "Refusing: identity mismatch" }
        Dismount-DiskImage -ImagePath $vhdx | Out-Null
    }
    $img = Get-DiskImage -ImagePath $vhdx
    if ($img.Attached) { throw "Still attached after Dismount-DiskImage" }
    $leftover = Get-Disk | Where-Object { $_.Location -ieq $vhdx -or $_.Guid -eq $identity.disk.guid }
    if ($leftover) { throw "A disk with the test identity is still present" }
    Write-Output "DETACHED: Attached=$($img.Attached)"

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
