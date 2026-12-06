import os
from pathlib import Path
import socket
import subprocess
import sys
import signal
import time

import httpx

ROOT=Path(__file__).resolve().parent.parent


def test_managed_stop_waits_for_all_workers_and_immediate_restart(tmp_path):
    """manage.py stop chờ đóng hết 6 cổng; start/stop lặp lại 3 lần liền vẫn ổn."""
    port=19765
    env={**os.environ,'DEMO_PORT':str(port),'DEMO_DATA_DIR':str(tmp_path/'runtime')}
    def manage(action):
        """Chạy `scripts/manage.py <action>` với cổng/thư mục riêng của test."""
        result=subprocess.run([sys.executable,'scripts/manage.py',action],cwd=ROOT,env=env,capture_output=True,text=True,timeout=50)
        assert result.returncode==0, result.stdout+result.stderr
    try:
        for _ in range(3):
            manage('start')
            assert httpx.get(f'http://127.0.0.1:{port}/health',trust_env=False).status_code==200
            manage('stop')
            for p in range(port,port+6):
                with socket.socket() as s:
                    assert s.connect_ex(('127.0.0.1',p))!=0
    finally:
        manage('stop')


def test_linux_workers_exit_if_owned_console_is_killed(tmp_path):
    """Console bị kill đột ngột → các tiến trình dịch vụ tự thoát, không còn cổng mồ côi."""
    if not sys.platform.startswith('linux'):
        import pytest
        pytest.skip('Parent watcher is Linux-specific')
    port=20765
    env={**os.environ,'DEMO_PORT':str(port),'DEMO_DATA_DIR':str(tmp_path/'runtime')}
    started=subprocess.run([sys.executable,'scripts/manage.py','start'],cwd=ROOT,env=env,capture_output=True,text=True,timeout=50)
    assert started.returncode==0,started.stdout+started.stderr
    details=httpx.get(f'http://127.0.0.1:{port}/health',trust_env=False).json()
    os.kill(details['pid'],signal.SIGKILL)
    for _ in range(100):
        opened=[]
        for p in range(port,port+6):
            with socket.socket() as s:
                if s.connect_ex(('127.0.0.1',p))==0:
                    opened.append(p)
        if not opened:
            return
        time.sleep(.1)
    assert not opened, f'Orphan worker ports: {opened}'
