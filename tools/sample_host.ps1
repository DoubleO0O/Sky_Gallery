#requires -Version 7.2
# Dot-source in a dedicated PowerShell session. Importing this file starts nothing.
# The sampler observes an existing QEMU process. It never controls the guest.

function Assert-GalleryRun {
    param([string]$Seat, [string]$Tag, [string]$Run, [string]$StopToken)
    if ($Seat -cnotmatch '\A[1-9][0-9]{0,5}[a-z]\z' -or
        $Tag -cnotmatch ("\Awhpx-" + $Seat.Substring(0, $Seat.Length-1) + "[0-9]{2}\z") -or
        $Run -cnotmatch ("\A(?:probe|bench-real|soak-host)-" + $Seat + "(?:-[a-z0-9][a-z0-9-]{0,39})?\z") -or
        $StopToken -cnotmatch '\A[0-9a-f]{32}\z') {
        throw 'Unexpected measurement seat, launch tag, run or stop marker'
    }
}

function Assert-GalleryLaunch {
    param([string]$CommandLine, [string]$Qemu, [string]$Seat, [string]$Tag)
    # The launcher quotes the executable as needed and uses space-free option values.
    if ($CommandLine -notmatch '\A(?:"(?<exe>[^"]+)"|(?<exe>\S+))\s+(?<args>[^"\r\n]+)\z' -or
        $Matches.exe -ine $Qemu) { throw 'Unexpected QEMU executable or argument quoting' }
    $argv = $Matches.args.Trim() -split '\s+'
    if ($argv -cnotcontains '-no-user-config' -or ($argv -cmatch '^--|^-blockdev$')) {
        throw 'Expected the dedicated launch options'
    }
    function Get-GalleryOptions([string]$Name) {
        for ($i = 0; $i -lt $argv.Length; $i++) {
            if ($argv[$i] -ceq $Name) {
                if ($i+1 -ge $argv.Length) { throw "Missing value for $Name" }
                $argv[$i+1]
            }
        }
    }
    $expected = @{
        '-name' = "Sky-Gallery-$Seat"
        '-accel' = 'whpx'
        '-machine' = 'q35'
        '-smp' = '4'
        '-m' = '8192'
        '-qmp' = "pipe:SkyGalleryLab-$Tag"
        '-serial' = "file:../logs/$Tag-serial.log"
    }
    foreach ($name in $expected.Keys) {
        $found = @(Get-GalleryOptions $name)
        if ($found.Count -ne 1 -or $found[0] -cne $expected[$name]) {
            throw "Incorrect or duplicate launch option $name"
        }
    }
    $drives = @(Get-GalleryOptions '-drive')
    $devices = @(Get-GalleryOptions '-device')
    if ($drives.Count -ne 2 -or
        $drives -cnotcontains "file=gallery-clean-$Seat.qcow2,if=none,id=system,format=qcow2,discard=unmap,detect-zeroes=unmap" -or
        $drives -cnotcontains "file=gallery-clean-$Seat.iso,media=cdrom,readonly=on" -or
        $devices -cnotcontains "scsi-hd,drive=system,bus=scsi0.0,rotation_rate=1,serial=SGClean$Seat") {
        throw 'Expected the named guest image and read-only seed'
    }
}

function Get-GalleryPlainItem([string]$Path, [bool]$Directory = $false) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
    if ($item.FullName -ine $Path -or $item.PSIsContainer -ne $Directory -or
        ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Expected a plain lab path' }
    return $item
}

function Get-GalleryStorageDigest([string]$Seat, [string]$UniqueId) {
    if ([string]::IsNullOrWhiteSpace($UniqueId)) { throw 'Missing physical storage identity' }
    # A moved VM keeps the same virtual disk name. Keep the hardware identifier
    # out of the record and scope the comparison to this measurement seat.
    $inputBytes = [Text.Encoding]::UTF8.GetBytes("sky-gallery/storage/v1`0$Seat`0$UniqueId")
    return [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($inputBytes)).ToLowerInvariant()
}

function Get-GalleryLoad([long[]]$Before, [long[]]$After) {
    $total = $After[1]-$Before[1]
    $idle = $After[0]-$Before[0]
    if ($total -le 0 -or $idle -lt 0 -or $idle -gt $total) { throw 'Invalid CPU counter deltas' }
    return [int][math]::Round(100.0*($total-$idle)/$total)
}

function Assert-GalleryInterval([long]$Space, [double]$Gap, [string]$Run) {
    if ($Space -lt 15GB) { throw 'Measured free space below 15 GiB. Run disqualified.' }
    if ($Gap -le 0 -or $Gap -ge 60 -or (!$Run.StartsWith('soak-host-') -and $Gap -gt 20)) {
        throw 'Host sample gap exceeds the review limit'
    }
}

function Initialize-GalleryCounters {
    if (!$IsWindows) { throw 'The WHPX sampler requires Windows' }
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class GalleryHostCounters {
  [StructLayout(LayoutKind.Sequential)]
  private struct Performance {
    public uint cb;
    public UIntPtr CommitTotal, CommitLimit, CommitPeak, PhysicalTotal, PhysicalAvailable;
    public UIntPtr SystemCache, KernelTotal, KernelPaged, KernelNonpaged, PageSize;
    public uint HandleCount, ProcessCount, ThreadCount;
  }
  [DllImport("kernel32.dll", SetLastError=true)]
  private static extern bool GetSystemTimes(out long idle, out long kernel, out long user);
  [DllImport("psapi.dll", SetLastError=true)]
  private static extern bool GetPerformanceInfo(out Performance perf, uint size);
  public static long[] Measure() {
    long idle,kernel,user;
    Performance p;
    if (Environment.ProcessorCount>64 || !GetSystemTimes(out idle, out kernel, out user) ||
        !GetPerformanceInfo(out p,(uint)Marshal.SizeOf<Performance>()))
        throw new InvalidOperationException("Windows performance counters unavailable");
    checked {
      long page=(long)p.PageSize.ToUInt64();
      long available=(long)p.PhysicalAvailable.ToUInt64();
      long committed=(long)p.CommitTotal.ToUInt64();
      long budget=(long)p.CommitLimit.ToUInt64();
      if(page<=0 || available<0 || (ulong)available>p.PhysicalTotal.ToUInt64() || committed>budget ||
         budget<1 || idle<0 || kernel<idle || user<0) throw new InvalidOperationException("Invalid OS counters");
      return new long[] {idle, kernel+user, available*page/1048576L,(budget-committed)*page/1048576L};
    }
  }
}
'@
}

function Start-GalleryHostSampling {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$Lab,
        [Parameter(Mandatory)][string]$Qemu,
        [Parameter(Mandatory)][string]$Seat,
        [Parameter(Mandatory)][string]$Tag,
        [Parameter(Mandatory)][ValidateRange(1,2147483647)][int]$VmPid,
        [Parameter(Mandatory)][ValidateRange(1,[long]::MaxValue)][long]$StartedFileTime,
        [Parameter(Mandatory)][string]$Run,
        [Parameter(Mandatory)][string]$StopToken
    )
    Set-StrictMode -Version Latest
    $ErrorActionPreference = 'Stop'
    Assert-GalleryRun $Seat $Tag $Run $StopToken
    if (!$IsWindows -or $Lab -notmatch '\A[A-Za-z]:\\' -or $Qemu -notmatch '\A[A-Za-z]:\\' -or
        [IO.Path]::GetFileName($Qemu) -ine 'qemu-system-x86_64.exe') { throw 'Expected local Windows paths' }
    foreach ($path in $Lab, $Qemu) {
        $dir = [IO.Path]::GetDirectoryName($path)
        while ($dir) {
            [void](Get-GalleryPlainItem $dir $true)
            $dir = [IO.Path]::GetDirectoryName($dir)
        }
    }
    $probe = $Run.StartsWith('probe-')
    $parent = if ($probe) { "$Lab\tmp" } else { "$Lab\evidence" }
    $folder = "$parent\$Run"
    $signal = "$folder\.stop-$StopToken"
    $pidFile = "$Lab\vm\$Tag.pid"
    $reserve = [IO.DriveInfo]::new('E')
    $invariant = [Globalization.CultureInfo]::InvariantCulture

    function Get-GalleryVm {
        $record = Get-GalleryPlainItem $pidFile
        if ($record.Length -gt 32 -or [IO.File]::ReadAllText($pidFile).Trim() -cne [string]$VmPid -or
            $record.LastWriteTimeUtc.ToFileTimeUtc() -ne $pidStamp) { throw 'Launch record changed' }
        $process = [Diagnostics.Process]::GetProcessById($VmPid)
        try {
            if ($process.HasExited -or $process.StartTime.ToFileTimeUtc() -ne $StartedFileTime -or
                $process.MainModule.FileName -ine $Qemu) { throw 'Original QEMU exited or changed' }
            return $process
        } catch { $process.Dispose(); throw }
    }
    function Format-GalleryUtc([DateTime]$When) {
        return $When.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.ffffffZ', $invariant)
    }

    foreach ($dir in $Lab, "$Lab\vm", "$Lab\logs", $parent) {
        [void](Get-GalleryPlainItem $dir $true)
    }
    foreach ($file in $Qemu, "$Lab\vm\gallery-clean-$Seat.qcow2", "$Lab\vm\gallery-clean-$Seat.iso",
                      "$Lab\logs\$Tag-serial.log", "$Lab\logs\$Tag-error.log", "$Lab\logs\$Tag-out.log") {
        [void](Get-GalleryPlainItem $file)
    }
    if (Test-Path -LiteralPath $folder) { throw 'Use a new private evidence group' }
    if ($reserve.AvailableFreeSpace -lt 15GB) { throw 'Development disk has less than 15 GiB free' }
    $pidStamp = (Get-GalleryPlainItem $pidFile).LastWriteTimeUtc.ToFileTimeUtc()
    if ($pidStamp -lt $StartedFileTime -or $pidStamp -gt $StartedFileTime+300000000L) {
        throw 'PID file is not from this launch'
    }
    $vm = Get-GalleryVm
    try {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$VmPid" -OperationTimeoutSec 20
        if ($proc.ExecutablePath -ine $Qemu -or
            [math]::Abs($proc.CreationDate.ToFileTimeUtc()-$StartedFileTime) -gt 10) {
            throw 'Independent process identity mismatch'
        }
        Assert-GalleryLaunch $proc.CommandLine.Trim() $Qemu $Seat $Tag
        $disk = Get-Partition -DriveLetter $Lab[0] | Get-Disk
        $actual = @(Get-PhysicalDisk | Where-Object { $_.UniqueId -eq $disk.UniqueId })
        if (!$disk.UniqueId -or $actual.Count -ne 1 -or $disk.BusType -ne 'NVMe' -or
            $actual[0].BusType -ne 'NVMe' -or $actual[0].MediaType -ne 'SSD') {
            throw 'Expected physical NVMe SSD for the guest'
        }
        Initialize-GalleryCounters
        if ($vm.HasExited) { throw 'Launch ended during preflight' }
        [void](New-Item -Path $folder -ItemType Directory)
        [void](Get-GalleryPlainItem $folder $true)
        $config = [ordered]@{
            counters = 'GetSystemTimes interval, GetPerformanceInfo MiB'
            pid = $VmPid; tag = $Tag; cpu = 4; memory = 8192
            disk = [string]$actual[0].MediaType; bus = [string]$disk.BusType; hypervisor = 'WHPX'
            storage = Get-GalleryStorageDigest $Seat $disk.UniqueId
            utc = Format-GalleryUtc ([DateTime]::UtcNow); seat = $Seat; probe = $probe
            startedUtc = Format-GalleryUtc $vm.StartTime; startedFileTime = [string]$StartedFileTime
        }
        $metadata = [IO.File]::Open("$folder\host.json", 'CreateNew', 'Write', 'Read')
        try {
            $bytes = [Text.Encoding]::UTF8.GetBytes(($config | ConvertTo-Json) + [Environment]::NewLine)
            $metadata.Write($bytes, 0, $bytes.Length)
        } finally { $metadata.Dispose() }
        $stream = [IO.File]::Open("$folder\host.csv", 'CreateNew', 'Write', 'Read')
        try {
            $writer = [IO.StreamWriter]::new($stream, [Text.UTF8Encoding]::new($false))
            $writer.AutoFlush = $true
            $writer.WriteLine('"UTC","Load","FreeMB","FreeCommitMB","VMBytes","CPUSeconds","SpaceE"')
            $clock = [Diagnostics.Stopwatch]::StartNew()
            $prior = [GalleryHostCounters]::Measure()
            $due = 1500L
            $count = 0
            $priorCpu = -1.0
            $priorTime = [datetime]::MinValue
            while (![IO.File]::Exists($signal)) {
                if ($vm.HasExited) { throw 'Original QEMU exited' }
                if ($probe -and $clock.Elapsed.TotalSeconds -ge 90) { throw 'Short probe expired' }
                $remaining = $due - $clock.ElapsedMilliseconds
                if ($remaining -gt 0) {
                    Start-Sleep -Milliseconds ([int][math]::Min(500L, $remaining))
                    continue
                }
                $now = [GalleryHostCounters]::Measure()
                $load = Get-GalleryLoad $prior $now
                $prior = $now
                $sample = Get-GalleryVm
                try {
                    $workingSet = $sample.WorkingSet64
                    $seconds = $sample.TotalProcessorTime.TotalSeconds
                    $space = $reserve.AvailableFreeSpace
                    $utc = [DateTime]::UtcNow
                    if ($workingSet -le 0 -or $seconds -lt $priorCpu -or $utc -le $priorTime -or
                        $sample.HasExited -or $vm.HasExited) { throw 'Process or clock changed during sampling' }
                } finally { $sample.Dispose() }
                $values = @((Format-GalleryUtc $utc), $load, $now[2], $now[3],
                            $workingSet, $seconds.ToString('0.#######', $invariant), $space)
                $writer.WriteLine('"' + ($values -join '","') + '"')
                $count++
                # Keep a disqualifying row. Do not announce readiness before its checks.
                $gap = if ($count -eq 1) { $clock.Elapsed.TotalSeconds } else { ($utc-$priorTime).TotalSeconds }
                Assert-GalleryInterval $space $gap $Run
                if ($count -eq 2) { Write-Output "READY $Run $VmPid" }
                $priorCpu = $seconds
                $priorTime = $utc
                # Never backfill a gap with manufactured timestamps.
                do { $due += 5000L } while ($due -le $clock.ElapsedMilliseconds)
            }
            [void](Get-GalleryPlainItem $folder $true)
            if ($vm.HasExited -or $count -lt 2 -or (Get-GalleryPlainItem $signal).Length -ne 0) {
                throw 'Unexpected end of sampling or invalid stop marker'
            }
            Write-Output "STOPPED $Run samples=$count"
        } finally { $stream.Dispose() }
    } finally { $vm.Dispose() }
}
