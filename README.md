# FreshTrack – Cài đặt và chạy trên máy Windows

FreshTrack là hệ thống lập tuyến giao hàng lạnh và giám sát nhiệt độ: FastAPI + SQLite (backend), React/Vite (giao diện), Mosquitto MQTT (nhận dữ liệu cảm biến), và bộ mô phỏng cảm biến.

Mọi thứ chạy **cục bộ trên máy của bạn** (`127.0.0.1`). Mỗi máy có CSDL, mật khẩu MQTT, khóa đăng nhập và chứng chỉ HTTPS **riêng**, tự tạo khi cài đặt. Kho mã không chứa bất kỳ CSDL hay secret nào.

| Thành phần | Địa chỉ trên máy của bạn |
|---|---|
| Giao diện web | `https://localhost:5173` |
| Backend (API) | `https://127.0.0.1:8000` |
| MQTT broker riêng của FreshTrack | `127.0.0.1:1884` (có mật khẩu, tùy chọn) |

---

## 1. Cài phần mềm cần có (miễn phí)

| Phần mềm | Phiên bản | Ghi chú |
|---|---|---|
| Windows | 10 hoặc 11, 64-bit | Dùng PowerShell có sẵn |
| [Git for Windows](https://git-scm.com/download/win) | bản mới | Để clone dự án |
| [Python](https://www.python.org/downloads/windows/) | **3.13** (64-bit) | Chọn đúng bản 3.13.x (dự án đã kiểm thử trên bản này). Khi cài, tick **"Add python.exe to PATH"** |
| [Node.js](https://nodejs.org/) | **22.12 trở lên** (khuyến nghị 22 LTS) | Cài mặc định, có sẵn npm |
| [Eclipse Mosquitto](https://mosquitto.org/download/) | 2.x, bản Windows 64-bit | **Tùy chọn.** Cài vào thư mục mặc định `C:\Program Files\mosquitto` |
| Edge hoặc Chrome | bản mới | Để mở giao diện |

Về Mosquitto:

- Nếu không cài Mosquitto, FreshTrack vẫn chạy đầy đủ, chỉ khác là dữ liệu nhiệt độ của bộ mô phỏng gửi qua HTTPS thay cho MQTT (xem mục 7).
- Trình cài Mosquitto có thể tạo dịch vụ Windows `mosquitto` ở cổng 1883. FreshTrack **không dùng** dịch vụ đó; nó chạy broker riêng ở cổng 1884.

Sau khi cài xong, **mở một cửa sổ PowerShell mới** và kiểm tra:

```powershell
python --version   # Python 3.13.x
node -v            # v22.x
git --version
```

## 2. Lấy mã nguồn

```powershell
cd $HOME\Documents
git clone <địa-chỉ-repository> FreshTrack
cd FreshTrack
```

Từ đây trở đi, mọi lệnh đều chạy **trong thư mục `FreshTrack`**.

## 3. Cho phép chạy script trong cửa sổ PowerShell hiện tại

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Lệnh này chỉ có hiệu lực trong cửa sổ đang mở, không thay đổi cấu hình máy. Mỗi khi mở cửa sổ PowerShell mới để chạy FreshTrack, hãy chạy lại lệnh này.

## 4. Cài đặt lần đầu (một lệnh)

```powershell
.\scripts\cai-dat-may-moi.ps1
```

Script làm lần lượt 5 bước, mất vài phút ở lần đầu:

1. Kiểm tra Python, Node.js và Mosquitto.
2. Tạo môi trường Python `.venv` và cài gói (`backend\requirements.txt`), cài gói giao diện (`frontend\package.json`).
3. Nếu có Mosquitto: tạo broker riêng với 2 tài khoản mật khẩu ngẫu nhiên.
   - Mật khẩu lưu ở `mqtt\credentials.env`.
   - Cấu hình broker lưu ở `%LOCALAPPDATA%\FreshTrack\mqtt`.
4. Tạo chứng chỉ HTTPS cục bộ trong `%LOCALAPPDATA%\FreshTrack\certs`.
5. Tạo CSDL mới `database\freshtrack.db` với dữ liệu demo:
   - 5 tài khoản demo;
   - 1 kho, 18 cửa hàng, 4 xe, lấy từ `database\du_lieu_mau`.

   Nếu CSDL này đã có thì script **không** ghi đè.

Có thể chạy lại script bất cứ lúc nào; bước nào đã xong sẽ được bỏ qua. Script không khởi động dịch vụ nào.

Khi backend chạy lần đầu, nó còn tự tạo `database\.jwt_secret` (khóa phiên đăng nhập) và `database\.device_key` (khóa thiết bị). Cả hai file đều riêng cho máy của bạn.

### (Khuyến nghị) Cho trình duyệt tin chứng chỉ HTTPS cục bộ

```powershell
.\scripts\trust-ca.ps1            # xem trạng thái
.\scripts\trust-ca.ps1 -Install   # cài: gõ CO để xác nhận, Windows sẽ hỏi thêm một lần
```

- CA chỉ được cài cho **tài khoản Windows hiện tại** và không cần quyền quản trị.
- Gỡ bằng `.\scripts\trust-ca.ps1 -Remove`.
- Nếu không cài, trình duyệt sẽ cảnh báo chứng chỉ. Khi đó chọn *Nâng cao → Tiếp tục tới localhost*.

Chi tiết: [docs/HUONG-DAN-HTTPS.md](docs/HUONG-DAN-HTTPS.md).

## 5. Khởi động FreshTrack

```powershell
.\scripts\start-dev.ps1 -Demo
```

- `-Demo` chạy trên **CSDL demo** `%LOCALAPPDATA%\FreshTrack\demo\freshtrack-demo.db`.
  - Đây là bản sao của `database\freshtrack.db` trên chính máy này.
  - Chỉ ở chế độ demo mới được chạy bộ mô phỏng cảm biến.
- Script khởi động broker MQTT (nếu đã cấu hình), backend và giao diện ở chế độ chạy nền, rồi in ra địa chỉ cần mở.
- Khi đã khởi động xong, có thể đóng cửa sổ PowerShell; các dịch vụ vẫn chạy.

Không có `-Demo` thì FreshTrack dùng `database\freshtrack.db`. Trên máy mới, file này cũng là CSDL demo vừa tạo ở mục 4.

## 6. Đăng nhập

Mở **`https://localhost:5173`**. Phải dùng `https://`; mở bằng `http://` sẽ không đăng nhập được.

Mọi tài khoản dùng chung mật khẩu **`FreshTrack@2026`**. Đây là tài khoản giả lập, không có dữ liệu cá nhân.

| Tài khoản | Vai trò |
|---|---|
| `dieuphoi01` | Điều phối (dữ liệu phân phối, lập tuyến, chốt chuyến) |
| `giamsat01` | Giám sát chuỗi lạnh (nhiệt độ, cảnh báo) |
| `taixe01` | Tài xế (chuyến của tôi) |
| `quanly01` | Quản lý vận hành (dashboard, cảnh báo quá hạn) |
| `quantri01` | Quản trị hệ thống (tài khoản) |

## 7. Chạy bộ mô phỏng cảm biến (an toàn)

Bộ mô phỏng chỉ nhận dữ liệu cho xe **có chuyến đã chốt trong ngày hôm nay**. CSDL mới chưa có chuyến nào, nên phải tạo chuyến trước.

**Bước A – Tạo chuyến cho hôm nay** (trên giao diện, làm một lần mỗi ngày):

1. Đăng nhập `dieuphoi01` → **Lập tuyến** → **Tối ưu tuyến**.
2. **Chốt** phương án cho ngày hôm nay. Mỗi xe có một chuyến `CX<ngày>-XE..`.
3. (Tùy chọn) Vào **Chuyến giao hàng**, giao chuyến của XE04 cho "Tài xế Demo" để xem thông báo phía tài xế.

**Bước B – Chạy bộ mô phỏng** trong một cửa sổ PowerShell **mới** (nhớ chạy lại lệnh ở mục 3):

```powershell
.\scripts\demo-simulator.ps1 --interval 5 --vehicles XE01,XE04 --profile XE04=critical
```

- Nếu **không cài Mosquitto**, thêm `--transport http`:

  ```powershell
  .\scripts\demo-simulator.ps1 --transport http --interval 5 --vehicles XE01,XE04 --profile XE04=critical
  ```

- Các kịch bản theo xe: `normal`, `warming`, `critical`, `freezing`. Ví dụ `--profile XE02=warming`.
- Dừng bộ mô phỏng: bấm **Ctrl+C** trong cửa sổ đó.

Cơ chế an toàn:

- Script **từ chối chạy** nếu backend không ở chế độ demo.
- Dữ liệu chỉ gửi tới `127.0.0.1` trên chính máy này.

Đăng nhập `giamsat01` → **Giám sát nhiệt độ** / **Cảnh báo nhiệt độ** để xem kết quả. Kịch bản trình diễn đầy đủ: [docs/KICH-BAN-DEMO.md](docs/KICH-BAN-DEMO.md).

## 8. Xem trạng thái và dừng hệ thống

```powershell
.\scripts\status-dev.ps1            # trạng thái, giao thức, CSDL đang dùng
.\scripts\status-dev.ps1 -Tail 20   # kèm 20 dòng log cuối của mỗi dịch vụ
.\scripts\stop-dev.ps1              # dừng broker, backend, giao diện
```

Log nằm trong thư mục `logs\`. Script chỉ dừng tiến trình do FreshTrack khởi động, không tắt chương trình khác.

## 9. Làm mới dữ liệu demo

Tạo lại CSDL demo từ `database\freshtrack.db`. Việc này xóa chuyến, nhiệt độ và cảnh báo đã sinh trong chế độ demo:

```powershell
.\scripts\stop-dev.ps1 -Only backend
.\scripts\start-dev.ps1 -Demo -ResetDemo
```

Để bắt đầu lại **hoàn toàn từ đầu trên máy của bạn**:

1. Chạy `.\scripts\stop-dev.ps1`.
2. Xóa các file `database\freshtrack.db*` và thư mục `%LOCALAPPDATA%\FreshTrack\demo`.
3. Chạy lại `.\scripts\cai-dat-may-moi.ps1`.

## 10. Lỗi thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| `running scripts is disabled on this system` | Chạy lệnh ở mục 3 trong cửa sổ PowerShell đó |
| Gõ `python` mở Microsoft Store, hoặc báo không tìm thấy | Cài Python từ python.org và tick "Add python.exe to PATH". Vào *Settings → Apps → Advanced app settings → App execution aliases*, tắt `python.exe`/`python3.exe`. Mở PowerShell mới |
| Cài gói Python lỗi (ví dụ `ortools`, `cryptography`) | Dùng Python **3.13 64-bit**. Xóa thư mục `.venv`, chạy lại `cai-dat-may-moi.ps1` |
| `npm install` lỗi hoặc báo Node quá cũ | Cài Node.js 22 LTS, mở PowerShell mới, chạy lại `cai-dat-may-moi.ps1` |
| `Cổng 8000 / 5173 / 1884 đang bị tiến trình khác dùng` | Tắt chương trình đang dùng cổng đó (script không tự tắt), rồi chạy lại `start-dev.ps1 -Demo` |
| `Không chuẩn bị được CSDL demo ... Không tìm thấy CSDL nguồn` | Chưa có `database\freshtrack.db`: chạy `.\scripts\cai-dat-may-moi.ps1` |
| Trình duyệt cảnh báo chứng chỉ | Cài CA (mục 4) rồi mở lại trình duyệt, hoặc chọn *Nâng cao → Tiếp tục* |
| Không đăng nhập được | Mở bằng `https://localhost:5173` (không phải `http://`). Mật khẩu `FreshTrack@2026` |
| `Chứng chỉ HTTPS chưa hợp lệ` khi khởi động | Xem [docs/HUONG-DAN-HTTPS.md](docs/HUONG-DAN-HTTPS.md). Script cố ý không tự chuyển sang HTTP |
| Bộ mô phỏng: `Từ chối chạy bộ mô phỏng` | Backend không ở chế độ demo: `.\scripts\stop-dev.ps1 -Only backend` rồi `.\scripts\start-dev.ps1 -Demo` |
| Bộ mô phỏng: `hôm nay chưa có chuyến đã chốt`, hoặc bản ghi bị loại "Xe không có chuyến trong ca" | Làm Bước A ở mục 7 cho **ngày hôm nay**, và chỉ định `--vehicles` |
| Bộ mô phỏng không gửi được qua MQTT | Thêm `--transport http`. Kiểm tra broker bằng `.\scripts\status-dev.ps1` |
| Cài đặt báo `thư mục ... có ký tự không phải ASCII` | Tên tài khoản Windows có dấu nên Mosquitto không chạy được. FreshTrack vẫn chạy; dùng `--transport http` cho bộ mô phỏng |
| Cài đặt báo `Chưa cài Mosquitto (tùy chọn)` dù đã cài | Script chỉ tìm `C:\Program Files\mosquitto\mosquitto.exe`. Cài lại Mosquitto vào thư mục mặc định đó, rồi chạy lại `cai-dat-may-moi.ps1` |
| Dịch vụ `chưa sẵn sàng sau ... giây` | Xem `.\scripts\status-dev.ps1 -Tail 20` hoặc `logs\backend.log`, `logs\frontend.log` |

## 11. Kiểm thử tự động (tùy chọn)

```powershell
.\scripts\check.ps1
```

Lệnh này chạy toàn bộ kiểm thử backend (pytest) và build giao diện, mất vài phút.

- Một số kiểm thử MQTT cần Mosquitto; chúng tự dựng một broker tạm ở cổng 1885.
- Không cần chạy kiểm thử để sử dụng FreshTrack.

## 12. Cấu hình tùy chọn

Không cần file cấu hình nào để chạy. Muốn đổi thông số (thời lượng phiên, giới hạn thời gian giải tuyến…):

1. Sao chép `.env.example` thành `.env`.
2. Sửa dòng cần đổi.

Không đưa `.env` lên Git.

## 13. Những gì KHÔNG có trong kho mã (và vì sao)

Các file sau được tạo riêng trên từng máy, đã nằm trong `.gitignore`, và **không bao giờ** được commit:

| File / thư mục | Nội dung | Tạo bởi |
|---|---|---|
| `database\*.db`, `*.db-wal`, `*.db-shm`, `database\backups\` | CSDL và bản sao lưu | Backend / `cai-dat-may-moi.ps1` |
| `database\.jwt_secret`, `database\.device_key` | Khóa phiên đăng nhập, khóa thiết bị | Backend khi chạy lần đầu |
| `mqtt\credentials.env` | Mật khẩu MQTT | `setup-mqtt.ps1` |
| `%LOCALAPPDATA%\FreshTrack\certs`, `...\mqtt`, `...\demo` | Chứng chỉ và khóa riêng HTTPS, cấu hình broker, CSDL demo | Các script ở trên (nằm ngoài thư mục dự án) |
| `.venv\`, `frontend\node_modules\`, `logs\` | Gói cài đặt, log | Cài đặt / khi chạy |

## Cấu trúc thư mục

```
backend/            FastAPI (app/), requirements.txt
frontend/           React + Vite + Tailwind
simulator/          Bộ mô phỏng cảm biến nhiệt độ
scripts/            Cài đặt, khởi động, dừng, trạng thái, chứng chỉ, MQTT
database/du_lieu_mau/  Dữ liệu mẫu giả lập (CSV), nạp tự động vào CSDL mới
tests/              Kiểm thử tự động (pytest)
docs/               Hướng dẫn HTTPS, kịch bản demo, báo cáo kiểm thử
```
