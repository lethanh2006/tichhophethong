"""Bàn điều khiển (console), cổng 8765: giao diện web và API điều khiển demo.

Console KHÔNG nằm trong luồng nghiệp vụ. Nó chỉ:
1) khởi động/dừng 5 tiến trình dịch vụ (qua Supervisor);
2) chuyển yêu cầu đăng ký của người dùng tới Academic;
3) gom trạng thái, bản ghi, trace từ các dịch vụ để hiển thị;
4) đổi cấu hình tuyến và khôi phục dữ liệu thực hành.
Lời gọi tới console và health check không được tính là cạnh nghiệp vụ.
"""
import asyncio
from contextlib import asynccontextmanager
import hashlib
import json
import os
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import httpx
import uvicorn

from app.domain import STUDENTS, COURSES, RegistrationRequest
from app.settings import DATA, ROOT, PORT, PORTS, ROLES, url
from app.supervisor import Supervisor
from app.topology import topology, set_routes, read_routes

# Một Supervisor duy nhất quản lý 5 tiến trình con của console này.
manager = Supervisor()


@asynccontextmanager
async def lifespan(app):
    """Vòng đời console: bật → đảm bảo có file tuyến và khởi động 5 dịch vụ; tắt → dừng cả 5."""
    for mode in ('p2p', 'hub'):
        read_routes(mode)
    await manager.start_all()
    yield
    await manager.stop_all()


app = FastAPI(title='EAI Lab — Topic 05', lifespan=lifespan)
app.mount('/static', StaticFiles(directory=ROOT / 'app' / 'static'), name='static')


@app.get('/')
async def index():
    """Trang giao diện chính (app/static/index.html)."""
    return FileResponse(ROOT / 'app' / 'static' / 'index.html')


@app.get('/health')
async def health():
    """Kiểm tra sống của console. manage.py dùng `root` và `instance` để chắc đúng bộ demo của mình."""
    return {'service': 'console', 'pid': os.getpid(), 'root': str(ROOT),
            'instance': os.environ.get('DEMO_INSTANCE', ''), 'status': 'running'}


async def fetch(client, role, path, fallback):
    """GET một endpoint của dịch vụ. Dịch vụ đang dừng hoặc lỗi → trả giá trị dự phòng (fallback)."""
    try:
        response = await client.get(url(role) + path)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        return fallback


@app.get('/api/state')
async def state():
    """GET /api/state: ảnh chụp toàn bộ hệ thống cho giao diện (gọi song song tới các dịch vụ).

    Gồm: trạng thái và PID của 5 dịch vụ; dữ liệu giả lập; tuyến/cạnh của 2 chế độ; các yêu cầu tại Academic;
    bản ghi tại LMS/Finance/Notification; trace của Academic và Hub (hai nơi phát lời gọi, nên đủ mọi cạnh nghiệp vụ);
    mã băm worker.py (chứng minh code dịch vụ không đổi khi chỉ đổi cấu hình tuyến).
    """
    async with httpx.AsyncClient(timeout=.8, trust_env=False) as client:
        healths = await asyncio.gather(*(fetch(client, role, '/health', {'service': role, 'status': 'stopped', 'pid': None}) for role in ROLES))
        snapshots = await asyncio.gather(*(fetch(client, role, '/records', None) for role in ('lms', 'finance', 'notification')))
        registrations = await fetch(client, 'academic', '/registrations', None)
        logs = await asyncio.gather(*(fetch(client, role, '/traces', []) for role in ('academic', 'hub')))
    traces = sorted([row for group in logs for row in group], key=lambda x: x['time'], reverse=True)
    return {'services': [{**item, 'port': PORTS[item['service']]} for item in healths],
            'catalog': {'students': STUDENTS, 'courses': COURSES},
            'topologies': {mode: topology(mode) for mode in ('p2p', 'hub')},
            'registrations': registrations, 'records': dict(zip(('lms', 'finance', 'notification'), snapshots)),
            'traces': traces,
            'service_code_sha256': hashlib.sha256((ROOT / 'app' / 'worker.py').read_bytes()).hexdigest()}


@app.get('/api/traces/{event_id}')
async def event_traces(event_id: str):
    """Toàn bộ trace của một event_id (lấy từ Academic và Hub), mới nhất trước."""
    async with httpx.AsyncClient(timeout=.8, trust_env=False) as client:
        logs = await asyncio.gather(*(fetch(client, role, '/traces?event_id='+event_id, []) for role in ('academic','hub')))
    return sorted([row for group in logs for row in group], key=lambda x:x['time'], reverse=True)


async def forward(path, value=None):
    """Chuyển tiếp một POST tới Academic, giữ nguyên mã HTTP và nội dung. Timeout → 504, không kết nối được → 503."""
    try:
        async with httpx.AsyncClient(timeout=40, trust_env=False) as client:
            response = await client.post(url('academic') + path, json=value)
        return JSONResponse(response.json(), status_code=response.status_code)
    except httpx.TimeoutException:
        raise HTTPException(504, 'Hết thời gian chờ Academic; kết quả có thể đã được lưu. Làm mới danh sách trước khi thử lại.')
    except httpx.RequestError:
        raise HTTPException(503, 'Academic chưa sẵn sàng. Khởi động lại dịch vụ rồi thử lại.')
    except ValueError:
        raise HTTPException(502, 'Academic trả phản hồi không hợp lệ. Kiểm tra log rồi thử lại.')


@app.post('/api/register')
async def register(value: RegistrationRequest):
    """POST /api/register: nút 'Gửi yêu cầu đăng ký' → Academic POST /registrations."""
    async with manager.lock:
        return await forward('/registrations', value.model_dump())


@app.post('/api/retry/{event_id}')
async def retry(event_id: str):
    """POST /api/retry/{event_id}: nút 'Thử lại cùng event ID' → Academic POST /registrations/{id}/retry."""
    async with manager.lock:
        return await forward(f'/registrations/{event_id}/retry')


@app.post('/api/services/{role}/{action}')
async def service_action(role: Literal['academic','lms','finance','notification','hub'], action: Literal['start','stop']):
    """POST /api/services/{role}/start|stop: nút 'Dừng Hub' / 'Khởi động Hub' (dừng/bật tiến trình thật)."""
    async with manager.lock:
        try:
            return await (manager.start(role) if action == 'start' else manager.stop(role))
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(409, str(exc))


class Configuration(BaseModel):
    """Yêu cầu đổi cấu hình: chế độ nào, bật hay tắt Notification."""
    mode: Literal['p2p','hub']
    notification: bool


@app.post('/api/config')
async def configure(value: Configuration):
    """POST /api/config: công tắc 'Thêm Notification', sửa file tuyến của Academic (P2P) hoặc của Hub."""
    async with manager.lock:
        return set_routes(value.mode, value.notification)


class Reset(BaseModel):
    """Phải gửi confirm=true mới được reset, tránh xóa nhầm."""
    confirm: Literal[True]


@app.post('/api/reset')
async def reset(value: Reset):
    """POST /api/reset: "Khôi phục dữ liệu thực hành".

    Dừng hết dịch vụ, xóa CSDL của demo, đưa hai bảng tuyến về v1, rồi khởi động lại cả 5 dịch vụ.
    """
    async with manager.lock:
        await manager.stop_all()
        # Remove only databases owned by this demo, after all writers have stopped.
        for role in ROLES:
            for suffix in ('.db', '.db-wal', '.db-shm'):
                path = DATA / 'data' / f'{role}{suffix}'
                path.unlink(missing_ok=True)
        set_routes('p2p', False)
        set_routes('hub', False)
        try:
            await manager.start_all()
        except RuntimeError as exc:
            raise HTTPException(503, str(exc))
    return {'status': 'reset', 'message': 'Đã khôi phục dữ liệu thực hành.'}


if __name__ == '__main__':
    uvicorn.run(app, host='127.0.0.1', port=PORT, log_level='warning', access_log=False)
