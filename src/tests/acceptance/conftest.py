"""Hook ghi kết quả từng ca nghiệm thu để sinh ACCEPTANCE_REPORT.md."""
import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Gắn kết quả bước 'call' vào item để fixture _record đọc được."""
    outcome = yield
    rep = outcome.get_result()
    if rep.when == "call":
        item.rep_call = rep
