"""Tạo môi trường ảo .venv trong thư mục src và cài đúng phiên bản thư viện ghi trong requirements.txt."""
from pathlib import Path
import os
import subprocess
import venv

ROOT = Path(__file__).resolve().parent.parent
venv.create(ROOT / '.venv', with_pip=True)
python = ROOT / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(ROOT/'requirements.txt')], check=True)
print('Cài đặt xong. Chạy:')
print(f'"{python}" scripts/manage.py start')
