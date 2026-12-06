"""Mô hình nghiệp vụ: dữ liệu giả lập, yêu cầu đăng ký và SỰ KIỆN CHUẨN (canonical event).

`Event` là hợp đồng dữ liệu dùng chung: Academic tạo ra, còn LMS, Finance, Notification và Hub
đều nhận đúng định dạng này. Pydantic kiểm tra kiểu và ràng buộc ở MỌI điểm nhận:
extra='forbid' nên trường lạ bị từ chối, frozen=True nên event không bị sửa sau khi tạo.
"""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

# 20 sinh viên giả lập SV001..SV020 (không dùng dữ liệu cá nhân thật).
STUDENTS = [
    {'id': f'SV{i:03d}', 'name': name, 'class_name': 'D24CQCN01-B'}
    for i, name in enumerate([
        'Nguyễn Minh An', 'Trần Hoài Bình', 'Lê Ngọc Chi', 'Phạm Anh Dũng',
        'Hoàng Gia Hân', 'Đỗ Minh Khang', 'Vũ Khánh Linh', 'Bùi Đức Minh',
        'Đặng Bảo Ngọc', 'Ngô Hải Phong', 'Dương Thu Quỳnh', 'Đinh Anh Tú',
        'Nguyễn Khánh Vy', 'Trần Nhật Nam', 'Lê Thanh Hà', 'Phạm Tuấn Kiệt',
        'Hoàng Thảo My', 'Vũ Gia Bảo', 'Bùi Phương Anh', 'Đỗ Quốc Huy'
    ], 1)
]
# 3 học phần giả lập. Học phí = số tín chỉ × đơn giá (đơn giá 500.000 đ/tín chỉ).
COURSES = [
    {'id': 'INT105', 'name': 'Nhập môn tích hợp hệ thống', 'credits': 3, 'unit_price': 500000},
    {'id': 'INT102', 'name': 'Cơ sở dữ liệu', 'credits': 3, 'unit_price': 500000},
    {'id': 'INT108', 'name': 'Lập trình Web', 'credits': 4, 'unit_price': 500000},
]


def now():
    """Thời điểm hiện tại theo UTC, dạng ISO 8601 có mili giây (dùng cho created_at, received_at, trace)."""
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


class RegistrationRequest(BaseModel):
    """Dữ liệu người dùng gửi vào Academic: mã SV, mã học phần và chế độ tích hợp (p2p hoặc hub).

    Sai định dạng (vd. 'BAD', 'SV1') hoặc chế độ lạ → FastAPI tự trả HTTP 422, chưa có lời gọi tích hợp nào.
    """
    model_config = ConfigDict(extra='forbid')
    student_id: str = Field(pattern=r'^SV\d{3}$')
    course_id: str = Field(pattern=r'^INT\d{3}$')
    mode: Literal['p2p', 'hub']


class Event(BaseModel):
    """Sự kiện chuẩn 'registration.submitted' (schema 1.0) đi qua mọi kênh tích hợp.

    - event_id (UUID): định danh duy nhất của yêu cầu, dùng để lần vết qua các dịch vụ và chống ghi trùng.
    - Event mang đủ thông tin (tên SV, tên học phần, tín chỉ, đơn giá) nên đích không cần gọi ngược Academic.
    """
    model_config = ConfigDict(extra='forbid', frozen=True)
    event_id: UUID
    event_type: Literal['registration.submitted'] = 'registration.submitted'
    schema_version: Literal['1.0'] = '1.0'
    mode: Literal['p2p', 'hub']
    student_id: str = Field(pattern=r'^SV\d{3}$')
    student_name: str = Field(min_length=1, max_length=100)
    course_id: str = Field(pattern=r'^INT\d{3}$')
    course_name: str = Field(min_length=1, max_length=100)
    semester: Literal['2026-1'] = '2026-1'
    credits: int = Field(ge=1, le=10, strict=True)
    unit_price: int = Field(ge=0, le=10000000, strict=True)
    created_at: datetime

    @property
    def amount(self):
        """Học phí = số tín chỉ × đơn giá (vd. INT105: 3 × 500.000 = 1.500.000 đ)."""
        return self.credits * self.unit_price


def build_event(request: RegistrationRequest) -> Event:
    """Tạo sự kiện chuẩn từ yêu cầu đăng ký: tra SV và học phần trong dữ liệu giả lập, sinh event_id mới.

    Ném KeyError nếu không có SV/học phần → Academic đổi thành HTTP 404 (không gửi gì đi).
    """
    student = next((s for s in STUDENTS if s['id'] == request.student_id), None)
    course = next((c for c in COURSES if c['id'] == request.course_id), None)
    if student is None:
        raise KeyError('Không tìm thấy sinh viên trong dữ liệu giả lập.')
    if course is None:
        raise KeyError('Không tìm thấy học phần trong dữ liệu giả lập.')
    return Event(event_id=uuid4(), mode=request.mode, student_id=student['id'],
                 student_name=student['name'], course_id=course['id'], course_name=course['name'],
                 credits=course['credits'], unit_price=course['unit_price'], created_at=now())
