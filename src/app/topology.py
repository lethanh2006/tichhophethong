"""Bảng tuyến (route table: ai gửi tới đâu) và cách đếm cạnh theo cấu hình.

Hai file tuyến đang chạy nằm trong <DATA>/config/:
- academic.routes.json : tuyến của Academic, chỉ dùng ở chế độ P2P (owner = academic)
- hub.routes.json      : tuyến của Hub, dùng ở chế độ Hub (owner = hub)
v1 = [lms, finance]; v2 = thêm notification. Bản mẫu v1/v2 nằm trong thư mục config/ của mã nguồn.
"""
import difflib
import json
import os
from app.settings import DATA, ROOT


def config_path(mode):
    """Đường dẫn file tuyến đang chạy của một chế độ (p2p → academic.routes.json, hub → hub.routes.json)."""
    return DATA / 'config' / ('academic.routes.json' if mode == 'p2p' else 'hub.routes.json')


def read_routes(mode):
    """Đọc bảng tuyến của chế độ. Nếu chưa có thì chép bản v1 từ thư mục config/ của mã nguồn."""
    path = config_path(mode)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((ROOT / 'config' / path.name).read_text(), encoding='utf-8')
    return json.loads(path.read_text(encoding='utf-8'))


def set_routes(mode, enabled):
    """Bật/tắt Notification cho MỘT chế độ, bằng cách sửa file tuyến của thành phần sở hữu tuyến đó.

    - P2P → sửa tuyến của Academic (ứng dụng nghiệp vụ nguồn phải thay đổi)
    - Hub → sửa tuyến của Hub (Academic, LMS, Finance giữ nguyên)
    Ghi ra file tạm rồi os.replace (đổi tên nguyên tử), nên không bao giờ đọc phải file đang ghi dở.
    Trả về cấu hình trước/sau, thành phần bị thay đổi và bản diff để giao diện hiển thị.
    """
    old = read_routes(mode)
    new = {'owner': 'academic' if mode == 'p2p' else 'hub',
           'version': 'v2' if enabled else 'v1',
           'targets': ['lms', 'finance'] + (['notification'] if enabled else [])}
    path = config_path(mode)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(new, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temporary, path)
    return {'before': old, 'after': new, 'changed_component': new['owner'],
            'file': str(path.relative_to(DATA)),
            'diff': '\n'.join(difflib.unified_diff(json.dumps(old, indent=2).splitlines(),
                     json.dumps(new, indent=2).splitlines(), fromfile=f'{old["owner"]}/{old["version"]}',
                     tofile=f'{new["owner"]}/{new["version"]}', lineterm=''))}


def topology(mode):
    """Các cạnh theo cấu hình hiện tại, dùng để vẽ sơ đồ và đếm cạnh.

    P2P: academic→mỗi đích (2 cạnh; thêm Notification thành 3).
    Hub: academic→hub cộng hub→mỗi đích (3 cạnh; thêm Notification thành 4).
    """
    config = read_routes(mode)
    source = 'academic' if mode == 'p2p' else 'hub'
    edges = [{'source': source, 'target': target} for target in config['targets']]
    if mode == 'hub':
        edges.insert(0, {'source': 'academic', 'target': 'hub'})
    return {**config, 'mode': mode, 'edges': edges, 'edge_count': len(edges)}
