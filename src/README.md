# EAI Lab chủ đề 05

Nhập môn Tích hợp hệ thống — lớp RIPT1305-20261-01 — nhóm 20: Lê Đình Thành (B24DCCC251, nhóm trưởng), Nguyễn Văn Duy (B24DCCC095), Nguyễn Trọng Đạt (B24DCCC056).

Demo **Point-to-Point và Hub-and-Spoke** cho cùng luồng đăng ký học phần. Academic, LMS, Finance, Notification và Hub chạy bằng các tiến trình HTTP độc lập; mỗi dịch vụ lưu SQLite riêng. Giao diện điều khiển chạy tại **http://127.0.0.1:8765**.

## Chạy nhanh

Yêu cầu: Python 3.12 trở lên, công cụ tạo virtual environment/pip; Internet khi cài thư viện lần đầu. Sau khi cài, demo và toàn bộ giao diện chạy cục bộ. Không cần sudo, Docker, MySQL hoặc khóa API.

```bash
cd src                      # thư mục chứa README này
python3 scripts/setup.py
.venv/bin/python scripts/manage.py start
```

Trên Windows dùng `python scripts/setup.py`, sau đó `.venv\Scripts\python scripts\manage.py start`. Chưa kiểm chứng trên Windows; kết quả kiểm thử bàn giao được thực hiện trên Linux và Python 3.12.

```bash
.venv/bin/python scripts/manage.py status
.venv/bin/python scripts/manage.py stop
```

`start` chạy nền, kiểm tra độ sẵn sàng của cả 5 dịch vụ. `stop` xác minh đúng tiến trình do lần khởi động này tạo trước khi dừng. Không chạy thêm `uvicorn --reload` hoặc nhiều worker trên cùng bộ dữ liệu. Khi tắt, các CSDL vẫn được giữ.

## Kịch bản demo

1. Mở URL, chọn Point-to-Point, đăng ký `SV001 / INT105`: 2 cạnh thực tế, LMS và Finance có bản ghi.
2. Chuyển Hub-and-Spoke, đăng ký cùng dữ liệu: 3 cạnh; số tiền giống P2P.
3. Bật Notification riêng ở từng chế độ; xem diff cấu hình, dùng `SV002` để tạo yêu cầu mới. Số cạnh lần lượt 3 và 4.
4. Dừng Hub bằng nút trên giao diện; PID mất và tiến trình thật dừng. Chế độ Hub với `SV003` thất bại, P2P cùng dữ liệu vẫn hoạt động.
5. Khởi động Hub, chuyển về chế độ Hub và dùng **Thử lại cùng event ID**. Kết quả thành công, đích không tạo bản ghi trùng.
6. Dùng **Khôi phục dữ liệu thực hành** để xóa dữ liệu demo và đưa hai cấu hình về v1. Thao tác có xác nhận.

Học phí INT105 là 3 × 500.000 = 1.500.000 VND. Finance chỉ tạo nghĩa vụ, trạng thái luôn chưa thanh toán. Notification chỉ xác nhận đã tiếp nhận yêu cầu. Dữ liệu 20 sinh viên là giả lập.

## Cổng và trách nhiệm

| Thành phần | Cổng mặc định | Trách nhiệm |
|---|---:|---|
| Console | 8765 | Giao diện, vòng đời tiến trình, tổng hợp dữ liệu quan sát |
| Academic | 8766 | Xác minh sinh viên/học phần, lưu yêu cầu, gửi trực tiếp hoặc qua Hub |
| LMS | 8767 | Ghi danh và chống ghi trùng event |
| Finance | 8768 | Tạo khoản học phí chưa thanh toán |
| Notification | 8769 | Lưu thông báo giả lập, không gửi ra ngoài |
| Hub | 8770 | Quản lý tuyến và chuyển tiếp sự kiện |

Đổi cổng bằng `DEMO_PORT` trước lệnh start; các dịch vụ dùng 5 cổng kế tiếp. Dùng cùng biến khi status/stop. `DEMO_DATA_DIR` thay thư mục runtime. `DEMO_HTTP_TIMEOUT` là timeout kết nối/đọc của mỗi đích, mặc định 2 giây; lời gọi đến Hub có ngân sách lớn hơn để bao phủ fanout tuần tự. Đây không phải cam kết độ trễ đầu cuối.

## API chính

| Dịch vụ | API |
|---|---|
| Academic | `GET /catalog`, `POST /registrations`, `GET /registrations`, `POST /registrations/{event_id}/retry`, `GET /topology` |
| Hub | `POST /events`, `GET /topology` |
| LMS, Finance, Notification | `POST /events`, `GET /records` |
| Mọi dịch vụ | `GET /health`, `GET /traces`, `POST /demo/behavior` |
| Console | `GET /api/state`, `POST /api/register`, `POST /api/retry/{event_id}`, `POST /api/config`, `POST /api/services/{role}/{start hoặc stop}`, `POST /api/reset` |

Ví dụ gửi tới Academic:

```json
{"student_id":"SV001","course_id":"INT105","mode":"p2p"}
```

Response gồm `event`, `state`, `attempt`, `deliveries`. `completed` nghĩa tất cả đích thành công hoặc xác nhận trùng; `partial` nghĩa có đích thành công và có đích lỗi; `failed` nghĩa các đích đều thất bại có xác nhận hoặc không kết nối được; `uncertain` nghĩa không có xác nhận thành công và có kết quả chưa rõ. `interrupted` đánh dấu Academic bị dừng khi đang xử lý. Timeout có thể xảy ra sau khi đích ghi dữ liệu, nên cần retry cùng event ID và xem trạng thái từng đích. Không suy ra hoàn tất nghiệp vụ chỉ từ HTTP 2xx. `route_snapshot` và `expected_edges` mô tả tuyến của chính event; cấu hình hiện tại chỉ áp dụng cho event mới (hoặc lần đầu Hub nhận event).

Academic trả 201 khi tạo yêu cầu hoàn tất/một phần, 503 khi tích hợp thất bại hoặc chưa xác định kết quả; retry trả 200 hoặc 503. Đầu vào sai trả 422, không có sinh viên/học phần trả 404, đăng ký trùng cùng mode/sinh viên/học phần/học kỳ trả 409. Receiver trả 201 khi tạo mới, 200 khi event trùng cùng payload, 409 khi cùng ID nhưng payload khác.

## Notification và cách đếm kết nối

`config/academic.routes.json` và `config/hub.routes.json` là cấu hình v1. Hai tệp `.v2.json` thể hiện thêm tuyến Notification. Khi chạy, bản cấu hình hoạt động nằm trong `.runtime/config/`; giao diện ghi thay đổi vào file tương ứng. Dịch vụ Notification và adapter nhận event đã có trong bản demo; thao tác mở rộng là kích hoạt tuyến tới dịch vụ đã chuẩn bị, không giả định đang tạo một sản phẩm mới từ đầu.

- P2P thay tuyến thuộc Academic; Hub-mode thay tuyến thuộc Hub. Academic không đọc cấu hình tuyến của Hub.
- Retry dùng snapshot tuyến đã nhận: P2P chụp lúc Academic tạo yêu cầu; Hub chụp lần đầu Hub thực sự nhận event. Nếu Hub dừng trước khi nhận, lần phục hồi đầu tiên dùng cấu hình Hub tại thời điểm đó.
- Đếm các cặp nguồn→đích duy nhất trong trace theo event ID, đối chiếu với cấu hình. Loại trừ console, health check, lượt trả response và retry lặp cùng cạnh.
- Fanout thực tế có 2/3 cạnh trước và 3/4 cạnh sau thêm Notification. Hub thêm một hop. Công thức full mesh `n(n−1)/2` chỉ là mô hình lý thuyết đầy đủ các cặp vô hướng; demo này không triển khai full mesh.

## Chạy kiểm thử

```bash
.venv/bin/python -m pytest tests -q --ignore=tests/acceptance   # domain + tích hợp tiến trình thật
.venv/bin/python -m pytest tests/acceptance -v                  # nghiệm thu theo đề
```

Test tích hợp khởi động bộ tiến trình riêng trên cổng 18765–18770, bộ nghiệm thu dùng 28765–28770; cả hai dùng thư mục tạm và tự dừng khi xong, không đụng dữ liệu của demo đang mở. Các cổng này phải trống. Bộ nghiệm thu ghi số liệu đo vào `.runtime/acceptance/` (`metrics.json`, `ACCEPTANCE_REPORT.md`).

Import hai tệp trong `postman/` vào Postman, chọn environment Topic 05 Local, rồi chạy collection trên dữ liệu đã reset. Request đầu collection reset dữ liệu. Các request điều khiển dừng/bật Hub có tác động thật tới demo cục bộ.

## Cấu trúc thư mục

- `app/`: domain, SQLite, giao tiếp HTTP, dịch vụ, supervisor và giao diện.
- `config/`: cấu hình tuyến v1/v2.
- `scripts/`: `setup.py` (tạo `.venv`, cài thư viện) và `manage.py` (start/status/stop).
- `tests/`: kiểm thử domain, tích hợp tiến trình thật và nghiệm thu theo đề.
- `postman/`: collection và environment Postman.

Báo cáo (PDF, Word), video demo và file phân công nằm ở thư mục cha, cạnh `src/`.

## Giới hạn và sử dụng khi bảo vệ

Đây là mô hình thực hành cục bộ. Các endpoint điều khiển tiến trình và reset chỉ dành cho máy demo; không đưa nguyên trạng lên Internet. Không có broker, outbox, giao dịch phân tán hoặc tự giao lại sau phục hồi. Academic giữ yêu cầu để người dùng retry thủ công. Hub là điểm phụ thuộc tập trung; P2P không đi qua Hub nên không bị ảnh hưởng khi Hub dừng. Kết quả này không chứng minh P2P tốt hơn trong mọi loại lỗi.

Độ trễ hiển thị là quan sát trên loopback, không dùng để kết luận hiệu năng sản xuất. Các dịch vụ dùng chung một máy; đây là độc lập về tiến trình và CSDL, chưa phải triển khai trên các máy riêng.

Công cụ AI đã dùng: Codex hỗ trợ triển khai và tạo hồ sơ; Claude góp ý thiết kế và review độc lập. Nhóm tự kiểm tra, luyện demo và giải thích từng phần theo quy định sử dụng AI của học phần.
