"""ACT a1b64e evidence and negative controls for the keyboard walk."""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11ydom import audit_keyboard, _programmatic_targets
from a11y_toolkit.a11yact import act_rules_for

rule, = act_rules_for('kbd_trap')
assert rule['url'].endswith('/a1b64e/proposed/')
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('Keyboard tests skipped without Playwright')
    sys.exit(0)

with sync_playwright() as pw:
    import os
    engine = os.environ.get('A11Y_REQUIRED_BROWSER', 'chromium')
    if not Path(getattr(pw, engine).executable_path).exists():
        if 'A11Y_REQUIRED_BROWSER' in os.environ:
            raise RuntimeError(f'Missing required browser: {engine}')
        print('Keyboard tests skipped without Chromium')
        sys.exit(0)
    from a11y_toolkit.a11ydom import _guarded_launch
    browser = _guarded_launch(getattr(pw, engine))
    try:
        page = browser.new_page()
        page.set_content('<button>Available but skipped by the browser</button>')
        assert _programmatic_targets(page, 8) == (0, False)
        page.set_content('<button disabled>Disabled</button><button hidden>Hidden</button>')
        assert _programmatic_targets(page, 8) == (0, True)
    finally:
        browser.close()


def walk(html, steps=8, lang='en'):
    # La ventana de observación del recorrido (75 ms) compite con los
    # onblur/setTimeout del fixture (20 ms). Dos carreras ambientales
    # conocidas, medidas: con carga el refoco llega tarde, y EN BATERÍA
    # macOS estrangula los timers de Chromium (setTimeout(20) tarda una
    # mediana de ~190 ms, medido el 13-dic) y ningún recorrido puede
    # confirmar la trampa. El motor la DECLARA con act_skipped, jamás la
    # inventa. El test reintenta una vez; el comportamiento público no
    # cambia y una trampa que solo sale con suerte se investiga.
    html = html.replace('<button', '<button tabindex="0"').replace('<a href=', '<a tabindex="0" href=')
    ultimo = None
    for _intento in (1, 2):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'page.html'
            path.write_text('<!doctype html><title>Booking</title><body>' + html, encoding='utf-8')
            ultimo = audit_keyboard(path.as_uri(), max_steps=steps, lang=lang, browser=engine)
        assert ultimo['browser'] == engine, ultimo
        if ultimo['findings'] or not ultimo.get('act_skipped'):
            return ultimo
    return ultimo


def clean(result, resolved=True):
    assert not any(h['signal'] == 'kbd_trap' for h in result['findings']), result
    assert bool(result['act_skipped']) != resolved, result
    assert result['score'] == 100, result


late = """<button>Previous</button>
<button onblur="setTimeout(() => this.focus(), 20)">Stay</button>
<button>Next</button>"""
issues = set()
for lang in ('es', 'en'):
    trapped = walk(late, lang=lang)
    finding, = trapped['findings']
    assert finding['signal'] == 'kbd_trap' and finding['criterion'].startswith('2.1.2')
    assert trapped['score'] == 88 and finding['remediation']
    assert not trapped['act_skipped'] and trapped['act_targets']['a1b64e'] == 2
    assert 'review_prompts' not in trapped, trapped   # trampa CONFIRMADA: hallazgo, sin pregunta
    assert trapped['cycle']['reverse_releases'] is False
    assert trapped['cycle']['reverse_after_escape'] is False
    issues.add(finding['issue'])
assert len(issues) == 2

one_way = walk("""<button>First</button><button
 onkeydown="if(event.key==='Tab' && !event.shiftKey) event.preventDefault()">Next</button>""")
clean(one_way)
assert one_way['cycle']['reverse_releases'] is True
escape = walk("""<button onkeydown="if(event.key==='Escape') this.onkeydown=null;
 else if(event.key==='Tab') event.preventDefault()">Dismiss</button>""")
clean(escape)
assert escape['cycle']['escape_releases'] is True
after = walk("""<button onkeydown="if(event.key==='Escape') this.ready=true;
 if(event.key==='Tab' && !(this.ready && event.shiftKey)) event.preventDefault()">Back</button>""")
clean(after)
assert after['cycle']['reverse_after_escape'] is True

uncertain = walk("""<dialog open><button onkeydown="if(event.key==='Tab') event.preventDefault()"
 onclick="this.parentNode.close()">Done</button></dialog>""")
clean(uncertain, False)
long_page = walk('<button>Item</button>' * 10, 4)
clean(long_page, False)
assert long_page['cycle']['budget_exhausted']
for html, count in [('<button disabled>Disabled</button><input hidden>', 0),
                    ('<div tabindex="-1">Result</div>', 1), ('<button>Go</button>', 1)]:
    result = walk(html)
    clean(result)
    assert result['act_targets']['a1b64e'] == count
print('Keyboard ACT checks passed including reverse exits, Escape, scoring and unresolved walks')


# ACT 80af7b: ciclo liberado (Escape devuelve el foco fuera) = PREGUNTA de
# revisión, jamás hallazgo de trampa ni efecto en la nota.
modal = """<div id="modal" tabindex="-1"><button>Guardar</button>
<button>Cerrar</button></div><a href="#" id="fuera">Siguiente sección</a>
<script>
const m = document.getElementById('modal');
m.addEventListener('keydown', e => {
  if (e.key === 'Escape') document.getElementById('fuera').focus(); });
m.addEventListener('focusout', e => {
  if (!m.contains(e.relatedTarget))
    setTimeout(() => m.querySelector('button').focus(), 20); });
</script>"""
liberado = walk(modal, steps=10)
assert not any(h['signal'] == 'kbd_trap' for h in liberado['findings']), liberado
assert liberado['score'] == 100, liberado
prompt, = liberado['review_prompts']
assert prompt['kind'] == 'kbd_cycle' and prompt['elements'], prompt
assert prompt['question'], prompt
assert 'released_by' not in prompt, prompt   # indeciso: la salida no quedó medida
assert liberado['cycle']['detected'], liberado['cycle']
assert liberado['act_skipped'] == {'a1b64e': 1}, liberado   # y se DECLARA indeciso
print('kbd_cycle review prompt OK: indeciso declarado + pregunta,',
      len(prompt['elements']), 'elementos')
