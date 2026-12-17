#!/usr/bin/env python3
"""Señales estáticas de medios y movimiento (tanda dic-2026).

- audio_no_transcript (1.2.1): <audio> con reproductor visible y sin pista
  ni descripción asociada. 1.2.1 pide alternativa textual para el audio.
  La evidencia no prueba la ausencia total (la transcripción puede enlazarse
  en otra página): severity low, nota honesta.
- live_region_hidden (4.1.3): región viva oculta (hidden, aria-hidden,
  display:none). Oculta no anuncia en ninguna combinación AT medida; si
  recibe contenido antes de revelarse, es silencio. Low con el porqué.
- view_transitions_motion (2.3.3): la API de View Transitions ignora
  prefers-reduced-motion por diseño; el CSS de la página opta a nombre de
  transición y no lleva override de movimiento reducido (AAA, low)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from a11y_toolkit.a11yaudit import _inline_hidden, audit_html
from media_controls import CASES


def _sig(html, **kw):
    r = audit_html(html, **kw)
    assert not r.get('error'), r.get('error')
    return r['findings']


BASE = ('<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<title>Medios</title>%s</head><body><main><h1>Medios</h1>%s'
        '</main></body></html>')

# ── audio_no_transcript ────────────────────────────────────────────────────
f = _sig(BASE % ('', '<audio controls src="charla.mp3"></audio>'))
hits = [h for h in f if h['signal'] == 'audio_no_transcript']
assert hits, [h['signal'] for h in f]
assert hits[0]['criterion'].startswith('1.2.1'), hits[0]['criterion']
assert hits[0]['severity'] == 'low', hits[0]['severity']

# Long malformed tokens must not hide a later real declaration.
assert _inline_hidden({'style': 'x' * 100000 + ';display:none'})
for name, signal, expected, fragment in CASES:
    findings = _sig(BASE % ('', fragment))
    assert sum(h['count'] for h in findings if h['signal'] == signal) == expected, name

# sin controls (ambiente) no se exige transcripción al estilo
f = _sig(BASE % ('', '<audio src="ambiente.mp3" autoplay muted></audio>'))
assert not [h for h in f if h['signal'] == 'audio_no_transcript'], 'FP sin controls'

# ── live_region_hidden ─────────────────────────────────────────────────────
f = _sig(BASE % ('', '<div role="alert" id="al">.</div>'
                 '<div aria-live="polite" style="display:none" id="lr">.</div>'
                 '<div role="status" aria-hidden="true" id="st">.</div>'))
hits = [h for h in f if h['signal'] == 'live_region_hidden']
assert hits, [h['signal'] for h in f]
assert hits[0]['criterion'].startswith('4.1.3'), hits[0]['criterion']
assert len(hits[0].get('examples', [])) >= 2, hits[0].get('examples')

# visibles no acusan; aria-live="off" es el autor diciendo «no anuncies»
f = _sig(BASE % ('', '<div role="status" id="ok">Listo</div>'
                 '<div aria-live="off" hidden id="apagada">.</div>'))
assert not [h for h in f if h['signal'] == 'live_region_hidden'], 'FP live region'

# ── view_transitions_motion ────────────────────────────────────────────────
f = _sig(BASE % ('<style>.card { view-transition-name: card-x; }</style>', ''))
hits = [h for h in f if h['signal'] == 'view_transitions_motion']
assert hits, [h['signal'] for h in f]
assert hits[0]['criterion'].startswith('2.3.3'), hits[0]['criterion']
assert hits[0]['severity'] == 'low', hits[0]['severity']

# con el override de movimiento reducido en el CSS de la página, pasa
f = _sig(BASE % ('<style>.card { view-transition-name: card-x; }\n'
                 '@media (prefers-reduced-motion: reduce) {\n'
                 '  ::view-transition-group(*) { animation: none; }\n'
                 '}</style>', ''))
assert not [h for h in f if h['signal'] == 'view_transitions_motion'], 'FP VT guard'

# startViewTransition en script inline sin override en toda la página
f = _sig(BASE % ('<script>document.addEventListener("click", () => {'
                 'document.startViewTransition(actualizar);});</script>', ''))
hits = [h for h in f if h['signal'] == 'view_transitions_motion']
assert hits, [h['signal'] for h in f]

# …y con la guarda matchMedia en el mismo script, no acusa
f = _sig(BASE % ('<script>const prm = matchMedia("(prefers-reduced-motion: '
                 'reduce)").matches; if (!prm) '
                 'document.startViewTransition(actualizar);</script>', ''))
assert not [h for h in f if h['signal'] == 'view_transitions_motion'], 'FP VT JS'

print('TEST MEDIOS WAVE ESTATICO PASA ✓ (audio, live region oculta, VT motion)')

# A hidden nested player or a template cannot borrow the outer player's
# tracks, close its record prematurely or suppress the next sibling.
for fragment, expected in [
    ('<video><template><video><track></video></template><track src="text.vtt" srclang="en"></video>', 0),
    ('<video><video hidden><track src="text.vtt"></video></video>', 1),
    ('<video hidden></video><video><div><track src="text.vtt"></div></video>', 1),
    ('<video><track kind="descriptions"></video>', 1),
    ('<video style="display:none"></video><video aria-hidden="true"></video>', 1),
    ('<video controls>', 1),
]:
    findings = _sig(BASE % ('', fragment))
    assert sum(h['count'] for h in findings if h['signal'] == 'video_captions') == expected, fragment
players = '<audio controls></audio>' * 9
hit = next(h for h in _sig(BASE % ('', players)) if h['signal'] == 'audio_no_transcript')
assert hit['count'] == 9, hit
print('Media ownership, visibility and uncapped instance counts OK')
