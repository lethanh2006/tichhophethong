"""Gửi sự kiện qua HTTP và tổng hợp kết quả.

Module này DÙNG CHUNG cho Academic (chế độ P2P) và Hub, nên hai kiến trúc có cùng cơ chế truyền
và cùng chính sách lỗi. Nhờ đó phép so sánh giữa hai kiến trúc là công bằng.
"""
import time
import httpx

from app.settings import TIMEOUT, url


async def send_event(store, source, target, event, attempt):
    """Gửi một event tới MỘT đích: POST <đích>/events kèm header X-Event-ID, X-Attempt, X-Caller.

    Phân loại kết quả (không chỉ nhìn HTTP 2xx):
    - delivered / duplicate : đích xác nhận đã ghi / đã có từ trước
    - rejected              : đích trả lỗi (vd. 409 xung đột, 503 đích đang lỗi)
    - unreachable           : không kết nối được (tiến trình đích đã dừng, cổng đóng)
    - timeout               : quá thời gian chờ. ĐÍCH CÓ THỂ ĐÃ GHI, nên phải thử lại cùng event_id
    - unknown               : mất kết nối giữa chừng, không rõ đích đã xử lý hay chưa
    - invalid_response      : phản hồi sai định dạng (vd. Hub trả thiếu trường)
    Lời gọi tới Hub được chờ lâu hơn (TIMEOUT*4+1) vì Hub còn phải gửi tiếp tới các đích phía sau.
    Mỗi lần gửi đều ghi một dòng trace. Trả về (outcome, body).
    """
    started = time.perf_counter()
    outcome = {'direction':'outbound', 'source': source, 'target': target, 'event_id': str(event.event_id),
               'mode': event.mode, 'attempt': attempt, 'http_status': None}
    body = None
    try:
        timeout = TIMEOUT * 4 + 1 if target == 'hub' else TIMEOUT
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            response = await client.post(url(target) + '/events', json=event.model_dump(mode='json'),
                headers={'X-Event-ID': str(event.event_id), 'X-Attempt': str(attempt), 'X-Caller': source})
        outcome['http_status'] = response.status_code
        body = response.json()
        if response.is_success:
            if target == 'hub' and not (isinstance(body, dict) and isinstance(body.get('deliveries'), list)
                    and body.get('state') in ('completed','partial','failed','uncertain')):
                raise ValueError('Invalid Hub response')
            outcome['result'] = 'duplicate' if body.get('duplicate') else 'delivered'
            if target == 'hub':
                outcome['business_state'] = body.get('state')
        else:
            outcome.update(result='rejected', error=str(body.get('detail', 'Dịch vụ từ chối yêu cầu.')))
    except (httpx.ConnectTimeout, httpx.ConnectError):
        outcome.update(result='unreachable', error='Không thiết lập được kết nối tới dịch vụ.')
    except httpx.TimeoutException:
        outcome.update(result='timeout', error='Hết thời gian chờ; đích có thể đã ghi dữ liệu. Thử lại cùng event ID.')
    except httpx.RequestError:
        outcome.update(result='unknown', error='Mất phản hồi; chưa xác định đích đã xử lý hay chưa. Thử lại cùng event ID.')
    except (ValueError, TypeError, AttributeError):
        outcome.update(result='invalid_response', error='Dịch vụ trả phản hồi không hợp lệ.')
        body = None
    outcome['duration_ms'] = round((time.perf_counter() - started) * 1000, 2)
    store.trace(outcome)
    return outcome, body


def delivery_state(deliveries):
    """Gộp kết quả các đích thành trạng thái nghiệp vụ của yêu cầu:

    - completed : mọi đích thành công (delivered hoặc duplicate)
    - partial   : có đích thành công, có đích lỗi
    - uncertain : không đích nào xác nhận, và có kết quả chưa rõ (timeout/unknown/invalid_response)
    - failed    : tất cả đều thất bại chắc chắn (rejected/unreachable)
    """
    successes = sum(d['result'] in ('delivered', 'duplicate') for d in deliveries)
    if successes == len(deliveries) and deliveries:
        return 'completed'
    if successes:
        return 'partial'
    if any(d['result'] in ('timeout', 'unknown', 'invalid_response') for d in deliveries):
        return 'uncertain'
    return 'failed'


async def fanout(store, source, targets, event, attempt):
    """Gửi LẦN LƯỢT (tuần tự) event tới từng đích trong danh sách, rồi tổng hợp trạng thái.

    P2P: source='academic', targets lấy từ tuyến của Academic.
    Hub: source='hub', targets lấy từ route snapshot của Hub.
    """
    deliveries = []
    for target in targets:
        result, _ = await send_event(store, source, target, event, attempt)
        deliveries.append(result)
    return {'state': delivery_state(deliveries), 'deliveries': deliveries}
