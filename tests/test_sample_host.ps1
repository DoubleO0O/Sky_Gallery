#requires -Version 7.2
# Pure argument checks on all hosts. On Windows also read two real counter snapshots.
# Never launch QEMU, write an evidence group or signal a running sampler.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '../tools/sample_host.ps1')

function Assert-Refused([scriptblock]$Action) {
    try { & $Action } catch { return }
    throw "Accepted an invalid input: $Action"
}

$marker = [guid]::NewGuid().ToString('N')
foreach ($mode in 'bench-real', 'soak-host', 'probe') {
    Assert-GalleryRun '34a' 'whpx-3415' "$mode-34a" $marker
    Assert-GalleryRun '34a' 'whpx-3415' "$mode-34a-r3" $marker
}
foreach ($run in 'soak-host-33a', 'soak-host-34b', 'probe-34a/next', 'bench-real-34a-', 'test-34a',
                    'soak-host-34a/..', "soak-host-34a-r3\path", "soak-host-34a'n") {
    Assert-Refused { Assert-GalleryRun '34a' 'whpx-3415' $run $marker }
}
Assert-Refused { Assert-GalleryRun '34a' 'whpx-3301' 'bench-real-34a' $marker }
Assert-Refused { Assert-GalleryRun '34a' 'whpx-3415' 'probe-34a' '../x' }
Assert-Refused { Assert-GalleryRun '../34a' 'whpx-3415' 'probe-34a' $marker }

$diskProof = Get-GalleryStorageDigest '34a' 'unit-test-disk-one'
if ($diskProof -cnotmatch '\A[0-9a-f]{64}\z' -or
    $diskProof -cne (Get-GalleryStorageDigest '34a' 'unit-test-disk-one') -or
    $diskProof -ceq (Get-GalleryStorageDigest '34a' 'unit-test-disk-two') -or
    $diskProof -ceq (Get-GalleryStorageDigest '35a' 'unit-test-disk-one')) {
    throw 'Storage receipt must distinguish physical drives and measurement seats'
}
Assert-Refused { Get-GalleryStorageDigest '34a' '   ' }
Assert-Refused { Get-GalleryStorageDigest '34a' $null }

$binary = 'program files/qemu-system-x86_64.exe'
$options = @(
    '-name Sky-Gallery-34a', '-no-user-config', '-machine q35', '-accel whpx', '-smp 4', '-m 8192'
    '-qmp pipe:SkyGalleryLab-whpx-3415', '-serial file:../logs/whpx-3415-serial.log'
    '-drive file=gallery-clean-34a.qcow2,if=none,id=system,format=qcow2,discard=unmap,detect-zeroes=unmap'
    '-drive file=gallery-clean-34a.iso,media=cdrom,readonly=on'
    '-device scsi-hd,drive=system,bus=scsi0.0,rotation_rate=1,serial=SGClean34a'
) -join ' '
$line = '"' + $binary + '" ' + $options
Assert-GalleryLaunch $line $binary '34a' 'whpx-3415'
Assert-GalleryLaunch "qemu $options" 'qemu' '34a' 'whpx-3415'
foreach ($old in 'qemu-system', 'Sky-Gallery-34a', 'q35', 'whpx', '8192', '-smp 4', 'SkyGalleryLab-whpx-3415',
                    '3415-serial', '34a.qcow2', '34a.iso', 'readonly=on', 'rotation_rate=1', 'SGClean34a') {
    $changed = $line.Replace($old, 'changed')
    if ($changed -ceq $line) { throw 'Ineffective test' }
    Assert-Refused { Assert-GalleryLaunch $changed $binary '34a' 'whpx-3415' }
}
foreach ($extra in '-m 8192', '-smp 2', '-drive file=other', '-qmp pipe:other', '-name',
                     '--smp 2', '-blockdev other') {
    Assert-Refused { Assert-GalleryLaunch "$line $extra" $binary '34a' 'whpx-3415' }
}
if ((Get-GalleryLoad @(100,200) @(160,300)) -ne 40 -or
    (Get-GalleryLoad @(100,200) @(200,300)) -ne 0 -or
    (Get-GalleryLoad @(100,200) @(100,300)) -ne 100) { throw 'Incorrect load' }
foreach ($next in @(90,300), @(100,200), @(201,300), @(200,100)) {
    Assert-Refused { Get-GalleryLoad @(100,200) $next }
}
Assert-GalleryInterval 15GB 20 'bench-real-34a'
Assert-GalleryInterval 15GB 59.99 'soak-host-34a'
Assert-Refused { Assert-GalleryInterval (15GB-1) 5 'soak-host-34a' }
Assert-Refused { Assert-GalleryInterval 15GB 0 'bench-real-34a' }
Assert-Refused { Assert-GalleryInterval 15GB 20.01 'bench-real-34a' }
Assert-Refused { Assert-GalleryInterval 15GB 60 'soak-host-34a' }
if ($IsWindows) {
    Initialize-GalleryCounters
    $a = [GalleryHostCounters]::Measure()
    Start-Sleep -Milliseconds 500
    $b = [GalleryHostCounters]::Measure()
    $load = Get-GalleryLoad $a $b
    if ($load -lt 0 -or $load -gt 100 -or $b.Count -ne 4 -or $b[2] -le 0 -or $b[3] -lt 0) {
        throw 'Invalid live Windows counters'
    }
    Write-Output "Windows counters read. Load $load%, available $($b[2]) MiB, commit remaining $($b[3]) MiB."
}
Write-Output 'Sampler argument and interval checks passed.'
