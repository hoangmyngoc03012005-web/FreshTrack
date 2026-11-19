# FR12 Phase 2 (M2): nâng cấp cấu hình broker MQTT ĐANG CÓ của FreshTrack, KHÔNG tạo lại mật khẩu.
#   - mosquitto.conf: persistence true, persistence_location, autosave_interval 60,
#     persistent_client_expiration 1d, max_queued_messages 2000 (các dòng khác giữ nguyên);
#   - acl: thêm quyền cho chủ đề demo freshtrack-demo/temperature/# (các dòng cũ giữ nguyên);
#   - passwords và mqtt\credentials.env: KHÔNG đụng tới.
# Mặc định chỉ hiển thị thay đổi (không ghi). Ghi thật cần -Apply, broker phải đang tắt, và có bản sao lưu
# trong <BrokerDir>\backup-<thời điểm>. Chạy lại nhiều lần không thêm dòng trùng.
# Bước 2b (broker thật) chỉ thực hiện khi người dùng đã phê duyệt.
param([string]$BrokerDir = (Join-Path $env:LOCALAPPDATA "FreshTrack\mqtt"), [switch]$Apply)
$ErrorActionPreference = "Stop"
$conf = Join-Path $BrokerDir "mosquitto.conf"
$acl = Join-Path $BrokerDir "acl"
$passwords = Join-Path $BrokerDir "passwords"
foreach ($f in $conf, $acl, $passwords) { if (-not (Test-Path -LiteralPath $f)) { throw "Không thấy $f. Chưa cài broker (scripts\setup-mqtt.ps1)." } }
if ($BrokerDir -match '[^\x20-\x7E]') { throw "Thư mục broker phải là ký tự ASCII: $BrokerDir" }

$port = $null
foreach ($line in Get-Content -LiteralPath $conf) { if ($line -match '^\s*listener\s+(\d+)') { $port = [int]$Matches[1] } }
if (-not $port) { throw "Không đọc được cổng listener trong $conf" }

$wanted = [ordered]@{
    "persistence" = "true"
    "persistence_location" = "$BrokerDir\"
    "autosave_interval" = "60"
    "persistent_client_expiration" = "1d"
    "max_queued_messages" = "2000"
}
$oldConf = @(Get-Content -LiteralPath $conf)
$newConf = New-Object System.Collections.Generic.List[string]
$seen = @{}
foreach ($line in $oldConf) {
    $key = ($line -split '\s+', 2)[0]
    if ($wanted.Contains($key)) {
        if (-not $seen[$key]) { $newConf.Add("$key $($wanted[$key])"); $seen[$key] = $true }
    } else { $newConf.Add($line) }
}
foreach ($key in $wanted.Keys) { if (-not $seen[$key]) { $newConf.Add("$key $($wanted[$key])") } }

$oldAcl = @(Get-Content -LiteralPath $acl)
$newAcl = New-Object System.Collections.Generic.List[string]
$addFor = @{ "freshtrack-device" = "topic write freshtrack-demo/temperature/#"; "freshtrack-backend" = "topic read freshtrack-demo/temperature/#" }
$current = $null
function Close-User([string]$User) {
    if ($User -and $addFor.ContainsKey($User) -and -not ($oldAcl -contains $addFor[$User])) { $newAcl.Add($addFor[$User]) }
}
foreach ($line in $oldAcl) {
    if ($line -match '^\s*user\s+(\S+)') { Close-User $current; $current = $Matches[1] }
    if ($line.Trim() -ne "" -or $newAcl.Count -gt 0) { if ($line.Trim() -ne "") { $newAcl.Add($line) } }
}
Close-User $current
foreach ($user in $addFor.Keys) { if (-not ($oldAcl -match "^\s*user\s+$user\s*$")) { throw "ACL không có tài khoản $user; không tự thêm tài khoản." } }

$confChanged = ($oldConf -join "`n") -ne ($newConf -join "`n")
$aclChanged = (($oldAcl | Where-Object { $_.Trim() -ne "" }) -join "`n") -ne ($newAcl -join "`n")
Write-Host "Broker: $BrokerDir (cổng $port)"
Write-Host "--- mosquitto.conf $(if ($confChanged) { '(sẽ thay đổi)' } else { '(không đổi)' })"; $newConf | ForEach-Object { Write-Host "  $_" }
Write-Host "--- acl $(if ($aclChanged) { '(sẽ thay đổi)' } else { '(không đổi)' })"; $newAcl | ForEach-Object { Write-Host "  $_" }
Write-Host "--- passwords: không đụng tới"
if (-not $Apply) { Write-Host "Chế độ xem trước: chưa ghi gì. Thêm -Apply để ghi."; exit 0 }
if (-not ($confChanged -or $aclChanged)) { Write-Host "Cấu hình đã đúng, không cần ghi."; exit 0 }

$open = $false
try { $c = New-Object Net.Sockets.TcpClient; $c.Connect("127.0.0.1", $port); $open = $c.Connected; $c.Close() } catch { $open = $false }
if ($open) { throw "Broker đang chạy trên cổng $port. Dừng broker trước (scripts\stop-dev.ps1 -Only mqtt) rồi chạy lại." }

$passwordHash = (Get-FileHash -LiteralPath $passwords -Algorithm SHA256).Hash
$backup = Join-Path $BrokerDir ("backup-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item -LiteralPath $conf, $acl -Destination $backup
$utf8 = New-Object System.Text.UTF8Encoding($false)
[IO.File]::WriteAllText($conf, (($newConf -join "`r`n") + "`r`n"), $utf8)
[IO.File]::WriteAllText($acl, (($newAcl -join "`r`n") + "`r`n"), $utf8)
if ((Get-FileHash -LiteralPath $passwords -Algorithm SHA256).Hash -ne $passwordHash) { throw "File mật khẩu bị thay đổi ngoài ý muốn." }
Write-Host "Đã ghi. Bản sao lưu: $backup. Mật khẩu không đổi. Khởi động lại broker để áp dụng."
