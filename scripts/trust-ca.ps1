# Cài hoặc gỡ CA cục bộ của FreshTrack trong kho chứng chỉ Windows của NGƯỜI DÙNG HIỆN TẠI.
# Chỉ chạy khi chính bạn muốn trình duyệt tin chứng chỉ HTTPS cục bộ. Không cần quyền quản trị.
#   scripts\trust-ca.ps1            xem trạng thái (không thay đổi gì)
#   scripts\trust-ca.ps1 -Install   cài CA (hỏi xác nhận; Windows cũng hiện hộp thoại cảnh báo)
#   scripts\trust-ca.ps1 -Remove    gỡ CA đã cài
# start-dev.ps1 KHÔNG bao giờ tự gọi script này.
param([switch]$Install, [switch]$Remove)
. "$PSScriptRoot\dev-lib.ps1"

if (-not (Test-Path -LiteralPath $CaFile)) {
    Write-Fail "Chưa có CA cục bộ ($CaFile). Chạy scripts\start-dev.ps1 một lần để tạo chứng chỉ."
    exit 1
}
$ca = New-Object Security.Cryptography.X509Certificates.X509Certificate2($CaFile)
$installed = @(Get-ChildItem Cert:\CurrentUser\Root | Where-Object { $_.Thumbprint -eq $ca.Thumbprint })
Write-Host "CA cục bộ: $($ca.Subject)"
Write-Host "  Vân tay SHA-1: $($ca.Thumbprint)   Hết hạn: $($ca.NotAfter.ToString('dd/MM/yyyy'))"
Write-Host ("  Trạng thái: {0}" -f $(if ($installed.Count) { "ĐÃ được tin (Current User\Root)" } else { "chưa được tin" }))

if ($Install) {
    if ($installed.Count) { Write-Ok "CA đã được cài, không làm gì thêm."; exit 0 }
    Write-Warn "Cài CA này cho phép trình duyệt tin MỌI chứng chỉ do CA cục bộ ký, chỉ trong tài khoản Windows này."
    Write-Warn "Khóa riêng của CA nằm ở $CertDir, chỉ tài khoản của bạn đọc được."
    $answer = Read-Host "Gõ CO để cài CA vào kho chứng chỉ của người dùng hiện tại"
    if ($answer -ne "CO") { Write-Info "Đã hủy, không thay đổi gì."; exit 0 }
    & certutil.exe -user -addstore Root $CaFile
    if ($LASTEXITCODE -eq 0) { Write-Ok "Đã cài CA. Mở lại trình duyệt để áp dụng. Gỡ bằng: scripts\trust-ca.ps1 -Remove" } else { Write-Fail "certutil báo lỗi (mã $LASTEXITCODE)." }
    exit $LASTEXITCODE
}
if ($Remove) {
    if (-not $installed.Count) { Write-Ok "CA chưa được cài, không có gì để gỡ."; exit 0 }
    & certutil.exe -user -delstore Root $ca.Thumbprint
    if ($LASTEXITCODE -eq 0) { Write-Ok "Đã gỡ CA khỏi kho chứng chỉ của người dùng hiện tại." } else { Write-Fail "certutil báo lỗi (mã $LASTEXITCODE)." }
    exit $LASTEXITCODE
}
Write-Host "Không thay đổi gì. Thêm -Install để cài hoặc -Remove để gỡ."
