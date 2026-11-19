# Trạng thái các dịch vụ FreshTrack. -Tail N: in thêm N dòng cuối log của mỗi dịch vụ.
param([int]$Tail = 0)
. "$PSScriptRoot\dev-lib.ps1"

Write-Host "Trạng thái FreshTrack:"
foreach ($key in $FreshTrackServices.Keys) {
    $svc = $FreshTrackServices[$key]
    $managed = Get-ManagedPid $key
    $listener = Get-ListenerPid $svc.Port
    if ($listener -and $managed -and (Test-IsDescendant $listener $managed)) {
        $mode = "chạy nền (script)"
    } elseif ($listener -and (Test-IsFreshTrackProcess $key $listener)) {
        $mode = "chạy bằng tay trong terminal"
    } elseif ($listener) {
        $mode = "CỔNG BỊ TIẾN TRÌNH KHÁC DÙNG ($((Get-ProcInfo $listener).Name))"
    } elseif ($managed) {
        $mode = "đang khởi động hoặc lỗi (xem log)"
    } else {
        $mode = "đã dừng"
    }
    if ($listener -and $key -ne "mqtt" -and $mode -notmatch "KHÁC") {
        $protocol = Get-ServiceProtocol $key
        $mode += $(switch ($protocol) {
            "https" { ", HTTPS, phản hồi tốt" }
            "http" { ", HTTP (chế độ phát triển, KHÔNG đạt TC37), phản hồi tốt" }
            "https-chứng-chỉ-lỗi" { ", HTTPS nhưng CHỨNG CHỈ KHÔNG HỢP LỆ" }
            default { ", KHÔNG phản hồi" }
        })
    }
    $line = "  {0,-16} cổng {1,-5} {2}" -f $svc.Label, $svc.Port, $mode
    if ($listener -and $mode -notmatch "KHÔNG|KHÁC") { Write-Host $line -ForegroundColor Green } elseif ($listener -or $managed) { Write-Host $line -ForegroundColor Yellow } else { Write-Host $line }
    if ($Tail -gt 0) { Show-LogTail $key $Tail }
}

$session = Get-CurrentSession
if ($session) {
    if ($session.demo) {
        Write-Host "  CSDL đang dùng: DEMO $($session.database)" -ForegroundColor Yellow
    } else {
        Write-Host "  CSDL đang dùng: thật $($session.database)"
    }
} elseif (Get-ListenerPid 8000) {
    Write-Host "  CSDL đang dùng: không xác định (backend chưa ghi thông tin phiên: khởi động bằng tay hoặc bằng script phiên bản trước Bước 10)" -ForegroundColor Yellow
}

$certOutput = & $Python (Join-Path $PSScriptRoot "freshtrack_certs.py") check
Write-Host "  $($certOutput -join ' | ')"
if (Test-Path -LiteralPath $CaFile) {
    $thumb = (New-Object Security.Cryptography.X509Certificates.X509Certificate2($CaFile)).Thumbprint
    $trusted = Get-ChildItem Cert:\CurrentUser\Root -ErrorAction SilentlyContinue | Where-Object { $_.Thumbprint -eq $thumb }
    if ($trusted) {
        Write-Host "  CA cục bộ: đã được tin trong Windows (người dùng hiện tại)."
    } else {
        Write-Host "  CA cục bộ: CHƯA được tin trong Windows. Trình duyệt sẽ cảnh báo chứng chỉ (xem docs\HUONG-DAN-HTTPS.md)." -ForegroundColor Yellow
    }
}

$sims = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'sensor_sim\.py' -and $_.ParentProcessId -notin (Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'sensor_sim\.py' }).ProcessId })
if ($sims.Count -gt 0) {
    Write-Host ("  Bộ mô phỏng đang chạy: {0} (PID {1})" -f $sims.Count, (($sims | ForEach-Object { $_.ProcessId }) -join ", ")) -ForegroundColor Yellow
} else {
    Write-Host "  Bộ mô phỏng: không chạy"
}
