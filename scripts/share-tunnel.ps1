# Chia sẻ FreshTrack DEMO ra Internet bằng Cloudflare Quick Tunnel (miễn phí, link tạm https://<ngẫu-nhiên>.trycloudflare.com).
#   scripts\share-tunnel.ps1           bật: build frontend, chạy bản build (vite preview, 127.0.0.1:4173) và tunnel tới đó
#   scripts\share-tunnel.ps1 -Status   xem link và trạng thái
#   scripts\share-tunnel.ps1 -Stop     tắt tunnel và bản build (không đụng backend, MQTT, frontend 5173)
#
# Chỉ MỘT đầu vào được public: bản build frontend. Lời gọi /api đi qua proxy có sẵn của Vite tới backend 127.0.0.1:8000
# (HTTPS, xác minh bằng CA cục bộ). Backend 8000, MQTT 1884 và CSDL KHÔNG được public.
# Từ chối bật nếu không xác minh được backend đang chạy HTTPS với CSDL DEMO (khởi động bằng scripts\start-dev.ps1 -Demo).
# Tunnel không tự theo dõi backend về sau: hãy -Stop trước khi dừng hoặc đổi chế độ backend.
param([switch]$Stop, [switch]$Status)
. "$PSScriptRoot\dev-lib.ps1"

$Cloudflared = @("C:\Program Files (x86)\cloudflared\cloudflared.exe", "C:\Program Files\cloudflared\cloudflared.exe") |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
$PreviewPort = 4173
$Share = [ordered]@{
    preview = @{ Label = "Bản build frontend (vite preview)"; Log = Join-Path $LogDir "share-preview.log"; Pid = Join-Path $RunDir "share-preview.pid" }
    tunnel  = @{ Label = "Cloudflare Tunnel"; Log = Join-Path $LogDir "share-tunnel.log"; Pid = Join-Path $RunDir "share-tunnel.pid" }
}
$UrlFile = Join-Path $RunDir "share-url.txt"

# PID của cửa sổ cmd ẩn do script này khởi động, chỉ khi dòng lệnh của nó chứa đúng đường dẫn log riêng.
function Get-SharePid([string]$Key) {
    $file = $Share[$Key].Pid
    if (-not (Test-Path -LiteralPath $file)) { return $null }
    $id = [int]((Get-Content -LiteralPath $file -Raw).Trim())
    $proc = Get-ProcInfo $id
    if ($proc -and $proc.CommandLine -and $proc.CommandLine.ToLower().Contains($Share[$Key].Log.ToLower())) { return $id }
    Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
    return $null
}

function Stop-Share([string]$Key) {
    $id = Get-SharePid $Key
    if ($id) {
        & taskkill.exe /PID $id /T /F | Out-Null
        Remove-Item -LiteralPath $Share[$Key].Pid -ErrorAction SilentlyContinue
        Write-Ok "Đã dừng $($Share[$Key].Label) (cmd ẩn PID $id và các tiến trình con)."
    } else {
        Write-Info "$($Share[$Key].Label) không chạy."
    }
}

function Start-Share([string]$Key, [string]$Command, [string]$WorkDir) {
    $log = $Share[$Key].Log
    if (Test-Path -LiteralPath $log) { Move-Item -LiteralPath $log -Destination ($log -replace '\.log$', '.prev.log') -Force }
    $arguments = "/d /s /c `"$Command > `"$log`" 2>&1`""
    $proc = Start-Process -FilePath $env:ComSpec -ArgumentList $arguments -WorkingDirectory $WorkDir -WindowStyle Hidden -PassThru
    Set-Content -LiteralPath $Share[$Key].Pid -Value $proc.Id -Encoding ASCII
    return $proc.Id
}

function Get-PublicUrl {
    $log = $Share.tunnel.Log
    if (-not (Test-Path -LiteralPath $log)) { return $null }
    $m = Select-String -LiteralPath $log -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -AllMatches | Select-Object -Last 1
    if ($m) { return $m.Matches[0].Value }
    return $null
}

if ($Stop) {
    Write-Host "Tắt chia sẻ FreshTrack..."
    Stop-Share "tunnel"
    Stop-Share "preview"
    Remove-Item -LiteralPath $UrlFile -ErrorAction SilentlyContinue
    exit 0
}

if ($Status) {
    foreach ($key in "tunnel", "preview") {
        $id = Get-SharePid $key
        Write-Host ("  {0,-36} {1}" -f $Share[$key].Label, $(if ($id) { "đang chạy (cmd ẩn PID $id)" } else { "không chạy" }))
    }
    $url = Get-PublicUrl
    if ((Get-SharePid "tunnel") -and $url) { Write-Host "  Link công khai: $url" -ForegroundColor Green }
    exit 0
}

# ---------- Bật ----------
Write-Host "Chia sẻ FreshTrack DEMO qua Cloudflare Quick Tunnel..."
if (-not $Cloudflared) { Write-Fail "Chưa cài cloudflared (winget install --id Cloudflare.cloudflared)."; exit 1 }
if ((Get-SharePid "tunnel") -or (Get-SharePid "preview")) {
    Write-Fail "Chia sẻ đang chạy. Xem link: scripts\share-tunnel.ps1 -Status   Tắt: scripts\share-tunnel.ps1 -Stop"
    exit 1
}

# 1. Bảo vệ CSDL thật: chỉ public khi backend đang chạy đúng là tiến trình demo đã ghi nhận, qua HTTPS.
$session = Get-CurrentSession
if (-not $session) { Write-Fail "Không xác định được backend đang chạy (cần backend do scripts\start-dev.ps1 -Demo khởi động). Không public."; exit 1 }
if (-not $session.demo) { Write-Fail "Backend đang dùng CSDL THẬT $($session.database). Không public."; exit 1 }
if ($session.protocol -ne "https") { Write-Fail "Backend không chạy HTTPS. Không public."; exit 1 }
& $Python (Join-Path $PSScriptRoot "demo_db.py") is-demo $session.database
if ($LASTEXITCODE -ne 0) { Write-Fail "Đường dẫn CSDL $($session.database) không phải CSDL demo. Không public."; exit 1 }
if ((Invoke-Probe "https://127.0.0.1:8000/api/health") -ne 0) { Write-Fail "Backend không phản hồi qua HTTPS (chứng chỉ được xác minh). Không public."; exit 1 }
Write-Ok "Backend đang dùng CSDL demo: $($session.database)"
if (Get-ListenerPid $PreviewPort) { Write-Fail "Cổng $PreviewPort đang bị tiến trình khác dùng. Không khởi động và không tắt tiến trình đó."; exit 1 }

# 2. Build frontend (frontend\dist, đã nằm trong .gitignore).
Write-Info "Build frontend..."
Push-Location -LiteralPath (Join-Path $Root "frontend")
try { & npm.cmd run build *> (Join-Path $LogDir "share-build.log"); $buildCode = $LASTEXITCODE } finally { Pop-Location }
if ($buildCode -ne 0) { Write-Fail "Build frontend thất bại, xem logs\share-build.log."; exit 1 }
Write-Ok "Đã build frontend."

# 3. Bản build qua HTTPS cục bộ; proxy /api tới backend được xác minh bằng CA cục bộ (cấu hình sẵn trong vite.config.ts).
$previewCmd = "set `"NO_COLOR=1`" && set `"FRESHTRACK_TLS_DIR=$CertDir`" && `"node_modules\.bin\vite.cmd`" preview --host 127.0.0.1 --port $PreviewPort --strictPort"
$previewPid = Start-Share "preview" $previewCmd (Join-Path $Root "frontend")
$ready = $false
for ($i = 0; $i -lt 60 -and -not $ready; $i++) {
    Start-Sleep -Milliseconds 500
    if (-not (Get-ProcInfo $previewPid)) { break }
    $ready = (Invoke-Probe "https://127.0.0.1:$PreviewPort/api/health") -eq 0
}
if (-not $ready) {
    Write-Fail "Bản build chưa phản hồi (hoặc proxy /api lỗi), xem $($Share.preview.Log)."
    Stop-Share "preview"; exit 1
}
Write-Ok "Bản build sẵn sàng: https://127.0.0.1:$PreviewPort (proxy /api tới backend demo hoạt động)."

# 4. Tunnel: chứng chỉ của máy gốc được xác minh bằng CA cục bộ (không dùng --no-tls-verify).
# Host gửi tới máy gốc là "localhost" để Vite chấp nhận; tên miền trycloudflare.com chỉ có ở phía Cloudflare.
$tunnelCmd = "`"$Cloudflared`" tunnel --no-autoupdate --url https://127.0.0.1:$PreviewPort --origin-ca-pool `"$CaFile`" --http-host-header localhost"
$null = Start-Share "tunnel" $tunnelCmd $Root
$url = $null
for ($i = 0; $i -lt 60 -and -not $url; $i++) { Start-Sleep -Seconds 1; $url = Get-PublicUrl }
if (-not $url) {
    Write-Fail "Không nhận được link công khai sau 60 giây, xem $($Share.tunnel.Log). Đang tắt chia sẻ."
    Stop-Share "tunnel"; Stop-Share "preview"; exit 1
}
Set-Content -LiteralPath $UrlFile -Value $url -Encoding ASCII

# 5. Kiểm tra qua chính link công khai (DNS của link mới có thể mất vài giây).
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$healthy = $false
for ($i = 0; $i -lt 30 -and -not $healthy; $i++) {
    try { $healthy = (Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 10 -UseBasicParsing).status -eq "ok" } catch { Start-Sleep -Seconds 2 }
}
Write-Host ""
if ($healthy) { Write-Ok "Link công khai hoạt động (/api/health qua tunnel: ok)." }
else { Write-Warn "Đã có link nhưng chưa kiểm tra được /api/health qua tunnel (DNS có thể còn đang cập nhật). Thử mở link sau ít phút." }
Write-Host "Link công khai: $url" -ForegroundColor Green
Write-Host "  Chỉ gửi link cho người bạn tin tưởng. Link đổi mỗi lần bật lại."
Write-Host "  Tắt: scripts\share-tunnel.ps1 -Stop   (hãy tắt trước khi dừng hoặc đổi chế độ backend)"
exit 0
