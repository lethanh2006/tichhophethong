import pytest
from app.domain import RegistrationRequest, build_event
from app.storage import Store, Conflict
from app.transport import delivery_state


def test_unconfirmed_write_is_uncertain_not_failed():
    """Timeout/unknown là 'uncertain' (đích có thể đã ghi), không phải 'failed'."""
    assert delivery_state([{'result':'timeout'},{'result':'unreachable'}]) == 'uncertain'
    assert delivery_state([{'result':'unknown'}]) == 'uncertain'
    assert delivery_state([{'result':'unreachable'}]) == 'failed'
    assert delivery_state([{'result':'delivered'},{'result':'timeout'}]) == 'partial'


def test_receiver_rejects_new_event_for_same_business_key(tmp_path):
    """Event mới nhưng trùng khóa nghiệp vụ → Conflict, chỉ còn một bản ghi."""
    store = Store(tmp_path/'finance.db')
    request = RegistrationRequest(student_id='SV001',course_id='INT105',mode='p2p')
    store.receive(build_event(request),'finance')
    with pytest.raises(Conflict):
        store.receive(build_event(request),'finance')
    assert len(store.records()) == 1


def test_interrupted_attempt_is_durable(tmp_path):
    """Yêu cầu đang xử lý khi Academic bị dừng được đánh dấu 'interrupted' và giữ số lần gửi."""
    store=Store(tmp_path/'academic.db')
    event=build_event(RegistrationRequest(student_id='SV001',course_id='INT105',mode='hub'))
    store.create_registration(event,['hub'])
    store.save_response(event.event_id,{'event':event.model_dump(mode='json'),'state':'in_progress','attempt':1,'deliveries':[]})
    store.mark_interrupted()
    assert store.registration(event.event_id)[2]['state'] == 'interrupted'
    assert store.registration(event.event_id)[2]['attempt'] == 1
