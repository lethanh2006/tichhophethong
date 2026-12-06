"""MỘT dịch vụ độc lập: `python -m app.worker academic|lms|finance|notification|hub`.

Cùng một file mã, nhưng mỗi vai trò chạy thành TIẾN TRÌNH RIÊNG, CỔNG RIÊNG, CSDL RIÊNG.
create_app(role) chỉ đăng ký những endpoint hợp với vai trò:
- Mọi dịch vụ               : GET /health, GET /records, GET /traces, POST /demo/behavior
- LMS / Finance / Notification: POST /events (nhận event, ghi CSDL, chống ghi trùng)
- Hub                       : POST /events (chụp tuyến rồi chuyển tiếp tới các đích), GET /topology
- Academic                  : POST /registrations, POST /registrations/{id}/retry, GET /registrations,
                              GET /catalog, GET /topology
"""
import asyncio
import os
import sys
import signal
import threading
import time
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import uvicorn

from app.domain import Event, RegistrationRequest, STUDENTS, COURSES, build_event
from app.settings import DATA, PORTS, ROLES
from app.storage import Store, Conflict
from app.topology import read_routes, topology
from app.transport import send_event, fanout, delivery_state


def create_app(role):
    """Tạo ứng dụng FastAPI cho một vai trò. Mỗi tiến trình gọi hàm này đúng một lần khi khởi động.

    - store    : CSDL riêng <DATA>/data/<role>.db
    - lock     : khóa asyncio để Academic/Hub xử lý lần lượt từng yêu cầu (tránh hai lần gửi đan xen)
    - behavior : "công tắc lỗi" cho kiểm thử: làm chậm phản hồi, hoặc báo lỗi trước khi ghi
    """
    if role not in ROLES:
        raise ValueError('Unknown service')
    store = Store(DATA / 'data' / f'{role}.db')
    if role == 'academic':
        store.mark_interrupted()
    app = FastAPI(title=f'EAI Lab — {role}', version='1.0.0')
    lock = asyncio.Lock()
    behavior = {'delay_seconds': 0.0, 'fail_before_write': False}

    @app.exception_handler(Conflict)
    async def conflict_handler(request, exc):
        """Đổi lỗi Conflict thành HTTP 409 kèm existing_event_id."""
        return JSONResponse(status_code=409, content={'detail': str(exc), 'existing_event_id': exc.existing_event_id})

    @app.get('/health')
    async def health():
        """Kiểm tra sống: trả tên dịch vụ, PID thật của tiến trình và mã phiên. Supervisor dựa vào PID để chắc đúng tiến trình mình vừa tạo."""
        return {'service': role, 'pid': os.getpid(), 'status': 'running', 'instance': os.environ.get('DEMO_INSTANCE','')}

    @app.get('/records')
    async def records():
        """Các bản ghi dịch vụ này đã nhận (có ý nghĩa với LMS/Finance/Notification)."""
        return store.records()

    @app.get('/traces')
    async def traces(event_id: UUID | None = None):
        """Nhật ký lời gọi của dịch vụ này; có thể lọc theo event_id."""
        return store.traces(event_id=event_id)

    class Behavior(BaseModel):
        """Tham số mô phỏng lỗi (chỉ dùng khi kiểm thử/thực hành).

        delay_seconds    : ghi xong rồi mới chờ thêm, giả lập "đích đã ghi nhưng phản hồi quá hạn" (timeout).
        fail_before_write: từ chối 503 trước khi ghi, giả lập đích gặp sự cố.
        """
        delay_seconds: float = Field(default=0, ge=0, le=5)
        fail_before_write: bool = False

    @app.post('/demo/behavior')
    async def set_behavior(value: Behavior):
        """Bật/tắt mô phỏng lỗi cho dịch vụ này."""
        behavior.update(value.model_dump())
        return behavior

    if role in ('lms', 'finance', 'notification'):
        @app.post('/events')
        async def receive(event: Event, x_caller: Annotated[str, Header()] = 'external'):
            """[LMS/Finance/Notification] Nhận event chuẩn.

            1) Đang mô phỏng lỗi → 503.
            2) Ghi CSDL qua store.receive (chống ghi trùng).
            3) Ghi trace chiều 'inbound' (ai đã gọi mình: academic hay hub).
            4) Trả 201 nếu ghi mới, 200 nếu event đã nhận từ trước (duplicate).
            """
            if behavior['fail_before_write']:
                raise HTTPException(503, 'Lỗi đích được kích hoạt trong môi trường thực hành.')
            result = store.receive(event, role)
            store.trace({'direction':'inbound','source':x_caller,'target':role,
                         'event_id':str(event.event_id),'mode':event.mode,
                         'result':'duplicate' if result['duplicate'] else 'received',
                         'pid':os.getpid()})
            if behavior['delay_seconds']:
                await asyncio.sleep(behavior['delay_seconds'])
            return JSONResponse(result, status_code=200 if result['duplicate'] else 201)

    if role == 'hub':
        @app.get('/topology')
        async def hub_topology():
            """Bảng tuyến hiện tại của Hub và các cạnh tương ứng."""
            return topology('hub')

        @app.post('/events')
        async def route(event: Event, x_attempt: Annotated[int, Header(ge=1, le=1000)] = 1):
            """[Hub] Nhận event từ Academic rồi định tuyến (vai trò message router).

            1) Chỉ chấp nhận event mode='hub'.
            2) Chụp tuyến: lần đầu nhận event thì lưu danh sách đích hiện tại; lần thử lại dùng lại danh sách đã chụp.
            3) Fanout tuần tự tới từng đích; header X-Attempt cho biết đây là lần gửi thứ mấy.
            4) Trả trạng thái tổng hợp, kết quả từng đích và route_snapshot cho Academic.
            """
            if event.mode != 'hub':
                raise HTTPException(422, 'Hub chỉ nhận sự kiện mode=hub.')
            targets = store.snapshot_targets(event, read_routes('hub')['targets'])
            async with lock:
                result = await fanout(store, 'hub', targets, event, x_attempt)
            return {**result, 'route_snapshot': {'owner':'hub', 'targets':targets,
                    'version':'v2' if 'notification' in targets else 'v1'}}

    if role == 'academic':
        @app.get('/catalog')
        async def catalog():
            """Dữ liệu giả lập: 20 sinh viên và 3 học phần."""
            return {'students': STUDENTS, 'courses': COURSES}

        @app.get('/topology')
        async def academic_topology():
            """Bảng tuyến hiện tại của Academic (chế độ P2P)."""
            return topology('p2p')

        @app.get('/registrations')
        async def registrations():
            """Mọi yêu cầu đăng ký đã lưu tại Academic, kèm kết quả mới nhất."""
            return store.registrations()

        async def deliver(event, targets, attempt, known_snapshot=None):
            """Gửi event của một yêu cầu đi và lưu kết quả. Dùng cho cả lần gửi đầu và Thử lại.

            - Ghi 'in_progress' trước; nếu tiến trình chết giữa chừng, lần khởi động sau sẽ thành 'interrupted'.
            - P2P: Academic tự fanout tới từng đích theo tuyến của chính nó (Academic giữ route snapshot).
            - Hub: Academic chỉ gửi MỘT event tới Hub. Hub trả kết quả hợp lệ → lấy trạng thái và kết quả từng đích từ Hub.
              Không tới được Hub → trạng thái chỉ dựa trên chặng academic→hub (failed hoặc uncertain).
            - expected_edges: các cạnh kỳ vọng của event, để đối chiếu với cạnh quan sát được trong trace.
            """
            snapshot = ({'owner':'academic', 'targets':targets, 'version':'v2' if 'notification' in targets else 'v1'}
                        if event.mode == 'p2p' else known_snapshot)
            store.save_response(event.event_id, {'event':event.model_dump(mode='json'), 'attempt':attempt,
                                'state':'in_progress', 'deliveries':[], 'route_snapshot':snapshot})
            if event.mode == 'p2p':
                result = await fanout(store, 'academic', targets, event, attempt)
            else:
                hop, body = await send_event(store, 'academic', 'hub', event, attempt)
                if hop['result'] == 'delivered' and isinstance(body, dict) and isinstance(body.get('deliveries'), list) and body.get('state') in ('completed', 'partial', 'failed', 'uncertain'):
                    result = {'state': body['state'], 'deliveries': body['deliveries'], 'hub_hop': hop}
                    snapshot = body.get('route_snapshot')
                else:
                    result = {'state': delivery_state([hop]), 'deliveries': [hop]}
            expected = ([{'source':snapshot['owner'],'target':t} for t in snapshot['targets']] if snapshot else [])
            if event.mode == 'hub':
                expected.insert(0, {'source':'academic','target':'hub'})
            response = {'event': event.model_dump(mode='json'), 'attempt': attempt, 'route_snapshot':snapshot,
                        'expected_edges':expected, **result}
            store.save_response(event.event_id, response)
            return response

        @app.post('/registrations')
        async def register(value: RegistrationRequest):
            """[Academic] POST /registrations: điểm vào của luồng đăng ký học phần.

            1) build_event: tra dữ liệu, tạo sự kiện chuẩn (SV/học phần không có → 404).
            2) Chọn đích: P2P đọc tuyến của Academic; Hub chỉ có một đích là 'hub'.
               Academic KHÔNG biết tuyến phía sau Hub, đó chính là chỗ giảm phụ thuộc.
            3) Lưu yêu cầu (trùng → 409), rồi deliver.
            4) HTTP 201 nếu completed/partial; 503 nếu failed/uncertain.
            """
            try:
                event = build_event(value)
            except KeyError as exc:
                raise HTTPException(404, exc.args[0])
            async with lock:
                # Academic knows recipient routes only in P2P; Hub owns Hub-mode routes.
                targets = read_routes('p2p')['targets'] if event.mode == 'p2p' else ['hub']
                store.create_registration(event, targets)
                result = await deliver(event, targets, 1)
            return JSONResponse(result, status_code=503 if result['state'] in ('failed','uncertain') else 201)

        @app.post('/registrations/{event_id}/retry')
        async def retry(event_id: UUID):
            """[Academic] Thử lại CÙNG event_id: tăng số lần gửi, dùng lại tuyến đã chụp.

            Đích nào đã ghi sẽ trả 'duplicate', nên không sinh bản ghi thứ hai (idempotency).
            """
            async with lock:
                record = store.registration(event_id)
                if not record:
                    raise HTTPException(404, 'Không tìm thấy yêu cầu đăng ký.')
                event, targets, previous = record
                result = await deliver(event, targets, previous['attempt'] + 1, previous.get('route_snapshot'))
            return JSONResponse(result, status_code=503 if result['state'] in ('failed','uncertain') else 200)

    return app


# Điểm chạy của một dịch vụ: đọc vai trò từ tham số dòng lệnh, chạy uvicorn trên cổng của vai trò đó.
if __name__ == '__main__':
    role = sys.argv[1]
    parent = os.environ.get('DEMO_PARENT_PID')
    if parent and sys.platform.startswith('linux'):
        def watch_parent():
            """Theo dõi tiến trình cha (console). Cha không còn thì tự gửi SIGTERM cho mình, tránh để lại tiến trình mồ côi."""
            while os.getppid() == int(parent):
                time.sleep(.5)
            os.kill(os.getpid(), signal.SIGTERM)
        threading.Thread(target=watch_parent, daemon=True).start()
    uvicorn.run(create_app(role), host='127.0.0.1', port=PORTS[role], log_level='warning', access_log=False)
