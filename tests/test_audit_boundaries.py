"""Public regression cases for local audits, sampling and autofix."""
import hashlib
import io
import json
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11yaudit as audit, a11ybudget, a11yfix

DOC = '<!doctype html><html lang="en"><head><title>Shop</title></head><body><main><h1>Shop</h1>{}</main></body></html>'


def check(body):
    return audit.audit_html(DOC.format(body), url='page.html')


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'page.html'
    reports = []
    for raw, loss in [(b'\xff', True), (b'\xfe', True), ('\ufffd'.encode(), False),
                      (b'\xef\xbb\xbfA\r\n', False)]:
        path.write_bytes(raw)
        output = io.StringIO()
        with redirect_stdout(output):
            rc = audit.main(['--file', str(path), '--strict-encoding'])
        report = json.loads(output.getvalue())
        assert rc == int(loss) and report['decoding_loss'] is loss
        assert report['source_bytes_sha256'] == hashlib.sha256(raw).hexdigest()
        assert not loss or report['incomplete']
        reports.append(report)
    assert len({r['source_sha256'] for r in reports[:3]}) == 1

small = check('<button></button>')
large = check('<button></button>' * 5000)
assert small['score'] == large['score']
finding = next(h for h in large['findings'] if h['signal'] == 'ctrl_name')
assert finding['omitted_paths'] == 4995
assert a11ybudget.compare(a11ybudget.init(small), large)['new_blocking_count'] == 4999
assert a11ybudget.compare(a11ybudget.init(large), small)['ok']
for char in ('\u200b', '\u2060', '\ufeff'):
    for fragment in ('<button>{}</button>', '<button aria-label="{}">Buy</button>',
                     '<span id="x">{}</span><button aria-labelledby="x"></button>'):
        report = check(fragment.format(char))
        assert report['name_review']['count'] == 1 and report['score'] == 100
for name in ('Buy\u200b', '👩‍💻', 'كتا\u200dب'):
    assert 'name_review' not in check('<button>' + name + '</button>')
for attrs, expected in [('hidden', 0), ('hidden style="display:block"', 1),
                        ('hidden style="display:block;display:none!important"', 0),
                        ('hidden style="display:invalid"', 0),
                        ('hidden inert style="display:flex"', 0)]:
    assert check('<button ' + attrs + '></button>')['control_coverage']['affected'] == expected
assert check('<div hidden><button hidden style="display:block"></button></div>')['control_coverage']['examined'] == 0
for lang in ('en', 'es', 'pt-BR'):
    absent = a11yfix.autofix(DOC.format('').replace('<title>Shop</title>', ''), lang=lang, title='Shop')
    assert any(h['signal'] == 'title_missing' for h in absent['not_applied'])
    filled = a11yfix.autofix(DOC.format('').replace('<title>Shop', '<title>'), lang=lang, title='A & B')
    assert '<title>A &amp; B</title>' in filled['fixed_html']
    assert not any(h['signal'] == 'title_missing' for h in filled['not_applied'])
print('Local audit boundaries OK')
