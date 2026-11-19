# Khởi động riêng MQTT broker của FreshTrack (127.0.0.1:1884, chỉ trên máy này) ở chế độ chạy nền.
. "$PSScriptRoot\dev-lib.ps1"

if (-not (Test-Path -LiteralPath (Join-Path $BrokerDir "mosquitto.conf"))) {
    Write-Fail "Chưa có cấu hình broker. Chạy scripts\setup-mqtt.ps1 trước."
    exit 1
}
if (-not (Start-FreshTrackService "mqtt")) { exit 1 }
