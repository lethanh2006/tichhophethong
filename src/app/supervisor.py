"""Quản lý vòng đời 5 tiến trình dịch vụ.

Chỉ điều khiển tiến trình do chính demo này tạo ra; không bao giờ kill một PID tùy ý trên máy.
"""
import asyncio
import os
import socket
import subprocess
import sys

import httpx

from app.settings import DATA, PORTS, ROLES, ROOT, url


class Supervisor:
    """Giữ đối tượng Popen và file log của từng dịch vụ.

    `lock` được console dùng để các thao tác (đăng ký, dừng/bật dịch vụ, reset) không chạy chồng lên nhau.
    """
    def __init__(self):
        self.processes = {}
        self.log_files = {}
        self.lock = asyncio.Lock()

    async def start(self, role):
        """Khởi động một dịch vụ thành tiến trình con `python -m app.worker <role>`.

        - Đang chạy → trả thông tin hiện tại. Cổng bị chương trình khác chiếm → báo lỗi, không khởi động.
        - Chờ tối đa khoảng 10 giây, tới khi GET /health trả ĐÚNG PID của tiến trình vừa tạo
          (tránh nhầm với tiến trình lạ trên cùng cổng).
        - Biến DEMO_PARENT_PID giúp tiến trình con tự thoát nếu console chết.
        """
        if role not in ROLES:
            raise ValueError('Dịch vụ không hợp lệ.')
        existing = self.processes.get(role)
        if existing and existing.poll() is None:
            return {'service': role, 'pid': existing.pid, 'status': 'running'}
        with socket.socket() as check:
            if check.connect_ex(('127.0.0.1', PORTS[role])) == 0:
                raise RuntimeError(f'Cổng {PORTS[role]} đang được chương trình khác sử dụng.')
        (DATA / 'logs').mkdir(parents=True, exist_ok=True)
        if role in self.log_files:
            self.log_files[role].close()
        log = (DATA / 'logs' / f'{role}.log').open('a', encoding='utf-8')
        self.log_files[role] = log
        process = subprocess.Popen([sys.executable, '-m', 'app.worker', role], cwd=ROOT,
                                   stdout=log, stderr=log,
                                   env={**os.environ,'DEMO_PARENT_PID':str(os.getpid())})
        self.processes[role] = process
        async with httpx.AsyncClient(timeout=.4, trust_env=False) as client:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError(f'{role} dừng khi khởi động. Xem logs/{role}.log.')
                try:
                    data = (await client.get(url(role) + '/health')).json()
                    if data.get('pid') == process.pid:
                        return data
                except (httpx.RequestError, ValueError):
                    pass
                await asyncio.sleep(.1)
        await self.stop(role)
        raise RuntimeError(f'{role} không sẵn sàng sau thời gian chờ.')

    async def stop(self, role):
        """Dừng thật một dịch vụ: gửi SIGTERM, chờ 5 giây, chưa thoát thì SIGKILL. Sau đó cổng đóng thật.

        Đây là cách demo "Hub tạm ngừng": tiến trình thật sự kết thúc, không phải cờ giả lập trong bộ nhớ.
        """
        if role not in ROLES:
            raise ValueError('Dịch vụ không hợp lệ.')
        process = self.processes.get(role)
        if process and process.poll() is None:
            process.terminate()
            try:
                await asyncio.to_thread(process.wait, 5)
            except subprocess.TimeoutExpired:
                process.kill()
                await asyncio.to_thread(process.wait, 3)
        return {'service': role, 'pid': None, 'status': 'stopped'}

    async def start_all(self):
        """Khởi động lần lượt cả 5 dịch vụ. Một dịch vụ lỗi thì dừng hết các dịch vụ đã bật."""
        try:
            for role in ROLES:
                await self.start(role)
        except Exception:
            await self.stop_all()
            raise

    async def stop_all(self):
        """Dừng cả 5 dịch vụ theo thứ tự ngược (Hub trước, Academic sau) và đóng file log."""
        for role in reversed(ROLES):
            await self.stop(role)
        for log in self.log_files.values():
            log.close()
        self.log_files.clear()
