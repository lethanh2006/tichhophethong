"""Kiểm thử tích hợp: tiến trình HTTP thật, cổng riêng 18765–18770, CSDL tạm dùng xong bỏ."""
import concurrent.futures
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
BASE = 18765
ROLES = ('academic', 'lms', 'finance', 'notification', 'hub')


@pytest.fixture(scope='module')
def lab(tmp_path_factory):
    """Khởi động một console riêng (kèm 5 dịch vụ) cho cả module test; trả HTTP client trỏ vào console."""
    for port in range(BASE, BASE + 6):
        with socket.socket() as s:
            assert s.connect_ex(('127.0.0.1', port)) != 0, f'Test port {port} is in use'
    runtime = tmp_path_factory.mktemp('integration-lab')
    env = {**os.environ, 'DEMO_PORT': str(BASE), 'DEMO_DATA_DIR': str(runtime), 'DEMO_HTTP_TIMEOUT': '.35'}
    with (runtime / 'test-server.log').open('w') as log:
        proc = subprocess.Popen([sys.executable, '-m', 'app.console'], cwd=ROOT, env=env, stdout=log, stderr=log)
        client = httpx.Client(base_url=f'http://127.0.0.1:{BASE}', timeout=45, trust_env=False)
        try:
            for _ in range(160):
                try:
                    if client.get('/health').status_code == 200:
                        break
                except httpx.RequestError:
                    pass
                assert proc.poll() is None, (runtime / 'test-server.log').read_text()
                time.sleep(.1)
            else:
                pytest.fail('Test server did not start')
            yield client
        finally:
            client.close()
            proc.terminate()
            proc.wait(timeout=15)
    for port in range(BASE, BASE + 6):
        with socket.socket() as s:
            assert s.connect_ex(('127.0.0.1', port)) != 0, f'Owned process on port {port} leaked'


@pytest.fixture(autouse=True)
def clean(lab):
    """Trước mỗi test: reset dữ liệu và cấu hình về v1."""
    response = lab.post('/api/reset', json={'confirm': True})
    assert response.status_code == 200, response.text


def worker(role, path, method='get', payload=None):
    """Gọi thẳng một dịch vụ (bỏ qua console) để kiểm tra dữ liệu/trace tại chỗ."""
    with httpx.Client(timeout=5, trust_env=False) as c:
        return c.request(method, f'http://127.0.0.1:{BASE+ROLES.index(role)+1}{path}', json=payload)


def register(lab, mode='p2p', student='SV001', course='INT105'):
    """Gửi yêu cầu đăng ký qua console như người dùng bấm nút."""
    return lab.post('/api/register', json={'mode': mode, 'student_id': student, 'course_id': course})


def edges(lab, event_id):
    """Tập cạnh (nguồn, đích) quan sát được trong trace của một event."""
    return {(t['source'], t['target']) for t in lab.get('/api/state').json()['traces'] if t['event_id'] == event_id}


@pytest.mark.parametrize('mode,expected', [('p2p',{('academic','lms'),('academic','finance')}),
    ('hub',{('academic','hub'),('hub','lms'),('hub','finance')})])
def test_base_topology_real_http(lab, mode, expected):
    """Luồng cơ bản: P2P có 2 cạnh academic→lms/finance; Hub có 3 cạnh qua hub. Finance ghi 1.500.000 đ."""
    response = register(lab, mode)
    assert response.status_code == 201
    result = response.json()
    assert result['state'] == 'completed'
    assert edges(lab, result['event']['event_id']) == expected
    assert worker('finance','/records').json()[0]['amount'] == 1500000
    received=worker('finance','/traces?event_id='+result['event']['event_id']).json()
    assert received[0]['source'] == ('academic' if mode=='p2p' else 'hub')
    assert received[0]['direction'] == 'inbound'


def test_same_business_data_is_equivalent_between_modes(lab):
    """Cùng dữ liệu, hai kiến trúc cho kết quả nghiệp vụ như nhau (số tiền, trạng thái chưa thanh toán)."""
    for mode in ('p2p','hub'):
        assert register(lab, mode).json()['state'] == 'completed'
    records = worker('finance','/records').json()
    assert len(records) == 2
    assert {r['mode'] for r in records} == {'p2p','hub'}
    assert {r['amount'] for r in records} == {1500000}
    assert {r['payment_status'] for r in records} == {'unpaid'}


@pytest.mark.parametrize('mode,count,owner', [('p2p',3,'academic'),('hub',4,'hub')])
def test_notification_extension_changes_owner_and_observed_edges(lab, mode, count, owner):
    """Thêm Notification: P2P sửa Academic (3 cạnh), Hub sửa Hub (4 cạnh); code dịch vụ và chế độ kia không đổi."""
    before = lab.get('/api/state').json()
    diff = lab.post('/api/config', json={'mode':mode,'notification':True}).json()
    assert diff['changed_component'] == owner
    assert 'notification' in diff['diff']
    after = lab.get('/api/state').json()
    other = 'hub' if mode == 'p2p' else 'p2p'
    assert before['topologies'][other] == after['topologies'][other]
    assert before['service_code_sha256'] == after['service_code_sha256']
    result = register(lab, mode).json()
    assert result['state'] == 'completed'
    assert len(edges(lab, result['event']['event_id'])) == count
    notification = worker('notification','/records').json()[0]
    assert 'tiếp nhận' in notification['message']
    assert 'thanh toán' not in notification['message']


def test_hub_process_outage_p2p_survives_and_retry_recovers(lab):
    """Dừng Hub: chế độ Hub thất bại (unreachable), P2P vẫn chạy; bật Hub (PID mới), thử lại → hoàn tất."""
    before = worker('hub','/health').json()['pid']
    assert lab.post('/api/services/hub/stop',json={}).status_code == 200
    with pytest.raises(httpx.ConnectError):
        worker('hub','/health')
    failed = register(lab,'hub')
    assert failed.status_code == 503
    result = failed.json()
    assert result['state'] == 'failed'
    assert result['deliveries'][0]['result'] == 'unreachable'
    assert worker('lms','/records').json() == []
    assert register(lab,'p2p').json()['state'] == 'completed'
    assert lab.post('/api/services/hub/start',json={}).status_code == 200
    assert worker('hub','/health').json()['pid'] != before
    retry = lab.post('/api/retry/'+result['event']['event_id'],json={}).json()
    assert retry['state'] == 'completed' and retry['attempt'] == 2
    assert len(worker('finance','/records').json()) == 2


@pytest.mark.parametrize('mode',['p2p','hub'])
def test_partial_failure_retry_does_not_duplicate_successful_receiver(lab, mode):
    """Finance dừng → 'partial'; bật lại rồi thử lại → hoàn tất, LMS trả duplicate, không ghi trùng."""
    lab.post('/api/services/finance/stop',json={}).raise_for_status()
    result = register(lab,mode).json()
    assert result['state'] == 'partial'
    assert len(worker('lms','/records').json()) == 1
    lab.post('/api/services/finance/start',json={}).raise_for_status()
    recovered = lab.post('/api/retry/'+result['event']['event_id'],json={}).json()
    assert recovered['state'] == 'completed'
    assert next(x for x in recovered['deliveries'] if x['target']=='lms')['result'] == 'duplicate'
    assert len(worker('lms','/records').json()) == len(worker('finance','/records').json()) == 1


@pytest.mark.parametrize('mode',['p2p','hub'])
def test_retry_keeps_route_snapshot_after_configuration_change(lab, mode):
    """Đổi cấu hình sau khi gửi: retry vẫn dùng tuyến v1 đã chụp; yêu cầu mới mới dùng v2."""
    initial = register(lab,mode).json()
    lab.post('/api/config',json={'mode':mode,'notification':True}).raise_for_status()
    retry = lab.post('/api/retry/'+initial['event']['event_id'],json={}).json()
    assert retry['state'] == 'completed'
    assert {r['target'] for r in retry['deliveries']} == {'lms','finance'}
    assert retry['route_snapshot']['version'] == 'v1'
    assert len(retry['expected_edges']) == (2 if mode == 'p2p' else 3)
    assert worker('notification','/records').json() == []
    new = register(lab,mode,student='SV002').json()
    assert {r['target'] for r in new['deliveries']} == {'lms','finance','notification'}
    assert new['route_snapshot']['version'] == 'v2'
    assert len(new['expected_edges']) == (3 if mode == 'p2p' else 4)


def test_timeout_after_commit_has_safe_retry(lab):
    """Đích ghi xong nhưng trả lời chậm → timeout; retry trả duplicate, vẫn chỉ một bản ghi."""
    worker('lms','/demo/behavior','post',{'delay_seconds':1}).raise_for_status()
    result = register(lab).json()
    assert result['state'] == 'partial'
    assert result['deliveries'][0]['result'] == 'timeout'
    assert len(worker('lms','/records').json()) == 1
    worker('lms','/demo/behavior','post',{'delay_seconds':0}).raise_for_status()
    retry = lab.post('/api/retry/'+result['event']['event_id'],json={}).json()
    assert retry['state'] == 'completed'
    assert retry['deliveries'][0]['result'] == 'duplicate'
    assert len(worker('lms','/records').json()) == 1


def test_invalid_and_unknown_input_cause_no_outbound_calls(lab):
    """Đầu vào sai (422) hoặc không tồn tại (404) không phát sinh lời gọi tích hợp nào."""
    assert register(lab,student='BAD').status_code == 422
    assert register(lab,student='SV999').status_code == 404
    assert register(lab,course='INT999').status_code == 404
    assert lab.get('/api/state').json()['traces'] == []
    assert worker('finance','/records').json() == []


def test_same_event_id_with_changed_payload_rejected_over_http(lab):
    """Gửi lại event_id cũ với nội dung sửa đổi qua HTTP → 409."""
    event = register(lab).json()['event']
    changed = {**event,'student_id':'SV002'}
    assert worker('finance','/events','post',changed).status_code == 409
    assert worker('finance','/records').json()[0]['student_id'] == 'SV001'


def test_concurrent_duplicate_registration_and_retries(lab):
    """Hai yêu cầu trùng đồng thời: một 201, một 409; hai retry đồng thời không ghi trùng."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _:register(lab),range(2)))
    assert sorted(r.status_code for r in responses) == [201,409]
    event_id = next(r.json()['event']['event_id'] for r in responses if r.status_code==201)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _:lab.post('/api/retry/'+event_id,json={}).json(),range(2)))
    assert sorted(r['attempt'] for r in results) == [2,3]
    assert all(r['state']=='completed' for r in results)
    assert len(worker('finance','/records').json()) == 1


def test_persistence_after_service_restart(lab):
    """Dữ liệu Finance còn nguyên sau khi dừng và bật lại dịch vụ (lưu bền trong SQLite)."""
    register(lab).raise_for_status()
    original = worker('finance','/records').json()
    lab.post('/api/services/finance/stop',json={}).raise_for_status()
    lab.post('/api/services/finance/start',json={}).raise_for_status()
    assert worker('finance','/records').json() == original


def test_control_rejects_unknown_service_and_unconfirmed_reset(lab):
    """API điều khiển từ chối dịch vụ lạ, reset thiếu xác nhận và event_id sai định dạng (422)."""
    assert lab.post('/api/services/ssh/stop',json={}).status_code == 422
    assert lab.post('/api/reset',json={}).status_code == 422
    assert lab.post('/api/retry/invalid',json={}).status_code == 422


def test_unconfirmed_write_with_no_ack_is_uncertain(lab):
    """LMS timeout và Finance dừng → 'uncertain' (503); thử lại sau khi phục hồi → hoàn tất, không trùng."""
    worker('lms','/demo/behavior','post',{'delay_seconds':1}).raise_for_status()
    lab.post('/api/services/finance/stop',json={}).raise_for_status()
    response = register(lab)
    assert response.status_code == 503
    result = response.json()
    assert result['state'] == 'uncertain'
    assert len(worker('lms','/records').json()) == 1
    worker('lms','/demo/behavior','post',{'delay_seconds':0}).raise_for_status()
    lab.post('/api/services/finance/start',json={}).raise_for_status()
    retry = lab.post('/api/retry/'+result['event']['event_id'],json={}).json()
    assert retry['state'] == 'completed'
    assert len(worker('lms','/records').json()) == 1


def test_hub_first_receipt_after_outage_snapshots_current_config(lab):
    """Hub dừng trước khi nhận event: lần nhận đầu sau phục hồi chụp cấu hình Hub lúc đó (v2, 4 cạnh)."""
    lab.post('/api/services/hub/stop',json={}).raise_for_status()
    failed = register(lab,'hub').json()
    assert failed['route_snapshot'] is None
    assert failed['expected_edges'] == [{'source':'academic','target':'hub'}]
    lab.post('/api/config',json={'mode':'hub','notification':True}).raise_for_status()
    lab.post('/api/services/hub/start',json={}).raise_for_status()
    recovered = lab.post('/api/retry/'+failed['event']['event_id'],json={}).json()
    assert recovered['state'] == 'completed'
    assert recovered['route_snapshot']['version'] == 'v2'
    assert len(recovered['expected_edges']) == 4


def test_hub_connection_loss_mid_fanout_is_uncertain(lab):
    """Hub bị kill giữa lúc đang fanout → 'uncertain'; bật Hub, thử lại → hoàn tất, không trùng."""
    import signal
    pid=worker('hub','/health').json()['pid']
    worker('finance','/demo/behavior','post',{'delay_seconds':1}).raise_for_status()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(register,lab,'hub')
        for _ in range(100):
            if worker('finance','/records').json():
                break
            time.sleep(.02)
        else:
            pytest.fail('Hub did not reach Finance')
        os.kill(pid,signal.SIGKILL)
        failed=future.result().json()
    assert failed['state'] == 'uncertain'
    worker('finance','/demo/behavior','post',{'delay_seconds':0}).raise_for_status()
    lab.post('/api/services/hub/start',json={}).raise_for_status()
    recovered=lab.post('/api/retry/'+failed['event']['event_id'],json={}).json()
    assert recovered['state'] == 'completed'
    assert len(worker('lms','/records').json()) == len(worker('finance','/records').json()) == 1
