<#
.SYNOPSIS
Creates a project-local Python environment on first launch and starts MoboCam.
.PARAMETER Connection
Auto uses native physical-network discovery. USB requires iPhone Personal Hotspot
or Android USB tethering. WiFi excludes USB adapters. No firewall or route changes occur.
#>
[CmdletBinding()]
param([ValidateSet('Auto', 'USB', 'WiFi')][string]$Connection = 'Auto')

$ErrorActionPreference = 'Stop'
$PythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$WirelessMediaTypes = @(1, 9)
$ListenerPorts = @(8080, 8443)
$Existing = @(Get-NetTCPConnection -LocalPort $ListenerPorts -State Listen -ErrorAction SilentlyContinue)
if ($Existing.Count -gt 0) {
    throw 'Port 8080 or 8443 is already in use. Open the existing dashboard or stop that app first.'
}
if (-not (Test-Path -LiteralPath $PythonPath)) {
    $Launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($Launcher) { & $Launcher.Source -3 -m venv (Join-Path $PSScriptRoot '.venv') }
    else {
        $Launcher = Get-Command python -ErrorAction Stop
        & $Launcher.Source -m venv (Join-Path $PSScriptRoot '.venv')
    }
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.11 or newer and try again.' }
}
& $PythonPath -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) { throw 'MoboCam requires Python 3.11 or newer.' }
& $PythonPath -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('mobocam') else 1)"
if ($LASTEXITCODE -ne 0) {
    & $PythonPath -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'Could not update the private Python environment.' }
    & $PythonPath -m pip install $PSScriptRoot
    if ($LASTEXITCODE -ne 0) { throw 'MoboCam installation failed. Check Python version and internet access.' }
}
if ($Connection -eq 'Auto') {
    & $PythonPath -m mobocam --open
    exit $LASTEXITCODE
}
$Adapters = @(Get-NetAdapter | Where-Object Status -eq 'Up')
$Usb = @($Adapters | Where-Object InterfaceDescription -Match 'Apple|iPhone|Android|RNDIS|Remote NDIS|UsbNcm|USB NCM|USB tether')
$Wifi = @($Adapters | Where-Object { [int]$_.NdisPhysicalMedium -in $WirelessMediaTypes })
$Selected = switch ($Connection) { 'USB' { $Usb }; 'WiFi' { $Wifi }; 'Auto' { $Usb; $Wifi } }
$Addresses = @(
    foreach ($Adapter in $Selected) {
        Get-NetIPAddress -InterfaceIndex $Adapter.InterfaceIndex -AddressFamily IPv4 -AddressState Preferred `
            -ErrorAction SilentlyContinue |
            Where-Object { $_.IPAddress -notlike '169.254.*' -and -not $_.SkipAsSource } |
            Select-Object -ExpandProperty IPAddress
    }
) | Select-Object -Unique
if (-not $Addresses) {
    throw 'No selected network has an IPv4 address. Connect Wi-Fi, enable Android USB tethering, or enable iPhone Personal Hotspot.'
}
& $PythonPath -m mobocam --ip @Addresses --open
exit $LASTEXITCODE
