# Phân công nhiệm vụ: Nhóm 20, Chủ đề 05

**Học phần:** Nhập môn Tích hợp hệ thống. **Lớp:** RIPT1305-20261-01.
**Đề tài:** So sánh kiến trúc Point-to-Point và Hub-and-Spoke trong EAI.

## 1. Chia việc

| Thành viên | Mã SV | Code và kiểm thử | Phần báo cáo |
|---|---|---|---|
| **Lê Đình Thành** (nhóm trưởng) | B24DCCC251 | Điều phối, chốt hợp đồng sự kiện. Phụ trách Academic, chế độ P2P và đếm kết nối | Chương 1, 2; sơ đồ P2P; mục số kết nối |
| **Nguyễn Văn Duy** | B24DCCC095 | LMS, Finance, dữ liệu giả lập, chống ghi trùng, kiểm thử pytest, Postman | Chương 5; bảng lỗi và ngoại lệ |
| **Nguyễn Trọng Đạt** | B24DCCC056 | Integration Hub, Notification, bàn điều khiển, dừng và phục hồi Hub | Chương 3, 4, 6; sơ đồ Hub; ảnh, video; biên tập |

**Kiểm tra chéo:** Thành rà cách tính học phí và chống ghi trùng. Duy rà định tuyến và xử lý lỗi của Hub. Đạt cài lại toàn bộ trên máy mình theo `src/README.md`.

## 2. Phân vai khi bảo vệ (khoảng 10 phút)

Mỗi người trình diễn một phần **không phải phần mình làm**.

| Thời lượng | Người trình bày | Nội dung |
|---|---|---|
| 0:00–1:30 | Thành | Bài toán, 3 ứng dụng, hai sơ đồ kiến trúc, cách đếm cạnh |
| 1:30–3:30 | Duy | Demo P2P (`SV001/INT105`): 2 cạnh. Bật Notification: sửa Academic, thành 3 cạnh |
| 3:30–5:30 | Đạt | Demo Hub, cùng dữ liệu: 3 cạnh. Bật Notification: chỉ sửa Hub, thành 4 cạnh, PID các app khác không đổi |
| 5:30–7:30 | Thành | Dừng Hub: chế độ Hub thất bại, P2P vẫn chạy. Bật lại Hub, thử lại cùng event ID: hoàn tất, không ghi trùng |
| 7:30–9:00 | Duy | Bảng số kết nối, so sánh n(n−1)/2 với n, kết quả kiểm thử, hạn chế |
| 9:00–10:00 | Đạt | Kết luận: khi nào chọn P2P, khi nào chọn Hub |

## 3. Việc cả nhóm phải xong trước buổi bảo vệ

1. Mỗi người tự cài và chạy demo trên máy mình theo hướng dẫn trong `src/README.md`.
2. Tập ít nhất hai lượt. Lượt hai đổi vai vòng tròn: Thành → Duy → Đạt → Thành.
3. Ai cũng phải giải thích được toàn bộ kiến trúc, luồng dữ liệu, lỗi và phục hồi, không chỉ phần mình.
4. Trước giờ bảo vệ: chạy `manage.py start`, bấm **Khôi phục dữ liệu thực hành**, mở sẵn báo cáo và video dự phòng.
