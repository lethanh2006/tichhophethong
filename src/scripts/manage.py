"""Lệnh vận hành demo chạy nền: start | status | stop (dùng Python của môi trường đang kích hoạt).

start : chạy console (python -m app.console) thành tiến trình nền, chờ tới khi /health trả đúng mã phiên.
status: in trạng thái console.
stop  : chỉ dừng khi xác minh được đúng tiến trình do lần start này tạo (PID, mã phiên, thư mục gốc).
"""
import argparse
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get('DEMO_DATA_DIR', ROOT / '.runtime')).resolve()
PORT = int(os.environ.get('DEMO_PORT', '8765'))
PIDFILE = DATA / 'console.json'


def health():
    """Gọi /health của console; trả None nếu console không chạy."""
    try:
        with urlopen(f'http://127.0.0.1:{PORT}/health', timeout=1) as response:
            return json.load(response)
    except Exception:
        return None


def still_running(pid):
    """Tiến trình PID còn sống hay không (trên Linux, tiến trình zombie coi như đã chết)."""
    proc_stat = Path(f'/proc/{pid}/stat')
    if proc_stat.exists():
        try:
            if proc_stat.read_text().split(') ',1)[1].split()[0] == 'Z':
                return False
        except (OSError, IndexError):
            pass
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def worker_ports_closed():
    """True khi cả 5 cổng dịch vụ đã đóng, tức mọi tiến trình con đã thoát thật."""
    for port in range(PORT+1, PORT+6):
        with socket.socket() as connection:
            connection.settimeout(.2)
            if connection.connect_ex(('127.0.0.1',port)) == 0:
                return False
    return True


def main():
    """Xử lý lệnh start/status/stop (xem mô tả đầu file)."""
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['start', 'stop', 'status'])
    action = parser.parse_args().action
    current = health()
    if action == 'status':
        print(json.dumps(current or {'status': 'stopped'}, ensure_ascii=False, indent=2))
        return
    if action == 'start':
        if current:
            if current.get('root') != str(ROOT):
                raise SystemExit('Cổng đang được chương trình khác sử dụng.')
            print(f'Demo đang chạy: http://127.0.0.1:{PORT}')
            return
        DATA.mkdir(parents=True, exist_ok=True)
        token = str(uuid4())
        env = {**os.environ, 'DEMO_INSTANCE': token}
        with (DATA / 'console.log').open('a') as log:
            process = subprocess.Popen([sys.executable, '-m', 'app.console'], cwd=ROOT, env=env,
                                       stdout=log, stderr=log, start_new_session=True)
        PIDFILE.write_text(json.dumps({'pid': process.pid, 'instance': token}), encoding='utf-8')
        for _ in range(200):
            if process.poll() is not None:
                raise SystemExit(f'Khởi động thất bại. Xem {DATA / "console.log"}')
            current = health()
            if current and current.get('instance') == token:
                print(f'Demo đang chạy nền: http://127.0.0.1:{PORT} (PID {process.pid})')
                return
            time.sleep(.1)
        process.terminate()
        raise SystemExit('Hết thời gian chờ khởi động.')
    if not current:
        print('Demo không chạy trên cổng này.')
        return
    saved = json.loads(PIDFILE.read_text()) if PIDFILE.exists() else {}
    if current.get('instance') != saved.get('instance') or current.get('pid') != saved.get('pid') or current.get('root') != str(ROOT):
        raise SystemExit('Không xác minh được tiến trình thuộc lần khởi động này; không dừng.')
    os.kill(saved['pid'], signal.SIGTERM)
    for _ in range(350):
        if not still_running(saved['pid']) and worker_ports_closed():
            PIDFILE.unlink(missing_ok=True)
            print('Đã dừng demo và các dịch vụ con.')
            return
        time.sleep(.1)
    raise SystemExit('Tiến trình chưa dừng; kiểm tra console.log.')


if __name__ == '__main__':
    main()
