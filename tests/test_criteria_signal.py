"""criteria --list: `signal` derives from MODES_BY_CRITERION, nothing else.

Contract (F02, external review 2026-12-23): A/AA criteria with a mapped
emission mode list signal true — exactly 50 of 55; the five unmapped
(1.2.4, 1.2.5, 2.3.1, 3.2.4, 3.3.7) list false; every AAA criterion lists
false (the automated claim is A/AA only); --new-in accepts only 2.2."""

import json
import subprocess
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from a11y_toolkit.a11ycrit import MODES_BY_CRITERION, _C

PY = sys.executable
CLI = ['-m', 'a11y_toolkit.a11y', 'criteria', '--list', '--json']
results = []


def check(name, cond):
    results.append((name, bool(cond)))
    print(('ok  ' if cond else 'FAIL') + ' ' + name)


def listing(*extra):
    out = subprocess.run([PY] + CLI + list(extra), capture_output=True,
                         text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return out.returncode, out.stdout


rc, out = listing()
payload = json.loads(out)
rows = payload['criteria']
by_code = {r['code']: r for r in rows}

check('every catalog criterion is listed', len(rows) == len(_C))
sin = {'1.2.4', '1.2.5', '2.3.1', '3.2.4', '3.3.7'}
check('signal true count == MODES size (50)',
      sum(1 for r in rows if r['signal']) == len(MODES_BY_CRITERION) == 50)
check('the five unmapped A/AA list signal false',
      all(by_code[c]['signal'] is False for c in sin))
check('1.2.1 lists signal true (was a false negative)',
      by_code['1.2.1']['signal'] is True)
check('all 31 AAA list signal false',
      all(r['signal'] is False for r in rows if r['level'] == 'AAA'))
rc_yes, out_yes = listing('--level', 'AA', '--signal-filter', 'yes')
rows_yes = json.loads(out_yes)['criteria']
check('--signal-filter yes on AA returns exactly the MODES-covered AA criteria',
      rc_yes == 0
      and {r['code'] for r in rows_yes} == {c for c, (l, _m) in _C.items()
                                            if l == 'AA' and c in MODES_BY_CRITERION})
rc_bad, _ = listing('--new-in', '9.9')
check('--new-in rejects unknown versions (argparse)', rc_bad == 2)

fallos = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(fallos)}/{len(results)} checks")
if fallos:
    print('FALLOS:', fallos)
    sys.exit(1)
print('CRITERIA SIGNAL OK ✓ (una sola fuente de verdad: MODES_BY_CRITERION; AAA sin señal)')
