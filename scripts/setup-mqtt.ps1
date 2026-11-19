# Creates FreshTrack's own local MQTT broker configuration (Eclipse Mosquitto, port 1884).
# Two accounts with random passwords: the device may only publish, the backend may only read.
# Run again with -Force to regenerate passwords.
#
# Mosquitto's Windows tools cannot open files under paths with non-ASCII characters (such as
# this project's folder), so broker files live in %LOCALAPPDATA%\FreshTrack\mqtt. Only the
# credentials read by the Python backend and simulator stay in the project's mqtt\ folder.
param([switch]$Force)

$root = Split-Path -Parent $PSScriptRoot
$projectDir = Join-Path $root "mqtt"
$brokerDir = Join-Path $env:LOCALAPPDATA "FreshTrack\mqtt"
$passwd = "C:\Program Files\mosquitto\mosquitto_passwd.exe"
if (-not (Test-Path -LiteralPath $passwd)) { throw "Mosquitto is not installed (missing $passwd)." }
if ($brokerDir -match '[^\x20-\x7E]') { throw "Broker folder must be ASCII only: $brokerDir" }
if ((Test-Path -LiteralPath (Join-Path $projectDir "credentials.env")) -and -not $Force) {
    Write-Host "MQTT is already configured. Use -Force to regenerate passwords."
    return
}
New-Item -ItemType Directory -Force -Path $projectDir, $brokerDir | Out-Null

function New-Secret { -join ((1..24) | ForEach-Object { "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"[(Get-Random -Maximum 57)] }) }
$backendPassword = New-Secret
$devicePassword = New-Secret

$utf8 = New-Object System.Text.UTF8Encoding($false)
[IO.File]::WriteAllText((Join-Path $brokerDir "mosquitto.conf"), @"
listener 1884 127.0.0.1
allow_anonymous false
password_file $brokerDir\passwords
acl_file $brokerDir\acl
persistence true
persistence_location $brokerDir\
autosave_interval 60
persistent_client_expiration 1d
max_queued_messages 2000
log_dest stdout
log_type error
log_type warning
log_type notice
log_type subscribe
"@, $utf8)
[IO.File]::WriteAllText((Join-Path $brokerDir "acl"), @"
user freshtrack-device
topic write freshtrack/temperature/#
topic write freshtrack-demo/temperature/#

user freshtrack-backend
topic read freshtrack/temperature/#
topic read freshtrack-demo/temperature/#
"@, $utf8)

$passwords = Join-Path $brokerDir "passwords"
Remove-Item -LiteralPath $passwords -ErrorAction SilentlyContinue
& $passwd -c -b $passwords freshtrack-backend $backendPassword
if ($LASTEXITCODE -ne 0) { throw "mosquitto_passwd failed" }
& $passwd -b $passwords freshtrack-device $devicePassword
if ($LASTEXITCODE -ne 0) { throw "mosquitto_passwd failed" }

[IO.File]::WriteAllText((Join-Path $projectDir "credentials.env"), @"
FRESHTRACK_MQTT_ENABLED=true
FRESHTRACK_MQTT_HOST=127.0.0.1
FRESHTRACK_MQTT_PORT=1884
FRESHTRACK_MQTT_USERNAME=freshtrack-backend
FRESHTRACK_MQTT_PASSWORD=$backendPassword
DEVICE_MQTT_USERNAME=freshtrack-device
DEVICE_MQTT_PASSWORD=$devicePassword
"@, $utf8)
Write-Host "MQTT configured: broker files in $brokerDir, credentials in mqtt\credentials.env."
