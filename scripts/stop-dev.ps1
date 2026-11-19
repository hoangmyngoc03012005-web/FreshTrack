# Dừng các dịch vụ FreshTrack do start-dev.ps1 khởi động.
#   -IncludeManual : dừng cả tiến trình FreshTrack mở bằng tay trong terminal (nhận diện qua dòng lệnh).
#   -Only backend,frontend,mqtt : chỉ dừng các dịch vụ được nêu.
# Không bao giờ tắt tiến trình không thuộc FreshTrack (ví dụ dịch vụ Windows "mosquitto" ở cổng 1883).
param([switch]$IncludeManual, [string[]]$Only = @("frontend", "backend", "mqtt"))
. "$PSScriptRoot\dev-lib.ps1"

Write-Host "Dừng FreshTrack..."
foreach ($key in @("frontend", "backend", "mqtt")) {
    if ($Only -contains $key) { Stop-FreshTrackService $key -IncludeManual:$IncludeManual }
}
