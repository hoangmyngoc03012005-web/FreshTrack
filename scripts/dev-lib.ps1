# Thư viện dùng chung cho các script chạy FreshTrack (nạp bằng: . "$PSScriptRoot\dev-lib.ps1").
#
# Mỗi dịch vụ chạy trong một cửa sổ cmd ẩn, tách khỏi terminal đã khởi động nó: đóng terminal,
# bấm Ctrl+C hay phím tắt trong terminal khác không làm dịch vụ dừng. Đầu ra ghi vào logs\<tên>.log,
# PID của cửa sổ cmd ghi vào logs\run\<tên>.pid. Script chỉ tắt tiến trình do chính nó khởi động
# (hoặc, khi được yêu cầu rõ, tiến trình FreshTrack nhận diện qua dòng lệnh), không bao giờ tắt
# tiến trình khác.

$Root = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $Root "logs"
$RunDir = Join-Path $LogDir "run"
$BrokerDir = Join-Path $env:LOCALAPPDATA "FreshTrack\mqtt"
$MosquittoExe = "C:\Program Files\mosquitto\mosquitto.exe"
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$RealDb = Join-Path $Root "database\freshtrack.db"
# HTTPS (NFR03, TC37): local CA and server certificate, outside the project (scripts\freshtrack_certs.py).
$CertDir = Join-Path $env:LOCALAPPDATA "FreshTrack\certs"
$CaFile = Join-Path $CertDir "ca.pem"
# Written by start-dev.ps1 once the backend is up: protocol and database of the running backend.
$SessionFile = Join-Path $RunDir "session.json"
New-Item -ItemType Directory -Force -Path $RunDir | Out-Null

$FreshTrackServices = [ordered]@{
    mqtt = @{
        Label = "MQTT broker"; Port = 1884; Url = $null; Timeout = 15
        Log = Join-Path $LogDir "mqtt.log"; WorkDir = $BrokerDir
        Command = "`"$MosquittoExe`" -c mosquitto.conf"
    }
    backend = @{
        Label = "Backend FastAPI"; Port = 8000; Url = "http://127.0.0.1:8000/api/health"; Timeout = 60
        Log = Join-Path $LogDir "backend.log"; WorkDir = $Root
        Command = "set `"PYTHONUTF8=1`" && `".venv\Scripts\python.exe`" -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000"
    }
    frontend = @{
        Label = "Frontend Vite"; Port = 5173; Url = "http://127.0.0.1:5173/"; Timeout = 60
        Log = Join-Path $LogDir "frontend.log"; WorkDir = Join-Path $Root "frontend"
        Command = "set `"NO_COLOR=1`" && npm.cmd run dev"
    }
}

function Write-Ok([string]$Text) { Write-Host "  [OK]   $Text" -ForegroundColor Green }
function Write-Info([string]$Text) { Write-Host "  [..]   $Text" }
function Write-Warn([string]$Text) { Write-Host "  [!]    $Text" -ForegroundColor Yellow }
function Write-Fail([string]$Text) { Write-Host "  [LỖI]  $Text" -ForegroundColor Red }

function Get-ListenerPid([int]$Port) {
    $c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { return [int]$c.OwningProcess }
    # Ngày 19/11/2026, trên máy Windows này, socket đang thực sự lắng nghe (backend 8000, MQTT 1884) bị báo
    # State = 0 thay vì Listen (netstat cũng không liệt kê). Socket như vậy chỉ được coi là listener khi đủ cả 3 điều kiện:
    #   1. gắn đúng cổng này và không có đầu bên kia (RemotePort 0): không nhận nhầm kết nối ra ngoài hay kết nối đã thiết lập;
    #   2. mọi socket như vậy trên cổng này thuộc về DUY NHẤT một tiến trình;
    #   3. kết nối TCP tới địa chỉ cục bộ của socket ở cổng này thành công (đóng ngay, không gửi dữ liệu).
    $odd = @(Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalPort -eq $Port -and $_.RemotePort -eq 0 -and [int]$_.State -eq 0 })
    $owners = @($odd | ForEach-Object { [int]$_.OwningProcess } | Sort-Object -Unique)
    if ($owners.Count -ne 1) { return $null }
    foreach ($s in $odd) {
        $ip = [Net.IPAddress]::Parse($s.LocalAddress)
        if ($ip.Equals([Net.IPAddress]::Any)) { $ip = [Net.IPAddress]::Loopback }
        elseif ($ip.Equals([Net.IPAddress]::IPv6Any)) { $ip = [Net.IPAddress]::IPv6Loopback }
        $client = New-Object Net.Sockets.TcpClient($ip.AddressFamily)
        try {
            if ($client.ConnectAsync($ip, $Port).Wait(1000) -and $client.Connected) { return $owners[0] }
        } catch {
            # Bị từ chối hoặc lỗi kết nối: không có gì lắng nghe ở địa chỉ này.
        } finally {
            $client.Close()
        }
    }
    return $null
}

function Get-ProcInfo([int]$ProcId) {
    return Get-CimInstance Win32_Process -Filter "ProcessId=$ProcId" -ErrorAction SilentlyContinue
}

function Get-PidFile([string]$Key) { return Join-Path $RunDir "$Key.pid" }

# PID của cửa sổ cmd ẩn do script khởi động, nếu còn chạy. Dòng lệnh của nó chứa đường dẫn log riêng,
# nên một PID đã được Windows cấp lại cho tiến trình khác sẽ không bị nhận nhầm.
function Get-ManagedPid([string]$Key) {
    $file = Get-PidFile $Key
    if (-not (Test-Path -LiteralPath $file)) { return $null }
    $id = [int]((Get-Content -LiteralPath $file -Raw).Trim())
    $proc = Get-ProcInfo $id
    if ($proc -and $proc.CommandLine -and $proc.CommandLine.ToLower().Contains($FreshTrackServices[$Key].Log.ToLower())) {
        return $id
    }
    Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
    return $null
}

function Test-IsDescendant([int]$ChildId, [int]$AncestorId) {
    $current = $ChildId
    for ($i = 0; $i -lt 8; $i++) {
        if ($current -eq $AncestorId) { return $true }
        $proc = Get-ProcInfo $current
        if (-not $proc -or $proc.ParentProcessId -eq $current) { return $false }
        $current = [int]$proc.ParentProcessId
    }
    return $false
}

# Tiến trình FreshTrack được khởi động bằng tay (không qua script), nhận diện qua dòng lệnh.
function Test-IsFreshTrackProcess([string]$Key, [int]$ProcId) {
    $proc = Get-ProcInfo $ProcId
    if (-not $proc) { return $false }
    if ($Key -eq "mqtt") {
        # Cổng 1884 là cổng riêng của FreshTrack; dịch vụ Windows "mosquitto" (cổng 1883) chạy dưới services.exe.
        $parent = Get-ProcInfo ([int]$proc.ParentProcessId)
        return $proc.Name -eq "mosquitto.exe" -and -not ($parent -and $parent.Name -eq "services.exe")
    }
    $line = "$($proc.CommandLine)".ToLower()
    $parentLine = "$((Get-ProcInfo ([int]$proc.ParentProcessId)).CommandLine)".ToLower()
    return $line.Contains($Root.ToLower()) -or $parentLine.Contains($Root.ToLower())
}

# Chế độ chạy: HTTPS (mặc định) hoặc HTTP (-Http, chế độ phát triển, không đạt TC37); CSDL thật hoặc demo.
$script:Scheme = "https"
$script:DemoDb = $null

function Set-FreshTrackMode([bool]$Https, [string]$DemoDb) {
    $script:Scheme = $(if ($Https) { "https" } else { "http" })
    $script:DemoDb = $DemoDb
    $vars = @("set `"PYTHONUTF8=1`"")
    $uvicorn = "`".venv\Scripts\python.exe`" -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000"
    if ($Https) {
        $vars += "set `"FRESHTRACK_COOKIE_SECURE=true`""
        $uvicorn += " --ssl-keyfile `"$(Join-Path $CertDir 'server-key.pem')`" --ssl-certfile `"$(Join-Path $CertDir 'server.pem')`""
    }
    if ($DemoDb) {
        $vars += "set `"FRESHTRACK_DATABASE_URL=sqlite:///$($DemoDb.Replace('\', '/'))`""
        $vars += "set `"FRESHTRACK_TELEMETRY_LOG_PATH=$(Join-Path $LogDir 'demo\telemetry_rejected.jsonl')`""
        # FR12 Phase 2 (M1): the demo backend has its own MQTT topic and client id, so its persistent
        # session never receives (or queues) real data, and the real backend never gets demo data.
        $vars += "set `"FRESHTRACK_MQTT_TOPIC_PREFIX=freshtrack-demo/temperature/`""
        $vars += "set `"FRESHTRACK_MQTT_CLIENT_ID=freshtrack-backend-demo`""
    }
    $FreshTrackServices.backend.Command = (($vars + $uvicorn) -join " && ")
    $FreshTrackServices.backend.Url = "$($script:Scheme)://127.0.0.1:8000/api/health"
    $vite = @("set `"NO_COLOR=1`"")
    if ($Https) { $vite += "set `"FRESHTRACK_TLS_DIR=$CertDir`"" }
    $FreshTrackServices.frontend.Command = (($vite + "npm.cmd run dev") -join " && ")
    $FreshTrackServices.frontend.Url = "$($script:Scheme)://127.0.0.1:5173/"
}

# Gọi scripts\probe.py: HTTPS được xác minh bằng CA cục bộ, không bao giờ bỏ qua lỗi chứng chỉ.
# Trả về mã thoát của probe: 0 trả lời, 1 không trả lời, 2 chứng chỉ không hợp lệ, 3 sai giao thức.
function Invoke-Probe([string]$Url) {
    $probeArgs = @((Join-Path $PSScriptRoot "probe.py"), $Url)
    if ($Url.StartsWith("https://")) { $probeArgs += @("--ca", $CaFile) }
    & $Python @probeArgs | Out-Null
    return $LASTEXITCODE
}

function Test-Url([string]$Url) {
    return (Invoke-Probe $Url) -eq 0
}

# Giao thức mà dịch vụ đang chạy thực sự trả lời: "https", "http", "https-chứng-chỉ-lỗi" hoặc $null.
function Get-ServiceProtocol([string]$Key) {
    $path = $(if ($Key -eq "backend") { "/api/health" } else { "/" })
    $port = $FreshTrackServices[$Key].Port
    $https = Invoke-Probe "https://127.0.0.1:$port$path"
    if ($https -eq 0) { return "https" }
    if ($https -eq 2) { return "https-chứng-chỉ-lỗi" }
    if ((Invoke-Probe "http://127.0.0.1:$port$path") -eq 0) { return "http" }
    return $null
}

function Read-Session {
    if (-not (Test-Path -LiteralPath $SessionFile)) { return $null }
    try { return Get-Content -LiteralPath $SessionFile -Raw -Encoding UTF8 | ConvertFrom-Json } catch { return $null }
}

# Phiên hiện tại chỉ được tin khi backend đang chạy đúng là tiến trình đã ghi trong session.json.
function Get-CurrentSession {
    $session = Read-Session
    $managed = Get-ManagedPid "backend"
    $listener = Get-ListenerPid 8000
    if ($session -and $managed -and $listener -and ([int]$session.backend_pid -eq $managed) -and (Test-IsDescendant $listener $managed)) {
        return $session
    }
    return $null
}

function Write-Session {
    $session = [ordered]@{
        protocol = $script:Scheme
        demo = [bool]$script:DemoDb
        database = $(if ($script:DemoDb) { $script:DemoDb } else { $RealDb })
        backend_pid = (Get-ManagedPid "backend")
        started_at = (Get-Date).ToString("s")
    }
    [IO.File]::WriteAllText($SessionFile, ($session | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
}

function Test-ServiceReady([string]$Key) {
    $svc = $FreshTrackServices[$Key]
    if (-not (Get-ListenerPid $svc.Port)) { return $false }
    if ($svc.Url) { return Test-Url $svc.Url }
    return $true
}

function Show-LogTail([string]$Key, [int]$Lines = 15) {
    $log = $FreshTrackServices[$Key].Log
    if (Test-Path -LiteralPath $log) {
        Write-Host "         --- $Lines dòng cuối của $log ---" -ForegroundColor DarkGray
        Get-Content -LiteralPath $log -Tail $Lines -Encoding UTF8 | ForEach-Object { Write-Host "         $_" -ForegroundColor DarkGray }
    }
}

# Trả về $true nếu dịch vụ đang chạy được (kể cả khi đã chạy từ trước).
function Start-FreshTrackService([string]$Key) {
    $svc = $FreshTrackServices[$Key]
    $managed = Get-ManagedPid $Key
    $listener = Get-ListenerPid $svc.Port

    if ($listener) {
        # Không tự dừng dịch vụ đang chạy để đổi giao thức hay đổi CSDL: báo và để người dùng quyết định.
        $ours = ($managed -and (Test-IsDescendant $listener $managed)) -or (Test-IsFreshTrackProcess $Key $listener)
        if ($Key -ne "mqtt" -and $ours) {
            $actual = Get-ServiceProtocol $Key
            if ($actual -and $actual -ne $script:Scheme) {
                Write-Fail "$($svc.Label) đang chạy ở chế độ $($actual.ToUpper()) (PID $listener), khác chế độ yêu cầu $($script:Scheme.ToUpper())."
                Write-Fail "       Không tự dừng. Chạy scripts\stop-dev.ps1 (thêm -IncludeManual nếu mở bằng tay) rồi chạy lại start-dev.ps1."
                return $false
            }
            if ($Key -eq "backend") {
                $session = Get-CurrentSession
                $wantDemo = [bool]$script:DemoDb
                if (-not $session -or [bool]$session.demo -ne $wantDemo) {
                    $current = $(if (-not $session) { "CSDL không xác định" } elseif ($session.demo) { "CSDL demo" } else { "CSDL thật" })
                    $wanted = $(if ($wantDemo) { "CSDL demo" } else { "CSDL thật" })
                    Write-Fail "Backend đang chạy với $current, khác yêu cầu ($wanted). Không tự dừng."
                    Write-Fail "       Chạy scripts\stop-dev.ps1 -Only backend rồi chạy lại start-dev.ps1."
                    return $false
                }
            }
        }
        if ($managed -and (Test-IsDescendant $listener $managed)) {
            Write-Ok "$($svc.Label) đã chạy sẵn (cổng $($svc.Port)), không khởi động thêm."
            return $true
        }
        if (Test-IsFreshTrackProcess $Key $listener) {
            $script:ManualServices += @($svc.Label)
            Write-Warn "$($svc.Label) đang chạy ngoài script (PID $listener, mở bằng tay trong một terminal). Giữ nguyên, không khởi động thêm."
            Write-Warn "       Tiến trình này sẽ dừng nếu terminal đó bị đóng. Chạy scripts\stop-dev.ps1 -IncludeManual rồi start-dev.ps1 để chuyển sang chạy nền."
            return $true
        }
        $proc = Get-ProcInfo $listener
        Write-Fail "Cổng $($svc.Port) đang bị tiến trình khác dùng ($($proc.Name), PID $listener). Không khởi động $($svc.Label) và không tắt tiến trình đó."
        return $false
    }
    if ($managed) {
        Write-Info "$($svc.Label) đã được khởi động trước đó nhưng chưa mở cổng $($svc.Port), đang chờ..."
    } else {
        if (Test-Path -LiteralPath $svc.Log) { Move-Item -LiteralPath $svc.Log -Destination ($svc.Log -replace '\.log$', '.prev.log') -Force }
        $arguments = "/d /s /c `"$($svc.Command) > `"$($svc.Log)`" 2>&1`""
        $proc = Start-Process -FilePath $env:ComSpec -ArgumentList $arguments -WorkingDirectory $svc.WorkDir -WindowStyle Hidden -PassThru
        Set-Content -LiteralPath (Get-PidFile $Key) -Value $proc.Id -Encoding ASCII
        $managed = $proc.Id
        Write-Info "Đang khởi động $($svc.Label) (cổng $($svc.Port))..."
    }

    $deadline = (Get-Date).AddSeconds($svc.Timeout)
    while ((Get-Date) -lt $deadline) {
        if (Test-ServiceReady $Key) {
            Write-Ok "$($svc.Label) sẵn sàng (cổng $($svc.Port)). Log: $($svc.Log)"
            return $true
        }
        if (-not (Get-ProcInfo $managed)) {
            Write-Fail "$($svc.Label) đã thoát ngay khi khởi động."
            Show-LogTail $Key
            Remove-Item -LiteralPath (Get-PidFile $Key) -ErrorAction SilentlyContinue
            return $false
        }
        Start-Sleep -Milliseconds 500
    }
    Write-Fail "$($svc.Label) chưa sẵn sàng sau $($svc.Timeout) giây."
    Show-LogTail $Key
    return $false
}

function Stop-FreshTrackService([string]$Key, [switch]$IncludeManual) {
    $svc = $FreshTrackServices[$Key]
    $managed = Get-ManagedPid $Key
    if ($managed) {
        & taskkill.exe /PID $managed /T /F | Out-Null
        Remove-Item -LiteralPath (Get-PidFile $Key) -ErrorAction SilentlyContinue
        if ($Key -eq "backend") { Remove-Item -LiteralPath $SessionFile -ErrorAction SilentlyContinue }
        Write-Ok "Đã dừng $($svc.Label) (cmd ẩn PID $managed và các tiến trình con)."
    }
    $listener = Get-ListenerPid $svc.Port
    if ($listener) {
        if ($IncludeManual -and (Test-IsFreshTrackProcess $Key $listener)) {
            & taskkill.exe /PID $listener /T /F | Out-Null
            Write-Ok "Đã dừng $($svc.Label) chạy bằng tay (PID $listener)."
        } elseif (-not $managed) {
            $proc = Get-ProcInfo $listener
            if (Test-IsFreshTrackProcess $Key $listener) {
                Write-Warn "$($svc.Label) đang chạy bằng tay (PID $listener), không do script khởi động. Thêm -IncludeManual nếu muốn dừng."
            } else {
                Write-Warn "Cổng $($svc.Port) thuộc tiến trình khác ($($proc.Name), PID $listener): không tắt."
            }
        }
    } elseif (-not $managed) {
        Write-Info "$($svc.Label) không chạy."
    }
}

# Mặc định: HTTPS với CSDL thật. start-dev.ps1 gọi lại hàm này theo tham số -Http / -Demo.
Set-FreshTrackMode -Https $true -DemoDb $null
