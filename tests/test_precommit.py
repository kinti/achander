"""precommit hook contract: an audit that did not happen must fail the hook.

The engine returns {'error': ...} (no findings) when the HTML exceeds
MAX_HTML; the hook must treat that as a failure, never as "0 findings, go
ahead". Reading is clamped to MAX_HTML + 1 characters; unreadable files fail;
the severity gate and the lang choice behave as documented."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from a11y_toolkit.precommit import main
from a11y_toolkit.a11yaudit import MAX_HTML

import tempfile

results = []


def check(name, cond):
    results.append((name, bool(cond)))
    print(('ok  ' if cond else 'FAIL') + ' ' + name)


tmp = tempfile.mkdtemp()
p_big = os.path.join(tmp, 'big.html')
with open(p_big, 'w', encoding='utf-8') as fh:
    fh.write('<html lang="en"><body>' + 'x' * (MAX_HTML + 500) + '</body></html>')

captured = []


def capture_print(text):
    captured.append(text)


import builtins
_real_print = builtins.print
builtins.print = capture_print
try:
    rc_big = main([p_big])
finally:
    builtins.print = _real_print

big_out = '\n'.join(captured)
check('oversized file fails the hook', rc_big == 1)
check('oversized file names the real cause, not "0 findings"',
      p_big in big_out and 'larger than' in big_out and '0 findings' not in big_out)

p_bad = os.path.join(tmp, 'bad.html')
with open(p_bad, 'w', encoding='utf-8') as fh:
    fh.write('<html lang="en"><head><title>t</title></head><body><img src="a.png"></body></html>')
captured.clear()
builtins.print = capture_print
try:
    rc_bad = main([p_bad])
finally:
    builtins.print = _real_print
check('broken file fails at the medium gate', rc_bad == 1)

p_ok = os.path.join(tmp, 'ok.html')
with open(p_ok, 'w', encoding='utf-8') as fh:
    fh.write('<html lang="en"><head><title>ok</title></head><body><h1>Hi</h1><p>Plain page.</p></body></html>')
rc_ok = main([p_ok])
check('clean file passes', rc_ok == 0)

p_ghost = os.path.join(tmp, 'ghost.html')
rc_ghost = main([p_ghost])
check('unreadable file fails', rc_ghost == 1)

rc_ptbr = main([p_ok, '--lang', 'pt-BR'])
check('pt-BR accepted as hook language', rc_ptbr == 0)

import shutil
shutil.rmtree(tmp, ignore_errors=True)

fallos = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(fallos)}/{len(results)} checks")
if fallos:
    print('FALLOS:', fallos)
    sys.exit(1)
print('PRECOMMIT OK ✓ (error del motor = fallo del hook; lectura acotada; pt-BR)')
