# Cài đặt FreshTrack lần đầu trên một máy Windows mới (sau khi clone từ GitHub).
# Chạy từ thư mục dự án:
#   powershell -ExecutionPolicy Bypass -File scripts\cai-dat-may-moi.ps1
#
# Script chỉ gọi lại các bước có sẵn của dự án, theo thứ tự:
#   1. Kiểm tra Python, Node.js/npm, Mosquitto (tùy chọn).
#   2. scripts\setup.ps1        tạo .venv, cài gói Python và gói frontend.
#   3. scripts\setup-mqtt.ps1   tạo broker MQTT riêng của máy này (mật khẩu ngẫu nhiên), nếu có Mosquitto.
#   4. freshtrack_certs.py      tạo chứng chỉ HTTPS cục bộ riêng của máy này.
#   5. Tạo CSDL mới database\freshtrack.db với dữ liệu demo (5 tài khoản, kho, 18 cửa hàng, 4 xe).
#      Nếu CSDL đã tồn tại thì KHÔNG đụng tới.
# Chạy lại an toàn: bước nào đã xong thì bỏ qua. Không khởi động dịch vụ nào.
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$database = Join-Path $root "database\freshtrack.db"
$mosquitto = "C:\Program Files\mosquitto\mosquitto.exe"

function Write-Step([string]$Text) { Write-Host ""; Write-Host $Text -ForegroundColor Cyan }
function Stop-Install([string]$Text) { Write-Host "[LỖI] $Text" -ForegroundColor Red; exit 1 }

Write-Step "[1/5] Kiểm tra phần mềm cần có"
if (-not (Test-Path -LiteralPath $python)) {
    $version = & python -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $version) {
        Stop-Install "Không chạy được lệnh 'python'. Cài Python 3.13 (python.org), tick 'Add python.exe to PATH', rồi mở PowerShell mới."
    }
    $parts = $version.Trim().Split(".")
    if ([int]$parts[0] -ne 3 -or [int]$parts[1] -lt 11) { Stop-Install "Cần Python 3.11 trở lên (khuyến nghị 3.13), máy đang có $version." }
    if ($version.Trim() -ne "3.13") { Write-Host "  [!] Python ${version}: dự án đã kiểm thử trên 3.13. Nếu cài gói lỗi, hãy dùng Python 3.13." -ForegroundColor Yellow }
    else { Write-Host "  [OK] Python $version" }
} else {
    Write-Host "  [OK] Đã có môi trường .venv"
}
$node = & node -v 2>$null
if ($LASTEXITCODE -ne 0 -or -not $node) { Stop-Install "Không chạy được lệnh 'node'. Cài Node.js 22 LTS (nodejs.org), rồi mở PowerShell mới." }
$nodeParts = $node.Trim().TrimStart("v").Split(".")
$nodeMajor = [int]$nodeParts[0]; $nodeMinor = [int]$nodeParts[1]
if ($nodeMajor -lt 20 -or ($nodeMajor -eq 20 -and $nodeMinor -lt 19) -or ($nodeMajor -eq 22 -and $nodeMinor -lt 12) -or $nodeMajor -eq 21) {
    Stop-Install "Cần Node.js 22.12 trở lên (hoặc 20.19+), máy đang có $node."
}
Write-Host "  [OK] Node.js $node"
$hasMosquitto = Test-Path -LiteralPath $mosquitto
if ($hasMosquitto) {
    Write-Host "  [OK] Mosquitto: $mosquitto"
} else {
    Write-Host "  [!] Chưa cài Mosquitto (tùy chọn). FreshTrack vẫn chạy; dữ liệu nhiệt độ gửi qua HTTPS thay cho MQTT." -ForegroundColor Yellow
}

Write-Step "[2/5] Cài gói Python và frontend (lần đầu mất vài phút)"
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "setup.ps1")
if ($LASTEXITCODE -ne 0) { Stop-Install "Cài gói thất bại (xem thông báo ở trên)." }

Write-Step "[3/5] Cấu hình MQTT broker riêng của máy này"
if (-not $hasMosquitto) {
    Write-Host "  Bỏ qua (chưa có Mosquitto)."
} elseif ($env:LOCALAPPDATA -match '[^\x20-\x7E]') {
    Write-Host "  [!] Bỏ qua: thư mục $env:LOCALAPPDATA có ký tự không phải ASCII, Mosquitto trên Windows không mở được. Dùng HTTPS thay cho MQTT." -ForegroundColor Yellow
} else {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "setup-mqtt.ps1")
    if ($LASTEXITCODE -ne 0) { Stop-Install "Cấu hình MQTT thất bại (xem thông báo ở trên)." }
}

Write-Step "[4/5] Tạo chứng chỉ HTTPS cục bộ"
& $python (Join-Path $PSScriptRoot "freshtrack_certs.py") ensure
if ($LASTEXITCODE -ne 0) { Stop-Install "Không tạo được chứng chỉ HTTPS (xem docs\HUONG-DAN-HTTPS.md)." }

Write-Step "[5/5] Tạo CSDL demo mới"
if (Test-Path -LiteralPath $database) {
    Write-Host "  Đã có $database, giữ nguyên (không ghi đè, không sửa)."
} else {
    $env:PYTHONUTF8 = "1"
    Push-Location -LiteralPath $root
    try {
        & $python -c "import sys; sys.path.insert(0, 'backend'); from app.startup import init_database; init_database()"
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    if ($code -ne 0) { Stop-Install "Không tạo được CSDL (xem thông báo ở trên)." }
    Write-Host "  [OK] Đã tạo $database (5 tài khoản demo, 1 kho, 18 cửa hàng, 4 xe)."
}

Write-Host ""
Write-Host "Cài đặt xong. Bước tiếp theo (xem README.md):" -ForegroundColor Green
Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\start-dev.ps1 -Demo"
Write-Host "  rồi mở https://localhost:5173 , đăng nhập quanly01 / FreshTrack@2026"
