# Hướng dẫn chạy FreshTrack qua HTTPS

Tài liệu dành cho thành viên nhóm và giảng viên chạy FreshTrack trên máy Windows của dự án.
Đáp ứng NFR03: mọi kết nối tới Dashboard và API dùng HTTPS (TC37).

## 1. Khởi động bằng một lệnh

Mở PowerShell trong thư mục dự án và chạy:

```powershell
.\scripts\start-dev.ps1
```

Lệnh này:

1. Kiểm tra chứng chỉ HTTPS cục bộ. Lần chạy đầu sẽ tạo chứng chỉ; các lần sau chỉ kiểm tra, không tạo lại.
2. Khởi động 3 dịch vụ chạy nền:

   | Dịch vụ | Địa chỉ |
   |---|---|
   | MQTT broker | cổng 1884 (bắt buộc đăng nhập) |
   | Backend (API) | `https://127.0.0.1:8000` |
   | Giao diện | `https://localhost:5173` |

3. In ra địa chỉ cần mở và CSDL đang dùng.

Nếu chứng chỉ có lỗi, script **dừng lại** và **không** tự chuyển sang HTTP.

Các dịch vụ chạy nền, nên có thể đóng cửa sổ PowerShell sau khi khởi động.

## 2. Kiểm tra và dừng dịch vụ

```powershell
.\scripts\status-dev.ps1      # trạng thái từng dịch vụ, giao thức, CSDL đang dùng, chứng chỉ
.\scripts\status-dev.ps1 -Tail 20   # kèm 20 dòng log cuối của mỗi dịch vụ
.\scripts\stop-dev.ps1        # dừng các dịch vụ do script khởi động
```

Khi chạy đúng, `status-dev.ps1` hiện:

```
Backend FastAPI  cổng 8000  chạy nền (script), HTTPS, phản hồi tốt
Frontend Vite    cổng 5173  chạy nền (script), HTTPS, phản hồi tốt
CSDL đang dùng: thật ...\database\freshtrack.db
```

Script không bao giờ tắt tiến trình không thuộc FreshTrack.

Nếu một dịch vụ đang chạy ở chế độ khác với chế độ yêu cầu (ví dụ đang chạy HTTP mà bạn yêu cầu HTTPS), `start-dev.ps1` báo lỗi và **không tự dừng** dịch vụ đó. Khi đó hãy chạy `.\scripts\stop-dev.ps1`, rồi chạy lại `.\scripts\start-dev.ps1`.

## 3. Mở website

Mở `https://localhost:5173` và đăng nhập. Ví dụ: tài khoản `quanly01`, mật khẩu `FreshTrack@2026`.

Các tài khoản demo còn lại: `dieuphoi01`, `giamsat01`, `taixe01`, `quantri01`, cùng mật khẩu trên.

> Phải mở bằng `https://`. Ở chế độ HTTPS, cookie đăng nhập có cờ `Secure`, nên nếu mở bằng `http://` sẽ không đăng nhập được.

## 4. Chứng chỉ HTTPS cục bộ

| Mục | Giá trị |
|---|---|
| Nơi lưu | `%LOCALAPPDATA%\FreshTrack\certs`, ngoài thư mục mã nguồn, không đưa vào Git |
| CA cục bộ | `ca.pem` và `ca-key.pem`, tên "FreshTrack Local Development CA", hạn 10 năm |
| Chứng chỉ máy chủ | `server.pem` và `server-key.pem`, cho `localhost` và `127.0.0.1`, hạn 397 ngày |
| Quyền đọc khóa riêng | Chỉ tài khoản Windows hiện tại và SYSTEM |
| Công cụ tạo | Thư viện `cryptography`, đã cài từ Bước 0, miễn phí |

Chứng chỉ máy chủ được tạo lại tự động khi gần hết hạn (còn dưới 30 ngày), sai SAN hoặc không do CA cục bộ ký. **CA hợp lệ không bao giờ bị thay**, nên CA đã cài vẫn dùng được tiếp.

Kiểm tra chứng chỉ:

```powershell
.\.venv\Scripts\python.exe scripts\freshtrack_certs.py check
```

### 4.1. Cảnh báo chứng chỉ trên trình duyệt

Mặc định Windows **chưa tin** CA cục bộ. Vì vậy trình duyệt sẽ báo "Kết nối của bạn không riêng tư" khi mở `https://localhost:5173`. Có hai cách xử lý.

**Cách A – Chấp nhận tạm thời trong trình duyệt** (không thay đổi gì trên Windows):
1. Bấm "Nâng cao".
2. Bấm "Tiếp tục truy cập localhost".

Trình duyệt chỉ nhớ lựa chọn này trong phiên làm việc.

**Cách B – Cài CA cục bộ cho tài khoản Windows của bạn** (không cần quyền quản trị):

```powershell
.\scripts\trust-ca.ps1            # xem trạng thái, không thay đổi gì
.\scripts\trust-ca.ps1 -Install   # cài: script hỏi xác nhận, Windows cũng hiện hộp thoại cảnh báo
.\scripts\trust-ca.ps1 -Remove    # gỡ khi không cần nữa
```

Sau khi cài, hãy mở lại trình duyệt. Edge và Chrome sẽ không còn cảnh báo.

> **Lưu ý bảo mật:** CA được cài sẽ được tin cho **mọi** chứng chỉ do nó ký, trong tài khoản Windows này. Khóa riêng của CA (`ca-key.pem`) chỉ tài khoản của bạn đọc được. Không chia sẻ thư mục `certs` cho người khác. Gỡ CA khi kết thúc dự án.

`start-dev.ps1` **không bao giờ tự cài CA**; chỉ bạn chủ động chạy `trust-ca.ps1 -Install`.

## 5. Chế độ HTTP dự phòng (chỉ để phát triển)

```powershell
.\scripts\stop-dev.ps1
.\scripts\start-dev.ps1 -Http     # địa chỉ http://localhost:5173
```

> **Chế độ HTTP KHÔNG đáp ứng NFR03 / TC37.** Chỉ dùng khi cần gỡ lỗi, không dùng khi nghiệm thu hay demo.

Để quay lại HTTPS:

```powershell
.\scripts\stop-dev.ps1
.\scripts\start-dev.ps1
```

## 6. Chế độ demo trên CSDL riêng

Xem chi tiết trong [KICH-BAN-DEMO.md](KICH-BAN-DEMO.md). Tóm tắt:

```powershell
.\scripts\stop-dev.ps1 -Only backend
.\scripts\start-dev.ps1 -Demo                    # dùng CSDL demo (tạo bản sao nếu chưa có)
.\scripts\start-dev.ps1 -Demo -ResetDemo         # tạo lại CSDL demo từ CSDL thật
.\scripts\demo-simulator.ps1 --interval 5 --profile XE04=critical
```

- **Vị trí CSDL demo:** `%LOCALAPPDATA%\FreshTrack\demo\freshtrack-demo.db`.
- **Cách tạo bản sao:** dùng SQLite Backup API, mở CSDL thật ở chế độ chỉ đọc. CSDL thật không bị ghi.
- **Bảo vệ CSDL thật:** `demo-simulator.ps1` từ chối chạy nếu không xác nhận được backend đang dùng CSDL demo.

**Quay về vận hành bình thường:**

```powershell
.\scripts\stop-dev.ps1 -Only backend
.\scripts\start-dev.ps1
```

`status-dev.ps1` khi đó phải hiện `CSDL đang dùng: thật ...`.

## 7. Xử lý sự cố

| Hiện tượng | Cách xử lý |
|---|---|
| `start-dev.ps1` báo "đang chạy ở chế độ HTTP, khác chế độ yêu cầu HTTPS" | Chạy `stop-dev.ps1` rồi `start-dev.ps1`. Nếu dịch vụ mở bằng tay: `stop-dev.ps1 -IncludeManual` |
| "Backend đang chạy với CSDL demo, khác yêu cầu (CSDL thật)" | `stop-dev.ps1 -Only backend` rồi `start-dev.ps1` |
| "Chứng chỉ HTTPS chưa hợp lệ" | Chạy `python scripts\freshtrack_certs.py check` để xem lỗi. Chạy lại `start-dev.ps1` để script tự sửa |
| "Cổng … đang bị tiến trình khác dùng" | Tắt chương trình đang dùng cổng đó. Script không tự tắt tiến trình lạ |
| Trình duyệt báo không riêng tư | Xem mục 4.1 |
| Đăng nhập không được dù đúng mật khẩu | Kiểm tra địa chỉ bắt đầu bằng `https://` |

## 8. Bộ mô phỏng gửi qua HTTPS

Mặc định bộ mô phỏng gửi qua MQTT (cổng 1884, có xác thực). Khi chọn gửi qua HTTPS, cần chỉ cho Python tin CA cục bộ bằng biến `SSL_CERT_FILE`. Không có lựa chọn tắt kiểm tra chứng chỉ.

```powershell
$env:SSL_CERT_FILE = "$env:LOCALAPPDATA\FreshTrack\certs\ca.pem"
.\.venv\Scripts\python.exe simulator\sensor_sim.py --transport http --api https://127.0.0.1:8000
```

`demo-simulator.ps1` tự đặt các giá trị này khi chạy ở chế độ demo.

> Bộ mô phỏng ghi vào CSDL mà backend đang dùng. Khi trình diễn, hãy dùng chế độ demo để không ghi vào CSDL thật.
