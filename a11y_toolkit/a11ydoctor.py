"""Environment readiness check: what can this machine run right now?

Pure checks, no network, no browser launch: interpreter and engine version,
locale packs, optional extras (Pillow, certifi), the commands the launchers
need (uv, node, playwright) and whether a Chromium build is installed for the
rendered lane. Exit codes: 0 ready, 1 degraded (optional pieces missing),
2 critical pieces missing. This is a diagnosis, not an audit.
"""

import os
import shutil
import sys


def run_checks():
    checks = []

    def add(name, ok, detail, remedy='', optional=False):
        checks.append({
            'name': name,
            'status': 'ok' if ok else ('optional' if optional else 'missing'),
            'detail': detail,
            'remedy': remedy if not ok else '',
        })

    major, minor = sys.version_info[:2]
    py_ok = (major, minor) >= (3, 9)
    add('python >= 3.9', py_ok, f'{major}.{minor}', 'Install Python 3.9 or newer')

    try:
        from a11y_toolkit import server as _server
        engine_version = getattr(_server, 'VERSION', '?')
        add('engine import', True, f'Achander engine {engine_version}')
    except Exception as exc:  # pragma: no cover - only on broken installs
        add('engine import', False, f'{type(exc).__name__}: {exc}',
            'Reinstall: python -m pip install a11y-toolkit')

    try:
        # B-05 (auditoría 24-dic): available() excluye _template por
        # diseño, y el doctor exige los TRES idiomas prometidos (antes
        # solo es; pt-BR se anunciaba sin comprobarse)
        from .a11yi18n import available
        packs = sorted(available())
        required_packs = {'en', 'es', 'pt-BR'}
        missing_packs = sorted(required_packs - set(packs))
        add('locale packs (en/es/pt-BR required)', not missing_packs,
            ', '.join(packs) if packs else 'none found',
            ('Reinstall the package so a11y_toolkit/locales ships complete'
             + (f' (missing: {", ".join(missing_packs)})' if missing_packs else '')))
    except OSError as exc:
        add('locale packs (en/es/pt-BR required)', False, str(exc), '')

    try:
        import PIL  # noqa: F401
        add('Pillow (image decoding for pixel contrast)', True, 'installed')
    except ImportError:
        add('Pillow (image decoding for pixel contrast)', False, 'not installed',
            'python -m pip install Pillow', optional=True)

    try:
        import certifi  # noqa: F401
        add('certifi (TLS fallback bundle)', True, 'installed')
    except ImportError:
        add('certifi (TLS fallback bundle)', False, 'not installed',
            'python -m pip install certifi', optional=True)

    for cmd, why, remedy in (
        ('uv', 'uvx launcher for the MCP server', 'pipx install uv'),
        ('node', 'npm launcher (npx -y -p @kinti/a11y-toolkit)', ''),
        ('git', 'audit --changed and pre-commit flows', ''),
    ):
        found = shutil.which(cmd)
        add(f'{cmd} on PATH', bool(found), found or 'not found', remedy, optional=True)

    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe = pw.chromium.executable_path
        add('Playwright Chromium for rendered checks', os.path.exists(exe),
            exe if os.path.exists(exe) else 'not installed',
            'python -m pip install playwright && playwright install chromium',
            optional=True)
    except Exception:
        add('Playwright Chromium for rendered checks', False, 'playwright not installed',
            'python -m pip install playwright && playwright install chromium',
            optional=True)

    return checks


def verdict(checks):
    """2 = a critical piece (python or the engine itself) is missing;
    1 = core works but optional pieces or the promised es pack are missing;
    0 = everything present."""
    by = {c['name']: c['status'] for c in checks}
    if by.get('python >= 3.9') == 'missing' or by.get('engine import') == 'missing':
        return 2
    if any(c['status'] != 'ok' for c in checks):
        return 1
    return 0


def doctor_main(argv=None):
    # M-11 (auditoría 24-dic): argparse de verdad — --help funciona, un flag
    # desconocido da rc 2 (antes se ignoraban y corrían los checks igual)
    import argparse
    ap = argparse.ArgumentParser(
        prog='achander doctor',
        description='Environment self-check: interpreter, optional engines, locale packs.')
    ap.add_argument('--json', action='store_true',
                    help='machine-readable output (checks + verdict)')
    args = ap.parse_args(argv)
    checks = run_checks()
    code = verdict(checks)
    if args.json:
        import json as _json
        print(_json.dumps({'checks': checks, 'verdict': code}, ensure_ascii=False, indent=1))
        return code
    for c in checks:
        mark = {'ok': '+', 'optional': '~', 'missing': 'x'}[c['status']]
        print(f'[{mark}] {c["name"]}: {c["detail"]}')
        if c['remedy']:
            print(f'      remedy: {c["remedy"]}')
    print({0: 'READY', 1: 'DEGRADED (core works; optional pieces missing)',
           2: 'CRITICAL PIECES MISSING'}[code])
    return code


if __name__ == '__main__':
    sys.exit(doctor_main(sys.argv[1:]))
