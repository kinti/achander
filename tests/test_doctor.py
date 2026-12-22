"""doctor: the environment readiness check.

Contract: pure checks (no network, no browser launch), a structured list with
ok/optional/missing statuses, and a verdict that is 2 only when the python or
engine check itself is missing, 1 when any optional piece or the promised es
pack is missing, 0 when everything is present. On a healthy install the real
check list must be all-ok: this machine either runs the suite or does not."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from a11y_toolkit.a11ydoctor import run_checks, verdict

results = []


def check(name, cond):
    results.append((name, bool(cond)))
    print(('ok  ' if cond else 'FAIL') + ' ' + name)


checks = run_checks()
names = [c['name'] for c in checks]
check('checks present', len(checks) >= 8)
check('statuses are from the closed set',
      all(c['status'] in ('ok', 'optional', 'missing') for c in checks))
check('critical pieces ok on this install',
      all(c['status'] == 'ok' for c in checks if c['name'] in ('python >= 3.9', 'engine import')))
check('es pack present (product promise)',
      any(c['name'].startswith('locale') and c['status'] == 'ok' for c in checks))
check('verdict mapping: all-ok list is 0',
      verdict([{'name': 'x', 'status': 'ok'}]) == 0)
check('verdict mapping: optional missing is 1',
      verdict([{'name': 'x', 'status': 'ok'}, {'name': 'y', 'status': 'optional'}]) == 1)
check('verdict mapping: engine missing is 2',
      verdict([{'name': 'engine import', 'status': 'missing'}]) == 2)
check('verdict mapping: python missing is 2',
      verdict([{'name': 'python >= 3.9', 'status': 'missing'}]) == 2)
check('remedies only on non-ok rows',
      all((not c['remedy']) or c['status'] != 'ok' for c in checks))

fallos = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(fallos)}/{len(results)} checks")
if fallos:
    print('FALLOS:', fallos)
    sys.exit(1)
print('DOCTOR OK ✓ (diagnóstico puro, sin red y sin lanzar navegador)')
