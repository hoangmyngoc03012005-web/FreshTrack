# Chạy bộ mô phỏng cảm biến CHỈ KHI backend đang dùng CSDL demo (khởi động bằng: scripts\start-dev.ps1 -Demo).
# Mọi tham số được chuyển nguyên cho simulator\sensor_sim.py, ví dụ:
#   scripts\demo-simulator.ps1 --interval 5 --profile XE02=warming --profile XE04=critical
# Từ chối chạy nếu không xác nhận được backend đang chạy đúng là tiến trình demo đã ghi nhận.
. "$PSScriptRoot\dev-lib.ps1"
$simArgs = @($args)

function Stop-Refused([string]$Reason) {
    Write-Fail "Từ chối chạy bộ mô phỏng: $Reason"
    Write-Fail "       Khởi động chế độ demo: scripts\stop-dev.ps1 -Only backend; scripts\start-dev.ps1 -Demo"
    exit 1
}

$session = Get-CurrentSession
if (-not $session) { Stop-Refused "không xác định được backend đang chạy (cần backend do start-dev.ps1 khởi động)." }
if (-not $session.demo) { Stop-Refused "backend đang dùng CSDL THẬT $($session.database)." }
& $Python (Join-Path $PSScriptRoot "demo_db.py") is-demo $session.database
if ($LASTEXITCODE -ne 0) { Stop-Refused "đường dẫn CSDL $($session.database) không phải CSDL demo." }
if ((Invoke-Probe "$($session.protocol)://127.0.0.1:8000/api/health") -ne 0) { Stop-Refused "backend không phản hồi qua $($session.protocol.ToUpper())." }

Write-Ok "Backend đang dùng CSDL demo: $($session.database)"
if ($session.protocol -eq "https") {
    # Chế độ gửi qua HTTP(S): tin CA cục bộ, không tắt kiểm tra chứng chỉ.
    $env:SSL_CERT_FILE = $CaFile
}
if (($simArgs -contains "http") -and -not ($simArgs -contains "--api")) {
    $simArgs += @("--api", "$($session.protocol)://127.0.0.1:8000")
}
$env:PYTHONIOENCODING = "utf-8"
& $Python (Join-Path $Root "simulator\sensor_sim.py") @simArgs
exit $LASTEXITCODE
