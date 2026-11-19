# Dữ liệu mẫu giả lập

Toàn bộ dữ liệu trong thư mục này là **giả lập**, không phải địa điểm hay số liệu thật của doanh nghiệp.

| File | Nội dung |
|---|---|
| `kho_cua_hang.csv` | 1 kho trung tâm và 18 cửa hàng, tọa độ giả lập trong khu vực Ninh Kiều, Cần Thơ (C03) |
| `xe.csv` | 4 xe, mỗi xe tải trọng 1.000 kg (giả định đã thống nhất, chỉnh sửa được) |
| `nhu_cau.csv` | Nhu cầu 18 cửa hàng, từ 110 đến 210 kg, tổng 2.850 kg |
| `nhu_cau_co_loi.csv` | File có lỗi để minh họa TC02: thiếu trường, sai định dạng, nhu cầu âm, cửa hàng không tồn tại |

Giả định:

- Đơn vị nhu cầu và tải trọng là kg (BRULE01 (5)).
- Tổng tải trọng 4.000 kg lớn hơn tổng nhu cầu 2.850 kg (A01).
- Bộ dữ liệu được chốt trước khi đo KPI và không chỉnh để đạt KPI.
- Hệ thống tự nạp ba file đầu khi CSDL chưa có dữ liệu phân phối. Dữ liệu đã có không bị ghi đè.

Định dạng: UTF-8, phân cách bằng dấu phẩy. Cũng chấp nhận dấu chấm phẩy với dấu phẩy thập phân (định dạng Excel tiếng Việt).
