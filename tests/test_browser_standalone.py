"""Verify the offline probe and CSS visibility in each required CI browser."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browser_preflight import require_or_skip
from scripts.browser_smoke import standalone
from a11y_toolkit import a11ydom

html = standalone()
assert 'window.auditSource = ' in html and '/compare' not in html
require_or_skip(__file__)
driver, browser, kind = a11ydom._start_browser('auto')
try:
    page = browser.new_page()
    page.set_content(html)
    page.wait_for_function(
        r"""() => document.querySelector('#results').textContent.trim().split('\n').length >= 13""",
        timeout=30000)
    lines = page.locator('#results').inner_text().strip().splitlines()
    assert len(lines) == 13 and all(line.startswith('PASS ') for line in lines), lines
    page.set_content('<button hidden style="display:block"></button><button hidden></button>')
    assert page.get_by_role('button').count() == 1
    assert page.locator('button').first.is_visible()
    assert not page.locator('button').last.is_visible()
    print(kind, browser.version, '13 offline probes and hidden override OK')
finally:
    try:
        browser.close()
    finally:
        driver.stop()
