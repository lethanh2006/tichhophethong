# Tóm tắt luồng và code: Chủ đề 05, Nhóm 20

Tài liệu ôn bảo vệ, đi từ bài toán → luồng dữ liệu → từng hàm trong code. Dùng để tự đọc hiểu, và để dán làm ngữ cảnh cho Gemini (hoặc trợ lý AI khác) khi luyện hỏi đáp.

- **Đề tài:** So sánh kiến trúc Point-to-Point (P2P) và Hub-and-Spoke trong EAI.
- **Lớp:** RIPT1305-20261-01, nhóm 20. **GVHD:** Nguyễn Huy Trung.
- **Thành viên:** Lê Đình Thành (B24DCCC251, nhóm trưởng), Nguyễn Văn Duy (B24DCCC095), Nguyễn Trọng Đạt (B24DCCC056).
- Mã nguồn nằm trong `src/`. Mọi tên file dưới đây tính từ `src/`.

---

## 0. Cách dùng với Gemini

Dán đoạn sau vào đầu cuộc trò chuyện, rồi dán **toàn bộ file này** ngay bên dưới:

```text
Bạn là trợ lý giúp nhóm sinh viên ôn bảo vệ bài tập lớn môn Nhập môn Tích hợp hệ thống.
Đề tài: so sánh kiến trúc Point-to-Point và Hub-and-Spoke trong EAI, có demo chạy thật.
Tài liệu bên dưới mô tả chính xác hệ thống, luồng dữ liệu, mã nguồn và số liệu đo.

Quy tắc:
1. Chỉ trả lời dựa trên tài liệu. Nếu tài liệu không có thông tin, nói rõ "tài liệu không nêu",
   không tự bịa số liệu, tên hàm hay kết quả.
2. Trả lời bằng tiếng Việt, ngắn gọn như khi trả lời giảng viên: ý chính trước, rồi bằng chứng
   (tên hàm, file, số liệu, mã kiểm thử AT).
3. Khi tôi nói "hỏi tôi", hãy đóng vai giảng viên: hỏi lần lượt từng câu, chờ tôi trả lời,
   rồi chấm và sửa câu trả lời của tôi.
4. Nếu câu hỏi bẫy (ví dụ "Hub luôn ít kết nối hơn"), chỉ ra chỗ sai trước khi trả lời.
```

Gợi ý câu lệnh luyện tập:

- "Giải thích luồng đăng ký ở chế độ Hub, kèm tên hàm theo thứ tự."
- "Hỏi tôi 10 câu khó nhất về chống ghi trùng và thử lại."
- "Nếu thầy hỏi vì sao Hub nhiều cạnh hơn P2P trong demo thì trả lời thế nào?"

---

## 1. Tóm tắt trong một trang

**Bài toán.** Sinh viên đăng ký học phần trên hệ thống đào tạo **Academic**. Thông tin phải đến:

- **LMS**: ghi danh vào lớp học phần.
- **Finance**: tạo khoản học phí = số tín chỉ × 500.000 đ, trạng thái chưa thanh toán.
- **Notification** (thêm ở phiên bản v2): ghi thông báo "đã tiếp nhận yêu cầu".

Cùng một luồng được chạy theo **hai kiến trúc** trên cùng hệ thống, để so sánh bằng số liệu đo thật:

| | Point-to-Point | Hub-and-Spoke |
|---|---|---|
| Academic gửi tới | Từng đích trực tiếp | Chỉ Integration Hub |
| Ai giữ bảng tuyến | Academic (`academic.routes.json`) | Hub (`hub.routes.json`) |
| Số cạnh v1 → v2 (thêm Notification) | 2 → 3 | 3 → 4 |
| Thêm Notification phải sửa | Academic (ứng dụng nghiệp vụ nguồn) | Chỉ Hub; PID Academic, LMS, Finance không đổi |
| Khi Hub ngừng | Không ảnh hưởng: `completed` | Mọi luồng qua Hub thất bại: `failed`, HTTP 503 |
| Độ trễ trung bình (20 yêu cầu, loopback) | 86,6 ms (trung vị 79,2; p95 108,2) | 121,6 ms (trung vị 119,8; p95 155,4) |
| Phục hồi | Thử lại cùng `event_id`, không ghi trùng | Như P2P, sau khi Hub chạy lại |

**Kết luận chính.**

1. Với luồng **một nguồn tới k đích**, P2P có k cạnh, Hub có k + 1 cạnh, nên ở demo Hub nhiều hơn 1 cạnh. Lợi thế số kết nối của Hub (n so với n(n−1)/2) chỉ xuất hiện khi **nhiều hệ thống trao đổi chéo**.
2. Lợi ích đo được của Hub là **vị trí thay đổi**: thêm hệ thống chỉ sửa Hub, không chạm ứng dụng nghiệp vụ.
3. Cái giá của Hub là **điểm lỗi tập trung** và thêm một chặng mạng.
4. Mã sự kiện bất biến (`event_id`) cộng bên nhận chống ghi trùng giúp thử lại an toàn ở cả hai kiến trúc.

**Kiểm thử:** 46/46 ca pytest đạt (31 kiểm thử hệ thống + 15 kiểm thử nghiệm thu AT01–AT15). Postman: 32/32 assertion trên 17 request.

---

## 2. Hệ thống chạy thật gồm những gì

### 2.1. Tiến trình và cổng

Cổng gốc lấy từ biến `DEMO_PORT` (mặc định 8765), các dịch vụ lấy cổng gốc + 1..5 (`app/settings.py`, biến `PORTS`).

| Tiến trình | Lệnh chạy | Cổng | CSDL |
|---|---|---|---|
| Bàn điều khiển (console) | `python -m app.console` | 8765 | Không có |
| Academic | `python -m app.worker academic` | 8766 | `.runtime/data/academic.db` |
| LMS | `python -m app.worker lms` | 8767 | `.runtime/data/lms.db` |
| Finance | `python -m app.worker finance` | 8768 | `.runtime/data/finance.db` |
| Notification | `python -m app.worker notification` | 8769 | `.runtime/data/notification.db` |
| Integration Hub | `python -m app.worker hub` | 8770 | `.runtime/data/hub.db` |

- **Cùng một file code `app/worker.py`** cho cả 5 dịch vụ. Hàm `create_app(role)` chỉ đăng ký endpoint hợp với vai trò. Mỗi vai trò là **tiến trình riêng, cổng riêng, CSDL riêng**.
- Console **không nằm trên đường đi của dữ liệu nghiệp vụ**. Nó chỉ bật/tắt tiến trình, chuyển yêu cầu của người dùng tới Academic, gom dữ liệu để hiển thị, đổi cấu hình tuyến và reset.
- Giao tiếp giữa các dịch vụ: **HTTP POST, JSON, đồng bộ**, thư viện `httpx`. Cả hai kiến trúc dùng chung module gửi `app/transport.py`, nên cơ chế truyền và chính sách lỗi giống hệt nhau. Nhờ vậy phép so sánh công bằng.

### 2.2. Thư mục dữ liệu khi chạy (`src/.runtime/`)

Đổi được bằng biến `DEMO_DATA_DIR`.

- `config/academic.routes.json`, `config/hub.routes.json`: bảng tuyến **đang chạy**. Lần đầu được chép từ bản mẫu v1 trong `src/config/`.
- `data/<role>.db`: CSDL SQLite của từng dịch vụ, chế độ WAL.
- `logs/<role>.log`, `console.log`: log tiến trình.
- `console.json`: PID và mã phiên của console, để `manage.py stop` chỉ dừng đúng tiến trình mình tạo.

### 2.3. Biến môi trường

| Biến | Mặc định | Tác dụng |
|---|---|---|
| `DEMO_PORT` | 8765 | Cổng console; 5 dịch vụ lấy 5 cổng tiếp theo |
| `DEMO_DATA_DIR` | `src/.runtime` | Nơi chứa CSDL, cấu hình đang chạy, log |
| `DEMO_HTTP_TIMEOUT` | 2 (giây) | Thời gian chờ mỗi lời gọi tới đích. Lời gọi tới Hub chờ `TIMEOUT*4+1` = 9 giây vì Hub còn phải gửi tiếp |
| `DEMO_INSTANCE` | sinh ngẫu nhiên | Mã phiên do `manage.py` tạo, để nhận đúng console của mình |
| `DEMO_PARENT_PID` | PID console | Supervisor truyền cho tiến trình con; con tự thoát nếu console chết |

---

## 3. Mô hình dữ liệu

### 3.1. Dữ liệu giả lập (`app/domain.py`)

- `STUDENTS`: 20 sinh viên `SV001`–`SV020`, tên giả, lớp D24CQCN01-B. Không dùng dữ liệu cá nhân thật.
- `COURSES`:

| Mã | Tên | Tín chỉ | Đơn giá | Học phí |
|---|---|---:|---:|---:|
| INT105 | Nhập môn tích hợp hệ thống | 3 | 500.000 | 1.500.000 đ |
| INT102 | Cơ sở dữ liệu | 3 | 500.000 | 1.500.000 đ |
| INT108 | Lập trình Web | 4 | 500.000 | 2.000.000 đ |

### 3.2. Yêu cầu đầu vào: `RegistrationRequest`

```text
student_id : chuỗi khớp ^SV\d{3}$
course_id  : chuỗi khớp ^INT\d{3}$
mode       : "p2p" | "hub"
extra='forbid' → trường lạ bị từ chối
```

Sai định dạng → FastAPI trả **422** ngay, chưa có lời gọi tích hợp nào. Đúng định dạng nhưng không có trong dữ liệu (ví dụ `SV099`) → `build_event` ném `KeyError` → Academic trả **404**.

### 3.3. Sự kiện chuẩn: `Event` (canonical event)

Hợp đồng dữ liệu dùng chung. Academic tạo ra; Hub, LMS, Finance, Notification đều nhận đúng định dạng này.

```text
event_id       : UUID, sinh MỘT lần cho mỗi yêu cầu (uuid4), giữ nguyên khi thử lại
event_type     : "registration.submitted"
schema_version : "1.0"
mode           : "p2p" | "hub"
student_id, student_name, course_id, course_name
semester       : "2026-1"
credits        : số nguyên 1..10
unit_price     : số nguyên 0..10.000.000
created_at     : thời điểm tạo (UTC, ISO 8601)
amount         : thuộc tính tính ra = credits × unit_price
```

- `extra='forbid'`: trường lạ bị từ chối ở mọi điểm nhận.
- `frozen=True`: event không sửa được sau khi tạo.
- Event mang **đủ thông tin** (tên SV, tên học phần, tín chỉ, đơn giá) nên bên nhận không cần gọi ngược Academic.

### 3.4. Bảng SQLite (`app/storage.py`, lớp `Store`)

Mỗi dịch vụ có file CSDL riêng, nhưng dùng chung cấu trúc bảng. Mỗi vai trò chỉ dùng phần bảng của mình.

| Bảng | Dùng ở | Khóa và ràng buộc | Nội dung |
|---|---|---|---|
| `received` | LMS, Finance, Notification | Khóa chính `(mode, event_id)`. Chỉ mục duy nhất `received_business` trên `(mode, student_id, course_id, semester)` | Event đã nhận, `hash` SHA-256 của nội dung, bản ghi nghiệp vụ |
| `registrations` | Academic | Khóa chính `event_id`. `UNIQUE(mode, student_id, course_id, semester)` | Yêu cầu đăng ký, danh sách đích, phản hồi mới nhất |
| `routes` | Hub | Khóa chính `(mode, event_id)` | **Ảnh chụp tuyến**: danh sách đích đã chốt cho từng event, kèm hash |
| `traces` | Mọi dịch vụ | id tự tăng | Nhật ký từng lời gọi HTTP nghiệp vụ |

Bản ghi nghiệp vụ tạo tại đích (`Store.receive`):

- LMS: `enrollment_status = 'enrolled'`.
- Finance: `amount`, `paid = 0`, `payment_status = 'unpaid'`.
- Notification: `message = "Đã tiếp nhận yêu cầu đăng ký <course> của <student>."`

Vì khóa nghiệp vụ có cả `mode`, cùng `SV001 / INT105` gửi được một lần ở P2P và một lần ở Hub. Nhờ đó so sánh hai kiến trúc trên cùng dữ liệu.

### 3.5. File tuyến

```json
{"owner": "academic", "version": "v1", "targets": ["lms", "finance"]}
{"owner": "hub",      "version": "v1", "targets": ["lms", "finance"]}
```

v2 = thêm `"notification"` vào `targets`. Bản mẫu nằm ở `src/config/` (`*.routes.json` là v1, `*.routes.v2.json` là v2). Bản đang chạy nằm ở `.runtime/config/`.

---

## 4. Các luồng chi tiết, từng bước, kèm tên hàm

Ký hiệu: `file → hàm`. Mọi lời gọi nghiệp vụ đi qua `transport.send_event`, và mỗi lần gửi ghi một dòng trace.

### 4.1. Khởi động demo

1. `scripts/setup.py`: tạo `.venv` trong `src/` rồi cài `requirements.txt`.
2. `scripts/manage.py start` → `main()`:
   - Sinh mã phiên `DEMO_INSTANCE`, chạy `python -m app.console` làm tiến trình nền (phiên riêng).
   - Ghi PID và mã phiên vào `.runtime/console.json`.
   - Gọi `/health` của console tới khi thấy đúng mã phiên.
3. `app/console.py → lifespan`:
   - `topology.read_routes('p2p')`, `read_routes('hub')`: bảo đảm có file tuyến (chưa có thì chép bản v1).
   - `Supervisor.start_all()`: bật lần lượt 5 dịch vụ.
4. `app/supervisor.py → Supervisor.start(role)`:
   - Cổng đã bị chương trình khác chiếm → báo lỗi, không bật.
   - `subprocess.Popen([python, -m, app.worker, role])` với `DEMO_PARENT_PID` = PID console.
   - Chờ tối đa khoảng 10 giây tới khi `GET /health` trả **đúng PID của tiến trình vừa tạo** (tránh nhầm tiến trình lạ trên cùng cổng).
5. `app/worker.py` (khối `__main__`):
   - Trên Linux, chạy luồng `watch_parent`: console chết thì tự gửi SIGTERM cho mình, không để tiến trình mồ côi.
   - `uvicorn.run(create_app(role), port=PORTS[role])`.
6. `create_app(role)`:
   - Mở `Store(.runtime/data/<role>.db)`.
   - Riêng Academic: `store.mark_interrupted()` chuyển các yêu cầu còn `pending`/`in_progress` (do lần trước bị dừng giữa chừng) sang `interrupted`.
   - Tạo `lock` (asyncio) và `behavior` (công tắc mô phỏng lỗi).

Dừng: `manage.py stop` chỉ dừng khi PID, mã phiên và thư mục gốc khớp với `console.json`. Gửi SIGTERM cho console → `lifespan` gọi `Supervisor.stop_all()` → dừng 5 dịch vụ theo thứ tự ngược (Hub trước, Academic sau).

### 4.2. Đăng ký ở chế độ P2P (SV001 / INT105)

1. Giao diện (`app/static/app.js`, form submit) → `POST /api/register` `{student_id, course_id, mode:"p2p"}`.
2. `console.py → register` lấy `manager.lock`, gọi `forward('/registrations')` → `POST http://127.0.0.1:8766/registrations`.
3. `worker.py → register` (Academic):
   1. `domain.build_event(value)`: tra SV và học phần, sinh `event_id = uuid4()`, tạo `Event`.
   2. Lấy `lock` của Academic (xử lý lần lượt từng yêu cầu).
   3. `targets = read_routes('p2p')['targets']` → `['lms', 'finance']`. **Academic tự biết danh sách đích.**
   4. `store.create_registration(event, targets)`: lưu yêu cầu trạng thái `pending` **trước khi gửi**. Trùng khóa nghiệp vụ → `Conflict` → HTTP 409 kèm `existing_event_id`.
   5. `deliver(event, targets, attempt=1)`.
4. `worker.py → deliver` (Academic):
   1. Snapshot của P2P = `{owner:'academic', targets, version}`.
   2. `store.save_response(... state:'in_progress' ...)`.
   3. `transport.fanout(store, 'academic', targets, event, attempt)`.
5. `transport.fanout`: gửi **lần lượt** tới từng đích bằng `send_event`, rồi `delivery_state(...)` gộp trạng thái.
6. `transport.send_event(store, 'academic', 'lms', event, 1)`:
   - `POST http://127.0.0.1:8767/events`, body = event, header `X-Event-ID`, `X-Attempt: 1`, `X-Caller: academic`.
   - Phân loại kết quả (bảng ở mục 5), đo `duration_ms`, ghi trace `direction:'outbound'` vào CSDL của Academic.
7. `worker.py → receive` (LMS, tương tự Finance):
   1. Nếu `fail_before_write` đang bật → 503.
   2. `store.receive(event, 'lms')`: chống ghi trùng (mục 4.8), ghi bản ghi `enrolled`.
   3. Ghi trace `direction:'inbound'`, `source = X-Caller` (= `academic`).
   4. Trả **201** nếu ghi mới, **200** nếu là bản trùng.
8. Quay về `deliver`: tính `expected_edges` = academic→lms, academic→finance; lưu phản hồi cuối qua `save_response`.
9. Academic trả **201** (`completed`). Console trả nguyên phản hồi cho giao diện.

Kết quả: 2 cạnh. Finance ghi `amount = 1.500.000`, `payment_status = unpaid`.

### 4.3. Đăng ký ở chế độ Hub (cùng SV001 / INT105)

Bước 1–3.2 giống P2P, khác ở chỗ:

1. Academic: `targets = ['hub']`. **Academic không biết LMS hay Finance ở đâu**, đây là chỗ giảm phụ thuộc.
2. `deliver`, nhánh Hub: `send_event(store, 'academic', 'hub', event, attempt)` → `POST http://127.0.0.1:8770/events`, chờ tối đa 9 giây.
3. `worker.py → route` (Hub):
   1. Chỉ nhận `mode == 'hub'`, sai → 422.
   2. `store.snapshot_targets(event, read_routes('hub')['targets'])`: **chụp tuyến**.
      - Lần đầu thấy event: lưu danh sách đích hiện tại vào bảng `routes`.
      - Lần sau (thử lại): dùng lại đúng danh sách đã lưu.
      - Cùng `event_id` mà khác nội dung → `Conflict` 409.
   3. Lấy `lock` của Hub, `fanout(store, 'hub', targets, event, X-Attempt)`: Hub gửi lần lượt tới LMS, Finance với `X-Caller: hub`.
   4. Trả `{state, deliveries, route_snapshot:{owner:'hub', targets, version}}` (HTTP 200).
4. `send_event` ở Academic kiểm tra phản hồi của Hub phải có `deliveries` (danh sách) và `state` hợp lệ, nếu không → `invalid_response`.
5. `deliver` lấy `state` và kết quả từng đích từ Hub, lưu `route_snapshot` của Hub. `expected_edges` = academic→hub, hub→lms, hub→finance.

Kết quả: 3 cạnh. Ở LMS/Finance, trace inbound ghi `source = hub`. Thời gian chặng Academic → Hub **đã bao gồm** thời gian Hub giao tới các đích, vì Hub giao đồng bộ rồi mới trả lời.

### 4.4. Kết nối thêm Notification

1. Giao diện: công tắc "Thêm Notification" → `POST /api/config {mode, notification:true}`.
2. `console.py → configure` → `topology.set_routes(mode, True)`:
   - P2P: viết lại tuyến của **Academic** (`owner:'academic'`, `version:'v2'`, targets thêm `notification`).
   - Hub: viết lại tuyến của **Hub**.
   - Ghi ra file tạm rồi `os.replace` (đổi tên nguyên tử), nên dịch vụ không bao giờ đọc phải file đang ghi dở.
   - Trả `before`, `after`, `changed_component`, `file` và `diff` (unified diff) để giao diện hiển thị.
3. Không cần khởi động lại tiến trình nào: Academic đọc tuyến ở **mỗi** yêu cầu (`read_routes('p2p')` trong `register`), Hub cũng vậy (`read_routes('hub')` trong `route`).
4. Gửi yêu cầu mới SV002 / INT105:
   - P2P: 3 cạnh, Academic có 3 lời gọi ra.
   - Hub: 4 cạnh, Academic vẫn 1 lời gọi ra.
5. Bằng chứng "Hub chỉ sửa Hub": diff chỉ ở `hub.routes.json`; PID của Academic, LMS, Finance không đổi; `/api/state` trả `service_code_sha256` (mã băm `worker.py`) không đổi, tức chỉ đổi cấu hình, không đổi code.
6. Yêu cầu cũ khi thử lại vẫn dùng danh sách đích đã chụp (v1), không tự thêm Notification.

Lưu ý trung thực: Notification được chuẩn bị sẵn, thao tác "thêm" là kích hoạt tuyến. Hệ thống thật thường phải sửa mã và triển khai lại. Số dòng cấu hình thay đổi ở hai kiến trúc như nhau; khác nhau ở **vị trí** thay đổi.

### 4.5. Hub ngừng và phục hồi (SV005 / INT108)

1. Nút "Dừng Hub" → `POST /api/services/hub/stop` → `Supervisor.stop('hub')`: gửi SIGTERM, chờ 5 giây, chưa thoát thì SIGKILL. **Tiến trình kết thúc thật**, cổng 8770 đóng, PID biến mất. Không phải cờ giả lập.
2. Gửi SV005 / INT108 ở chế độ Hub:
   - Academic vẫn `create_registration` thành công (yêu cầu và `event_id` được giữ).
   - `send_event(... 'hub' ...)` gặp `httpx.ConnectError` → kết quả `unreachable`.
   - `delivery_state([hop])` → `failed`. Academic trả **503**. Snapshot = `None`, `expected_edges` chỉ có academic→hub.
   - LMS, Finance, Notification vẫn chạy nhưng **không nhận được gì**.
3. Cùng lúc gửi ở chế độ P2P: `completed`, vì không đi qua Hub.
4. Nút "Khởi động Hub" → `Supervisor.start('hub')` → Hub chạy với **PID mới**.
5. Nút "Thử lại cùng event ID" → `POST /api/retry/{event_id}` → Academic `retry`:
   - `store.registration(event_id)` đọc lại event, targets, phản hồi trước.
   - `deliver(event, targets, attempt = trước + 1, known_snapshot = snapshot trước)`.
   - Hub nhận event **lần đầu**, nên chụp tuyến theo cấu hình hiện tại (có kiểm thử riêng cho trường hợp này), rồi giao tới các đích.
   - Kết quả lần gửi 2: `completed`, HTTP 200. Mỗi đích có **đúng 1 bản ghi**.
6. Nhật ký lọc theo `event_id` cho thấy hai lần gửi: lần 1 dừng ở chặng Academic → Hub, lần 2 đi hết các chặng.

Ý nghĩa: chứng minh **mức phụ thuộc vào Hub** (điểm lỗi tập trung), không chứng minh P2P bền hơn trong mọi loại lỗi. Khi một đích ngừng, cả hai kiến trúc đều chỉ hoàn tất một phần.

### 4.6. Một đích lỗi: trạng thái `partial` rồi thử lại (AT07, AT08)

1. Bật lỗi giả lập ở LMS: `POST <lms>/demo/behavior {"fail_before_write": true}`. LMS sẽ trả 503 **trước khi ghi**.
2. Gửi đăng ký: LMS → `rejected`, Finance → `delivered`. `delivery_state` → `partial`. Academic trả 201 (vì có đích thành công).
   - P2P: Academic tự ghi kết quả từng đích.
   - Hub: Hub trả kết quả từng đích cho Academic.
3. Tắt lỗi ở LMS, bấm thử lại cùng `event_id`: LMS ghi mới (201), Finance trả `duplicate` (200, không ghi thêm) → `completed`.

### 4.7. Hết thời gian chờ nhưng đích đã ghi: `timeout` / `uncertain` (AT15)

1. Bật `delay_seconds` ở một đích: đích **ghi xong rồi mới chờ**, giả lập "đã ghi nhưng phản hồi quá hạn".
2. Bên gửi gặp `httpx.TimeoutException` → kết quả `timeout` (không phải thất bại, vì đích có thể đã ghi).
3. Trạng thái tổng:
   - Có đích khác thành công → `partial`.
   - Không đích nào xác nhận và có kết quả chưa rõ (`timeout`, `unknown`, `invalid_response`) → `uncertain`, HTTP 503.
4. Cách xử lý đúng: thử lại cùng `event_id`. Đích đã ghi trả `duplicate`, không sinh bản ghi thứ hai.

Các trường hợp liên quan có kiểm thử riêng:

- Mất kết nối giữa lúc Hub đang fanout → `uncertain`.
- Ghi chưa được xác nhận và không có phản hồi → `uncertain`, không phải `failed`.

### 4.8. Chống ghi trùng và xử lý đồng thời

**Bên nhận chống ghi trùng** (idempotent receiver, `Store.receive`):

1. `BEGIN IMMEDIATE`: giành khóa ghi ngay đầu giao dịch, nên hai yêu cầu đồng thời không cùng lọt qua bước kiểm tra.
2. Tìm `(mode, event_id)` trong bảng `received`:
   - Có, cùng hash → trả `{duplicate: true}`, HTTP 200, không ghi thêm.
   - Có, khác hash (cùng `event_id`, nội dung khác) → `Conflict` → 409.
3. Chưa có → `INSERT`. Nếu trùng chỉ mục `received_business` (cùng chế độ, SV, học phần, học kỳ nhưng `event_id` khác) → 409.

`payload_hash(event)` = SHA-256 của JSON đã chuẩn hóa (`encode`: sắp xếp khóa, bỏ khoảng trắng). Nhờ đó phân biệt được "gửi lại đúng event cũ" với "cùng mã nhưng nội dung khác".

**Bên gửi**:

- Academic lưu yêu cầu **trước khi** gửi, và luôn thử lại bằng **cùng** `event_id`.
- Academic chặn trùng ở bảng `registrations` (`UNIQUE(mode, student_id, course_id, semester)`), trả 409 kèm `existing_event_id` để giao diện chọn lại yêu cầu cũ và cho thử lại.

**Tuần tự hóa** (để kết quả demo dễ quan sát):

- `lock` (asyncio) trong Academic: `register` và `retry` chạy lần lượt.
- `lock` trong Hub: các lần fanout chạy lần lượt.
- `manager.lock` trong console: đăng ký, thử lại, bật/tắt dịch vụ, đổi cấu hình và reset không chồng lên nhau.

### 4.9. Academic bị dừng giữa chừng

`deliver` ghi `in_progress` trước khi gửi. Nếu tiến trình Academic chết lúc đó, lần khởi động sau `mark_interrupted()` chuyển yêu cầu sang `interrupted`. Giao diện báo người dùng cần thử lại. Trạng thái này được lưu bền (có kiểm thử riêng).

### 4.10. Khôi phục dữ liệu thực hành (reset)

Nút "Khôi phục dữ liệu thực hành" → `POST /api/reset {"confirm": true}` (thiếu `confirm` → 422):

1. `Supervisor.stop_all()`: dừng hết dịch vụ trước, để không còn ai đang ghi.
2. Xóa `.runtime/data/<role>.db`, `.db-wal`, `.db-shm` của 5 dịch vụ.
3. `set_routes('p2p', False)`, `set_routes('hub', False)`: đưa hai bảng tuyến về v1.
4. `Supervisor.start_all()`: bật lại cả 5.

### 4.11. Đếm cạnh

- **Theo cấu hình**: `topology.topology(mode)`.
  - P2P: academic → mỗi đích.
  - Hub: academic → hub, cộng hub → mỗi đích.
- **Thực tế**: đếm các cặp nguồn → đích **duy nhất** trong trace của một `event_id`, chỉ tính lần giao thành công. Giao diện hiện "quan sát / kỳ vọng", so với `expected_edges` mà `deliver` tính.
- **Không tính**: lời gọi của console, health check, gói phản hồi, các lần thử lại lặp lại trên cùng cạnh.
- Console lấy trace từ **Academic và Hub**, hai nơi phát lời gọi, nên đủ mọi cạnh nghiệp vụ. Trace inbound ở đích dùng để đối chiếu bên gọi (`academic` hay `hub`).

### 4.12. Giao diện cập nhật thế nào

`app/static/app.js`:

- `refresh()` gọi `GET /api/state` mỗi 6 giây, và sau mỗi thao tác.
- Nếu đang chọn một yêu cầu, gọi thêm `GET /api/traces/{event_id}` để lấy đủ trace của nó.
- `render()` vẽ lại:
  - sơ đồ (`drawTopology`): nút đỏ nếu dịch vụ dừng;
  - danh sách dịch vụ, cổng, PID (`renderServices`);
  - kết quả từng đích (`renderResults`);
  - bản ghi tại đích (`renderRecords`);
  - nhật ký HTTP (`renderTraces`).
- `action(fn)`: khóa các nút khi đang xử lý. Gặp 409 có `existing_event_id` thì tự chọn yêu cầu cũ để người dùng bấm thử lại.

`GET /api/state` gọi **song song** `/health` của 5 dịch vụ, `/records` của 3 đích, `/registrations` của Academic, `/traces` của Academic và Hub. Dịch vụ nào đang dừng thì trả giá trị dự phòng (`fetch` với `fallback`), giao diện không bị treo.

---

## 5. Trạng thái và mã HTTP

### 5.1. Kết quả của MỘT lần gửi (`transport.send_event`)

| Kết quả | Khi nào | Coi là |
|---|---|---|
| `delivered` | Đích trả 2xx, ghi mới | Thành công |
| `duplicate` | Đích trả 2xx với `duplicate: true` (đã có từ trước) | Thành công |
| `rejected` | Đích trả lỗi (409 xung đột, 503 đích lỗi, 422…) | Thất bại chắc chắn |
| `unreachable` | `ConnectError` / `ConnectTimeout`: tiến trình đích đã dừng, cổng đóng | Thất bại chắc chắn |
| `timeout` | Quá thời gian chờ. **Đích có thể đã ghi** | Chưa rõ |
| `unknown` | Mất kết nối giữa chừng (`RequestError` khác) | Chưa rõ |
| `invalid_response` | Phản hồi sai định dạng (ví dụ Hub trả thiếu trường) | Chưa rõ |

### 5.2. Trạng thái của MỘT yêu cầu (`transport.delivery_state` và Academic)

| Trạng thái | Điều kiện | HTTP từ Academic |
|---|---|---|
| `pending` | Vừa lưu, chưa gửi | — |
| `in_progress` | Đang gửi | — |
| `completed` | Mọi đích thành công | 201 (lần đầu), 200 (thử lại) |
| `partial` | Có đích thành công, có đích lỗi | 201 / 200 |
| `uncertain` | Không đích nào xác nhận, có kết quả chưa rõ | 503 |
| `failed` | Tất cả thất bại chắc chắn | 503 |
| `interrupted` | Academic chết khi đang `pending`/`in_progress` | — (đặt lúc khởi động lại) |

### 5.3. Mã HTTP theo endpoint

| Endpoint | Mã trả về |
|---|---|
| Academic `POST /registrations` | 201 completed/partial; 503 failed/uncertain; 404 SV hoặc học phần không có; 409 trùng khóa nghiệp vụ (kèm `existing_event_id`); 422 sai định dạng |
| Academic `POST /registrations/{id}/retry` | 200 completed/partial; 503 failed/uncertain; 404 không có yêu cầu |
| Đích `POST /events` | 201 ghi mới; 200 trùng; 409 cùng `event_id` khác nội dung, hoặc trùng khóa nghiệp vụ; 503 đang bật lỗi giả lập; 422 event sai |
| Hub `POST /events` | 200 kèm `state`; 422 nếu `mode` khác `hub` hoặc event sai; 409 cùng `event_id` khác nội dung |
| Console `/api/register`, `/api/retry/{id}` | Giữ nguyên mã của Academic; 504 Academic quá hạn; 503 không kết nối được Academic; 502 Academic trả phản hồi sai |
| Console `/api/services/{role}/{start|stop}` | 200; 409 nếu cổng bị chiếm hoặc khởi động lỗi; 422 tên dịch vụ lạ |
| Console `/api/reset` | 200; 422 nếu thiếu `confirm: true`; 503 nếu khởi động lại lỗi |

---

## 6. Bản đồ code: file → hàm → tác dụng

### `app/settings.py`

- `ROOT`, `DATA`, `PORT`, `ROLES`, `PORTS`, `TIMEOUT`: cấu hình chung đọc từ biến môi trường.
- `url(role)`: địa chỉ `http://127.0.0.1:<cổng>` của một dịch vụ.

### `app/domain.py`

- `STUDENTS`, `COURSES`: dữ liệu giả lập.
- `now()`: thời điểm UTC dạng ISO 8601.
- `RegistrationRequest`: kiểm tra đầu vào.
- `Event`: sự kiện chuẩn; `amount` = tín chỉ × đơn giá.
- `build_event(request)`: tra dữ liệu, sinh `event_id`, tạo `Event`; không thấy → `KeyError` (→ 404).

### `app/storage.py`

- `Conflict(message, existing_event_id)`: lỗi xung đột, worker đổi thành 409.
- `encode(value)`: JSON chuẩn hóa để băm và lưu.
- `payload_hash(event)`: SHA-256 nội dung event.
- `Store.__init__`: tạo bảng, bật WAL.
- `Store.connect`: mở kết nối; dùng `with` để tự commit/rollback.
- `Store.receive(event, role)`: đích ghi nhận, chống ghi trùng (mục 4.8).
- `Store.records`: bản ghi đích đã nhận.
- `Store.create_registration(event, targets)`: Academic lưu yêu cầu trước khi gửi.
- `Store.registration(event_id)`: đọc lại một yêu cầu để thử lại.
- `Store.save_response(event_id, response)`: ghi phản hồi mới nhất.
- `Store.registrations`: mọi yêu cầu tại Academic.
- `Store.mark_interrupted`: chuyển yêu cầu dở dang sang `interrupted` khi Academic khởi động lại.
- `Store.snapshot_targets(event, targets)`: Hub chụp tuyến cho từng event.
- `Store.trace(entry)`, `Store.traces(limit, event_id)`: ghi và đọc nhật ký lời gọi.

### `app/transport.py`

- `send_event(store, source, target, event, attempt)`: gửi tới một đích, phân loại kết quả, ghi trace.
- `delivery_state(deliveries)`: gộp kết quả thành trạng thái yêu cầu.
- `fanout(store, source, targets, event, attempt)`: gửi lần lượt tới mọi đích. Dùng chung cho Academic (P2P) và Hub.

### `app/topology.py`

- `config_path(mode)`: đường dẫn file tuyến đang chạy.
- `read_routes(mode)`: đọc tuyến; chưa có thì chép bản v1.
- `set_routes(mode, enabled)`: bật/tắt Notification, ghi nguyên tử, trả diff.
- `topology(mode)`: danh sách cạnh và số cạnh theo cấu hình.

### `app/worker.py`

- `create_app(role)`: dựng ứng dụng FastAPI cho một vai trò.
- `conflict_handler`: `Conflict` → 409.
- Endpoint chung: `health` (PID thật), `records`, `traces`, `set_behavior` (mô phỏng lỗi `delay_seconds`, `fail_before_write`).
- LMS/Finance/Notification: `receive`.
- Hub: `hub_topology`, `route`.
- Academic: `catalog`, `academic_topology`, `registrations`, `deliver`, `register`, `retry`.
- `watch_parent` (khối `__main__`): tự thoát khi console chết (Linux).

### `app/supervisor.py`

- `Supervisor.start(role)`: bật tiến trình con, chờ `/health` đúng PID.
- `Supervisor.stop(role)`: SIGTERM, chờ 5 giây, rồi SIGKILL.
- `Supervisor.start_all`: bật 5 dịch vụ; lỗi thì dừng hết.
- `Supervisor.stop_all`: dừng theo thứ tự ngược, đóng log.

### `app/console.py`

- `lifespan`: bật/tắt 5 dịch vụ cùng console.
- `index`, `health`.
- `fetch`: GET có giá trị dự phòng.
- `state`, `event_traces`: gom dữ liệu cho giao diện.
- `forward`: chuyển POST tới Academic, đổi lỗi mạng thành 504/503/502.
- `register`, `retry`, `service_action`, `configure`, `reset`: API của các nút bấm.

### `app/static/`

- `index.html`, `style.css`: giao diện.
- `app.js`: `api`, `action`, `refresh`, `render`, `drawTopology`, `renderServices`, `renderResults`, `renderRecords`, `renderTraces` và các trình xử lý nút.

### `scripts/`

- `setup.py`: tạo `.venv`, cài thư viện.
- `manage.py`: `start` / `status` / `stop` console chạy nền. Các hàm: `health`, `still_running`, `worker_ports_closed`, `main`.

### `config/`, `postman/`, `tests/`

- `config/`: bản mẫu tuyến v1 và v2.
- `postman/`: bộ Postman 17 request, 32 assertion, kèm file môi trường.
- `tests/`: kiểm thử (mục 8).

---

## 7. Danh sách API

### Console (cổng 8765)

| Phương thức | Đường dẫn | Tác dụng |
|---|---|---|
| GET | `/` | Giao diện |
| GET | `/health` | Trạng thái console (PID, thư mục gốc, mã phiên) |
| GET | `/api/state` | Toàn bộ trạng thái cho giao diện |
| GET | `/api/traces/{event_id}` | Trace của một event từ Academic và Hub |
| POST | `/api/register` | Gửi đăng ký `{student_id, course_id, mode}` |
| POST | `/api/retry/{event_id}` | Thử lại cùng `event_id` |
| POST | `/api/services/{role}/start` hoặc `/stop` | Bật/dừng tiến trình thật |
| POST | `/api/config` | `{mode, notification}`: bật/tắt Notification |
| POST | `/api/reset` | `{confirm: true}`: khôi phục dữ liệu |

### Dịch vụ (cổng 8766–8770)

| Dịch vụ | Endpoint |
|---|---|
| Mọi dịch vụ | `GET /health`, `GET /records`, `GET /traces?event_id=`, `POST /demo/behavior` |
| Academic | `POST /registrations`, `POST /registrations/{id}/retry`, `GET /registrations`, `GET /catalog`, `GET /topology` |
| LMS, Finance, Notification | `POST /events` |
| Hub | `POST /events`, `GET /topology` |

Tài liệu API tự sinh của FastAPI có ở `/docs` của từng cổng.

---

## 8. Kiểm thử

Chạy trong `src/`:

```bash
.venv/bin/python -m pytest tests -q --ignore=tests/acceptance   # 31 kiểm thử hệ thống
.venv/bin/python -m pytest tests/acceptance -v                  # 15 kiểm thử nghiệm thu AT01–AT15
```

Kết quả: **46/46 đạt** (chạy lại ngày 05/12/2026, sau khi thêm chú thích vào code). Kiểm thử chạy trên **tiến trình thật, cổng thật**, không giả lập HTTP.

### 8.1. Nghiệm thu theo đề (`tests/acceptance/test_acceptance.py`)

| Mã | Nội dung |
|---|---|
| AT01 | P2P: luồng đăng ký trực tiếp |
| AT02 | Hub: luồng đăng ký qua Hub |
| AT03 | Cùng nghiệp vụ cho cùng kết quả ở hai kiến trúc |
| AT04 | Thêm Notification ở P2P phải sửa Academic |
| AT05 | Thêm Notification ở Hub chỉ sửa Hub |
| AT06 | Hub tạm ngừng: điểm lỗi tập trung; kiểm tra cả cổng lẫn PID |
| AT07 | Đích lỗi ở P2P: `partial`, rồi thử lại |
| AT08 | Đích lỗi ở Hub: `partial` |
| AT09 | Kiểm tra dữ liệu đầu vào |
| AT10 | Chống đăng ký trùng |
| AT11 | Bên nhận chống ghi trùng (idempotent receiver) |
| AT12 | Đếm kết nối khớp cấu hình và công thức |
| AT13 | Đo độ trễ hai kiến trúc |
| AT14 | Tiến trình và CSDL độc lập |
| AT15 | Hết thời gian chờ nhưng đích đã ghi |

### 8.2. Kiểm thử hệ thống (`test_domain.py`, `test_integration.py`, `test_lifecycle.py`, `test_review_regressions.py`)

Các nhóm chính, theo tên hàm kiểm thử:

- **Nghiệp vụ:** học phí lấy từ danh mục; đầu vào sai bị từ chối; SV không tồn tại bị từ chối.
- **Chống trùng:** bên nhận idempotent và lưu bền; cùng `event_id` khác nội dung bị 409 (cả qua HTTP); trùng khóa nghiệp vụ bị chặn theo từng chế độ; đăng ký trùng và thử lại đồng thời.
- **Hub:** ảnh chụp tuyến bất biến; thử lại giữ ảnh chụp tuyến dù cấu hình đã đổi; Hub nhận lần đầu sau sự cố thì chụp theo cấu hình hiện tại; mất kết nối giữa fanout → `uncertain`.
- **Tích hợp:** cấu trúc liên kết cơ bản qua HTTP thật; cùng dữ liệu cho kết quả tương đương hai chế độ; thêm Notification đổi đúng thành phần sở hữu và số cạnh quan sát; Hub ngừng thì P2P vẫn chạy và thử lại phục hồi.
- **Lỗi:** lỗi một phần, thử lại không ghi trùng ở đích đã thành công; timeout sau khi đã ghi, thử lại an toàn; ghi không được xác nhận → `uncertain` chứ không `failed`; đầu vào sai không sinh lời gọi ra ngoài.
- **Vòng đời:** dữ liệu còn sau khi khởi động lại dịch vụ; lần gửi bị gián đoạn được lưu bền; dừng có quản lý chờ đủ mọi tiến trình và khởi động lại ngay được; tiến trình con tự thoát khi console bị kill (Linux); console từ chối dịch vụ lạ và reset không xác nhận.

### 8.3. Postman

`postman/Topic05.postman_collection.json` cùng `Local.postman_environment.json`: 17 request, 32 assertion, 0 lỗi.

---

## 9. So sánh, khi nào chọn, hạn chế

### 9.1. So sánh theo dữ liệu đo

| Tiêu chí | P2P | Hub | Đánh giá |
|---|---|---|---|
| Số kết nối (3 → 4 hệ thống) | 2 → 3 | 3 → 4 | Hub nhiều hơn 1 cạnh với luồng một nguồn |
| Phụ thuộc | Academic biết và gọi từng đích | Academic chỉ biết Hub | Xác nhận |
| Thêm hệ thống | Sửa Academic | Chỉ sửa Hub | Xác nhận |
| Chi phí tích hợp | Không cần Hub | Thêm một thành phần phải vận hành | Xác nhận một phần: đo được vị trí thay đổi, công sức tương đương vì dùng chung định dạng |
| Quản trị | Nhật ký gửi ở Academic | Tuyến, ảnh chụp tuyến, nhật ký giao tập trung tại Hub | Xác nhận |
| Điểm lỗi tập trung | Không có | Hub ngừng thì 100% luồng qua Hub thất bại | Xác nhận |
| Lỗi tại một đích | `partial`, Academic tự thử lại | `partial`, Hub báo từng đích | Tương đương (giao đồng bộ, chưa có hàng đợi) |
| Độ trễ | 1 chặng mỗi đích | 2 chặng, chậm hơn khoảng 35 ms | Xác nhận định tính |
| Phục hồi | Thử lại cùng `event_id` | Như P2P sau khi Hub chạy lại | Idempotency hoạt động ở cả hai |

### 9.2. Số kết nối khi mọi hệ thống trao đổi với nhau (mô hình)

| n | P2P n(n−1)/2 | Hub n | Ứng dụng cũ phải sửa khi nối hệ thống thứ n (P2P / Hub) |
|---:|---:|---:|---|
| 3 | 3 | 3 | 2 / 0 |
| 5 | 10 | 5 | 4 / 0 |
| 10 | 45 | 10 | 9 / 0 |
| 20 | 190 | 20 | 19 / 0 |

### 9.3. Khi nào chọn

- **P2P:** ít hệ thống (2–3), quan hệ ổn định; cần độ trễ thấp; không muốn vận hành thêm thành phần trung tâm; chủ yếu một nguồn tới ít đích.
- **Hub-and-Spoke:** nhiều hệ thống, hay thêm bớt, trao đổi chéo nhiều chiều; cần quản trị và lần vết tập trung; tổ chức đủ năng lực bảo đảm Hub sẵn sàng cao.
- **Bối cảnh trường đại học** (Academic, LMS, Finance, Notification, sau này thêm Thư viện, Ký túc xá, Khảo thí): chọn Hub-and-Spoke, hoặc bus / nền tảng tích hợp phát triển từ nó, kèm cơ chế sẵn sàng cao cho Hub.

### 9.4. Hạn chế của demo

1. Giao đồng bộ qua HTTP, Hub chưa có hàng đợi lưu và chuyển tiếp.
2. Chưa có outbox, phục hồi phải bấm thử lại thủ công.
3. Các đích dùng chung định dạng, chưa có bộ chuyển đổi (Message Translator). Đây là đơn giản hóa có lợi cho P2P.
4. Notification chuẩn bị sẵn; "thêm" là kích hoạt tuyến.
5. Chỉ một luồng một nguồn; quy luật bình phương mới phân tích bằng mô hình.
6. Chạy chung một máy; độ trễ chỉ mang tính định tính.
7. Academic và Hub xử lý từng yêu cầu một (khóa), hệ thống thật cần xử lý song song.

### 9.5. Hướng phát triển

Hàng đợi bền vững tại Hub (ví dụ RabbitMQ, queue durable); outbox tại Academic; chạy hai bản Hub (active–passive hoặc active–active) có giám sát; bộ chuyển đổi định dạng cho từng đích; thêm luồng nhiều chiều để đo trực tiếp quy luật tăng số kết nối.

---

## 10. Câu hỏi có thể gặp và gợi ý trả lời

### A. Kiến trúc và số kết nối

**1. Đăng ký SV001 – INT105 ở chế độ Hub thì dữ liệu đi qua những đâu?**
Console → Academic (`register`: kiểm tra đầu vào, `build_event` sinh `event_id`, `create_registration` lưu yêu cầu) → Hub (`route`: `snapshot_targets` chụp danh sách đích, `fanout`) → LMS rồi Finance (`receive`). Kết quả đi ngược Hub → Academic → Console. Minh chứng là nhật ký HTTP lọc theo `event_id`.

**2. Demo Hub có nhiều cạnh hơn P2P, sao vẫn nói Hub giảm kết nối?**
Luồng đăng ký là một nguồn tới k đích: P2P k cạnh, Hub k + 1. Hub giảm kết nối khi nhiều hệ thống trao đổi chéo: lưới đầy đủ cần n(n−1)/2 so với n, ví dụ 45 so với 10 khi n = 10. Trong demo, lợi ích đo được của Hub là thành phần phải sửa và quản trị tập trung.

**3. n(n−1)/2 và n(n−1) khác nhau thế nào?**
n(n−1)/2 đếm mỗi cặp hệ thống một kết nối (vô hướng). n(n−1) đếm riêng hai chiều gửi. Cả hai tăng theo bình phương; Hub tăng tuyến tính.

**4. "Kết nối thực tế" được đếm thế nào?**
Đếm cặp nguồn → đích duy nhất trong nhật ký HTTP của từng sự kiện, chỉ tính lần giao thành công, đối chiếu với nhật ký nhận ở đích và với bảng tuyến. Không tính health check, lời gọi của console, gói phản hồi, các lần thử lại trên cùng cạnh.

**5. Academic phụ thuộc vào gì ở mỗi kiến trúc?**
P2P: địa chỉ, danh sách đích, cách diễn giải phản hồi và trạng thái của từng đích. Hub: chỉ địa chỉ Hub và định dạng sự kiện chuẩn, nhưng phụ thuộc hoàn toàn vào việc Hub đang chạy.

**6. Đổi địa chỉ Finance thì sửa ở đâu?**
P2P: cấu hình của mọi nguồn gọi tới Finance (trong demo là Academic). Hub: chỉ cấu hình Hub, các nguồn không bị ảnh hưởng.

**7. Hub của nhóm thiếu gì so với message broker hay ESB thật?**
Hàng đợi bền vững, tự giao lại, định tuyến theo nội dung phức tạp, chuyển đổi định dạng, bảo mật, sẵn sàng cao, mở rộng ngang. ESB còn phân tán chức năng trên nhiều nút thay vì một máy chủ trung tâm.

### B. Thêm Notification

**8. Thêm Notification thì mỗi kiến trúc sửa gì? Bằng chứng ở đâu?**
P2P sửa bảng tuyến của Academic; Hub sửa bảng tuyến của Hub (`topology.set_routes`). Bằng chứng: diff do hệ thống sinh; nhật ký 3 hoặc 4 cạnh; PID Academic, LMS, Finance không đổi ở chế độ Hub; mã băm `worker.py` không đổi.

**9. Hai bên đều sửa một tệp, khác nhau ở đâu?**
Khác vị trí. P2P chạm vào ứng dụng nghiệp vụ nguồn; nếu nhiều nguồn cùng gửi cho Notification thì phải sửa từng nguồn, và thực tế còn phải viết bộ chuyển đổi định dạng. Hub chỉ sửa một thành phần tích hợp.

**10. Vì sao bật Notification không cần khởi động lại dịch vụ?**
Academic gọi `read_routes('p2p')` ở mỗi yêu cầu, Hub gọi `read_routes('hub')` ở mỗi event. File tuyến được thay bằng `os.replace` (nguyên tử), nên lần đọc sau thấy ngay cấu hình mới, không bao giờ đọc file ghi dở.

**11. Yêu cầu cũ khi thử lại có tự gửi thêm cho Notification không?**
Không. P2P dùng danh sách đích lưu lúc tạo yêu cầu; Hub dùng ảnh chụp tuyến trong bảng `routes`. Ngoại lệ: nếu Hub chưa từng nhận event đó (ví dụ Hub ngừng ở lần 1), Hub chụp tuyến theo cấu hình hiện tại ở lần nhận đầu tiên.

**12. Vì sao thông báo chỉ ghi "đã tiếp nhận yêu cầu"?**
Vì lúc đó Finance mới tạo nghĩa vụ học phí, chưa có thanh toán. Ghi "đã hoàn tất" hay "đã thanh toán" sẽ sai nghiệp vụ.

### C. Lỗi, Hub ngừng, phục hồi

**13. Khi Hub ngừng, vì sao P2P vẫn chạy? Có kết luận P2P bền hơn được không?**
P2P không đi qua Hub. Kết quả chứng minh sự phụ thuộc tập trung, không chứng minh P2P bền hơn: khi một đích ngừng, cả hai đều chỉ `partial`, và ở P2P mỗi nguồn phải tự xử lý lỗi.

**14. Làm sao biết "Dừng Hub" là dừng thật?**
`Supervisor.stop` gửi SIGTERM rồi SIGKILL nếu cần; tiến trình kết thúc, PID biến mất, cổng 8770 không lắng nghe. Lỗi nhận được là `unreachable` ở tầng TCP. Khởi động lại có PID mới. AT06 kiểm tra cả cổng lẫn PID.

**15. Giảm điểm lỗi tập trung của Hub bằng cách nào?**
Chạy nhiều bản Hub có cơ chế sẵn sàng cao, hàng đợi bền vững để lưu và chuyển tiếp, outbox tại nguồn để gửi lại, thử lại an toàn nhờ bên nhận chống ghi trùng, cộng giám sát và cảnh báo.

**16. Hết thời gian chờ nhưng LMS đã ghi thì trạng thái là gì?**
Kết quả giao là `timeout`, tức chưa xác định, không phải thất bại. Thử lại cùng `event_id`: LMS trả `duplicate`, không ghi thêm (AT15).

**17. `failed` khác `uncertain` thế nào?**
`failed`: mọi đích thất bại **chắc chắn** (`rejected`, `unreachable`), chắc chắn chưa ai ghi. `uncertain`: không đích nào xác nhận nhưng có kết quả chưa rõ (`timeout`, `unknown`, `invalid_response`), có thể đích đã ghi. Cả hai đều trả 503 và đều xử lý bằng thử lại cùng `event_id`.

**18. Academic bị kill giữa lúc gửi thì sao?**
Yêu cầu đã được lưu trước khi gửi, trạng thái `in_progress`. Khi Academic khởi động lại, `mark_interrupted` chuyển sang `interrupted`. Người dùng bấm thử lại; đích nào đã ghi sẽ trả `duplicate`.

### D. Chống ghi trùng và nhất quán

**19. Thử lại có tạo bản ghi trùng không? Cơ chế nào ngăn?**
Không. Thử lại gửi đúng sự kiện cũ (cùng `event_id`). Bên nhận dùng khóa chính `(mode, event_id)` và mã băm nội dung; gặp lại thì trả `duplicate` (200). Ngoài ra còn chỉ mục duy nhất theo khóa nghiệp vụ.

**20. Cùng `event_id` nhưng nội dung khác? `event_id` mới nhưng cùng SV và học phần?**
Cả hai trả 409, không ghi đè dữ liệu cũ. Trường hợp đầu bị chặn nhờ so mã băm; trường hợp sau bị chặn bởi chỉ mục duy nhất `(mode, student_id, course_id, semester)`.

**21. Hai yêu cầu giống nhau tới cùng lúc thì sao?**
`Store.receive` mở `BEGIN IMMEDIATE`, giành khóa ghi SQLite ngay đầu giao dịch, nên bước "kiểm tra đã có chưa" và "ghi" không bị chen ngang: một yêu cầu ghi, yêu cầu kia thấy bản đã có và trả `duplicate`. Thêm nữa Academic, Hub và console đều có khóa asyncio tuần tự hóa thao tác. Có kiểm thử riêng cho đăng ký trùng và thử lại đồng thời.

**22. Vì sao không dùng giao dịch phân tán (2PC)?**
2PC đòi mọi hệ thống hỗ trợ cùng giao thức điều phối và khóa tài nguyên lâu, không hợp với các ứng dụng độc lập. Nhóm chọn nhất quán sau cùng (eventual consistency): mã sự kiện bất biến, thử lại, bên nhận chống ghi trùng; gần tư tưởng Saga.

**23. Vì sao cần mã băm, chỉ so `event_id` không đủ sao?**
Chỉ so `event_id` thì một event lỗi (cùng mã nhưng nội dung khác, ví dụ do bug hay giả mạo) sẽ bị coi là bản trùng và lặng lẽ bỏ qua. So mã băm phân biệt được "gửi lại đúng event cũ" (an toàn, trả `duplicate`) với "cùng mã nhưng nội dung khác" (xung đột, 409).

### E. Thiết kế và công nghệ

**24. Vì sao cả hai kiến trúc dùng HTTP đồng bộ?**
Để phép so sánh chỉ khác nhau ở kiến trúc kết nối. Nếu Hub dùng hàng đợi còn P2P dùng HTTP, khác biệt quan sát được sẽ lẫn với khác biệt đồng bộ và bất đồng bộ, vốn là nội dung chủ đề 06.

**25. Vì sao một file `worker.py` mà gọi là 5 dịch vụ độc lập?**
Cùng mã nguồn nhưng mỗi vai trò chạy thành tiến trình riêng (PID riêng), cổng riêng, CSDL riêng, và chỉ giao tiếp qua HTTP. Dừng một tiến trình không ảnh hưởng bộ nhớ hay CSDL của tiến trình khác. AT14 kiểm tra điều này. Dùng chung mã giúp hai kiến trúc có cùng cơ chế truyền và chính sách lỗi.

**26. Console có làm sai lệch số cạnh không?**
Không. Console chỉ gọi Academic (đăng ký/thử lại) và gọi GET để hiển thị. Cạnh nghiệp vụ được đếm từ trace do Academic và Hub ghi khi gửi event; lời gọi của console và health check không ghi vào đó.

**27. Vì sao Academic trả 201 cho cả `partial`?**
Vì yêu cầu đã được tạo và ít nhất một đích đã nhận; phản hồi mang kết quả từng đích để người vận hành thấy đích nào lỗi và thử lại. 503 dành cho trường hợp không đích nào xác nhận (`failed`, `uncertain`).

**28. Vì sao lời gọi Academic → Hub chờ lâu hơn?**
Hub giao đồng bộ tới các đích rồi mới trả lời, nên thời gian chặng Academic → Hub bao gồm cả thời gian Hub gửi tiếp. Thời gian chờ là `TIMEOUT*4+1` (9 giây với mặc định 2 giây) để không báo `timeout` oan.

**29. Supervisor làm sao chắc khởi động đúng tiến trình của mình?**
Trước khi bật, kiểm tra cổng còn trống. Sau khi bật, chờ `/health` trả PID trùng với PID tiến trình vừa tạo. `manage.py` thêm mã phiên `DEMO_INSTANCE`, và chỉ dừng khi PID, mã phiên, thư mục gốc đều khớp. Không bao giờ kill một PID tùy ý trên máy.

**30. Độ trễ đo được có tin được không?**
Chỉ định tính: mọi tiến trình chạy chung một máy qua loopback và có thời gian ghi SQLite. Kết luận đáng tin là Hub thêm một chặng mạng cho mỗi lần giao (khoảng +35 ms trong điều kiện đo).

---

## 11. Thuật ngữ

| Thuật ngữ | Nghĩa trong đề tài |
|---|---|
| EAI | Tích hợp ứng dụng doanh nghiệp: cho các ứng dụng độc lập trao đổi dữ liệu |
| Point-to-Point (P2P) | Mỗi ứng dụng gọi thẳng ứng dụng cần dữ liệu |
| Hub-and-Spoke | Mọi ứng dụng chỉ nối với một Hub trung tâm; Hub định tuyến |
| Canonical event | Sự kiện chuẩn dùng chung định dạng cho mọi bên |
| Idempotent receiver | Bên nhận xử lý cùng một thông điệp nhiều lần vẫn cho cùng kết quả, không ghi trùng |
| Route snapshot | Ảnh chụp danh sách đích của một event tại lần nhận đầu |
| Fan-out | Một nguồn gửi cùng một sự kiện tới nhiều đích |
| SPOF | Điểm lỗi tập trung (single point of failure) |
| Outbox | Bảng lưu sự kiện cần gửi trong cùng giao dịch nghiệp vụ, tiến trình nền gửi lại |
| Message Translator | Bộ chuyển đổi định dạng thông điệp cho từng đích |
| Eventual consistency | Nhất quán sau cùng: các hệ thống khớp nhau sau một khoảng thời gian, nhờ thử lại |
| WAL | Chế độ ghi nhật ký trước của SQLite, cho đọc và ghi đồng thời tốt hơn |
