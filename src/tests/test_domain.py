from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domain import Event, RegistrationRequest, build_event
from app.storage import Store, Conflict


def test_amount_comes_from_catalog():
    """Học phí lấy từ danh mục: INT105 = 3 tín chỉ × 500.000 = 1.500.000 đ."""
    event = build_event(RegistrationRequest(student_id='SV001', course_id='INT105', mode='p2p'))
    assert event.credits == 3
    assert event.amount == 1500000
    assert event.student_name


def test_invalid_input_rejected():
    """Mã SV sai định dạng hoặc chế độ lạ bị Pydantic từ chối."""
    with pytest.raises(ValidationError):
        RegistrationRequest(student_id='bad', course_id='INT105', mode='p2p')
    with pytest.raises(ValidationError):
        RegistrationRequest(student_id='SV001', course_id='INT105', mode='other')


def test_unknown_student_rejected():
    """SV không có trong dữ liệu giả lập → build_event ném KeyError (Academic trả 404)."""
    with pytest.raises(KeyError):
        build_event(RegistrationRequest(student_id='SV999', course_id='INT105', mode='p2p'))


def test_receiver_is_idempotent_and_persists(tmp_path):
    """Đích nhận cùng event hai lần chỉ lưu một bản ghi; dữ liệu còn sau khi mở lại CSDL."""
    store = Store(tmp_path / 'finance.db')
    event = build_event(RegistrationRequest(student_id='SV001', course_id='INT105', mode='p2p'))
    assert store.receive(event, 'finance')['duplicate'] is False
    assert store.receive(event, 'finance')['duplicate'] is True
    records = Store(tmp_path / 'finance.db').records()
    assert len(records) == 1
    assert records[0]['amount'] == 1500000
    assert records[0]['payment_status'] == 'unpaid'


def test_same_id_different_payload_conflicts(tmp_path):
    """Cùng event_id nhưng nội dung khác → Conflict, bản ghi cũ giữ nguyên."""
    store = Store(tmp_path / 'lms.db')
    event = build_event(RegistrationRequest(student_id='SV001', course_id='INT105', mode='hub'))
    store.receive(event, 'lms')
    changed = event.model_copy(update={'student_id': 'SV002'})
    with pytest.raises(Conflict):
        store.receive(changed, 'lms')
    assert store.records()[0]['student_id'] == 'SV001'


def test_business_duplicate_is_rejected_per_mode(tmp_path):
    """Cùng SV + học phần trong cùng chế độ bị từ chối; khác chế độ (p2p/hub) thì vẫn được."""
    store = Store(tmp_path / 'academic.db')
    first = build_event(RegistrationRequest(student_id='SV001', course_id='INT105', mode='p2p'))
    store.create_registration(first, ['lms', 'finance'])
    with pytest.raises(Conflict):
        store.create_registration(build_event(RegistrationRequest(student_id='SV001', course_id='INT105', mode='p2p')), [])
    store.create_registration(build_event(RegistrationRequest(student_id='SV001', course_id='INT105', mode='hub')), [])
    assert len(store.registrations()) == 2


def test_hub_route_snapshot_is_immutable(tmp_path):
    """Tuyến Hub đã chụp cho một event không đổi, dù lần sau đưa danh sách đích khác."""
    store = Store(tmp_path / 'hub.db')
    event = build_event(RegistrationRequest(student_id='SV001', course_id='INT105', mode='hub'))
    assert store.snapshot_targets(event, ['lms','finance']) == ['lms','finance']
    assert store.snapshot_targets(event, ['lms','finance','notification']) == ['lms','finance']
