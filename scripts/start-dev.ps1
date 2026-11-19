# Khởi động FreshTrack chạy nền bằng một lệnh: MQTT broker (1884, nếu đã cấu hình), backend (8000), frontend (5173).
#   (mặc định)  HTTPS với chứng chỉ cục bộ (NFR03, TC37), CSDL thật database\freshtrack.db.
#   -Http       Chế độ phát triển HTTP: KHÔNG đáp ứng NFR03/TC37. Chỉ dùng khi cần gỡ lỗi.
#   -Demo       Dùng CSDL demo riêng (bản sao của CSDL thật) để chạy bộ mô phỏng khi trình diễn.
#   -ResetDemo  Cùng -Demo: tạo lại CSDL demo từ CSDL thật trước khi khởi động.
# Chạy lại an toàn: dịch vụ đang chạy đúng chế độ thì giữ nguyên; khác chế độ thì báo lỗi, không tự dừng.
# Lỗi chứng chỉ HTTPS thì dừng lại, không bao giờ tự chuyển sang HTTP.
param([switch]$Http, [switch]$Demo, [switch]$ResetDemo)
. "$PSScriptRoot\dev-lib.ps1"

if ($ResetDemo -and -not $Demo) {
    Write-Fail "-ResetDemo chỉ dùng cùng -Demo."
    exit 1
}
$scheme = $(if ($Http) { "http" } else { "https" })
Write-Host ("Khởi động FreshTrack ({0}, {1})..." -f $scheme.ToUpper(), $(if ($Demo) { "CSDL demo" } else { "CSDL thật" }))
if ($Http) {
    Write-Warn "Chế độ HTTP chỉ dành cho phát triển và KHÔNG đáp ứng NFR03 / TC37 (100% kết nối dùng HTTPS)."
} else {
    & $Python (Join-Path $PSScriptRoot "freshtrack_certs.py") ensure | ForEach-Object { Write-Info $_ }
    if ($LASTEXITCODE -ne 0) {
        Write-Fail "Chứng chỉ HTTPS chưa hợp lệ (xem các dòng trên). Không khởi động, không chuyển sang HTTP."
        Write-Fail "       Hướng dẫn: docs\HUONG-DAN-HTTPS.md"
        exit 1
    }
}

$demoDb = $null
if ($Demo) {
    $session = Get-CurrentSession
    if ($ResetDemo -and $session -and $session.demo) {
        Write-Fail "Backend demo đang chạy và đang mở CSDL demo. Chạy scripts\stop-dev.ps1 -Only backend trước khi -ResetDemo."
        exit 1
    }
    $prepareArgs = @((Join-Path $PSScriptRoot "demo_db.py"), "prepare")
    if ($ResetDemo) { $prepareArgs += "--reset" }
    $output = & $Python @prepareArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Fail "Không chuẩn bị được CSDL demo: $output"
        exit 1
    }
    Write-Info $output
    $demoDb = (& $Python (Join-Path $PSScriptRoot "demo_db.py") path | Select-Object -First 1).Trim()
}
Set-FreshTrackMode -Https (-not $Http) -DemoDb $demoDb

$script:ManualServices = @()
$ok = $true
if (Test-Path -LiteralPath (Join-Path $BrokerDir "mosquitto.conf")) {
    $ok = (Start-FreshTrackService "mqtt") -and $ok
} else {
    Write-Warn "MQTT chưa được cấu hình (chạy scripts\setup-mqtt.ps1). Backend vẫn nhận dữ liệu qua HTTP(S)."
}
$backendOk = Start-FreshTrackService "backend"
$ok = $backendOk -and $ok
if ($backendOk -and -not (Get-CurrentSession)) { Write-Session }
if ($ok) { $ok = (Start-FreshTrackService "frontend") -and $ok }

Write-Host ""
if ($ok) {
    $session = Get-CurrentSession
    Write-Host "FreshTrack đã sẵn sàng: mở $($scheme)://localhost:5173" -ForegroundColor Green
    if ($session) {
        $label = $(if ($session.demo) { "CSDL DEMO" } else { "CSDL thật" })
        Write-Host "  $label đang dùng: $($session.database)"
    }
    if ($Http) { Write-Host "  Lưu ý: đang chạy HTTP (không đạt TC37)." -ForegroundColor Yellow }
    if ($script:ManualServices.Count -gt 0) {
        Write-Host ("Lưu ý: {0} đang chạy trong terminal mở bằng tay, sẽ dừng nếu đóng terminal đó." -f ($script:ManualServices -join ", ")) -ForegroundColor Yellow
    } else {
        Write-Host "Các dịch vụ chạy nền, có thể đóng cửa sổ này."
    }
    Write-Host "Xem trạng thái: scripts\status-dev.ps1   Dừng: scripts\stop-dev.ps1"
    if ($Demo) {
        Write-Host "Chạy bộ mô phỏng trên CSDL demo: scripts\demo-simulator.ps1 --interval 5 --profile XE04=critical"
    } else {
        Write-Host "Bộ mô phỏng ghi vào CSDL đang dùng. Để trình diễn mà không ghi vào CSDL thật: scripts\start-dev.ps1 -Demo" -ForegroundColor Yellow
    }
} else {
    Write-Host "Có dịch vụ chưa khởi động được, xem thông báo [LỖI] ở trên." -ForegroundColor Red
    exit 1
}
