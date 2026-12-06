"""Cấu hình chung của demo: thư mục dữ liệu, cổng, danh sách dịch vụ và thời gian chờ HTTP.

Giá trị đọc từ biến môi trường để chạy được nhiều bộ demo song song mà không đụng nhau
(demo thật dùng cổng 8765, bộ test tích hợp 18765, bộ nghiệm thu 28765):
- DEMO_DATA_DIR    : thư mục chứa CSDL, cấu hình tuyến đang chạy và log (mặc định <src>/.runtime)
- DEMO_PORT        : cổng của console; 5 dịch vụ dùng 5 cổng kế tiếp
- DEMO_HTTP_TIMEOUT: thời gian chờ (giây) cho mỗi lời gọi tới một đích, mặc định 2
"""
import os
from pathlib import Path

# Thư mục gốc của mã nguồn (thư mục src/).
ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get('DEMO_DATA_DIR', ROOT / '.runtime')).resolve()
PORT = int(os.environ.get('DEMO_PORT', '8765'))
# Năm dịch vụ. Thứ tự cố định quyết định cổng: academic=PORT+1, lms=+2, finance=+3,
# notification=+4, hub=+5 (mặc định 8766..8770).
ROLES = ('academic', 'lms', 'finance', 'notification', 'hub')
PORTS = {role: PORT + i + 1 for i, role in enumerate(ROLES)}
TIMEOUT = float(os.environ.get('DEMO_HTTP_TIMEOUT', '2'))


def url(role):
    """Địa chỉ gốc http://127.0.0.1:<cổng> của một dịch vụ, tra theo vai trò (role)."""
    return f'http://127.0.0.1:{PORTS[role]}'
