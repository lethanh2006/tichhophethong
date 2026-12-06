"""Lưu trữ SQLite. MỖI DỊCH VỤ (mỗi tiến trình) có MỘT FILE CSDL RIÊNG: academic.db, lms.db, finance.db...

Các bảng (cùng lược đồ, mỗi dịch vụ chỉ dùng phần của mình):
- received      : bản ghi mà đích (LMS/Finance/Notification) đã nhận. Khóa chính (mode, event_id) cùng chỉ mục
                  duy nhất theo khóa nghiệp vụ (mode, SV, học phần, học kỳ) → SQLite tự chặn ghi trùng.
- registrations : yêu cầu đăng ký tại Academic, kèm phản hồi mới nhất (trạng thái, kết quả từng đích).
- routes        : Hub "chụp" danh sách đích (route snapshot) của từng event khi nhận lần đầu.
- traces        : nhật ký từng lời gọi HTTP (nguồn → đích, kết quả, thời gian); dùng để đếm cạnh và lần vết.
"""
import hashlib
import json
import sqlite3
from pathlib import Path

from app.domain import Event, now


class Conflict(Exception):
    """Lỗi xung đột dữ liệu; worker đổi thành HTTP 409.

    existing_event_id: event_id của yêu cầu đã có, để giao diện chọn lại yêu cầu cũ và cho Thử lại.
    """
    def __init__(self, message, existing_event_id=None):
        super().__init__(message)
        self.existing_event_id = existing_event_id


def encode(value):
    """Chuyển giá trị sang chuỗi JSON ổn định (sắp xếp khóa, bỏ khoảng trắng) để băm và lưu nhất quán."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def payload_hash(event):
    """Băm SHA-256 nội dung event.

    Phân biệt "gửi lại đúng event cũ" (cùng hash → bỏ qua an toàn) với
    "cùng event_id nhưng nội dung khác" (khác hash → Conflict 409).
    """
    return hashlib.sha256(encode(event.model_dump(mode='json')).encode()).hexdigest()


class Store:
    """Truy cập CSDL SQLite của MỘT dịch vụ. Khởi tạo sẽ tạo file và các bảng nếu chưa có."""
    def __init__(self, path):
        """Mở/tạo file CSDL tại `path`, bật chế độ WAL (đọc và ghi đồng thời tốt hơn), tạo các bảng."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS received (
                  mode TEXT, event_id TEXT, hash TEXT NOT NULL, payload TEXT NOT NULL,
                  record TEXT NOT NULL, PRIMARY KEY(mode,event_id));
                CREATE UNIQUE INDEX IF NOT EXISTS received_business ON received (
                  mode, json_extract(payload,'$.student_id'),
                  json_extract(payload,'$.course_id'), json_extract(payload,'$.semester'));
                CREATE TABLE IF NOT EXISTS registrations (
                  event_id TEXT PRIMARY KEY, mode TEXT NOT NULL, student_id TEXT NOT NULL,
                  course_id TEXT NOT NULL, semester TEXT NOT NULL, event TEXT NOT NULL,
                  targets TEXT NOT NULL, response TEXT NOT NULL,
                  UNIQUE(mode,student_id,course_id,semester));
                CREATE TABLE IF NOT EXISTS routes (
                  mode TEXT, event_id TEXT, hash TEXT NOT NULL, targets TEXT NOT NULL,
                  PRIMARY KEY(mode,event_id));
                CREATE TABLE IF NOT EXISTS traces (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL);
            ''')

    def connect(self):
        """Mở một kết nối mới. Dùng `with` để tự commit (hoặc rollback khi lỗi); hàng trả về truy cập theo tên cột."""
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def receive(self, event: Event, role: str):
        """Đích (LMS/Finance/Notification) ghi nhận một event. Đây là cơ chế CHỐNG GHI TRÙNG (idempotent receiver).

        - Tạo bản ghi theo vai trò: LMS → enrollment_status='enrolled'; Finance → amount, payment_status='unpaid';
          Notification → câu thông báo "đã tiếp nhận yêu cầu".
        - (mode, event_id) đã có: cùng hash → trả {'duplicate': True} (HTTP 200, không ghi thêm);
          khác hash → Conflict (409).
        - event_id mới nhưng trùng khóa nghiệp vụ (cùng chế độ, SV, học phần, học kỳ) → Conflict (409).
        - BEGIN IMMEDIATE giành khóa ghi ngay đầu giao dịch, để hai yêu cầu đồng thời không cùng lọt qua bước kiểm tra.
        """
        digest = payload_hash(event)
        record = event.model_dump(mode='json')
        record['received_at'] = now()
        if role == 'finance':
            record.update(amount=event.amount, paid=0, payment_status='unpaid')
        elif role == 'notification':
            record['message'] = f'Đã tiếp nhận yêu cầu đăng ký {event.course_id} của {event.student_id}.'
        else:
            record['enrollment_status'] = 'enrolled'
        with self.connect() as db:
            # Khóa ghi ngay từ đầu: kiểm tra và ghi nằm trong cùng một giao dịch.
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT hash,record FROM received WHERE mode=? AND event_id=?',
                                  (event.mode, str(event.event_id))).fetchone()
            if existing:
                if existing['hash'] != digest:
                    raise Conflict('Event ID đã tồn tại với nội dung khác.')
                return {'duplicate': True, 'record': json.loads(existing['record'])}
            try:
                db.execute('INSERT INTO received VALUES (?,?,?,?,?)',
                           (event.mode, str(event.event_id), digest, encode(event.model_dump(mode='json')), encode(record)))
            # Chỉ mục duy nhất received_business chặn cùng SV + học phần + học kỳ với event_id khác.
            except sqlite3.IntegrityError as exc:
                raise Conflict('Đã có đăng ký cho cùng sinh viên, học phần, học kỳ và chế độ với event ID khác.') from exc
        return {'duplicate': False, 'record': record}

    def records(self):
        """Danh sách bản ghi đích đã nhận, mới nhất trước (giao diện hiện ở bảng 'Dữ liệu tại ứng dụng đích')."""
        with self.connect() as db:
            return [json.loads(r['record']) for r in db.execute('SELECT record FROM received ORDER BY rowid DESC')]

    def create_registration(self, event, targets):
        """Academic lưu yêu cầu đăng ký mới (trạng thái 'pending') TRƯỚC KHI gửi đi.

        Nhờ vậy, dù tích hợp lỗi, yêu cầu và event_id vẫn còn để Thử lại.
        `targets` là danh sách đích của yêu cầu (P2P: các ứng dụng; Hub: chỉ ['hub']).
        Trùng (chế độ, SV, học phần, học kỳ) → Conflict 409 kèm event_id cũ.
        """
        response = {'event': event.model_dump(mode='json'), 'state': 'pending', 'deliveries': [], 'attempt': 0}
        try:
            with self.connect() as db:
                db.execute('INSERT INTO registrations VALUES (?,?,?,?,?,?,?,?)',
                           (str(event.event_id), event.mode, event.student_id, event.course_id, event.semester,
                            encode(event.model_dump(mode='json')), encode(targets), encode(response)))
        except sqlite3.IntegrityError as exc:
            with self.connect() as db:
                row = db.execute('SELECT event_id FROM registrations WHERE mode=? AND student_id=? AND course_id=? AND semester=?',
                                 (event.mode,event.student_id,event.course_id,event.semester)).fetchone()
            raise Conflict('Sinh viên đã có yêu cầu cho học phần này trong chế độ đã chọn. Hãy dùng Thử lại.',
                           row['event_id'] if row else None) from exc
        return response

    def registration(self, event_id):
        """Đọc lại một yêu cầu theo event_id. Trả (Event, targets, phản hồi gần nhất) hoặc None."""
        with self.connect() as db:
            row = db.execute('SELECT event,targets,response FROM registrations WHERE event_id=?', (str(event_id),)).fetchone()
        if not row:
            return None
        return Event.model_validate_json(row['event']), json.loads(row['targets']), json.loads(row['response'])

    def save_response(self, event_id, response):
        """Ghi đè phản hồi mới nhất của yêu cầu (trạng thái, số lần gửi, kết quả từng đích, route snapshot)."""
        with self.connect() as db:
            db.execute('UPDATE registrations SET response=? WHERE event_id=?', (encode(response), str(event_id)))

    def registrations(self):
        """Phản hồi của mọi yêu cầu tại Academic, mới nhất trước (giao diện dùng để hiện kết quả)."""
        with self.connect() as db:
            return [json.loads(r['response']) for r in db.execute('SELECT response FROM registrations ORDER BY rowid DESC')]

    def mark_interrupted(self):
        """Gọi khi Academic khởi động lại.

        Yêu cầu nào còn 'pending'/'in_progress' (tiến trình bị dừng giữa chừng) được chuyển sang 'interrupted',
        để người dùng biết cần Thử lại.
        """
        for response in self.registrations():
            if response['state'] in ('pending', 'in_progress'):
                response['state'] = 'interrupted'
                self.save_response(response['event']['event_id'], response)

    def snapshot_targets(self, event, targets):
        """Hub chụp tuyến (route snapshot) cho một event.

        Lần đầu nhận event: lưu danh sách đích hiện tại. Các lần thử lại sau: dùng lại đúng danh sách đã chụp,
        nên việc đổi cấu hình Hub giữa chừng không làm lệch yêu cầu cũ.
        Cùng event_id mà nội dung khác → Conflict.
        """
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT hash,targets FROM routes WHERE mode=? AND event_id=?',
                                  (event.mode, str(event.event_id))).fetchone()
            if existing:
                if existing['hash'] != payload_hash(event):
                    raise Conflict('Event ID đã tồn tại với nội dung khác tại Hub.')
                return json.loads(existing['targets'])
            db.execute('INSERT INTO routes VALUES (?,?,?,?)',
                       (event.mode, str(event.event_id), payload_hash(event), encode(targets)))
        return targets

    def trace(self, entry):
        """Ghi một dòng nhật ký lời gọi (tự thêm thời điểm). Mỗi lời gọi HTTP nghiệp vụ là một dòng; đếm cạnh dựa trên bảng này."""
        with self.connect() as db:
            db.execute('INSERT INTO traces(data) VALUES (?)', (encode({'time': now(), **entry}),))

    def traces(self, limit=5000, event_id=None):
        """Đọc nhật ký lời gọi, mới nhất trước. Lọc theo event_id nếu có, để lần theo một yêu cầu qua các dịch vụ."""
        with self.connect() as db:
            if event_id:
                return [json.loads(r['data']) for r in db.execute(
                    "SELECT data FROM traces WHERE json_extract(data,'$.event_id')=? ORDER BY id DESC", (str(event_id),))]
            return [json.loads(r['data']) for r in db.execute('SELECT data FROM traces ORDER BY id DESC LIMIT ?', (limit,))]
