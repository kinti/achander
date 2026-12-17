"""Measure parser time and traced Python allocations on repeated markup."""
import json
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import audit_html, completed_report_pages


def measure(n):
    html = ('<!doctype html><html lang="en"><title>Scale</title><main><h1>Scale</h1>'
            + '<span>Text</span>' * n + '<button></button></main></html>')
    start = time.perf_counter()
    report = audit_html(html)
    elapsed = time.perf_counter() - start
    pages, error = completed_report_pages(report)
    if error or not any(f['signal'] == 'ctrl_name' for f in pages[0]['findings']):
        raise RuntimeError('Missing end marker or incomplete scan')
    tracemalloc.start()
    try:
        audit_html(html)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return dict(spans=n, seconds=round(elapsed, 3), peak_bytes=peak)


if __name__ == '__main__':
    for size in (1000, 10000, 50000):
        print(json.dumps(measure(size)), flush=True)
