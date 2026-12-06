"""Kiểm thử nghiệm thu theo từng yêu cầu của đề chủ đề 05 (hộp đen, qua HTTP thật).

Mỗi test mang mã ATxx và ghi rõ yêu cầu được kiểm (Y1..Y8 của chủ đề, C1..C4 yêu cầu chung).
Bộ test tự khởi động một bản demo riêng (cổng 28765..28770, dữ liệu tạm) để không đụng demo đang chạy,
và ghi số liệu đo được vào .runtime/acceptance/metrics.json + ACCEPTANCE_REPORT.md.

Chạy:  python -m pytest tests/acceptance -v
"""
from __future__ import annotations

import json
import os
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = Path(os.environ.get("ACCEPTANCE_EVIDENCE_DIR", ROOT / ".runtime" / "acceptance"))
BASE = int(os.environ.get("ACCEPTANCE_PORT", "28765"))
ROLES = ("academic", "lms", "finance", "notification", "hub")
PORT = {role: BASE + i + 1 for i, role in enumerate(ROLES)}

METRICS: dict = {"ports_base": BASE, "scenarios": {}}
RESULTS: list[dict] = []


# --------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="session")
def lab(tmp_path_factory):
    """Khởi động một console riêng (cổng 28765–28770, CSDL tạm) cho cả phiên nghiệm thu."""
    for port in range(BASE, BASE + 6):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                pytest.skip(f"Cổng {port} đang bận — đặt ACCEPTANCE_PORT khác")
    runtime = tmp_path_factory.mktemp("acceptance-lab")
    env = {**os.environ, "DEMO_PORT": str(BASE), "DEMO_DATA_DIR": str(runtime), "DEMO_HTTP_TIMEOUT": "1"}
    log = (runtime / "console.log").open("w")
    proc = subprocess.Popen([sys.executable, "-m", "app.console"], cwd=ROOT, env=env, stdout=log, stderr=log)
    client = httpx.Client(base_url=f"http://127.0.0.1:{BASE}", timeout=60, trust_env=False)
    try:
        for _ in range(200):
            try:
                if client.get("/health").status_code == 200 and all(
                    s["status"] == "running" for s in client.get("/api/state").json()["services"]
                ):
                    break
            except (httpx.RequestError, KeyError, ValueError):
                pass
            assert proc.poll() is None, (runtime / "console.log").read_text()
            time.sleep(0.1)
        else:
            pytest.fail("Bản demo nghiệm thu không khởi động được")
        yield client
    finally:
        client.close()
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


@pytest.fixture()
def fresh(lab):
    """Reset dữ liệu và cấu hình về v1 trước ca kiểm thử."""
    r = lab.post("/api/reset", json={"confirm": True})
    assert r.status_code == 200, r.text
    return lab


@pytest.fixture(autouse=True)
def _record(request):
    """Ghi kết quả và thời gian của từng ca để sinh báo cáo nghiệm thu."""
    start = time.perf_counter()
    yield
    rep = getattr(request.node, "rep_call", None)  # được gán bởi hook trong conftest.py
    RESULTS.append({
        "id": request.node.name.split("_")[1].upper() if request.node.name.startswith("test_at") else request.node.name,
        "name": request.node.name,
        "doc": (request.node.function.__doc__ or "").strip().splitlines()[0],
        "outcome": rep.outcome if rep else "error",
        "seconds": round(time.perf_counter() - start, 2),
    })


@pytest.fixture(scope="session", autouse=True)
def _write_evidence():
    """Cuối phiên: ghi metrics.json và ACCEPTANCE_REPORT.md vào .runtime/acceptance/."""
    yield
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    METRICS["results"] = RESULTS
    METRICS["generated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (EVIDENCE / "metrics.json").write_text(json.dumps(METRICS, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Báo cáo kiểm thử nghiệm thu (sinh tự động)", "",
             f"Thời điểm chạy: {METRICS['generated_at']}", "",
             "| Mã | Nội dung | Kết quả | Thời gian (s) |", "|---|---|---|---:|"]
    for r in RESULTS:
        mark = "ĐẠT" if r["outcome"] == "passed" else r["outcome"].upper()
        lines.append(f"| {r['id']} | {r['doc']} | {mark} | {r['seconds']} |")
    passed = sum(r["outcome"] == "passed" for r in RESULTS)
    lines += ["", f"**Tổng: {passed}/{len(RESULTS)} ca đạt.**", ""]
    (EVIDENCE / "ACCEPTANCE_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


# --------------------------------------------------------------------------- helpers
def worker(role: str, path: str, method: str = "get", payload=None):
    """Gọi thẳng một dịch vụ (bỏ qua console)."""
    with httpx.Client(timeout=10, trust_env=False) as c:
        return c.request(method, f"http://127.0.0.1:{PORT[role]}{path}", json=payload)


def register(lab, mode, student="SV001", course="INT105"):
    """Gửi yêu cầu đăng ký qua console; trả (response, thời gian phản hồi ms)."""
    t0 = time.perf_counter()
    r = lab.post("/api/register", json={"mode": mode, "student_id": student, "course_id": course})
    return r, round((time.perf_counter() - t0) * 1000, 2)


def state(lab):
    """Ảnh chụp trạng thái hệ thống từ console (/api/state)."""
    return lab.get("/api/state").json()


def traces_for(lab, event_id):
    """Các dòng trace của một event."""
    return [t for t in state(lab)["traces"] if t["event_id"] == event_id]


def edges_for(lab, event_id, only_success=True):
    """Danh sách cạnh 'nguồn→đích' của một event (mặc định chỉ tính lời gọi thành công)."""
    ok = {"delivered", "duplicate"}
    return sorted({f"{t['source']}→{t['target']}" for t in traces_for(lab, event_id)
                   if not only_success or t.get("result") in ok})


def inbound_sources(role, event_id):
    """Các nguồn đã gọi tới dịch vụ `role` cho event này (đọc trace chiều inbound)."""
    rows = worker(role, f"/traces?event_id={event_id}").json()
    return sorted({t["source"] for t in rows if t.get("direction") == "inbound"})


def records_for(role, event_id):
    """Bản ghi của một event tại dịch vụ đích."""
    return [r for r in worker(role, "/records").json() if str(r.get("event_id")) == event_id]


def pids(lab):
    """PID hiện tại của 5 dịch vụ."""
    return {s["service"]: s.get("pid") for s in state(lab)["services"]}


def port_open(port):
    """Cổng có đang mở (có tiến trình lắng nghe) hay không."""
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def set_notification(lab, mode, enabled):
    """Bật/tắt Notification cho một chế độ qua console."""
    r = lab.post("/api/config", json={"mode": mode, "notification": enabled})
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------- tests
def test_at01_p2p_luong_dang_ky_truc_tiep(fresh):
    """AT01 [Y2,Y3,C1] P2P: Academic gọi trực tiếp LMS và Finance, dữ liệu ghi thật ở hai CSDL đích"""
    r, ms = register(fresh, "p2p", "SV001", "INT105")
    assert r.status_code == 201, r.text
    body = r.json()
    eid = body["event"]["event_id"]
    assert body["state"] == "completed"
    assert edges_for(fresh, eid) == ["academic→finance", "academic→lms"]
    lms, fin = records_for("lms", eid), records_for("finance", eid)
    assert len(lms) == 1 and len(fin) == 1
    assert fin[0]["amount"] == 3 * 500000
    assert inbound_sources("lms", eid) == ["academic"] and inbound_sources("finance", eid) == ["academic"]
    METRICS["scenarios"]["p2p_v1"] = {"inbound_confirmed": True, "event_id": eid, "edges": edges_for(fresh, eid), "edge_count": 2,
                                      "client_ms": ms, "finance_amount": fin[0]["amount"],
                                      "hops": [{k: t.get(k) for k in ("source", "target", "http_status", "result", "duration_ms")}
                                               for t in traces_for(fresh, eid)]}


def test_at02_hub_luong_dang_ky_qua_hub(fresh):
    """AT02 [Y2,Y4,C1] Hub-and-Spoke: Academic chỉ gửi tới Hub; Hub chuyển tiếp LMS và Finance"""
    r, ms = register(fresh, "hub", "SV001", "INT105")
    assert r.status_code == 201, r.text
    body = r.json()
    eid = body["event"]["event_id"]
    assert body["state"] == "completed"
    assert edges_for(fresh, eid) == ["academic→hub", "hub→finance", "hub→lms"]
    academic_targets = {t["target"] for t in traces_for(fresh, eid) if t["source"] == "academic"}
    assert academic_targets == {"hub"}, "Ở chế độ Hub, Academic không được gọi thẳng đích"
    assert len(records_for("lms", eid)) == 1 and len(records_for("finance", eid)) == 1
    assert inbound_sources("lms", eid) == ["hub"] and inbound_sources("finance", eid) == ["hub"]
    METRICS["scenarios"]["hub_v1"] = {"inbound_confirmed": True, "event_id": eid, "edges": edges_for(fresh, eid), "edge_count": 3,
                                      "client_ms": ms,
                                      "hops": [{k: t.get(k) for k in ("source", "target", "http_status", "result", "duration_ms")}
                                               for t in traces_for(fresh, eid)]}


def test_at03_cung_nghiep_vu_hai_kien_truc(fresh):
    """AT03 [Y2] Cùng SV/học phần cho kết quả nghiệp vụ như nhau ở hai kiến trúc (số tiền, ghi danh)"""
    a = register(fresh, "p2p", "SV003", "INT108")[0].json()
    b = register(fresh, "hub", "SV003", "INT108")[0].json()
    fa = records_for("finance", a["event"]["event_id"])[0]
    fb = records_for("finance", b["event"]["event_id"])[0]
    assert fa["amount"] == fb["amount"] == 4 * 500000
    la = records_for("lms", a["event"]["event_id"])[0]
    lb = records_for("lms", b["event"]["event_id"])[0]
    assert la["student_id"] == lb["student_id"] == "SV003" and la["course_id"] == lb["course_id"] == "INT108"


def test_at04_them_notification_p2p_phai_sua_academic(fresh):
    """AT04 [Y5,Y7] P2P thêm Notification: thành phần phải đổi là Academic; cạnh tăng 2 → 3"""
    change = set_notification(fresh, "p2p", True)
    assert change["changed_component"] == "academic"
    r, _ = register(fresh, "p2p", "SV002", "INT105")
    body = r.json()
    eid = body["event"]["event_id"]
    assert body["state"] == "completed"
    assert edges_for(fresh, eid) == ["academic→finance", "academic→lms", "academic→notification"]
    note = records_for("notification", eid)
    assert len(note) == 1
    msg = json.dumps(note[0], ensure_ascii=False).lower()
    assert "thanh toán" not in msg.replace("chưa thanh toán", ""), "Thông báo không được khẳng định đã thanh toán"
    METRICS["scenarios"]["p2p_v2"] = {"event_id": eid, "edges": edges_for(fresh, eid), "edge_count": 3,
                                      "changed_component": change["changed_component"], "diff": change.get("diff"),
                                      "file": change.get("file")}


def test_at05_them_notification_hub_chi_sua_hub(fresh):
    """AT05 [Y5,Y7] Hub thêm Notification: chỉ Hub đổi, Academic/LMS/Finance giữ nguyên PID; cạnh 3 → 4"""
    before = pids(fresh)
    p2p_cfg_before = state(fresh)["topologies"]["p2p"]
    change = set_notification(fresh, "hub", True)
    assert change["changed_component"] == "hub"
    after_cfg = state(fresh)["topologies"]
    assert after_cfg["p2p"]["edge_count"] == p2p_cfg_before["edge_count"], "Cấu hình Academic không được đổi"
    r, _ = register(fresh, "hub", "SV002", "INT105")
    body = r.json()
    eid = body["event"]["event_id"]
    assert body["state"] == "completed"
    assert edges_for(fresh, eid) == ["academic→hub", "hub→finance", "hub→lms", "hub→notification"]
    after = pids(fresh)
    for role in ("academic", "lms", "finance"):
        assert before[role] == after[role], f"{role} không được khởi động lại khi thêm Notification ở Hub"
    METRICS["scenarios"]["hub_v2"] = {"event_id": eid, "edges": edges_for(fresh, eid), "edge_count": 4,
                                      "changed_component": change["changed_component"], "diff": change.get("diff"),
                                      "file": change.get("file"),
                                      "pids_unchanged": {r_: before[r_] for r_ in ("academic", "lms", "finance")}}


def test_at06_hub_tam_ngung_spof(fresh):
    """AT06 [Y8,C2] Dừng Hub thật: giao dịch Hub thất bại, đích không nhận gì; P2P cùng lúc vẫn hoàn tất"""
    pid_before = pids(fresh)["hub"]
    r = fresh.post("/api/services/hub/stop")
    assert r.status_code == 200, r.text
    assert not port_open(PORT["hub"]), "Cổng Hub phải đóng sau khi dừng tiến trình"
    assert pids(fresh)["hub"] is None
    lms_before = len(worker("lms", "/records").json())
    fin_before = len(worker("finance", "/records").json())
    rh, _ = register(fresh, "hub", "SV005", "INT108")
    hub_body = rh.json()
    assert rh.status_code == 503 and hub_body["state"] == "failed"
    eid = hub_body["event"]["event_id"]
    assert [d["result"] for d in hub_body["deliveries"]] == ["unreachable"]
    assert len(worker("lms", "/records").json()) == lms_before
    assert len(worker("finance", "/records").json()) == fin_before
    rp, _ = register(fresh, "p2p", "SV005", "INT108")
    assert rp.status_code == 201 and rp.json()["state"] == "completed", "P2P không phụ thuộc Hub"
    METRICS["scenarios"]["hub_outage"] = {
        "hub_pid_before": pid_before, "hub_port_open": False, "hub_mode_http": rh.status_code,
        "hub_mode_state": hub_body["state"], "hub_mode_deliveries": hub_body["deliveries"],
        "p2p_state_same_time": rp.json()["state"], "event_id": eid,
        "lms_records_unchanged": True, "finance_records_unchanged": True}
    # phục hồi
    r = fresh.post("/api/services/hub/start")
    assert r.status_code == 200, r.text
    pid_after = pids(fresh)["hub"]
    assert pid_after and pid_after != pid_before
    rr = fresh.post(f"/api/retry/{eid}")
    assert rr.status_code == 200, rr.text
    retry = rr.json()
    assert retry["state"] == "completed" and retry["attempt"] == 2
    assert len(records_for("lms", eid)) == 1 and len(records_for("finance", eid)) == 1
    METRICS["scenarios"]["hub_recovery"] = {"hub_pid_after": pid_after, "retry_state": retry["state"],
                                            "attempt": retry["attempt"], "records_per_target": 1}


def test_at07_dich_loi_p2p_partial_roi_retry(fresh):
    """AT07 [C2] P2P khi Finance ngừng: trạng thái một phần; bật lại rồi thử lại không tạo trùng LMS"""
    assert fresh.post("/api/services/finance/stop").status_code == 200
    r, _ = register(fresh, "p2p", "SV007", "INT102")
    body = r.json()
    eid = body["event"]["event_id"]
    assert body["state"] == "partial"
    results = {d["target"]: d["result"] for d in body["deliveries"]}
    assert results["lms"] == "delivered" and results["finance"] == "unreachable"
    assert fresh.post("/api/services/finance/start").status_code == 200
    retry = fresh.post(f"/api/retry/{eid}").json()
    results2 = {d["target"]: d["result"] for d in retry["deliveries"]}
    assert retry["state"] == "completed"
    assert results2["lms"] == "duplicate" and results2["finance"] == "delivered"
    assert len(records_for("lms", eid)) == 1 and len(records_for("finance", eid)) == 1
    METRICS["scenarios"]["p2p_finance_outage"] = {"first": results, "retry": results2, "state_after_retry": retry["state"]}


def test_at08_dich_loi_hub_partial(fresh):
    """AT08 [C2] Hub khi Finance ngừng: Hub vẫn giao LMS, báo Finance lỗi; Academic không cần biết Finance"""
    assert fresh.post("/api/services/finance/stop").status_code == 200
    r, _ = register(fresh, "hub", "SV008", "INT102")
    body = r.json()
    assert body["state"] == "partial"
    results = {d["target"]: d["result"] for d in body["deliveries"]}
    assert results["lms"] == "delivered" and results["finance"] == "unreachable"
    assert fresh.post("/api/services/finance/start").status_code == 200
    METRICS["scenarios"]["hub_finance_outage"] = {"first": results}


def test_at09_kiem_tra_du_lieu_dau_vao(fresh):
    """AT09 [C2] Dữ liệu sai định dạng → 422; SV không tồn tại → 404; không phát sinh bản ghi"""
    bad = fresh.post("/api/register", json={"mode": "p2p", "student_id": "abc", "course_id": "INT105"})
    assert bad.status_code == 422
    missing = fresh.post("/api/register", json={"mode": "p2p", "student_id": "SV999", "course_id": "INT105"})
    assert missing.status_code == 404
    wrong_mode = fresh.post("/api/register", json={"mode": "esb", "student_id": "SV001", "course_id": "INT105"})
    assert wrong_mode.status_code == 422
    assert worker("lms", "/records").json() == [] and worker("finance", "/records").json() == []
    METRICS["scenarios"]["validation"] = {"bad_format": bad.status_code, "unknown_student": missing.status_code,
                                          "unknown_mode": wrong_mode.status_code}


def test_at10_chong_dang_ky_trung(fresh):
    """AT10 [C2] Gửi lại cùng SV/học phần/chế độ → 409, không tạo khoản học phí thứ hai"""
    first, _ = register(fresh, "p2p", "SV010", "INT105")
    assert first.status_code == 201
    second, _ = register(fresh, "p2p", "SV010", "INT105")
    assert second.status_code == 409
    fin = [r for r in worker("finance", "/records").json() if r["student_id"] == "SV010"]
    assert len(fin) == 1
    METRICS["scenarios"]["duplicate_registration"] = {"first": first.status_code, "second": second.status_code,
                                                      "finance_rows": len(fin)}


def test_at11_idempotent_receiver(fresh):
    """AT11 [C2] Đích nhận lại cùng event → không ghi trùng; cùng event_id nhưng nội dung khác → 409"""
    body = register(fresh, "p2p", "SV011", "INT102")[0].json()
    event = body["event"]
    replay = worker("lms", "/events", "post", event)
    assert replay.status_code == 200 and replay.json().get("duplicate") is True
    tampered = {**event, "credits": event["credits"] + 1}
    conflict = worker("finance", "/events", "post", tampered)
    assert conflict.status_code == 409
    assert len(records_for("lms", event["event_id"])) == 1
    assert records_for("finance", event["event_id"])[0]["amount"] == event["credits"] * event["unit_price"]
    import uuid
    other = {**event, "event_id": str(uuid.uuid4())}
    same_business = worker("finance", "/events", "post", other)
    assert same_business.status_code == 409, "Cùng SV/học phần/học kỳ nhưng event_id khác không được tạo khoản phí thứ hai"
    fin_rows = [r for r in worker("finance", "/records").json() if r["student_id"] == event["student_id"]]
    assert len(fin_rows) == 1
    METRICS["scenarios"]["idempotency"] = {"replay_status": replay.status_code, "tampered_status": conflict.status_code,
                                           "same_business_new_id_status": same_business.status_code}


def test_at12_dem_ket_noi_khop_cau_hinh_va_cong_thuc(fresh):
    """AT12 [Y7] Số cạnh quan sát khớp cấu hình; công thức n(n−1)/2 và n cho bảng tăng trưởng"""
    topo = state(fresh)["topologies"]
    assert topo["p2p"]["edge_count"] == 2 and topo["hub"]["edge_count"] == 3
    set_notification(fresh, "p2p", True)
    set_notification(fresh, "hub", True)
    topo = state(fresh)["topologies"]
    assert topo["p2p"]["edge_count"] == 3 and topo["hub"]["edge_count"] == 4
    growth = [{"n": n, "p2p_full_mesh": n * (n - 1) // 2, "p2p_directed": n * (n - 1), "hub": n,
               "fanout_p2p": n - 1, "fanout_hub": n} for n in range(2, 13)]
    METRICS["growth"] = growth
    METRICS["observed_edges"] = {"p2p_v1": 2, "hub_v1": 3, "p2p_v2": 3, "hub_v2": 4}


def test_at13_do_tre_hai_kien_truc(fresh):
    """AT13 [Y7] Đo thời gian phản hồi 20 lượt mỗi kiến trúc (loopback) và số chặng (hop)"""
    data = {}
    for mode in ("p2p", "hub"):
        times = []
        for i in range(1, 21):
            r, ms = register(fresh, mode, f"SV{i:03d}", "INT102")
            assert r.status_code == 201 and r.json()["state"] == "completed"
            times.append(ms)
        data[mode] = {"n": len(times), "mean_ms": round(statistics.mean(times), 1),
                      "median_ms": round(statistics.median(times), 1),
                      "p95_ms": round(sorted(times)[int(0.95 * len(times)) - 1], 1),
                      "min_ms": round(min(times), 1), "max_ms": round(max(times), 1),
                      "hops_per_target": 1 if mode == "p2p" else 2}
    METRICS["latency"] = data


def test_at14_tien_trinh_va_csdl_doc_lap(fresh):
    """AT14 [Y2,C4] Năm dịch vụ là năm tiến trình riêng (PID khác nhau), mỗi dịch vụ một cổng và CSDL riêng"""
    p = pids(fresh)
    assert all(p[r] for r in ROLES)
    assert len(set(p.values())) == len(ROLES)
    for role in ROLES:
        assert port_open(PORT[role])
        h = worker(role, "/health").json()
        assert h["pid"] == p[role] and h["service"] == role
    METRICS["processes"] = {r: {"pid": p[r], "port": PORT[r]} for r in ROLES}


def test_at15_timeout_nhung_dich_da_ghi(fresh):
    """AT15 [C2] Đích ghi xong nhưng phản hồi quá thời gian chờ → timeout (không coi là chưa ghi); retry không trùng"""
    r = worker("lms", "/demo/behavior", "post", {"delay_seconds": 1.6, "fail_before_write": False})
    assert r.status_code == 200
    try:
        body = register(fresh, "p2p", "SV015", "INT105")[0].json()
        eid = body["event"]["event_id"]
        results = {d["target"]: d["result"] for d in body["deliveries"]}
        assert results["lms"] == "timeout" and results["finance"] == "delivered"
        assert body["state"] == "partial"
        assert len(records_for("lms", eid)) == 1, "LMS đã ghi dù Academic hết thời gian chờ"
    finally:
        worker("lms", "/demo/behavior", "post", {"delay_seconds": 0, "fail_before_write": False})
    retry = fresh.post(f"/api/retry/{eid}").json()
    results2 = {d["target"]: d["result"] for d in retry["deliveries"]}
    assert retry["state"] == "completed" and results2["lms"] == "duplicate"
    assert len(records_for("lms", eid)) == 1
    METRICS["scenarios"]["timeout_written"] = {"first": results, "retry": results2}
