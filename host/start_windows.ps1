param(
    [string]$DriverRoot = "$PSScriptRoot\..\..\t40-radar-windows",
    [string]$TapGuid,
    [string]$Channel = "PCAN_USBBUS1",
    [switch]$Active,
    [switch]$ExistingTransport,
    [switch]$Check
)
$ErrorActionPreference = "Stop"

$native = Join-Path $DriverRoot "native_windows"
$python = (Get-Command python.exe).Source
$mode = "winusb"
$opts = @("-u",('"' + "$PSScriptRoot\winusb_transport.py" + '"'),"--boot","--services","--ap","--serve")
if ($TapGuid) {
    $guid = ([guid]$TapGuid).ToString("B")
    $mode = "tap"
    $opts += @("--tap-guid",$guid,"--tap-ip","192.168.8.1","--tap-direct")
}
if (!$ExistingTransport) {
    if (!(Test-Path "$native\probe_winusb.py")) { throw "Missing native_windows. See docs/WINDOWS.md" }
    & $python -c "import usb1"
    if ($LASTEXITCODE) { throw "Missing libusb1" }
}
& $python -c "import can, numpy, PySide6, pyqtgraph"
if ($LASTEXITCODE) { throw "Install host/requirements-win.txt" }
if ($Active -or $Check) {
    & $python -c "import os,sys; sys.exit(0 if os.path.isfile(os.path.join(os.environ['SystemRoot'],'System32','PCANBasic.dll')) else 1)"
    if ($LASTEXITCODE) {
        if ($Active) { throw "Install x64 PEAK PCAN-Basic in System32" }
        Write-Warning "PCAN-Basic missing. Active mode unavailable."
    }
}
if ($Check) {
    $devices = @(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match 'VID_0CF3&PID_1022|VID_0C72' })
    if (!$devices.Count) { Write-Warning "No AR1021x or PEAK device detected" }
    $devices | Format-Table Status,FriendlyName
    if (!$ExistingTransport) {
        Push-Location $native
        try {
            & $python "$PSScriptRoot\winusb_transport.py" --help
            if ($LASTEXITCODE) { throw "WinUSB transport import failed" }
            & $python -c "from ath6kl_win.firmware import load_verified; from pathlib import Path; load_verified(Path('firmware'))"
            if ($LASTEXITCODE) { throw "Firmware verification failed" }
        } finally { Pop-Location }
    }
    return
}
$transport = $null
try {
    if (!$ExistingTransport) {
        if (Get-NetUDPEndpoint -LocalAddress 127.0.0.2 -LocalPort 40204 -ErrorAction SilentlyContinue) {
            throw "Transport already present. Use -ExistingTransport."
        }
        $transport = Start-Process -FilePath $python -WorkingDirectory $native -ArgumentList $opts -WindowStyle Hidden -PassThru -RedirectStandardOutput "$env:TEMP\t40-usb.log" -RedirectStandardError "$env:TEMP\t40-usb.err"
        $ready = $false
        $runtime = if ($env:RADAR_RUNTIME_DIR) { $env:RADAR_RUNTIME_DIR } else { Join-Path $native "runtime" }
        for ($i = 0; $i -lt 90; $i++) {
            Start-Sleep -Milliseconds 500
            if ($transport.HasExited) { break }
            try { $state = Get-Content (Join-Path $runtime "status.json") -Raw | ConvertFrom-Json } catch { continue }
            if ($state.pid -eq $transport.Id -and $state.state -eq "running") { $ready = $true; break }
        }
        if (!$ready) { throw "WinUSB not ready. Check TEMP\t40-usb.err" }
        if ($transport.HasExited) { throw "Transport exited. See TEMP\t40-usb.err" }
    }
    $viewer = @("$PSScriptRoot\t40_cloud_view.py","--src",$mode,"--pcan",$Channel)
    if ($Active) { $viewer += "--active" }
    & $python @viewer
    if ($LASTEXITCODE) { throw "Viewer exited with $LASTEXITCODE" }
} finally {
    if ($transport -and !$transport.HasExited) {
        if ($ready) { $marker = New-Item -Path (Join-Path $runtime "stop") -ItemType File }
        if (!$transport.WaitForExit(3000)) { Stop-Process -InputObject $transport }
        if ($marker -and (Test-Path -LiteralPath $marker.FullName)) { Remove-Item -LiteralPath $marker.FullName }
    }
}
