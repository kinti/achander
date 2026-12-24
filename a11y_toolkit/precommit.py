"""pre-commit hook: WCAG 2.2 audit of the HTML files pre-commit stages.

pre-commit passes the staged paths as arguments; this hook audits each one
with the static engine (no browser) and fails the hook when at least one
finding meets the severity gate. The default gate is medium, the same
threshold as the documented write-time guard. This is a filter, not
conformance: automated checks cover about one third of WCAG.

Installed as the ``achander-precommit`` console script, referenced by
``.pre-commit-hooks.yaml`` at the repository root.
"""

import argparse
import sys

from a11y_toolkit.a11yaudit import MAX_HTML, audit_html

_SEVERITY_RANK = {'low': 0, 'medium': 1, 'high': 2}
_MAX_PRINTED = 10


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='achander-precommit',
        description='Audit staged HTML files against WCAG 2.2 (static engine).',
    )
    parser.add_argument('--fail-severity', default='medium',
                        choices=['low', 'medium', 'high'],
                        help='lowest severity that fails the hook (default medium)')
    parser.add_argument('--lang', default='en', choices=['en', 'es', 'pt-BR'],
                        help='finding language (default en)')
    parser.add_argument('staged', nargs='+', help='HTML files staged by pre-commit')
    args = parser.parse_args(argv)
    gate = _SEVERITY_RANK[args.fail_severity]

    # M-08 (auditoría 24-dic): los hallazgos llevan →, ≥ y texto localizado;
    # en Windows una redirección hereda cp1252 y el primer carácter no
    # codificable mataba el hook con UnicodeEncodeError. El CLI (a11y.py)
    # ya reconfigura stdio; este entry point no lo hacía.
    try:
        from a11y_toolkit.a11y import _utf8_stdio
        _utf8_stdio()
    except ImportError:  # noqa: BLE001 — a11y ausente en instalaciones mínimas
        for _stream in (sys.stdout, sys.stderr):
            if hasattr(_stream, 'reconfigure'):
                try:
                    _stream.reconfigure(encoding='utf-8', errors='backslashreplace')
                except (ValueError, OSError, AttributeError):
                    pass

    failed = False
    for path in args.staged:
        try:
            with open(path, encoding='utf-8', errors='replace') as fh:
                text = fh.read(MAX_HTML + 1)
        except OSError as exc:
            print('%s: unreadable (%s)' % (path, exc))
            failed = True
            continue
        report = audit_html(text, url=path, lang=args.lang)
        if report.get('error') or not isinstance(report.get('findings'), list):
            print('%s: %s' % (path, report.get('error')
                              or 'the engine returned no findings list'))
            failed = True
            continue
        findings = report['findings']
        summary = report.get('summary') or {}
        print('%s: score %s, %d findings (high %s / medium %s / low %s)' % (
            path, report.get('score'), len(findings),
            summary.get('high', 0), summary.get('medium', 0), summary.get('low', 0)))
        breaching = [h for h in findings
                     if _SEVERITY_RANK.get(h.get('severity', ''), 0) >= gate]
        for h in breaching[:_MAX_PRINTED]:
            print('  %s: %s: %s' % (h.get('severity'), h.get('criterion'), h.get('issue')))
        if len(breaching) > _MAX_PRINTED:
            print('  ... and %d more at or above the gate' % (len(breaching) - _MAX_PRINTED))
        if breaching:
            failed = True

    if failed:
        print('achander: findings at or above %s severity. A filter, not '
              'conformance: run the full audit for the complete picture.' % args.fail_severity)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
