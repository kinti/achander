#!/usr/bin/env python3
"""RENDERED accessibility audit via Playwright (what static HTML cannot see).

a11y_audit_dom loads the URL in Chromium and evaluates the computed DOM:
text contrast against effective backgrounds with alpha compositing, 24×24
target size (WCAG 2.2's 2.5.8), focus indicator (computed style, confirmed
with viewport screenshots: one changed pixel anywhere is a visible indicator),
:focus/:hover state contrast, open shadow DOM, same-origin iframes, scrollable
regions nothing can focus (2.1.1) and iframes taken out of the tab order with
focusable content inside (2.1.1) — plus the static signals on the live DOM.

Requires local Playwright: pip install playwright && playwright install chromium.
Honest heuristics — a filter, not a verdict.

CLI:
  a11ydom.py https://example.com [--lang es] [--timeout 45]
"""

import argparse
import asyncio
import json
import re as _re
import sys

from . import __version__ as _ENGINE_VERSION
from .a11yaudit import (CRIT, T, mark_review, _zoom_restrictions, _ARIA_GLOBAL, _NAME_PROHIBITED_ROLES, _GRAPHICS_ROLES, _IMPLICIT_ROLE,
                        _IMPLICIT_ROLE_FIXED, _INPUT_ROLE, _INPUT_TEXTUAL, _ROLES_ARIA,
                        _css_matrix_deg, _css_rotate_prop_deg, _ORIENTATION_TOLERANCE_DEG,
                        _refresh_delay, compute_score)
from .contrast import _area_percent, reported_ratio, parse_color, decode_png, sample_rgb, hexs, luminance, composite

# textos de las funciones renderizadas que NO viven en locales (errores de
# carga y limits): bilingües aquí, igual que el catálogo (invariante es/en)
_LOAD_ERR = {'es': 'no se pudo cargar: {e}',
             'en': 'could not load: {e}'}


class _NavigationHTTPError(RuntimeError):
    def __init__(self, status, url):
        super().__init__(f'HTTP {status}: could not load the requested page')
        self.status = status
        self.url = url

    def report(self, lang='en'):
        message = (f'HTTP {self.status}: no se pudo cargar la página solicitada'
                   if lang == 'es' else str(self))
        return {'error': message, 'url': self.url, 'http_status': self.status}


class _NavigationLoadError(RuntimeError):
    """The page did not load at all (timeout, network failure). Reported with
    the same clean contract as an HTTP error — never raised to the caller."""

    def __init__(self, url, reason):
        super().__init__(reason)
        self.url = url
        self.reason = reason

    def report(self, lang='en'):
        return {'error': _LOAD_ERR.get(lang, _LOAD_ERR['en']).format(e=self.reason),
                'url': self.url}


def _first_line(error):
    """One-line cause of a Playwright error (its message carries a call log)."""
    return str(error).strip().split('\n')[0] or type(error).__name__


def _is_playwright_timeout(error):
    """Playwright's TimeoutError without importing Playwright at module load
    (the toolkit must stay importable without it)."""
    try:
        from playwright.sync_api import TimeoutError as _PwTimeout
    except Exception:  # noqa: BLE001
        return False
    return isinstance(error, _PwTimeout)


def _rendered_despite_timeout(page, error):
    """True when `load` timed out but the document IS there: the navigation
    committed (the page is no longer about:blank) and the parser finished
    (readyState interactive/complete) — a hanging subresource, not a dead
    page. False for any other failure and when the navigation never committed."""
    if not _is_playwright_timeout(error):
        return False
    try:
        if page.url in ('', 'about:blank'):
            return False
        return page.evaluate('document.readyState') in ('interactive', 'complete')
    except Exception:  # noqa: BLE001
        return False


_SLOW_LOAD = {'es': ('el evento load no llegó en {t} s: se auditó el DOM ya '
                     'renderizado (readyState {rs}); lo que cargue después '
                     'no está evaluado'),
              'en': ('the load event did not fire within {t} s: the rendered '
                     'DOM was audited (readyState {rs}); whatever loads '
                     'later is not evaluated')}

# iframes fuera del presupuesto o no accesibles: parte del documento no se
# midió. Los hallazgos observados siguen; las capas de arriba (budget, ledger,
# evidencia, disprove) ya tratan un page_errors no vacío como «medición no
# completa» — el falso verde era el informe limpio con cobertura recortada
# (revisión externa 11-dic: un botón sin nombre en el 5º iframe).
_FRAMES_NOTE = {'es': ('{n} de {total} iframes del documento no se midieron '
                       '(presupuesto {budget}): los hallazgos valen, pero la '
                       'cobertura está incompleta'),
                'en': ('{n} of {total} document iframes were not measured '
                       '(budget {budget}): the findings stand, but coverage '
                       'is incomplete')}


def _load_page(page, url, timeout, wait_until='load'):
    response = page.goto(url, wait_until=wait_until, timeout=timeout)
    if response is not None and response.status >= 400:
        raise _NavigationHTTPError(response.status, page.url)


def _load_error(error, lang, template='{e}'):
    if isinstance(error, _NavigationHTTPError):
        return error.report(lang)
    return {'error': template.format(e=error)}


_LIMITS_HCM = {
    'es': ('Revisión de rellenos SVG y de estilos de foco en hasta ocho controles del '
           'documento principal. La emulación usa foco programático. Comprueba los '
           'indicadores con teclado y el contraste alto de Windows.'),
    'en': ('Reviews SVG fills and focus styles on up to eight controls in the main '
           'document. Emulation uses programmatic focus. Check indicators with the '
           'keyboard in Windows High Contrast.'),
}
_LIMITS_MOTION = {
    'es': ('Mide CSS animations y video[autoplay]. No cubre animaciones '
           'JS/WebGL ni parallax por scroll — revisión manual.'),
    'en': ('Measures CSS animations and video[autoplay]. Does not cover '
           'JS/WebGL animations or scroll parallax — manual review.'),
}

from . import a11yi18n  # noqa: E402 (tras la lectura de arialive.js)
import atexit  # noqa: E402

# browser pool: Chromium reutilizable entre llamadas consecutivas. El pool ES
# el dueño del driver — browser y Playwright nacen y mueren JUNTOS (la lección
# del «Event loop is closed»: una función abría `with sync_playwright()`,
# guardaba el browser en el pool y el with mataba la sesión que lo creó; el
# objeto huérfano quedaba en el pool con is_connected() rancio y envenenaba
# TODAS las llamadas siguientes del servidor MCP). Las auditorías nunca cierran
# el navegador del pool: cierran su página/contexto y lo devuelven caliente;
# el driver muere una sola vez, al reciclar el pool o al acabar el proceso.
_POOL = {'playwright': None, 'browser': None, 'type': None, 'requested': None,
         'version': None}

class BrowserLaunchBlocked(RuntimeError):
    """A host restriction applies to every local browser channel."""

    def report(self):
        return {'error': str(self), 'error_code': 'browser_launch_blocked',
                'measurement_status': 'unmeasured'}


def _mac_registration_denied():
    """Query this process's policy without registering a service or starting a browser."""
    if sys.platform != 'darwin':
        return False
    import ctypes
    import os
    try:
        check = ctypes.CDLL('/usr/lib/libsandbox.dylib').sandbox_check
        # The fourth argument is variadic. Declare the fixed args for Apple Silicon.
        check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        name = b'org.chromium.Chromium.MachPortRendezvousServer.%d' % os.getpid()
        global_name = 2  # SANDBOX_FILTER_GLOBAL_NAME
        result = check(os.getpid(), b'mach-register', global_name, ctypes.c_char_p(name))
    except (AttributeError, OSError):
        result = -1
    # sandbox_check is not available on every macOS release.
    return result == 1 or (result < 0 and 'CODEX_SANDBOX_NETWORK_DISABLED' in os.environ)


def check_browser_launch():
    """Check local policy only. No driver, browser or network access."""
    import os
    if os.environ.get('A11Y_BROWSER_LAUNCH') == '0':
        raise BrowserLaunchBlocked('A11Y_BROWSER_LAUNCH=0 — local browsers disabled / navegadores locales desactivados')
    if _mac_registration_denied():
        raise BrowserLaunchBlocked(
            'macOS sandbox: mach-register unavailable. Run browser checks outside this sandbox or in CI. '
            'Ejecuta las pruebas de navegador fuera de este entorno restringido o en CI.')


def _guarded_launch(engine, **options):
    """One entry point for sync and async Playwright launches."""
    check_browser_launch()
    return engine.launch(**options)


# cadena de detección: el primer navegador disponible gana.
# El usuario puede forzar con el parámetro 'browser' (chromium, firefox,
# webkit, chrome, msedge y los canales beta/dev/canary de vigilancia) o
# dejar 'auto' para que use lo que tenga.
_CHAIN = [
    ('chromium', lambda pw: _guarded_launch(pw.chromium, headless=True)),
    ('firefox', lambda pw: _guarded_launch(pw.firefox, headless=True)),
    ('webkit', lambda pw: _guarded_launch(pw.webkit, headless=True)),
    ('chrome', lambda pw: _guarded_launch(pw.chromium, channel='chrome', headless=True)),
    ('msedge', lambda pw: _guarded_launch(pw.chromium, channel='msedge', headless=True)),
    # canales de VIGILANCIA DE DERIVA: el mismo Blink en versiones futuras.
    # No ganan en la cadena auto: se piden a propósito (puerta de precisión).
    ('chrome-beta', lambda pw: _guarded_launch(pw.chromium, channel='chrome-beta', headless=True)),
    ('chrome-dev', lambda pw: _guarded_launch(pw.chromium, channel='chrome-dev', headless=True)),
    ('chrome-canary', lambda pw: _guarded_launch(pw.chromium, channel='chrome-canary', headless=True)),
    ('msedge-beta', lambda pw: _guarded_launch(pw.chromium, channel='msedge-beta', headless=True)),
    ('msedge-dev', lambda pw: _guarded_launch(pw.chromium, channel='msedge-dev', headless=True)),
    ('chromium-tip-of-tree', lambda pw: _guarded_launch(pw.chromium, channel='chromium-tip-of-tree', headless=True)),
]

def _detect_browser(pw, preferred=None, *, required=None):
    """Try the requested engine first and launch each channel at most once."""
    if required:
        if required not in ('chromium', 'firefox', 'webkit'):
            raise ValueError('Invalid A11Y_REQUIRED_BROWSER')
        return _guarded_launch(getattr(pw, required), headless=True), required
    for name, fn in sorted(_CHAIN, key=lambda item: item[0] != preferred):
        if name != preferred and name.endswith(('-beta', '-dev', '-canary', '-tip-of-tree')):
            continue
        try:
            br = fn(pw)
            return br, name
        except BrowserLaunchBlocked:
            raise
        except Exception as exc:
            # Even if the policy query was unavailable, never repeat a host denial.
            if ('MachPortRendezvousServer' in str(exc)
                    and any(reason in str(exc).lower() for reason in ('permission denied', 'operation not permitted'))):
                raise BrowserLaunchBlocked('macOS: mach-register denied / registro Mach denegado') from exc
            # B-08 (auditoría 24-dic): un canal pedido EXPLÍCITAMENTE que no
            # arranca es un ERROR, no una sustitución silenciosa — quien
            # pide webkit y recibe chromium sin aviso no puede reproducir
            # su medición. El fallback en cadena queda para 'auto'.
            if preferred not in (None, 'auto') and name == preferred:
                raise RuntimeError(
                    f'el navegador pedido ({name!r}) no pudo arrancar: {exc}. '
                    'Sin sustitución silenciosa: pide otro canal o instala el '
                    'que falta (playwright install ' + name + ')') from exc
            continue
    raise RuntimeError(
        'ningún navegador disponible. Instala uno: '
        'pip install playwright && playwright install chromium')


def _stop_driver(pw):
    """Stop only a driver we own, including a partially opened session."""
    if pw is None:
        return
    loop = getattr(pw, '_loop', None)
    try:
        pw.stop()
    except Exception:  # noqa: BLE001 — preserve the primary failure
        pass
    finally:
        if loop is not None and asyncio._get_running_loop() is loop:
            asyncio._set_running_loop(None)


def _start_browser(preferred):
    check_browser_launch()
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    try:
        import os
        required = os.environ.get('A11Y_REQUIRED_BROWSER') if preferred in (None, 'auto') else None
        browser, kind = _detect_browser(pw, preferred, required=required)
    except BaseException:
        _stop_driver(pw)
        raise
    return pw, browser, kind


def _get_browser(headless=True, preferred=None):
    """Devuelve un browser del pool (o crea uno si no existe). El driver de
    Playwright lo arranca y posee el PROPIO pool: el browser devuelto vive
    mientras viva el pool, no la sesión de quien lo pidió.

    A11Y_BROWSER_POOL=0 desactiva el pool (ciclo por llamada, el modelo
    pre-pool): el pool deja un event loop CORRIENDO en el hilo que lo crea —
    incompatible con hosts que mezclan su propio Playwright síncrono o varios
    hilos en el mismo proceso (FastAPI threadpool, suites de test con
    fixtures de navegador propias). El proceso MCP es single-thread y
    exclusivo: ahí el pool amortiza de verdad."""
    import os as _os
    if _os.environ.get('A11Y_BROWSER_POOL', '1') == '0':
        return _NoPoolBrowser(headless, preferred)
    required = _os.environ.get('A11Y_REQUIRED_BROWSER') if preferred in (None, 'auto') else None
    if required and _POOL['type'] != required:
        _close_pool()
    if _POOL['browser'] is not None and _POOL['browser'].is_connected() and \
            (preferred in (None, 'auto') or preferred in (_POOL['type'], _POOL['requested'])):
        return _POOL['browser']
    _close_pool()
    pw, br, kind = _start_browser(preferred)
    _POOL['playwright'] = pw
    _POOL['browser'] = br
    _POOL['requested'] = preferred
    _POOL['type'] = kind
    _POOL['version'] = getattr(br, 'version', None)
    return br


def _close_pool():
    """Cierra el pool: browser y driver JUNTOS, en orden (browser, luego
    playwright.stop). Llamada al reciclar y al terminar el proceso (atexit)."""
    br, pw = _POOL['browser'], _POOL['playwright']
    _POOL['browser'] = None
    _POOL['playwright'] = None
    _POOL['requested'] = None
    _POOL['type'] = None
    if br is not None:
        try:
            br.close()
        except Exception:  # noqa: BLE001
            pass
    _stop_driver(pw)


def _pool_loop():
    """The asyncio loop the pool's Playwright driver runs on (None: no pool)."""
    return getattr(_POOL['playwright'], '_loop', None)


def _unpin_loop():
    """Detach the pool loop from THIS thread so a SECOND sync session can
    start here (a11y_snapshot, a host's own Playwright).

    Root cause closed (review 2026-11-25): Playwright's sync client ends every
    call with asyncio._set_running_loop(loop) and the loop stays suspended
    inside its dispatcher greenlet, so it still reports is_running() == True.
    The next sync_playwright() in the same thread found that marker and died
    with «It looks like you are using Playwright Sync API inside the asyncio
    loop» (a11y_snapshot right after a11y_audit_dom). Only the pool's OWN
    loop is detached: a real host loop running in the thread is never touched
    (Playwright keeps its own error for that misuse). No pool loop
    (A11Y_BROWSER_POOL=0, pool never started): no-op, as before."""
    loop = _pool_loop()
    if loop is not None and asyncio._get_running_loop() is loop:
        asyncio._set_running_loop(None)


def _pin_loop():
    """Re-attach the pool loop to THIS thread after the second session ended:
    the pool is touched again as if nothing happened. The sync client needs
    its loop marked as running to resume it («no running event loop»)."""
    loop = _pool_loop()
    if loop is not None and asyncio._get_running_loop() is None:
        asyncio._set_running_loop(loop)


class _OwnSyncSession:
    """`with` guard for a caller that opens its OWN sync Playwright session in
    a thread where the pool may have run (a11y_snapshot): detaches the pool
    loop first and re-attaches it once the second session is over, so the
    thread is left exactly as the pool expects it."""

    def __enter__(self):
        _unpin_loop()
        return self

    def __exit__(self, *exc):
        _pin_loop()


atexit.register(_close_pool)


class _NoPoolBrowser:
    """Ciclo por llamada (A11Y_BROWSER_POOL=0): crea SU playwright+browser y
    los cierra cuando la última página prestada se cierra — la forma pre-pool
    de vivir, para hosts multihilo que no pueden compartir loop."""

    def __init__(self, headless, preferred):
        self._pw, self._nav, self.kind = _start_browser(preferred)
        self.version = getattr(self._nav, 'version', None)

    def new_context(self, **kw):
        return self._nav.new_context(**kw)

    def new_page(self, **kw):
        return self._nav.new_page(**kw)

    def is_connected(self):
        return self._nav.is_connected()

    def close(self):
        try:
            self._nav.close()
        finally:
            _stop_driver(self._pw)


def _pooled_page(nav, auth_state=None, **kw):
    """Acquire one isolated context and return its idempotent release callback.

    Own the unpooled browser before loading storage state. A missing file or
    failing new_page must leave the next sync session on this thread usable.
    """
    from contextlib import ExitStack

    def close(resource):
        try:
            resource.close()
        except Exception:  # noqa: BLE001 — continue releasing owned resources
            pass

    with ExitStack() as stack:
        if isinstance(nav, _NoPoolBrowser):
            stack.callback(close, nav)
        if auth_state:
            kw['storage_state'] = auth_state
        ctx = nav.new_context(**kw)
        stack.callback(close, ctx)
        page = ctx.new_page()
        return page, stack.pop_all().close


MAX_EXAMPLES = 6
# Elements that contrast_fail locates. Contrast is counted per element and
# grouped per color pair only to describe it: one example per group left most
# failing elements without a selector. The total stays in `count`.
MAX_CONTRAST_PATHS = 60
# Candidate budget per selector. Before 5.51 this was a hard 600 inside deepQ:
# the 31 citation backlinks of Wikipedia and the 9 red inline links of
# link-in-text-block lived past that cut, so the rendered pass never saw them.
# 8000 covers real long pages; the per-call time budget protects pathological
# DOMs. When either limit is hit, the report carries a coverage entry so the
# truncation is visible instead of silent.
MAX_CANDIDATES = 8000
CANDIDATE_TIME_MS = 2000

_TD = a11yi18n.pair('dom')  # locales/<lang>.json — community-editable



def _t(lang, key, n=None):
    """Message by key; `{"one","other"}` entries resolve via the locale's
    CLDR plural rule when the caller passes the count."""
    value = _TD.get(lang, _TD['es']).get(key) or T.get(lang, T['es']).get(key, key)
    return a11yi18n.plural_entry(value, lang, n) if n is not None else value


# ------------------------------------------------------------------- JS -----
# Accessible-name computation, spliced into _JS below. Module-level so the
# accname PRECEDENCE is pinnable by test_dom as a plain string (no browser
# needed): labelledby (multi-id list, texts joined in order) > aria-label >
# implicit <label> > content > title. Static string — no page data ever lands
# here.
_JS_NAMEOF = r'''
  // Layout-free text. innerText only returns what is being PAINTED: the
  // content of a closed <details> keeps its boxes in Chromium (so it passes
  // the visibility filter) but is not painted, and every link of a closed
  // menu came out as having NO accessible name. When innerText gives nothing
  // the same text is read from the tree — when the user opens the disclosure
  // that IS the name — while a really empty element keeps giving ''.
  const hiddenKid = '[aria-hidden="true" i]';
  const generatedText = (el, pseudo) => {
    const style = getComputedStyle(el, pseudo);
    if (style.display === 'none' || style.visibility !== 'visible') return '';
    // Firefox may keep attr(name) in the serialized alternative.
    // Parse tokens in order. Never reinterpret quoted text or an attribute
    // value as CSS. URLs and counters do not contribute literal arguments.
    const re = /"((?:[^"\\]|\\.)*)"|attr\(\s*([\w-]+)\s*\)|[\w-]+\((?:[^()"]|"(?:[^"\\]|\\.)*")*\)|(\/)/gi;
    const parts = [];
    let m;
    while ((m = re.exec(style.content))) {
      if (m[3]) parts.length = 0;
      else if (m[2]) parts.push(el.getAttribute(m[2]) || '');
      else if (m[1]) parts.push(m[1]);
    }
    // sin trim: los espacios del nombre los trae la propia cadena CSS
    // ('" alt-before "') y el colapso final los normaliza
    return parts.join('');
  };
  const embeddedControl = 'input, select, textarea, [role~="textbox" i], '
    + '[role~="searchbox" i], [role~="combobox" i], [role~="listbox" i], '
    + '[role~="slider" i], [role~="spinbutton" i], [role~="scrollbar" i]';
  const roleOf = el => (el.getAttribute('role') || '').trim().toLowerCase().split(/\s+/)[0];
  // aria-owns reubica: el elemento poseído deja de aportar al nombre del padre
  // ORIGINAL. Mapa id→propietario por raíz (un dueño aria-hidden no reubica)
  const __ownedCache = new WeakMap();
  const ownerOf = c => {
    const root = c.getRootNode();
    if (!__ownedCache.has(root)) {
      const map = new Map();
      for (const o of root.querySelectorAll('[aria-owns]')) {
        if (o.closest('[aria-hidden="true"]')) continue;
        for (const id of (o.getAttribute('aria-owns') || '').trim().split(/\s+/)) {
          if (id) map.set(id, o);
        }
      }
      __ownedCache.set(root, map);
    }
    return __ownedCache.get(root).get(c.id);
  };
  const ownedElsewhere = (c, owner) => {
    const holder = ownerOf(c);
    return !!holder && holder !== owner && !owner.contains(holder);
  };
  // oculto para TODOS (hidden propio o heredado, display:none, visibility):
  // un poseído así no alimenta el nombre (aria-owns.html, corpus WPT)
  const hiddenFromAll = el => {
    for (let a = el; a && a.nodeType === 1; a = a.parentElement) {
      if (a.hasAttribute('hidden')) return true;
      const s = getComputedStyle(a);
      if (s.display === 'none' || s.visibility === 'hidden') return true;
    }
    return false;
  };
  const embeddedValue = el => {
    const role = roleOf(el);
    if (el.tagName === 'INPUT' && ['password', 'hidden', 'file'].includes(el.type)) return '';
    if (['slider', 'spinbutton', 'scrollbar'].includes(role)
        || (el.tagName === 'INPUT' && ['number', 'range'].includes(el.type))) {
      return el.getAttribute('aria-valuetext') ?? el.getAttribute('aria-valuenow') ?? el.value ?? '';
    }
    if (el.tagName === 'SELECT') {
      return [...el.selectedOptions].map(opt => opt.label).join(' ');
    }
    if (role === 'combobox' || role === 'listbox') {
      const selected = el.querySelectorAll('[role~="option" i][aria-selected="true" i]');
      if (selected.length) {
        return [...selected].map(opt => opt.getAttribute('aria-label') || opt.textContent).join(' ');
      }
    }
    if (el.tagName === 'TEXTAREA'
        || (el.tagName === 'INPUT' && ['text', 'search', 'email', 'tel', 'url'].includes(el.type))) {
      return el.value;
    }
    if (['textbox', 'searchbox', 'combobox', 'listbox'].includes(role)) {
      return el.innerText || el.textContent || '';
    }
    return null;
  };
  const textOf = (el, owner = el, referenced = false, seen = null) => {
    // accname (name-from-content): un descendiente aria-hidden="true" NO
    // aporta — el «×» decorativo no nombra a un botón. La RAÍZ sí se lee
    // entera aunque esté oculta: es lo REFERENCIADO por aria-labelledby/label,
    // que accname incluye. El texto sr-only (CSS, no aria-hidden) sigue siendo
    // nombre. innerText SOLO se usa en hojas de texto: medido en el corpus
    // WPT, en botones pega spans ('onetwothree'), en un host con shadow pierde
    // el texto claro y con visibility parcial devuelve solo lo visible
    // ('barbaz'); el árbol decide el espaciado.
    if (referenced) {
      const value = el === owner ? null : embeddedValue(el);
      if (value !== null) return value;
      const label = (el.getAttribute('aria-label') || '').trim();
      if (label) return label;
    }
    const source = el.shadowRoot || el;
    const before = generatedText(el, '::before'), after = generatedText(el, '::after');
    // pegado literal: el espacio del nombre lo pone el contenido CSS real
    // (' before ' lo trae); el join no AÑADE separaciones que Chromium no pone
    const withGenerated = text => [before, text, after].filter(Boolean).join('');
    if (source === el && !el.children.length) {
      const painted = (el.innerText || '').trim();
      if (painted) return withGenerated(painted);
    }
    const parts = [];
    const hidden = node => {
      const s = getComputedStyle(node);
      return node.matches(hiddenKid) || s.display === 'none'
        || s.visibility === 'hidden' || s.visibility === 'collapse' || s.contentVisibility === 'hidden';
    };
    const includeHidden = referenced && hidden(el);
    const queue = [...source.childNodes].reverse();
    while (queue.length) {
      const c = queue.pop();
      if (c === ' ') { parts.push(c); continue; }
      if (c.nodeType === 3) { parts.push(c.nodeValue); continue; }
      if (c.nodeType !== 1 || c === owner) continue;
      if (['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE'].includes(c.tagName)) continue;
      if (!includeHidden && c.hasAttribute('inert')) continue;
      if (!includeHidden && hidden(c)) {
        // visibility:hidden oculta el NODO, no el subárbol: los hijos con
        // visibility:visible siguen aportando (WPT hidden_not_referenced);
        // display:none y aria-hidden sí esconden todo el subárbol
        const cs = getComputedStyle(c);
        if (cs.visibility === 'hidden' || cs.visibility === 'collapse') {
          for (let i = c.childNodes.length - 1; i >= 0; i--) {
            if (c.childNodes[i].nodeType === 1) queue.push(c.childNodes[i]);
          }
        }
        continue;
      }
      // lo ya consumido por una referencia de esta recursión no se repite
      // (accname: la imagen del primer enlace no vuelve a nombrar al segundo)
      if (seen && seen.has(c)) continue;
      // el descendiente reubicado por un aria-owns AJENO ya no está aquí
      if (c.id && ownedElsewhere(c, owner)) continue;
      // el control embebido aporta su VALOR (accname 2F: el input number del
      // checkbox label manda sobre su propio aria-label, corpus WPT)
      const value = embeddedValue(c);
      if (value !== null) {
        if (value) parts.push(' ', value, ' ');
        continue;
      }
      // un descendiente con nombre de autor aporta SU nombre, no su contenido
      // raw_levels (accname: el enlace con aria-label dentro del heading). El SLOT
      // no: su texto asignado (o por defecto) gana a su aria-label (WPT slot)
      if (c !== owner && c.tagName !== 'SLOT') {
        const own = (c.getAttribute('aria-label') || '').trim()
          || (c.getAttribute('aria-labelledby') || '').trim();
        if (own) {
          const cn = nameOf(c, true, seen);
          if (cn) { parts.push(' ', cn, ' '); continue; }
        }
      }
      // controles embebidos sin valor (checkbox/radio con <label for>, input
      // submit con value): su nombre accesible es la contribución
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(c.tagName) || (c.labels && c.labels.length)) {
        const cn = nameOf(c, true, seen);
        if (cn) { parts.push(' ', cn, ' '); continue; }
      }
      if (c.tagName === 'IMG') {
        // el nombre de la imagen se resuelve por SUS fuentes de autor en
        // orden accname (labelledby → aria-label → alt → title): solo leer
        // alt acusaba tres casos conformes del corpus ACT donde el nombre
        // viene de aria-label, title o labelledby (revisión externa 8-dic)
        if (c.getAttribute('aria-labelledby')) {
          const iroot = c.getRootNode();
          const itxt = c.getAttribute('aria-labelledby').trim().split(/\s+/)
            .map(id => {
              const r = iroot.getElementById
                ? iroot.getElementById(id) : iroot.querySelector('#' + CSS.escape(id));
              return r ? ((r.innerText || r.textContent || '')).trim() : '';
            }).filter(Boolean).join(' ').trim();
          if (itxt) { parts.push(' ', itxt, ' '); continue; }
        }
        const ial = (c.getAttribute('aria-label') || '').trim();
        if (ial) { parts.push(' ', ial, ' '); continue; }
        const ialt = c.getAttribute('alt');
        if (ialt !== null) { if (ialt.trim()) parts.push(' ', ialt, ' '); continue; }
        const itt = (c.getAttribute('title') || '').trim();
        if (itt) { parts.push(' ', itt, ' '); }
        // sin nada: una imagen sin nombre no contribuye (alt="" decorativa)
        continue;
      }
      if (c.tagName === 'BR' || !['inline', 'contents'].includes(getComputedStyle(c).display)) {
        parts.push(' ');
        queue.push(' ');
      }
      const assigned = c.tagName === 'SLOT' ? c.assignedNodes() : [];
      const children = assigned.length ? assigned : (c.shadowRoot || c).childNodes;
      for (let i = children.length - 1; i >= 0; i--) queue.push(children[i]);
    }
    if (referenced && !parts.join('').trim() && el.tagName === 'IMG') return el.alt || '';
    return withGenerated(parts.join('').replace(/\s+/g, ' ').trim());
  };
  const authorNameOf = (el, seen) => {
    let n = '';
    // 1. aria-labelledby: a whitespace-SEPARATED id list — resolve each id
    //    within the root (shadow roots carry getElementById too), join the
    //    name texts in ORDER, skip missing ids (accname step 2B). Una
    //    referencia que ES un control aporta SU nombre accesible (label for,
    //    aria-label: comp_embedded_control del corpus WPT), y cada referencia
    //    queda marcada en seen: la recursión no la repite.
    if (el.getAttribute('aria-labelledby')) {
      const root = el.getRootNode();
      const byId = id => (root.getElementById ? root.getElementById(id)
                          : root.querySelector('#' + CSS.escape(id)));
      const parts = [];
      for (const id of el.getAttribute('aria-labelledby').trim().split(/\s+/)) {
        const ref = byId(id);
        if (!ref) continue;
        // autoreferencia: aporta el propio nombre de autor sin labelledby
        // (comp_labelledby: «self label + first heading»); ciclo: no re-entrar
        if (ref === el) { parts.push(textOf(ref, el, true, seen)); continue; }
        if (seen.has(ref)) continue;
        seen.add(ref);
        const refNamed = ref.matches('input, select, textarea')
          || (ref.getAttribute('aria-label') || '').trim()
          || (ref.getAttribute('aria-labelledby') || '').trim()
          || (ref.labels && [...ref.labels].length);
        parts.push(refNamed ? nameOf(ref, true, seen) : textOf(ref, el, true, seen));
        // un control EMBEBIDO sin nombre propio aporta su valor (accname 2E): la
        // opción elegida de un select, el texto de un campo (Chromium mide lo
        // mismo). Con nombre propio manda su nombre, como hasta ahora.
        if (!parts[parts.length - 1] && embeddedValue(ref)) parts[parts.length - 1] = embeddedValue(ref);
      }
      n = parts.filter(p => p && p.trim()).join(' ').trim();
    }
    // 2. aria-label
    return n || (el.getAttribute('aria-label') || '').trim();
  };
  const nameOf = (el, noPlaceholder, seen = new Set(), semanticRole = roleOf(el)) => {
    let n = authorNameOf(el, seen);
    let imgAltCloses = false;
    // 3. implicit <label>
    if (!n && el.labels) n = [...el.labels].map(label => textOf(label, el, true, seen)).filter(Boolean).join(' ');
    // 4. content: input value/image alt, element text, descendant img alt
    if (!n && el.tagName === 'INPUT' && ['submit', 'button', 'reset'].includes(el.type)) n = el.value || '';
    if (!n && el.tagName === 'INPUT' && el.type === 'image') n = el.alt || '';
    // <option>/<optgroup label="…">: el atributo label es el nombre y el
    // contenido queda como texto visible (HTML-AAM); vacío, en la opción
    // manda el contenido. El optgroup NUNCA toma nombre de sus opciones:
    // sus hijos son su contenido listado (Ladybird y Chromium exponen
    // group name="Fruits"; corpus Ladybird, fixture select-optgroup).
    if (!n && (el.tagName === 'OPTION' || el.tagName === 'OPTGROUP')
        && (el.getAttribute('label') || '').trim()) n = el.getAttribute('label').trim();
    // name-from-content vale también para un control HECHO con otra etiqueta
    // (<div role="button">Guardar</div>): batería ARIA del 29-nov, salía
    // como «sin nombre» con severidad alta
    if (!n && (el.matches('a, button, summary, h1, h2, h3, h4, h5, h6, th, td, option')
               || ['button', 'link', 'heading', 'tab', 'menuitem', 'menuitemcheckbox',
                   'menuitemradio', 'checkbox', 'radio', 'switch', 'treeitem', 'option',
                   'cell', 'columnheader', 'gridcell', 'rowheader'].includes(semanticRole))) {
      n = textOf(el, el, false, seen);
      // accname: a descendant image's alt contributes to the link's name
      // (bajo aria-hidden no: mismo name-from-content que el texto)
      if (!n) {
        const im = [...el.querySelectorAll('img[alt]')].find(i => !i.closest('[aria-hidden="true" i]') && !i.closest('[inert]'));
        if (im) n = (im.getAttribute('alt') || '').trim();
      }
    }
    // aria-owns: los elementos poseídos son hijos en el árbol (AOM) y se
    // CONCATENAN al contenido aunque este no esté vacío (interop: «A link
    // using aria-owns to concatenate extra text»); se ignora si el poseedor
    // está bajo aria-hidden o si el poseído está oculto para todos
    if (el.getAttribute('aria-owns') && !el.closest('[aria-hidden="true"]')) {
      const oroot = el.getRootNode();
      const ownedTxt = el.getAttribute('aria-owns').trim().split(/\s+/)
        .map(id => oroot.getElementById ? oroot.getElementById(id) : oroot.querySelector('#' + CSS.escape(id)))
        .filter(ref => ref && (!el.contains(ref) || ref.closest('[aria-hidden="true"]'))
                && !ref.matches('[aria-hidden="true"]') && !hiddenFromAll(ref))
        .map(ref => textOf(ref, el, true, seen));
      const extra = ownedTxt.filter(Boolean).join(' ').trim();
      if (extra) n = n ? n + ' ' + extra : extra;
    }
    // contenedores con nombre nativo: fieldset>legend, table>caption y el
    // <title> de cualquier elemento SVG o de sus hijos (comp_host_language:
    // circle>title[role=none] sigue nombrando al círculo)
    if (!n && el.tagName === 'FIELDSET') {
      const lg = el.querySelector(':scope > legend');
      if (lg) n = textOf(lg, el, true, seen);
    }
    if (!n && el.tagName === 'TABLE') {
      const cp = el.querySelector(':scope > caption');
      if (cp) n = textOf(cp, el, true, seen);
    }
    if (!n && (el.tagName.toLowerCase() === 'svg' || el.ownerSVGElement)) {
      const st = el.querySelector('title');
      if (st) n = (st.textContent || '').trim();
    }
    // 5. contenido CSS generado (::before/::after con texto): los cuatro
    //    motores lo exponen en el nombre (interop-accessibility); sin este
    //    paso, un botón etiquetado SOLO con ::before salía «sin nombre» y
    //    «objetivo pequeño» — falso positivo medido (6-dic). Solo texto
    //    resuelto entre comillas: counters y url() no se inventan.
    if (!n) n = [generatedText(el, '::before'), generatedText(el, '::after')].filter(Boolean).join(' ');
    if (!n && el.tagName === 'IMG') {
      // alt presente (aunque VACÍO) cierra la cadena: una img decorativa no
      // cae a title (comp_tooltip del corpus WPT)
      const altAttr = el.getAttribute('alt');
      if (altAttr !== null) { n = altAttr.trim(); imgAltCloses = true; }
    }
    // 5. title — the LAST resort in the accname order
    if (!n && !imgAltCloses) n = (el.getAttribute('title') || '').trim();
    // 6. placeholder para inputs de texto (último recurso): Chromium lo
    // expone como nombre de reserva en el árbol; el cuarto caso conforme
    // del corpus ACT. El pase estático revisa por separado la etiqueta.
    if (!n && !noPlaceholder) {
      const t = ((el.tagName === 'INPUT' ? el.type : 'textarea') || '').toLowerCase();
      if (el.tagName === 'TEXTAREA'
          || ['text', 'search', 'tel', 'url', 'email', 'number', 'password']
            .includes(t)) {
        n = (el.getAttribute('placeholder') || '').trim();
      }
    }
    return n.trim();
  };
'''

# Selector compartido con la calibración WPT. Los hermanos sin id tienen
# índice y cada shadow root queda anclado a su host.
_JS_NAME_TARGET = r'''el => {
  const segments = [];
  for (let node = el; node;) {
    const root = node.getRootNode();
    const id = node.id && '#' + CSS.escape(node.id);
    if (id && root.querySelectorAll(id).length === 1) {
      segments.unshift(id);
      if (root.host) segments.unshift(' ::slotted> ');
      node = root.host;
      continue;
    }
    let position = 1;
    for (let sibling = node.previousElementSibling; sibling; sibling = sibling.previousElementSibling) {
      if (sibling.localName === node.localName) position++;
    }
    const repeated = position > 1 || (node.parentNode
      && [...node.parentNode.children].some(child => child !== node && child.localName === node.localName));
    const suffix = repeated ? ':nth-of-type(' + position + ')' : '';
    segments.unshift(CSS.escape(node.localName) + suffix);
    if (node.parentElement) segments.unshift(' > ');
    else if (root.host) segments.unshift(' ::slotted> ');
    node = node.parentElement || root.host;
  }
  return segments.join('');
}'''

# Orden de foco secuencial, caja visible, alcance y "tinta" — UNA definición
# empalmada en tres guiones (_JS, desde el bloque de foco hasta el sondeo de
# zonas desplazables; _JS_FRAME_SEQ y _JS_FRAME_OWNER, ACT akn7bn), marca
# /*__SEQHELPERS__*/. Identificadores en inglés; sin datos de página.
_JS_SEQ_HELPERS = r'''
  const hostOf = n => (n && n.getRootNode && n.getRootNode().host) || null;
  const chain = function* (el) {
    for (let n = el; n && n.nodeType === 1; n = n.parentElement || hostOf(n)) yield n;
  };
  const shortwhere = el => {
    if (el.id) return '#' + el.id;
    let p = el.tagName.toLowerCase(), n = el, depth = 0;
    while (n.parentElement && depth < 3) {
      n = n.parentElement;
      p = n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + ' > ' + p;
      depth++;
    }
    return p;
  };
  const where = el => {
    const hint = shortwhere(el);
    if (el.getRootNode() !== document) return hint;
    try {
      const match = document.querySelectorAll(hint);
      if (match.length === 1 && match[0] === el) return hint;
    } catch {}
    const parts = [];
    for (let n = el; n; n = n.parentElement) {
      let i = 1;
      for (let prev = n.previousElementSibling; prev; prev = prev.previousElementSibling) i++;
      parts.push(CSS.escape(n.localName) + ':nth-child(' + i + ')');
    }
    const selector = parts.reverse().join(' > ');
    return document.querySelector(selector) === el ? selector : hint;
  };
  const alphaOf = c => { const m = /rgba?\(([^)]+)\)/.exec(String(c || ''));
    if (!m) return 1; const p = m[1].split(','); return p.length > 3 ? parseFloat(p[3]) : 1; };
  // caja visible: renderizado (display, visibility, opacidad propia y de los
  // ancestros) y recortada por cada ancestro con overflow hidden/clip; sin caja
  // → null. Lo desplazable (auto/scroll) NO recorta: se trae al viewport
  // desplazando («visible» según ACT)
  const visibleBox = el => {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || s.visibility === 'collapse'
        || parseFloat(s.opacity || '1') <= 0.05) return null;
    const r = el.getBoundingClientRect();
    let L = r.left, T = r.top, R = r.right, B = r.bottom;
    let first = true;
    for (const n of chain(el)) {
      if (first) { first = false; continue; }
      const cs = getComputedStyle(n);
      if (cs.display === 'none' || parseFloat(cs.opacity || '1') <= 0.05) return null;
      if (cs.overflowX === 'hidden' || cs.overflowY === 'hidden'
          || cs.overflowX === 'clip' || cs.overflowY === 'clip') {
        const nr = n.getBoundingClientRect();
        L = Math.max(L, nr.left + (parseFloat(cs.borderLeftWidth) || 0));
        T = Math.max(T, nr.top + (parseFloat(cs.borderTopWidth) || 0));
        R = Math.min(R, nr.right - (parseFloat(cs.borderRightWidth) || 0));
        B = Math.min(B, nr.bottom - (parseFloat(cs.borderBottomWidth) || 0));
      }
    }
    return (R - L >= 1 && B - T >= 1) ? { w: R - L, h: B - T } : null;
  };
  // ¿se puede traer al viewport desplazando? En coordenadas de documento, todo
  // lo que cae dentro del área desplazable llega (esté o no a la vista ahora);
  // lo que queda fuera (left:-9999px) nunca llega. Lo fijo (propio o heredado)
  // no se desplaza: solo cuenta si corta el viewport
  const reachable = el => {
    const r = el.getBoundingClientRect();
    const de = document.documentElement;
    let fixed = false;
    for (const n of chain(el)) {
      if (getComputedStyle(n).position === 'fixed') { fixed = true; break; }
    }
    const sx = fixed ? 0 : (window.scrollX || 0), sy = fixed ? 0 : (window.scrollY || 0);
    const x1 = fixed ? (window.innerWidth || 0) : Math.max(de ? de.scrollWidth : 0, window.innerWidth || 0);
    const y1 = fixed ? (window.innerHeight || 0) : Math.max(de ? de.scrollHeight : 0, window.innerHeight || 0);
    return r.right + sx > 0 && r.left + sx < x1 && r.bottom + sy > 0 && r.top + sy < y1;
  };
  const inInert = el => { for (const n of chain(el)) if (n.hasAttribute && n.hasAttribute('inert')) return true; return false; };
  const openModal = () => { try { return document.querySelector('dialog:modal'); } catch (e) { return null; } };
  const NATIVE_SEQ_SEL = 'a[href],area[href],button,input,select,textarea,iframe,frame,summary,audio[controls],video[controls],[contenteditable]';
  const SEQ_SEL = NATIVE_SEQ_SEL + ',[tabindex]';
  // ¿está en el orden de foco secuencial? Por la regla del estándar (tabindex
  // ≥ 0, no disabled, no inert, no bloqueado por un diálogo modal, renderizado)
  // El foco nativo de regiones desplazables se comprueba por separado,
  // porque algunos navegadores las incluyen aunque tabIndex siga siendo -1.
  const inSeqFocus = (el, modal) => {
    if (el.tabIndex < 0 || !el.matches) return false;
    if (el.tagName === 'INPUT' && el.type === 'hidden') return false;
    try { if (el.matches(':disabled')) return false; } catch (e) { /* selector no soportado */ }
    if (inInert(el) || (modal && !modal.contains(el))) return false;
    for (let n = el; n.parentElement; n = n.parentElement) {
      const p = n.parentElement;
      if (p.tagName === 'DETAILS' && !p.open && n.tagName !== 'SUMMARY') return false;
    }
    return visibleBox(el) !== null;
  };
  // hijos en el flat tree: de un <slot>, sus nodos asignados (o su contenido
  // de respaldo si no hay); de un host, los nodos de su shadow root; del resto,
  // sus hijos DOM
  const flatKids = el => {
    if (el.tagName === 'SLOT' && el.assignedNodes) {
      const assigned = el.assignedNodes({ flatten: true });
      return assigned.length ? assigned : el.childNodes;
    }
    return el.shadowRoot ? el.shadowRoot.childNodes : el.childNodes;
  };
  const INK_TAGS = new Set(['IMG', 'SVG', 'PICTURE', 'VIDEO', 'CANVAS', 'IFRAME', 'OBJECT', 'EMBED',
                            'INPUT', 'BUTTON', 'SELECT', 'TEXTAREA', 'HR', 'METER', 'PROGRESS']);
  // ¿dibuja algo este nodo o su subárbol? Texto no blanco, fondo, borde, sombra,
  // contorno o contenido reemplazado. Un <div> vacío y transparente de 1000×1
  // px tiene caja pero no pinta nada
  const hasInk = (node, depth) => {
    if (depth > 30) return true;
    if (node.nodeType === 3) {
      if (!/\S/.test(node.nodeValue || '')) return false;
      const p = node.parentElement;
      if (!p) return false;
      const s = getComputedStyle(p);
      if (!(parseFloat(s.fontSize) > 0) || alphaOf(s.color) <= 0.02) return false;
      return !(parseFloat(s.textIndent) < -100 && /hidden|clip/.test(s.overflow + s.overflowX + s.overflowY));
    }
    if (node.nodeType !== 1) return false;
    const el = node;
    if (['TEMPLATE', 'NOSCRIPT', 'SCRIPT', 'STYLE', 'DATALIST'].includes(el.tagName)) return false;
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || s.visibility === 'collapse'
        || parseFloat(s.opacity || '1') <= 0.05) return false;
    if (INK_TAGS.has(el.tagName)) return true;
    if (s.backgroundImage && s.backgroundImage !== 'none') return true;
    if (alphaOf(s.backgroundColor) > 0.02) return true;
    if (s.boxShadow && s.boxShadow !== 'none') return true;
    for (const k of ['Top', 'Right', 'Bottom', 'Left'])
      if (s['border' + k + 'Style'] !== 'none' && parseFloat(s['border' + k + 'Width']) > 0
          && alphaOf(s['border' + k + 'Color']) > 0.02) return true;
    if (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0 && alphaOf(s.outlineColor) > 0.02) return true;
    for (const kid of flatKids(el)) if (hasInk(kid, depth + 1)) return true;
    return false;
  };
'''

# Rendered role mapping for the evidence diagnostic. The static ACT checks
# apply their own rule-specific applicability and do not use this sample.
_JS_ROLEOF = r'''
  const htmlRoles = __HTML_ROLES__;
  const inputRoles = __INPUT_ROLES__;
  const textInputs = new Set(__TEXT_INPUTS__);
  const explicitRoles = new Set(__EXPLICIT_ROLES__);
  const globalAria = new Set(__GLOBAL_ARIA__);
  const sectioning = 'article, aside, nav, section';
  const explicitRole = el => (el.getAttribute('role') || '').toLowerCase()
    .split(/[\t\n\f\r ]+/).find(role => explicitRoles.has(role));
  const landmarkName = el => authorNameOf(el, new Set()) || (el.getAttribute('title') || '').trim();
  const focusableForRole = el => !el.matches(':disabled')
    && (/^[\t\n\f\r ]*[+-]?\d/.test(el.getAttribute('tabindex') || '')
        || el.matches('a[href], area[href], button, select, textarea, iframe, input:not([type="hidden" i]), '
                      + 'audio[controls], video[controls], [contenteditable=""], [contenteditable="true" i]')
        || isSummary(el));
  const isSummary = el => el.localName === 'summary' && el.parentElement?.localName === 'details'
    && el.parentElement.querySelector(':scope > summary') === el;
  const hasListParent = el => {
    for (let parent = ownerOf(el) || el.parentElement; parent; parent = parent.parentElement) {
      const authored = explicitRole(parent);
      if (!authored && parent.localName === 'li') return false;
      const role = authored || implicitRole(parent);
      if (role !== 'generic') return role === 'list';
    }
    return false;
  };
  const implicitRole = el => {
    const tag = el.localName;
    if (el.namespaceURI !== 'http://www.w3.org/1999/xhtml') return '';
    switch (tag) {
    case 'a':
    case 'area': return el.hasAttribute('href') ? 'link' : 'generic';
    case 'aside': return el.parentElement?.closest(sectioning) && !landmarkName(el) ? 'generic' : 'complementary';
    case 'header':
    case 'footer': return el.parentElement?.closest(sectioning + ', main')
      ? 'section' + tag : tag === 'header' ? 'banner' : 'contentinfo';
    case 'form':
    case 'section': return landmarkName(el) ? (tag === 'form' ? 'form' : 'region') : 'generic';
    case 'img': {
      const alt = el.getAttribute('alt');
      if (authorNameOf(el, new Set()) || alt?.trim()) return 'image';
      if ((alt !== null && !focusableForRole(el))
          || (!el.getAttribute('src')?.trim() && !el.getAttribute('srcset')?.trim()
              && !(alt === null && el.getAttribute('title')?.trim()))) return 'generic';
      return 'image';
    }
    case 'input':
      if (el.type === 'checkbox' && el.hasAttribute('switch')) return 'switch';
      if (textInputs.has(el.type)) return el.list ? 'combobox'
        : el.type === 'search' ? 'searchbox' : 'textbox';
      return inputRoles[el.type] || '';
    case 'li': return hasListParent(el) ? 'listitem' : 'generic';
    case 'select': return el.multiple || el.size > 1 ? 'listbox' : 'combobox';
    case 'summary': return isSummary(el) ? 'html-summary' : 'generic';
    case 'td': return ['grid', 'treegrid'].includes(explicitRole(el.closest('table') || el)) ? 'gridcell' : 'cell';
    case 'th': {
      const scope = (el.getAttribute('scope') || '').toLowerCase();
      if (scope === 'row' || scope === 'rowgroup') return 'rowheader';
      if (scope === 'col' || scope === 'colgroup') return 'columnheader';
      return el.parentElement?.querySelector(':scope > td') ? 'rowheader' : 'columnheader';
    }
    default: return Object.hasOwn(htmlRoles, tag) ? htmlRoles[tag] : 'generic';
    }
  };
  const computedRoleOf = el => {
    if (!el.isConnected || el.matches('input[type="hidden" i]')) return '';
    const role = explicitRole(el);
    const presentational = role === 'none' || role === 'presentation';
    if (role === 'region' || role === 'form') return landmarkName(el) ? role : 'generic';
    if (role === 'img') return 'image';
    if (role && !presentational && role !== 'generic') return role;
    const native = implicitRole(el);
    if (native === 'generic' && el.matches('[autofocus], [draggable]:not([draggable="false" i]), [popover]'))
      return 'group';
    if (presentational && !focusableForRole(el) && ![...globalAria].some(name => el.hasAttribute(name)))
      return 'none';
    return role === 'generic' ? role : native;
  };
'''
for _placeholder, _values in {
    '__HTML_ROLES__': dict(_IMPLICIT_ROLE, **_IMPLICIT_ROLE_FIXED, address='group',
                           blockquote='blockquote', caption='caption', cite='html-cite', code='code',
                           dd='definition', dfn='term', dir='list',
                           dt='term', em='emphasis', hgroup='group', ins='insertion',
                           mark='mark', menu='list', p='paragraph', s='deletion',
                           strong='strong', sub='subscript', sup='superscript', tbody='rowgroup',
                           tfoot='rowgroup', thead='rowgroup', time='time', tr='row',
                           **{'del': 'deletion'}),
    '__INPUT_ROLES__': _INPUT_ROLE,
    '__TEXT_INPUTS__': sorted(_INPUT_TEXTUAL),
    '__EXPLICIT_ROLES__': sorted((_ROLES_ARIA | _GRAPHICS_ROLES)
                                 - {'input', 'section', 'sectionhead', 'select', 'searchfield'}),
    '__GLOBAL_ARIA__': sorted(_ARIA_GLOBAL),
}.items():
    _JS_ROLEOF = _JS_ROLEOF.replace(_placeholder, json.dumps(_values))


# ACT ff89c9, bc4a75, kb1m8s, d0f69e. Approximation of exposed relationships,
# not a browser accessibility tree dump. Bound the work to one candidate scan.
_JS_ACT_STRUCTURE = r'''
  {
    const requiredParent = {
      listitem: ['list'], tab: ['tablist'], option: ['group', 'listbox'],
      treeitem: ['group', 'tree'], row: ['rowgroup', 'table', 'grid', 'treegrid'],
      rowgroup: ['grid', 'table', 'treegrid'], cell: ['row'], gridcell: ['row'],
      rowheader: ['row'], columnheader: ['row']
    };
    const menuItems = ['menuitem', 'menuitemcheckbox', 'menuitemradio'];
    for (const role of menuItems) requiredParent[role] = ['menu', 'menubar', 'group'];
    const cells = ['cell', 'gridcell', 'columnheader', 'rowheader'];
    const requiredChildren = {
      list: ['listitem'], listbox: ['option', 'group'], tablist: ['tab'],
      menu: [...menuItems, 'group', 'separator'], menubar: [...menuItems, 'group', 'separator'],
      tree: ['treeitem', 'group'], row: cells, rowgroup: ['row'],
      table: ['row', 'rowgroup'], grid: ['row', 'rowgroup'], treegrid: ['row', 'rowgroup']
    };
    const prohibited = new Set(__PROHIBITED_ROLES__);
    const nameAttrs = ['aria-label', 'aria-labelledby', 'aria-braillelabel'];
    const roleAttrs = ['aria-roledescription', 'aria-brailleroledescription'];
    const globals = new Set([...globalAria, ...nameAttrs, ...roleAttrs, 'aria-description']);
    const targets = Object.assign(out.actTargets, {ff89c9: 0, bc4a75: 0, kb1m8s: 0, d0f69e: 0});
    const skipped = out.actSkipped = {};
    const skip = id => { skipped[id] = (skipped[id] || 0) + 1; };
    for (const key of ['roleOrphans', 'badOwned', 'badGlobals', 'unassignedHeaders']) {
      out[key] = [];
      out[key + 'Total'] = 0;
    }
    const record = (key, el, detail) => {
      out[key + 'Total']++;
      if (out[key].length < 20) out[key].push(path(el) + ' (' + detail + ')');
    };
    const fieldRoles = new Set(['checkbox', 'combobox', 'listbox', 'menuitemcheckbox',
      'menuitemradio', 'radio', 'searchbox', 'slider', 'spinbutton', 'switch', 'textbox']);
    const nodes = deepQ('*');
    const included = new Set(), roles = new Map(), owners = new Map(), children = new Map();
    const flatParent = el => el.assignedSlot || el.parentElement || hostOf(el);
    const exposedCache = new Map();
    const exposed = el => {
      if (getComputedStyle(el).visibility !== 'visible') return false;
      const path = [];
      let visible = true;
      for (let n = el; n; n = flatParent(n)) {
        if (exposedCache.has(n)) { visible = exposedCache.get(n); break; }
        path.push(n);
        if (n.matches('[inert], [aria-hidden="true" i]') || getComputedStyle(n).display === 'none'
            || (n.parentElement?.shadowRoot && !n.assignedSlot)
            || (n.parentElement?.localName === 'slot' && n.parentElement.assignedNodes().length)
            || (n.parentElement?.matches('details:not([open])') && !isSummary(n))) {
          visible = false;
          break;
        }
      }
      for (const n of path) exposedCache.set(n, visible);
      return visible;
    };
    const globalsOn = el => el.getAttributeNames().filter(attr => globals.has(attr));
    for (const el of nodes) {
      if (!exposed(el) || el.matches('script, style, template, col, colgroup')) continue;
      included.add(el);
      const role = computedRoleOf(el);
      roles.set(el, role);
      const attrs = globalsOn(el);
      targets.kb1m8s += attrs.length;
      // The generic fallback of computedRoleOf is not evidence that a
      // custom element or an unmapped native control prohibits naming.
      if (!prohibited.has(role) || (role === 'generic' && explicitRole(el) !== 'generic'
          && !el.matches('div, span, a:not([href]), area:not([href]), b, i, bdi, bdo, small'))) continue;
      const invalid = attrs.filter(a => nameAttrs.includes(a) || (role === 'generic' && roleAttrs.includes(a)));
      if (invalid.length) record('badGlobals', el, role + ' / ' + invalid.join(', '));
    }
    // Field coverage has its own budget. A page with many unrelated
    // nodes must still reach a form at the end of the document.
    for (const el of deepQ('input, select, textarea, [role]')) {
      if (!exposed(el) || el.matches('input[type="hidden" i]')) continue;
      const role = roles.get(el) || computedRoleOf(el);
      const nativeField = el.matches('input, textarea, select')
        && !['submit', 'button', 'reset', 'hidden'].includes(el.type);
      if (role === 'none' || (!fieldRoles.has(role) && !nativeField)) continue;
      // label[for] does not label a div with role=textbox. Its contents
      // represent the field value, not its name.
      const name = nameOf(el, false, new Set(), role);
      fieldNames.set(el, name);
      if (name) continue;
      out.fieldsTotal++;
      if (out.fields.length < 30) out.fields.push(path(el));
    }
    // ID references never cross a shadow boundary. Ambiguous ownership,
    // cycles and excessive depth cannot prove a missing relationship.
    for (const el of included) {
      if (!el.hasAttribute('aria-owns')) continue;
      for (const id of new Set(el.getAttribute('aria-owns').trim().split(/\s+/))) {
        const child = id && el.getRootNode().getElementById(id);
        if (included.has(child)) owners.set(child, owners.has(child) ? null : el);
      }
    }
    const parent = el => owners.has(el) ? owners.get(el) : flatParent(el);
    const transparent = el => roles.get(el) === 'none' || el.localName === 'slot'
      || (roles.get(el) === 'generic' && !globalsOn(el).length && !focusableForRole(el)
          && !explicitRole(el) && el.childElementCount > 0);
    const busy = new Set(), ambiguous = new Set();
    for (const el of included) {
      const role = roles.get(el);
      const seen = new Set([el]);
      let p = null, uncertain = false;
      if (el.matches('[aria-busy="true" i]')) busy.add(el);
      for (let n = parent(el); n; n = parent(n)) {
        if (seen.has(n) || seen.size > 128 || owners.get(n) === null) { uncertain = true; break; }
        seen.add(n);
        if (n.matches('[aria-busy="true" i]')) busy.add(el);
        if (!p && included.has(n) && !transparent(n)) p = n;
      }
      if (uncertain || owners.get(el) === null) {
        ambiguous.add(el);
        if (requiredParent[role] && explicitRole(el) === role) skip('ff89c9');
        if (requiredChildren[role]) skip('bc4a75');
        continue;
      }
      if (transparent(el)) continue;
      if (p) {
        if (!children.has(p)) children.set(p, []);
        children.get(p).push(el);
      }
      const allowed = requiredParent[role];
      if (!allowed || explicitRole(el) !== role || implicitRole(el) === role) continue;
      targets.ff89c9++;
      if (!allowed.includes(roles.get(p))) record('roleOrphans', el, role + ' → ' + allowed.join('/'));
    }
    for (const el of included) {
      const role = roles.get(el), allowed = requiredChildren[role];
      if (!allowed || busy.has(el) || ambiguous.has(el)) continue;
      targets.bc4a75++;
      const pending = (children.get(el) || []).slice();
      while (pending.length) {
        const child = pending.pop(), kind = roles.get(child);
        if (kind === 'caption' && el.localName === 'table') continue;
        if (!allowed.includes(kind)) {
          record('badOwned', el, role + ' → ' + (kind || child.localName) + ' ' + path(child));
          break;
        }
        if (kind === 'group' && !busy.has(child)) {
          for (const member of children.get(child) || []) pending.push(member);
        }
      }
    }
    // A row or column header can label other headers too. Index occupied
    // columns, so a spanning cell is considered in each covered column.
    const checkTable = table => {
      const rows = [], headers = [], refs = new Map(), used = new Set();
      for (const child of children.get(table) || []) {
        if (roles.get(child) === 'row') rows.push(child);
        if (roles.get(child) === 'rowgroup') {
          if (child.hasAttribute('aria-owns')) return;
          for (const row of children.get(child) || []) if (roles.get(row) === 'row') rows.push(row);
        }
      }
      let budget = 32000;
      const occupied = [], above = [];
      for (let y = 0; y < rows.length; y++) {
        const row = rows[y];
        if (row.matches('[aria-rowindex], [aria-colindex], [aria-owns]')) return;
        let x = 0;
        const left = [];
        for (const el of children.get(row) || []) {
          const role = roles.get(el);
          if (!cells.includes(role)) continue;
          if (el.matches('[aria-colindex], [aria-rowindex], [scope="rowgroup" i], [scope="colgroup" i]')) return;
          const width = Number(el.getAttribute('aria-colspan') ?? el.colSpan ?? 1);
          const height = Number(el.getAttribute('aria-rowspan') ?? el.rowSpan ?? 1);
          if (!Number.isSafeInteger(width) || !Number.isSafeInteger(height)
              || width < 1 || height < 1 || width * height > budget) return;
          budget -= width * height;
          while (occupied[x] > y) x++;
          const explicit = el.hasAttribute('headers');
          if (explicit) {
            for (const id of el.getAttribute('headers').trim().split(/\s+/)) {
              if (id && el.id !== id) refs.set(id, el.getRootNode().getElementById(id));
            }
          } else {
            for (const h of left) used.add(h);
            left.length = 0;
          }
          for (let col = x; col < x + width; col++) {
            if (occupied[col] > y) return;
            occupied[col] = y + height;
            if (!explicit && above[col]) {
              for (const h of above[col]) used.add(h);
              above[col] = [];
            }
            if (role === 'columnheader') (above[col] ||= []).push(el);
          }
          if (role === 'rowheader') {
            if (height !== 1) return;
            left.push(el);
          }
          if (role.endsWith('header') && !notRendered(el)) headers.push(el);
          x += width;
        }
      }
      targets.d0f69e += headers.length;
      for (const h of headers) {
        if (!used.has(h) && refs.get(h.id) !== h) record('unassignedHeaders', h, roles.get(h));
      }
      return true;
    };
    for (const el of included) {
      if (!['table', 'grid'].includes(roles.get(el))) continue;
      if (busy.has(el) || ambiguous.has(el) || coverage.get('*').truncated
          || el.matches('[aria-owns], [aria-rowcount], [aria-colcount]') || !checkTable(el))
        skip('d0f69e');
    }
  }
'''.replace('__PROHIBITED_ROLES__', json.dumps(sorted(_NAME_PROHIBITED_ROLES)))

_MASK_LIMIT = 8
_JS_LOOP_STATE = r'''
  // One animation per name. Shorter duration/count/state lists repeat.
  const loopState = cs => {
    const count = cs.animationIterationCount || '';
    if (!count.includes('infinite') || !cs.animationName || cs.animationName === 'none') return null;
    // Keep commas inside quoted names and escaped identifiers.
    const names = cs.animationName.match(/(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\\.|[^,"'\\])+/g) || [];
    const counts = count.split(',');
    const durations = (cs.animationDuration || '0s').split(',');
    const states = (cs.animationPlayState || 'running').split(',');
    let result = null;
    for (let i = 0; i < names.length; i++) {
      if (names[i].trim() === 'none' || counts[i % counts.length].trim() !== 'infinite') continue;
      const time = durations[i % durations.length].trim();
      if (!(parseFloat(time) > (time.endsWith('ms') ? 150 : 0.15))) continue;
      if (states[i % states.length].trim() !== 'paused') return 'running';
      result = 'paused';
    }
    return result;
  };
'''

_JS = r'''(maxEj, maskNodes = [], fieldTabNodes = null) => {
  fieldTabNodes = fieldTabNodes || [];
  const INTER = 'a[href], button, input, select, textarea, summary, [role="button"], [role="link"], [tabindex]';
  const POINTER_TARGETS = 'a[href], button, input:not([type="hidden"]), select, textarea, summary, area[href], '
    + '[role~="button" i], [role~="link" i], [role~="checkbox" i], [role~="radio" i], '
    + '[role~="switch" i], [role~="menuitem" i], [role~="menuitemcheckbox" i], '
    + '[role~="menuitemradio" i], [role~="tab" i], [role~="option" i], [role~="treeitem" i], '
    + '[role~="slider" i], [role~="spinbutton" i], [role~="combobox" i]';
  const out = { actTargets: {'0ssw9k': 0, afw4f7: 0, "09o5cg": 0}, contrast: {}, contrastEnhanced: [], contrastReview: 0, contrastZones: [], targets: [], targetsUA: [], targetsUATotal: 0, unnamed: [], named: [], roles: [], fields: [],
                placeholderContrast: [],
                imgs: [], canvasNoName: [], chartsNoEquiv: [], iframes: [], headings: [], tabindex: [], ariaHidden: [],
                blank: 0, videos: 0, videoSubs: 0, videoReview: [], tables: 0, tableTh: 0,
                audioReview: [], audioReviewTotal: 0, svgReview: [], svgReviewTotal: 0,
                focus: [], focusFail: [], focusReview: [], focusContrast: [], focusObscured: [],
                focusObscuredReview: [], marks: 0,
                colorUnparsed: 0,
                ids: {}, lang: null, title: '', viewport: null, refresh: null,
                main: false, skip: false, elements: 0, shadow_roots: 0,
                colorOnly: [], orderInversions: 0, loopingAnims: 0,
                focusProbe: [], scrollUnfocusable: [], scrollNativeFocus: [],
                caretHidden: [], tableStripped: [], baseSelectUnnamed: [],
                caretContrast: [], unnamedDialogs: [], cssContentNoAlt: [],
                letterSplit: [], lineClampTrunc: [], lineClampCount: 0,
                // Totales reales, separados de las muestras. Un tope de
                // presentación nunca vuelve a publicarse como si fuera el
                // número de instancias.
                contrastTotal: 0, contrastEnhancedTotal: 0,
                placeholderTotal: 0, targetsTotal: 0, unnamedTotal: 0,
                fieldsTotal: 0, imgsTotal: 0, colorOnlyTotal: 0,
                labelInName: [], labelInNameTotal: 0,
                scrollUnfocusableTotal: 0, scrollNativeFocusTotal: 0,
                ariaHiddenTotal: 0, iframesTotal: 0, canvasNoNameTotal: 0,
                chartsNoEquivTotal: 0, tabindexTotal: 0,
                dlBad: [], dlBadTotal: 0,
                // 2.4.11 (revisión externa 12-dic): enfocables dentro de un
                // ancestro con mask/clip-path — la verdad de píxeles la mide Python
                maskCandidates: [], maskTotal: 0,
                // 1.3.2: contenedores con reading-flow (el orden visual se
                // separa del DOM; Chromium 147 lo soporta en grid)
                readingFlow: [],
                // Cobertura por selector: {selector, found, examined, budget,
                // truncated, reason}. deepQ la rellena.
                coverage: [], coverageTruncated: false };
  /*__SEQHELPERS__*/
  const fixedCandidates = [...document.querySelectorAll('*')].filter(el => {
    const s = getComputedStyle(el);
    return (s.position === 'fixed' || s.position === 'sticky') && s.display !== 'none'
           && el.getBoundingClientRect().height > 8;
  });
  const fixed_els = fixedCandidates.slice(0, 12);

  // ---- raíces: document + shadow roots ABIERTOS (tope 20, profundidad 6) ----
  const roots = [document];
  const collectRoots = (base, prof) => {
    if (prof > 6 || roots.length >= 20) return;
    for (const el of base.querySelectorAll('*')) {
      if (el.shadowRoot) { roots.push(el.shadowRoot); collectRoots(el.shadowRoot, prof + 1); }
    }
  };
  try { collectRoots(document, 0); } catch (e) { /* no bloquear por raíces */ }
  out.shadow_roots = roots.length - 1;
  // Candidatos con presupuesto EXPLÍCITO. El total se cuenta antes de
  // recorrer (querySelectorAll devuelve una lista estática), así el informe
  // puede distinguir "no hay más" de "nos cortamos". Un selector se registra
  // una sola vez: varias pasadas comparten la peor cobertura observada.
  const coverage = new Map();
  coverage.set('focus occluders', {selector: 'focus occluders', found: fixedCandidates.length,
    examined: fixed_els.length, budget: 12, truncated: fixedCandidates.length > fixed_els.length,
    reason: fixedCandidates.length > fixed_els.length ? 'count' : ''});
  const deepQ = (sel, shadowSelector = sel) => {
    const acc = [];
    const lists = roots.map(r => r.querySelectorAll(r === document ? sel : shadowSelector));
    const found = lists.reduce((n, l) => n + l.length, 0);
    let truncated = false, reason = '';
    const started = Date.now();
    for (const list of lists) {
      for (const el of list) {
        if (acc.length >= /*__MAX_CANDIDATES__*/) { truncated = true; reason = 'count'; break; }
        // Presupuesto de tiempo: solo se consulta cada 512 nodos. Protege
        // páginas patológicas sin castigar el caso normal.
        if ((acc.length & 511) === 0
            && Date.now() - started > /*__CANDIDATE_TIME_MS__*/) {
          truncated = true; reason = 'time'; break;
        }
        acc.push(el);
      }
      if (truncated) break;
    }
    const prev = coverage.get(sel);
    const row = prev || {selector: sel, found: 0, examined: 0,
                         budget: /*__MAX_CANDIDATES__*/,
                         truncated: false, reason: ''};
    row.found = Math.max(row.found, found);
    row.examined = Math.max(row.examined, acc.length);
    if (truncated) { row.truncated = true; row.reason = reason; }
    coverage.set(sel, row);
    return acc;
  };

  // Visual checks only. Transparent elements can still expose accessible names.
  // Local to this synchronous scan. Walk iteratively even on deeply nested pages.
  const effectiveOpacity = new WeakMap();
  // (el cuerpo del cálculo vive en effOpacity, junto a bgUnder) — declarado
  // aquí para vis(); la definición real llega más abajo en el IIFE.
  const visuallyOpaqueEnough = el => effOpacity(el) > 0.05;
  const vis = el => {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const s = getComputedStyle(el);
    return s.visibility === 'visible' && s.display !== 'none' && visuallyOpaqueEnough(el)
      && !el.closest('[aria-hidden="true"]');
  };
  const visText = el => {
    if (!vis(el)) return false;
    const s = getComputedStyle(el);
    const ti = parseFloat(s.textIndent) || 0;
    if (ti < -100 && (['hidden', 'clip'].includes(s.overflow) || ['hidden', 'clip'].includes(s.overflowX) || ['hidden', 'clip'].includes(s.overflowY))) return false;
    if (s.position === 'absolute' && (s.clip !== 'auto' || s.clipPath !== 'none')) {
      const r = el.getBoundingClientRect();
      if (r.width <= 2 && r.height <= 2) return false;
    }
    return true;
  };
  const hasVisibleText = el => {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walker.nextNode())) {
      const txt = (n.nodeValue || '').trim();
      if (!txt) continue;
      const p = n.parentElement;
      if (p && visText(p)) return true;
    }
    return false;
  };
  // oculto como lo decide el ESTÁTICO (a11yaudit.py, pila _hidden del parser):
  // hidden/inert propios o heredados y aria-hidden heredado, que
  // aria-hidden="false" RE-ACTIVA (vis() usa closest(), que no lo hace). Con
  // notRendered(), las señales de nombre (img_no_alt, iframe_title) eximen en
  // los dos pases a los mismos elementos.
  const hiddenStatic = el => {
    for (let n = el; n && n.nodeType === 1; ) {
      if (n.hasAttribute('hidden') || n.hasAttribute('inert')) return true;
      const ah = (n.getAttribute('aria-hidden') || '').trim().toLowerCase();
      if (ah === 'true') return true;
      const rn = n.getRootNode();
      n = n.assignedSlot || n.parentElement || (rn && rn.host) || null;
    }
    return false;
  };
  // sin caja o invisible por el layout (display, visibility): lo que solo el
  // renderizado sabe. La OPACIDAD NO está aquí (auditoría 27-dic, A3):
  // Chromium mantiene un control con opacity:0 en el árbol de accesibilidad,
  // enfocable y clickeable (aria_snapshot lo incluye, checkVisibility true),
  // así que la opacidad propia o heredada no exime de nombres, alternativas,
  // títulos ni tamaño de objetivo. La invisibilidad visual vive en vis() y
  // paintedHidden para las señales puramente visuales.
  const notRendered = el => {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return true;
    const s = getComputedStyle(el);
    return s.display === 'none' || s.visibility === 'hidden';
  };
  // ocultación REAL (lo que saca del árbol de accesibilidad) para señales
  // estructurales (auditoría 27-dic, A4): atributos (hiddenStatic ya cruza
  // slots/hosts), display:none en la cadena plana (display no hereda: un
  // ancestro display:none saca el subárbol entero) y el visibility COMPUTADO
  // del propio elemento (getComputedStyle ya resuelve herencia y reset).
  // La opacidad tampoco oculta del árbol aquí.
  const structHidden = el => {
    for (let n = el; n && n.nodeType === 1; ) {
      if (getComputedStyle(n).display === 'none') return true;
      const rn = n.getRootNode();
      n = n.assignedSlot || n.parentElement || (rn && rn.host) || null;
    }
    return hiddenStatic(el) || getComputedStyle(el).visibility === 'hidden';
  };
  // oculto por estilo SIN mirar la caja: display:contents y los controles sin
  // dimensiones no tienen rect pero SÍ nombre en el árbol (WPT display_contents,
  // 13 omisiones del diagnóstico). Para NOMBRAR y acusar «sin nombre» vale
  // esto; las señales geométricas siguen midiendo con vis()
  // A descendant can have display:block even inside display:none.
  // Box size is not a substitute (display:contents and zero-size controls).
  const displaySuppressed = el => {
    for (let n = el; n; n = n.assignedSlot || n.parentElement || n.getRootNode().host) {
      if (getComputedStyle(n).display === 'none') return true;
    }
    return false;
  };
  const paintedHidden = el => {
    const s = getComputedStyle(el);
    // sin la cláusula de opacity (auditoría 27-dic, A3): un control con
    // opacity:0 sigue en el árbol de Chromium, enfocable y clickeable —
    // la opacidad (propia o heredada) no exime de nombres, títulos ni tamaño.
    // La opacidad sigue pesando en vis() para las señales puramente visuales.
    return displaySuppressed(el) || s.visibility === 'hidden' || s.visibility === 'collapse';
  };
  // el contenido de un <details> cerrado no está renderizado (se mide al
  // abrir); el <summary> de ese details SÍ lo está
  const hiddenInDetails = el => {
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      if (n.tagName === 'SUMMARY') return false;
      if (n.tagName === 'DETAILS') return !n.open;
    }
    return false;
  };
  const shortpath = el => {
    let p = el.tagName.toLowerCase();
    if (el.id) return '#' + el.id;
    let n = el, depth = 0;
    while (n && depth < 3) {
      if (n === document.body) break;
      if (!n.parentElement && n.getRootNode && n.getRootNode().host) {
        n = n.getRootNode().host;
        p = (n.id ? '#' + n.id : n.tagName.toLowerCase()) + ' ::slotted> ' + p;
        depth++;
        continue;
      }
      if (!n.parentElement) break;
      n = n.parentElement;
      p = n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + ' > ' + p;
      depth++;
    }
    return p;
  };
  const path = el => {
    const hint = shortpath(el);
    if (el.getRootNode() !== document) return hint;
    try {
      const match = document.querySelectorAll(hint);
      if (match.length === 1 && match[0] === el) return hint;
    } catch {}
    const parts = [];
    for (let n = el; n; n = n.parentElement) {
      let i = 1;
      for (let prev = n.previousElementSibling; prev; prev = prev.previousElementSibling) i++;
      parts.push(CSS.escape(n.localName) + ':nth-child(' + i + ')');
    }
    const selector = parts.reverse().join(' > ');
    return document.querySelector(selector) === el ? selector : hint;
  };

  // ---- contraste real: fondo efectivo con composición de alfas ----
  const parseCol = c => {
    const s = String(c || '');
    let m = /rgba?\(([^)]+)\)/.exec(s);
    if (m) {
      const p = m[1].split(',').map(x => parseFloat(x));
      return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
    }
    // color(srgb r g b [/ a]) — CSS Color 4: Chromium devuelve ESTO para
    // colores declarados modernos y sin parseo el texto se omitía en
    // silencio (revisión externa, 3ª pasada). Otros espacios (display-p3,
    // lab…) no se convierten: cuentan como no convertidos, jamás inventados
    m = /color\(\s*srgb\s+([^)]+)\)/.exec(s);
    if (m) {
      const parts = m[1].split('/');
      const rgb = parts[0].trim().split(/\s+/);
      const conv = v => v.endsWith('%') ? parseFloat(v) * 2.55 : parseFloat(v) * 255;
      const a = parts.length > 1
        ? (parts[1].trim().endsWith('%') ? parseFloat(parts[1]) / 100 : parseFloat(parts[1]))
        : 1;
      if (rgb.length >= 3 && isFinite(conv(rgb[0])) && isFinite(conv(rgb[1]))
          && isFinite(conv(rgb[2])) && isFinite(a)) {
        return { r: Math.round(conv(rgb[0])), g: Math.round(conv(rgb[1])),
                 b: Math.round(conv(rgb[2])), a };
      }
    }
    return null;
  };
  const over = (fg, bg) => ({
    r: Math.round(fg.r * fg.a + bg.r * (1 - fg.a)),
    g: Math.round(fg.g * fg.a + bg.g * (1 - fg.a)),
    b: Math.round(fg.b * fg.a + bg.b * (1 - fg.a)), a: 1 });
  const bgOf = el => {
    const stack = [];
    let n = el;
    while (n) {
      const s = getComputedStyle(n);
      if (s.backgroundImage && s.backgroundImage !== 'none') return { image: true };
      const c = parseCol(s.backgroundColor);
      if (c && c.a > 0) { stack.push(c); if (c.a >= 1) break; }
      if (n === document.documentElement) break;
      n = n.assignedSlot || n.parentElement || (n.getRootNode && n.getRootNode().host) || null;
    }
    let color = { r: 255, g: 255, b: 255, a: 1 };
    for (const c of stack.reverse()) color = over(c, color);
    return color;
  };
  // opacidad EFECTIVA (propia + ancestros, cruzando slots/hosts), memoizada.
  // display:contents no genera caja: su opacity no crea grupo (A1).
  const effOpacity = el => {
    const pending = [];
    let n = el;
    while (n && !effectiveOpacity.has(n)) {
      pending.push(n);
      n = n.assignedSlot || n.parentElement || (n.getRootNode && n.getRootNode().host) || null;
    }
    let opacity = n ? effectiveOpacity.get(n) : 1;
    while (pending.length) {
      const current = pending.pop();
      const style = getComputedStyle(current);
      if (style.display !== 'contents') opacity *= Number(style.opacity);
      effectiveOpacity.set(current, opacity);
    }
    return opacity;
  };
  // grupo de composición de opacidad: el ancestro MÁS EXTERIOR con
  // opacity<1 (incluido el propio elemento) marca el borde del grupo; el
  // producto de las opacidades hasta él es o. El grupo pinta su contenido
  // (texto Y fondo local) sobre una lona vacía y después se mezcla ENTERO
  // con lo de detrás (auditoría 27-dic, A1).
  const groupOf = el => {
    let root = null, o = 1;
    for (let n = el; n; n = n.assignedSlot || n.parentElement
        || (n.getRootNode && n.getRootNode().host) || null) {
      const s = getComputedStyle(n);
      if (s.display !== 'contents') {
        const v = Number(s.opacity);
        o *= v;
        if (v < 1) root = n;
      }
    }
    return { o, root };
  };
  // fondo DETRÁS del grupo: mismo pase que bgOf empezando FUERA de stopEl
  const bgUnder = stopEl => {
    if (!stopEl) return bgOf(document.body);
    let n = stopEl.assignedSlot || stopEl.parentElement
      || (stopEl.getRootNode && stopEl.getRootNode().host) || null;
    if (!n) return { r: 255, g: 255, b: 255, a: 1 };
    const stack = [];
    while (n) {
      const s = getComputedStyle(n);
      if (s.backgroundImage && s.backgroundImage !== 'none') return { image: true };
      const c = parseCol(s.backgroundColor);
      if (c && c.a > 0) { stack.push(c); if (c.a >= 1) break; }
      if (n === document.documentElement) break;
      n = n.assignedSlot || n.parentElement || (n.getRootNode && n.getRootNode().host) || null;
    }
    let color = { r: 255, g: 255, b: 255, a: 1 };
    for (const c of stack.reverse()) color = over(c, color);
    return color;
  };
  const lum = c => { const f = v => { v /= 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const ratioOf = (a, b) => {
    const x = lum(a), y = lum(b);
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  };

  // ---- contraste de text_ en TODAS las raíces ----
  const fails = new Map();
  // 1.4.6 (AAA): lo que cumple 1.4.3 y no llega a 7:1 (4,5:1 el grande)
  const enhanced = new Map();
  // cuántos ELEMENTOS que fallan se localizan en total (el ejemplo nombra uno
  // por pareja de color; count trae el total): mismo valor que
  // MAX_CONTRAST_PATHS en Python
  let pathBudget = 60;
  const scanTexts = root => {
    const walker = document.createTreeWalker(root.body || root, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      const txt = (node.nodeValue || '').trim();
      if (!txt) continue;
      let el = node.parentElement;
      if (!el) {
        // text_ DIRECTO bajo un shadow root (sin elemento): manda el HOST
        const _rn = node.getRootNode();
        el = (_rn && _rn.host) || null;
      }
      if (!el || el.closest('script, style, noscript, svg title')) continue;
      if (!vis(el)) continue;
      if (!visText(el)) continue;
      // componente inactivo (fieldset disabled, aria-disabled, control
      // disabled): la excepción del propio 1.4.3 — sin requisito
      if (el.closest('fieldset[disabled], [aria-disabled="true"], button[disabled], input[disabled], select[disabled], textarea[disabled]')) continue;
      // label de control disabled, o label sin control: componente inactivo
      // o no-componente — el contraste no aplica (afw4f7)
      if (el.tagName === 'LABEL') {
        const ctl = el.control || (el.getAttribute('for') ? el.getRootNode().getElementById(el.getAttribute('for')) : null);
        if (!ctl || ctl.disabled) continue;
      }
      const s = getComputedStyle(el);
      // A visible HTML character is a target even when it subsequently
      // qualifies for a symbol or single-character exception.
      if (el.namespaceURI === 'http://www.w3.org/1999/xhtml' && reachable(el)) {
        out.actTargets.afw4f7++;
        out.actTargets['09o5cg']++;
      }
      // text_ de solo símbolos (±±±@@) o UN carácter ASCII (X de cerrar):
      // contenido no verbal — sin requisito. CUALQUIER letra/dígito de
      // cualquier alfabeto (CJK, cirílico, árabe…) ES text_ verbal
      if (!/\p{L}|\p{N}/u.test(txt)) continue;
      if (txt.length === 1 && /[a-zA-Z0-9]/.test(txt)) continue;
      const fg = parseCol(s.color);
      if (!fg) { out.colorUnparsed++; continue; }   // declarado, jamás omitido en silencio
      // text-shadow: los colores de la sombra pintan DETRÁS del text_, pero
      // NO son un fondo opaco — se componen sobre el fondo real con SU alfa
      // (tabla de decisión abajo, rBg × rShadow)
      const shCols = (s.textShadow && s.textShadow !== 'none')
        ? (s.textShadow.match(/rgba?\([^)]+\)/g) || []).map(parseCol).filter(Boolean)
        : [];
      // -webkit-text-stroke: el trazo pinta detrás del glifo y hace de borde;
      // mismo tratamiento que una sombra-halo (ronda 34: umbral 0.025em de
      // axe-core, get-foreground-color.js getStrokeColor; su fixture oficial
      // aprueba 0.03em y falla 0.02em)
      const _strokeW = parseFloat(s.webkitTextStrokeWidth || '0');
      if (_strokeW > 0 && s.fontSize && _strokeW / parseFloat(s.fontSize) >= 0.025) {
        const _strokeCol = parseCol(s.webkitTextStrokeColor);
        if (_strokeCol) shCols.push(_strokeCol);
      }
      const bgRaw = bgOf(el);
      if (bgRaw.image) {
        out.contrastReview++;
        const fa = (fg.a === undefined) ? 1 : fg.a;
        const pxx = parseFloat(s.fontSize);
        const isLargePx = pxx >= 24 || (parseInt(s.fontWeight || '400', 10) >= 700 && pxx >= 18.66);  // spec bold=700 (600 daba 3:1 a text_ normal)
        // text_ con ALFA: el color real depende del fondo bajo cada píxel; se
        // muestrea en los DOS extremos (compuesto sobre negro y sobre blanco)
        // — el peor decide (bf47c65f: rgba(90,90,90,.8) sobre split negro)
        if (out.contrastZones.length < 11 && fa < 1 && !el.hasAttribute('data-a11ytxt')) {
          const rr = el.getBoundingClientRect();
          if (rr.width > 2 && rr.height > 2 && rr.width <= 1400 && rr.height <= 400) {
            const zi = out.contrastZones.length;
            el.setAttribute('data-a11ytxt', zi);
            for (const pol of [{r:0,g:0,b:0}, {r:255,g:255,b:255}]) {
              const c2 = over({r: fg.r, g: fg.g, b: fg.b, a: fa}, pol);
              out.contrastZones.push({
                i: zi, example: path(el) + (pol.r ? ' (sobre claro)' : ' (sobre oscuro)'),
                fg: 'rgb(' + Math.round(c2.r) + ',' + Math.round(c2.g) + ',' + Math.round(c2.b) + ')',
                px: pxx, large: isLargePx, x: rr.x, y: rr.y, w: rr.width, h: rr.height });
            }
          }
        }
        if (out.contrastZones.length < 12 && fa >= 1 && !el.hasAttribute('data-a11ytxt')) {
          const rr = el.getBoundingClientRect();
          if (rr.width > 2 && rr.height > 2 && rr.width <= 1400 && rr.height <= 400) {
            el.setAttribute('data-a11ytxt', out.contrastZones.length);
            out.contrastZones.push({
              i: out.contrastZones.length, example: path(el),
              fg: 'rgb(' + Math.round(fg.r) + ',' + Math.round(fg.g) + ',' + Math.round(fg.b) + ')',
              px: pxx, large: isLargePx, x: rr.x, y: rr.y, w: rr.width, h: rr.height });
          }
        }
        continue;
      }
      const px = parseFloat(s.fontSize);
      const bold = parseInt(s.fontWeight || '400', 10) >= 700;
      const isLarge = px >= 24 || (bold && px >= 18.66);
      const over_ = (f, b) => { const a = (f.a === undefined) ? 1 : f.a;
        return { r: Math.round(f.r * a + b.r * (1 - a)),
          g: Math.round(f.g * a + b.g * (1 - a)),
          b: Math.round(f.b * a + b.b * (1 - a)), a: 1 }; };
      // grupo de opacidad (A1, auditoría 27-dic): opacity compone TODO el
      // grupo — texto y fondo local — con el exterior. Antes la opacidad se
      // aplicaba SOLO al color del texto y el fondo del grupo quedaba opaco:
      // negro sobre blanco al 50% daba «3.95 sobre blanco» cuando el píxel
      // real es 5.32 sobre gris, y blanco sobre negro desvanecido no se
      // acusaba (3.95 real). o = producto de opacidades hasta el grupo más
      // exterior; B = lo que hay DETRÁS del grupo.
      const g = groupOf(el);
      const o = g.o;
      const fa = (fg.a === undefined) ? 1 : fg.a;
      const alphaTot = fa * o;
      // texto bajo opacidad ~0 (panel cerrado, diapositiva fuera de vista,
      // estado previo a una animación): su alfa efectiva es 0 y contra
      // cualquier fondo daba «1:1» — alto falso. No se juzga, igual que
      // visibility:hidden
      if (alphaTot < 0.05) continue;
      const bgInside = bgOf(el);
      const B = g.root ? bgUnder(g.root) : null;
      const blend = px => (g.root && B && !B.image)
        ? { r: Math.round(px.r * o + B.r * (1 - o)),
            g: Math.round(px.g * o + B.g * (1 - o)),
            b: Math.round(px.b * o + B.b * (1 - o)), a: 1 }
        : px;
      const bg = blend(bgInside);
      // el glifo dentro del grupo: color (con su alfa de color) sobre el
      // fondo local; después la mezcla del grupo con el exterior
      const fgE = blend(over_({ r: fg.r, g: fg.g, b: fg.b, a: fa }, bgInside));
      const threshold = isLarge ? 3.0 : 4.5;
      // rBg = text_ contra el fondo real; rShadow = text_ contra la sombra ya
      // compuesta (una sombra casi del color del glifo solo lo engorda: se
      // ignora). El color de la sombra CUENTA como fondo cuando queda detrás
      // de la letra (ACT afw4f7: #666 sobre blanco rodeado de sombras #aaa
      // falla; #ccc sobre negro con sombra negra pasa):
      //   pasa/pasa                      → sin hallazgo
      //   falla el fondo, pasa la sombra → REVISIÓN: la letra solo se lee
      //                                    gracias a la sombra — no se decide
      //   pasa el fondo, falla la sombra → fallo: la sombra emborrona
      //   falla/falla                    → fallo
      // En todo fallo la evidencia nombra el fondo que da la peor razón
      // (worstBg), no el de la página.
      let worstBg = bg;
      let r = ratioOf(fgE, bg);
      // para 1.4.6: text_ contra el fondo real sin sombras, la peor sombra y su fondo
      const plain = r;
      let shadowRatio = null, shadowBg = null;
      if (shCols.length) {
        const rBg = r;
        const glyph = fgE;
        const sbPairs = shCols.map(sc => {
          const sIn = over_({ r: sc.r, g: sc.g, b: sc.b, a: sc.a }, bgInside);
          return { in: sIn, eff: blend(sIn) };
        }).filter(p =>
          Math.max(Math.abs(p.eff.r - glyph.r), Math.abs(p.eff.g - glyph.g),
                   Math.abs(p.eff.b - glyph.b)) > 24);
        if (sbPairs.length) {
          let rShadow = Infinity;
          let worstPair = null;
          let silhSave = false;
          for (const p of sbPairs) {
            const tOverS = blend(over_({ r: fg.r, g: fg.g, b: fg.b, a: fa }, p.in));
            const rs = ratioOf(tOverS, p.eff);
            if (rs < rShadow) { rShadow = rs; worstPair = p; }
            // ronda 34 (ACT appt / axe color-contrast-evaluate): el carácter
            // pasa si ALGUNA pareja alcanza el umbral — texto-fondo, texto-
            // sombra y SILUETA (el halo visto contra la página: la sombra
            // #444 sobre fondo #aaa son 4,19:1 aunque el glifo se funda con
            // su halo). Casa: sombra que salva → revisión, nunca aprobado.
            if (ratioOf(p.eff, bg) >= threshold
                || ratioOf(glyph, p.eff) >= threshold) silhSave = true;
          }
          shadowRatio = rShadow; shadowBg = worstPair.eff; worstBg = worstPair.eff;
          if (rBg < threshold && (rShadow >= threshold || silhSave)) {
            out.contrastReview++;
            continue;
          }
          r = Math.min(rShadow, rBg);
          if (rBg < rShadow) worstBg = bg;
        }
      }
      if (r >= threshold) {
        // 1.4.6 (AAA, ACT 09o5cg): el MISMO cálculo con 7:1 (texto normal) y
        // 4,5:1 (grande), solo para lo que ya cumple 1.4.3 — lo que no cumple
        // sigue en contrast_fail y no se duplica. Misma tabla de sombras: manda
        // la peor; la letra que solo se lee gracias a la sombra ya se fue por
        // el «continue» de arriba
        const need = isLarge ? 4.5 : 7.0;
        const worst = shadowRatio === null ? plain : shadowRatio;
        if (worst < need) {
          const wb = (shadowRatio !== null && shadowRatio < plain) ? shadowBg : bg;
          const kf = `rgb(${fg.r},${fg.g},${fg.b})`;
          const kb = `rgb(${wb.r},${wb.g},${wb.b})`;
          const k2 = kf + '|' + kb + '|' + (isLarge ? 'L' : 'N');
          if (!enhanced.has(k2)) enhanced.set(k2, { fg: kf, bg: kb, large: isLarge,
                                                   ratio: Math.round(worst * 100) / 100, n: 0, example: path(el) });
          enhanced.get(k2).n++;
        }
        continue;
      }
      const fk = `rgb(${fg.r},${fg.g},${fg.b})`;
      const bk = `rgb(${worstBg.r},${worstBg.g},${worstBg.b})`;
      const key = fk + '|' + bk + '|' + (isLarge ? 'L' : 'N');
      if (!fails.has(key)) fails.set(key, { fg: fk, bg: bk, large: isLarge, ratio: Math.round(r * 100) / 100,
                                            n: 0, example: path(el), elements: [] });
      const f = fails.get(key);
      f.n++;
      if (pathBudget > 0) { f.elements.push(path(el)); pathBudget--; }
    }
  };
  for (const r of roots) scanTexts(r);
  const failGroups = [...fails.values()];
  const enhancedGroups = [...enhanced.values()];
  out.contrast = failGroups.slice(0, 40);
  out.contrastEnhanced = enhancedGroups.slice(0, 40);
  // El total son ELEMENTOS, no grupos fg/bg/tamaño: 5 nodos del mismo par
  // son 5 instancias aunque se presenten como un grupo.
  out.contrastTotal = failGroups.reduce((sum, f) => sum + f.n, 0);
  out.contrastEnhancedTotal = enhancedGroups.reduce((sum, f) => sum + f.n, 0);

  // ---- 1.4.1 use of color: inline links distinguishable ONLY by color ----
  for (const el of deepQ('a[href]')) {
    if (!getComputedStyle(el).display.includes('inline')) continue;
    const cont = el.closest('p, li, dd, dt, td, figcaption, blockquote');
    if (!cont || cont.textContent.trim().length < 40) continue;   // needs surrounding prose
    const s = getComputedStyle(el);
    if (s.textDecorationLine.includes('underline') || parseInt(s.fontWeight || '400', 10) >= 700) continue;  // bold spec=700
    if (el.querySelector('img, svg')) continue;                    // icon = extra cue
    const cl = parseCol(s.color), cp = parseCol(getComputedStyle(cont).color);
    if (cl && cp && ratioOf(cl, cp) < 3) {
      // ronda 34 (axe allowSameColor:true + check link-in-text-block-style;
      // Understanding 1.4.1: lo que no puede depender es del TONO — la
      // luminancia del fondo y el tamaño valen): indicadores que salvan
      const cs = getComputedStyle(cont);
      const sameColor = s.color === cs.color;          // el autor no usa color
      const _fl = parseFloat(s.fontSize), _cf = parseFloat(cs.fontSize);
      const sizeCue = _fl > 0 && _cf > 0 && Math.abs(_fl - _cf) >= 1;
      const _bl = parseCol(s.backgroundColor), _cl2 = parseCol(cs.backgroundColor);
      const bgCue = _bl && _bl.a === 1 && _cl2 && _cl2.a === 1 && ratioOf(_bl, _cl2) >= 3;
      if (sameColor || sizeCue || bgCue) continue;
      out.colorOnlyTotal++;
      if (out.colorOnly.length < 12) out.colorOnly.push(path(el));
    }
  }

  // ---- 1.4.3 contraste del placeholder (::placeholder) ----
  // El placeholder ES texto que la gente con visión baja tiene que leer (y el
  // 1.4.3 no distingue pseudo-elementos). El gris típico sobre blanco falla.
  // Excepciones espejo del text_: control disabled (inactivo) y fondos de
  // imagen (ahí ya manda la revisión manual). Sin color propio del autor el
  // navegador pinta su gris por defecto: getComputedStyle lo devuelve igual,
  // y si ese gris falla, el fallo es real y visible — se corrige estilando el
  // placeholder, no dejando de usarlo.
  for (const el of deepQ('input[placeholder], textarea[placeholder]')) {
    if (el.disabled || el.closest('fieldset[disabled]')) continue;
    if (!vis(el)) continue;
    if ((el.value || '').length) continue;         // con valor, el placeholder no se ve
    const ps = getComputedStyle(el, '::placeholder');
    const fg = parseCol(ps.color);
    if (!fg) continue;
    const px = parseFloat(ps.fontSize || getComputedStyle(el).fontSize);
    const bold = parseInt(ps.fontWeight || getComputedStyle(el).fontWeight || '400', 10) >= 700;
    const isLarge = px >= 24 || (bold && px >= 18.66);
    // mismo modelo de grupo que scanTexts (A1/A2, auditoría 27-dic): la
    // opacidad del campo y de sus ancestros compone el RESULTADO del grupo
    // (placeholder y fondo local) con lo de detrás, no solo el texto
    const g = groupOf(el);
    const o = g.o;
    const B = g.root ? bgUnder(g.root) : null;
    const blendP = pxx => (g.root && B && !B.image)
      ? { r: Math.round(pxx.r * o + B.r * (1 - o)),
          g: Math.round(pxx.g * o + B.g * (1 - o)),
          b: Math.round(pxx.b * o + B.b * (1 - o)), a: 1 }
      : pxx;
    const bgInsideP = bgOf(el);
    if (bgInsideP.image) continue;
    const bg = blendP(bgInsideP);
    const a = (fg.a === undefined) ? 1 : fg.a;
    const comp = blendP({ r: Math.round(fg.r * a + bgInsideP.r * (1 - a)),
                          g: Math.round(fg.g * a + bgInsideP.g * (1 - a)),
                          b: Math.round(fg.b * a + bgInsideP.b * (1 - a)), a: 1 });
    const r = ratioOf(comp, bg);
    const threshold = isLarge ? 3.0 : 4.5;
    if (r >= threshold) continue;
    out.placeholderTotal++;
    if (out.placeholderContrast.length < 12) out.placeholderContrast.push({
      example: path(el) + ' ::placeholder',
      fg: 'rgb(' + fg.r + ',' + fg.g + ',' + fg.b + ')',
      bg: 'rgb(' + bg.r + ',' + bg.g + ',' + bg.b + ')',
      ratio: Math.round(r * 100) / 100, large: isLarge });
  }

  // ---- 1.3.2 meaningful sequence: DOM order vs visual order, same parent ----
  {
    const byParent = new Map();
    for (const el of deepQ('p, li, h1, h2, h3, h4, h5, h6')) {
      if (byParent.size > 200) break;
      if (!el.offsetParent) continue;
      const r = el.getBoundingClientRect();
      if (r.height < 4 || r.width < 4) continue;
      const p = el.parentElement;
      if (!p) continue;
      if (!byParent.has(p)) byParent.set(p, []);
      byParent.get(p).push({ top: r.top });
    }
    let inv = 0;
    for (const listEls of byParent.values()) {
      for (let i = 0; i < listEls.length - 1; i++)
        if (listEls[i + 1].top + 4 < listEls[i].top) inv++;   // next-in-DOM clearly above
    }
    out.orderInversions = inv;
  }

  // ---- 2.2.2 computed looping animations (review-only count) ----
  {
    /*__LOOP_STATE__*/
    let n = 0;
    for (const r of roots) {
      for (const el of r.querySelectorAll('*')) {
        if (loopState(getComputedStyle(el)) === 'running') n++;
      }
    }
    out.loopingAnims = n;
  }

  // ---- target size 2.5.8 (todas las raíces) ----
  // El puntero y el teclado tienen conjuntos distintos de objetivos. La
  // excepción inline requiere texto no interactivo en la misma línea.
  const targetModal = openModal();
  const pointerTarget = el => {
    if (el.type === 'hidden') return false;
    if (el.tabIndex < 0 && !el.matches(POINTER_TARGETS)) return false;
    try { if (el.matches(':disabled')) return false; } catch (e) { /* selector */ }
    if (inInert(el) || (targetModal && !targetModal.contains(el))) return false;
    const style = getComputedStyle(el);
    // sin cláusula de opacity (A3, auditoría 27-dic): el hit-testing de
    // Chromium llega a un control con opacity:0 (propio o heredado) — es un
    // objetivo de puntero de verdad y el tamaño se juzga igual
    return !hiddenInDetails(el) && style.display !== 'none' && style.visibility === 'visible'
      && style.pointerEvents !== 'none';
  };
  const inlineTextBlock = el => {
    if (!getComputedStyle(el).display.includes('inline')) return false;
    let block = el.parentElement;
    while (block && block !== document.body) {
      const bd = getComputedStyle(block).display;
      if (!bd.includes('inline') && bd !== 'contents') break;
      block = block.parentElement;
    }
    if (!block) return false;
    const vertical = getComputedStyle(block).writingMode !== 'horizontal-tb';
    const rects = [...el.getClientRects()];
    const range = document.createRange();
    let seen = 0;
    const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walker.nextNode())) {
      if (++seen > 600) break;
      if (!(n.nodeValue || '').trim()) continue;
      const p = n.parentElement;
      if (!p || el.contains(p)) continue;
      if (p.closest(POINTER_TARGETS + ', [tabindex]')) continue;   // texto de otro widget
      // Solo texto de la MISMA línea de flujo: si el nodo vive en un bloque
      // descendiente (un <p>, <h1>, <li>) no es texto que rodee al enlace.
      let q = p, inlineChain = true;
      while (q && q !== block) {
        if (!getComputedStyle(q).display.includes('inline')) {
          inlineChain = false;
          break;
        }
        q = q.parentElement;
      }
      if (!inlineChain) continue;
      if (!visText(p)) continue;
      range.selectNodeContents(n);
      if ([...range.getClientRects()].some(text => rects.some(rect => vertical
        ? Math.min(text.right, rect.right) > Math.max(text.left, rect.left)
        : Math.min(text.bottom, rect.bottom) > Math.max(text.top, rect.top)))) return true;
    }
    return false;
  };
  // Una sola pasada: filas aplicables y rejilla espacial. La rejilla evita
  // el O(n²) que con 600 candidatos era tolerable y con 8000 sería una
  // auditoría de minutos.
  const targetRows = [];
  for (const el of deepQ(POINTER_TARGETS + ', ' + INTER)) {
    if (el.matches(INTER)) out.elements++;
    if (!pointerTarget(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width <= 2 || r.height <= 2) continue;   // skip link / caja fantasma
    if (inlineTextBlock(el)) continue;             // excepción inline de 2.5.8
    targetRows.push({ el, r });
  }
  const CELL = 64;
  const grid = new Map();
  const cellKey = (x, y) => Math.floor(x / CELL) + ':' + Math.floor(y / CELL);
  for (const row of targetRows) {
    const x1 = Math.floor(row.r.left / CELL), x2 = Math.floor(row.r.right / CELL);
    const y1 = Math.floor(row.r.top / CELL), y2 = Math.floor(row.r.bottom / CELL);
    const cells = (x2 - x1 + 1) * (y2 - y1 + 1);
    // Un rect enorme cubriría miles de celdas: se indexa por su centro. Los
    // objetivos pequeños, que son los que necesitan vecinos, se indexan
    // completos.
    if (cells > 256) {
      const k = cellKey(row.r.left + row.r.width / 2, row.r.top + row.r.height / 2);
      if (!grid.has(k)) grid.set(k, []);
      grid.get(k).push(row);
      continue;
    }
    for (let gx = x1; gx <= x2; gx++) {
      for (let gy = y1; gy <= y2; gy++) {
        const k = gx + ':' + gy;
        if (!grid.has(k)) grid.set(k, []);
        grid.get(k).push(row);
      }
    }
  }
  // ¿el autor fijó un tamaño? (ronda 34, exención UA de 2.5.8): inline y
  // reglas CSS que alcancen al elemento; hoja CORS ilegible → conservador
  const authorSized = el => {
    if (/width|height|padding|font-size|line-height/i.test(el.getAttribute('style') || '')) return true;
    try {
      for (const sheet of document.styleSheets) {
        let rules;
        try { rules = sheet.cssRules; } catch (e) { continue; }   // CORS: conservador
        for (const rule of rules || []) {
          if (!rule.selectorText || !rule.style) continue;
          let ok = false;
          try { ok = el.matches(rule.selectorText); } catch (e) { continue; }
          if (ok && /\b(width|height|padding|font-size|line-height)\b/.test(rule.style.cssText || '')) return true;
        }
      }
    } catch (e) { /* escáner defensivo: sin decidir, revisión */ }
    return false;
  };
  for (const row of targetRows) {
    const r = row.r;
    if (r.width >= 24 && r.height >= 24) continue;
    // ronda 34 (2.5.8, excepción "user agent control"): el control nativo que
    // conserva el tamaño del navegador está exento aunque mida menos de 24 —
    // lo que NO puede hacer el autor es reducirlo él (inline o por CSS con
    // selector que lo alcance). Revisión honesta, no fallo (fixtures axe:
    // botón y select por defecto pasan la regla target-size).
    if (row.el.matches('button, select, textarea, input:not([type="hidden"])')
        && !authorSized(row.el)) {
      out.targetsUATotal++;
      if (out.targetsUA.length < 12) out.targetsUA.push(path(row.el));
      continue;
    }
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const near = new Set();
    const gx1 = Math.floor((r.left - 12) / CELL), gx2 = Math.floor((r.right + 12) / CELL);
    const gy1 = Math.floor((r.top - 12) / CELL), gy2 = Math.floor((r.bottom + 12) / CELL);
    for (let gx = gx1; gx <= gx2; gx++) {
      for (let gy = gy1; gy <= gy2; gy++) {
        for (const q of (grid.get(gx + ':' + gy) || [])) near.add(q);
      }
    }
    let best = Infinity;
    for (const q of near) {
      if (q === row || q.el === row.el) continue;
      if (q.el.contains(row.el) || row.el.contains(q.el)) continue;   // mismo widget
      // SIN exención por mismo destino: dos enlaces contiguos al mismo href
      // son DOS objetivos y cada uno acredita sus 24 px (revisión externa)
      const nr = q.r;
      const nx = Math.max(nr.left, Math.min(cx, nr.right));
      const ny = Math.max(nr.top, Math.min(cy, nr.bottom));
      let d = Math.hypot(cx - nx, cy - ny);   // centro del objetivo al borde del vecino
      if (nr.width < 24 || nr.height < 24) {
        // El vecino tampoco acredita 24: su propio círculo de 12 también
        // cuenta, y la distancia entre centros debe ser >= 24.
        const dc = Math.hypot(cx - (nr.left + nr.width / 2),
                              cy - (nr.top + nr.height / 2)) - 12;
        if (dc < d) d = dc;
      }
      if (d < best) best = d;
      if (best <= 0) break;
    }
    // Círculo de 24 centrado en el objetivo: radio 12. Tolerancia 0.05 px
    // para no convertir un borde exacto en un falso positivo por redondeo.
    if (best < 12 - 0.05) {
      out.targetsTotal++;
      if (out.targets.length < 60) out.targets.push(
        { example: path(row.el), w: Math.round(r.width), h: Math.round(r.height),
          inline: false, spacing: Math.round(best * 10) / 10 });
    }
  }

  // ---- nombres accesibles renderizados ----
  /*__NAMEOF__*/
  /*__ROLEOF__*/
  const fieldNames = new Map();
  /*__ACT_STRUCTURE__*/
  const nameTarget = /*__NAME_TARGET__*/;
  // 2.5.3 compara la etiqueta pintada, incluidos los textos visibles con
  // aria-hidden, con el nombre efectivo tras resolver aria-labelledby.
  const labelWords = text => text.normalize('NFKC').replace(/\([^)]*\)/g, ' ').toLowerCase()
    .replace(/[^\p{L}\p{N}\p{M}\s]/gu, '').trim().split(/\s+/).filter(Boolean);
  const visibleLabel = el => {
    if (el.tagName === 'INPUT' && ['button', 'submit', 'reset'].includes(el.type)) return el.value;
    const parts = [];
    for (const root of el.labels?.length ? el.labels : [el]) {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const p = node.parentElement;
        if (!p || p.closest('script, style, template') || !visibleBox(p)) continue;
        const s = getComputedStyle(p);
        // ronda 34 (ACT 59br37): para 2.5.3 la etiqueta VISIBLE es lo que se
        // ve; un recorte de área NULA no se ve aunque la caja conserve su
        // tamaño (clip rect cerrado, inset ≥50%, circle/ellipse radio 0). El
        // NOMBRADO no cambia: Chromium nativo nombra igual por ese camino.
        if (s.position === 'absolute') {
          const _m = s.clip !== 'auto'
            ? /rect\(\s*([\d.]+)(?:px)?\s*,\s*([\d.]+)(?:px)?\s*,\s*([\d.]+)(?:px)?\s*,\s*([\d.]+)(?:px)?\s*\)/.exec(s.clip)
            : null;
          if (_m && (parseFloat(_m[3]) <= parseFloat(_m[1])
                     || parseFloat(_m[2]) <= parseFloat(_m[4]))) continue;
          if (s.clipPath !== 'none'
              && (/^inset\(\s*(?:[5-9]\d|100)(?:\.\d+)?%/.test(s.clipPath)
                  || /^(circle|ellipse)\(\s*0/.test(s.clipPath))) continue;
        }
        const r = p.getBoundingClientRect();
        if ((s.clip !== 'auto' || s.clipPath !== 'none') && r.width <= 2 && r.height <= 2) continue;
        if (parseFloat(s.textIndent || '0') < -100 && /hidden|clip/.test(s.overflowX)) continue;
        parts.push(node.nodeValue);
      }
    }
    return parts.join(' ');
  };
  for (const el of deepQ(POINTER_TARGETS)) {
    if (!(el.getAttribute('aria-label')?.trim() || el.getAttribute('aria-labelledby')?.trim())
        || !vis(el) || hiddenInDetails(el)) continue;
    const visible = visibleLabel(el).trim();
    const words = labelWords(visible);
    if (!words.length || (words.length === 1 && /^\p{L}{1,2}$/u.test(words[0]))) continue;
    const name = nameOf(el);
    const nameWords = labelWords(name);
    // 2.5.3 pide CONTENCIÓN de texto: con la pegada literal de los
    // pseudo-elementos («★Favorito») vale subcadena, no solo palabra entera
    if (!nameWords.length
        || (' ' + nameWords.join(' ') + ' ').includes(' ' + words.join(' ') + ' ')
        || name.normalize('NFKC').replace(/\s+/g, ' ').toLowerCase()
             .includes(visible.normalize('NFKC').replace(/\s+/g, ' ').toLowerCase())) continue;
    out.labelInNameTotal++;
    if (out.labelInName.length < 20)
      out.labelInName.push({example: nameTarget(el), visible: visible.slice(0, 80), name: name.slice(0, 120)});
  }
  const namedSeen = new Set();
  const recordName = (el, name) => {
    namedSeen.add(el);
    if (name && out.named.length < 200 && !hiddenStatic(el))
      out.named.push({target: nameTarget(el), name});
  };
  // Primero los controles y los roles explícitos. Las búsquedas de controles
  // y campos conservan sus propios topes y hallazgos.
  for (const el of deepQ('a[href], button, summary, [role="button"], [role="link"], [role]')) {
    if (hiddenStatic(el) || paintedHidden(el)) continue;
    const rv = roleOf(el);
    const esControl = el.matches('a[href], button, summary, [role="button"], [role="link"]')
      && !fieldNames.has(el);
    // role=presentation/none y sin rol: fuera del escáner histórico
    if (!esControl && (rv === 'presentation' || rv === 'none' || !rv)) continue;
    const nm = fieldNames.get(el) ?? nameOf(el);
    recordName(el, nm);
    if (!nm) {
      // «sin nombre» solo para CONTROLES: un div role=alert/status vacío es
      // el patrón estándar de región viva — acusarlo sería una máquina de
      // falsos positivos (medido sobre los fixtures del interop)
      if (esControl) {
        out.unnamedTotal++;
        if (out.unnamed.length < 30) out.unnamed.push(path(el));
      }
    }
  }
  for (const el of deepQ('input, select, textarea')) {
    if (el.type === 'hidden' || hiddenStatic(el) || paintedHidden(el)) continue;
    const nm = fieldNames.get(el) ?? nameOf(el);
    if (!namedSeen.has(el)) recordName(el, nm);
  }
  // El resto de nombres visibles es diagnóstico, sin generar hallazgos.
  for (const el of deepQ('body, body *', '*')) {
    if (out.named.length >= 200 && out.roles.length >= 200) break;
    if (hiddenStatic(el) || paintedHidden(el)) continue;
    if (out.roles.length < 200 && !hiddenInDetails(el)) {
      const role = computedRoleOf(el);
      if (role && role !== 'generic' && role !== 'none') out.roles.push({target: nameTarget(el), role});
    }
    if (out.named.length >= 200 || namedSeen.has(el)) continue;
    const rv = roleOf(el);
    if (rv === 'presentation' || rv === 'none') continue;
    recordName(el, nameOf(el));
  }
  // caret oculto (2.4.7): caret-color transparente — quien teclea no ve
  // dónde cae lo que escribe. El color se computa a rgba(...,0)
  for (const el of deepQ('input, textarea, [contenteditable=""], [contenteditable="true"]')) {
    if (el.tagName === 'INPUT' && ['checkbox', 'radio', 'button', 'submit',
        'reset', 'file', 'range', 'color', 'image', 'hidden'].includes(el.type)) continue;
    if (!vis(el)) continue;
    const cc = getComputedStyle(el).caretColor;
    // solo rgba con alpha 0 («transparent» computa a rgba(0,0,0,0)); un
    // regex voraz sobre «, 0)» cazaba el negro puro rgb(0,0,0)
    const _ccm = cc.match(/^rgba?\(([^)]+)\)$/);
    if (_ccm && _ccm[1].split(',').length === 4
        && parseFloat(_ccm[1].split(',')[3]) === 0 && out.caretHidden.length < 12) {
      out.caretHidden.push(path(el));
      continue;
    }
    // caret de bajo contraste (1.4.11): color opaco contra el fondo
    // efectivo (primer ancestro con background opaco; blanco si no hay)
    if (_ccm) {
      const parts = _ccm[1].split(',').map(s => parseFloat(s.trim()));
      const alpha = parts.length === 4 ? parts[3] : 1;
      if (alpha > 0 && out.caretContrast.length < 12) {
        const __lum = (r, g, b) => {
          const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
          return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
        };
        let bg = null, node = el;
        while (node && node !== document.documentElement) {
          const bc = getComputedStyle(node).backgroundColor;
          const bm = bc && bc.match(/^rgba?\(([^)]+)\)$/);
          if (bm) {
            const bp = bm[1].split(',').map(s => parseFloat(s.trim()));
            const ba = bp.length === 4 ? bp[3] : 1;
            if (ba >= 0.95) { bg = bp; break; }
          }
          node = node.parentElement;
        }
        if (!bg) bg = [255, 255, 255, 1];
        const l1 = __lum(parts[0], parts[1], parts[2]);
        const l2 = __lum(bg[0], bg[1], bg[2]);
        const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
        if (ratio < 3) out.caretContrast.push(path(el) + ' (ratio ' + ratio.toFixed(2) + ')');
      }
    }
  }
  // diálogos sin nombre (4.1.2): el nombre del diálogo viene del AUTOR
  // (aria-label/labelledby/title), nunca del contenido — al contrario que
  // las regiones vivas, aquí exigir nombre NO fabrica falsos positivos
  for (const el of deepQ('[role="dialog"], [role="alertdialog"], dialog[open]')) {
    if (!vis(el) || el.closest('[aria-hidden="true"]')) continue;
    const al = (el.getAttribute('aria-label') || '').trim();
    const lbIds = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
    const lb = lbIds.map(id => {
      const r = document.getElementById(id);
      return r ? (r.getAttribute('aria-label') || r.textContent || '').trim() : '';
    }).join(' ').trim();
    const ti = (el.getAttribute('title') || '').trim();
    if (!al && !lb && !ti && (out.unnamedDialogs || []).length < 12)
      out.unnamedDialogs.push(path(el));
  }
  // contenido CSS generado sin alternativa (1.1.1): url() sin la sintaxis
  // / "alt" o símbolo sin / "" en un elemento sin texto propio
  for (const el of deepQ('body *')) {
    if (!vis(el) || el.closest('[aria-hidden="true"]')) continue;
    if ((el.innerText || '').trim()) continue;   // con texto propio: no acusa
    if (out.cssContentNoAlt.length >= 12) break;
    for (const pseudo of ['::before', '::after']) {
      const c = getComputedStyle(el, pseudo).content || '';
      if (c === 'none' || c === 'normal' || c === '""') continue;
      const hasAlt = /\s\/\s*"/.test(c);
      if (/url\(/.test(c)) {
        if (!hasAlt) { out.cssContentNoAlt.push(path(el) + ' (' + pseudo + ' url sin alt)'); break; }
      } else {
        const m = c.match(/^"(.*)"$/s);
        if (m && !hasAlt && !/\p{L}|\p{N}/u.test(m[1])) {
          out.cssContentNoAlt.push(path(el) + ' (' + pseudo + ' símbolo sin alt)'); break;
        }
      }
    }
  }
  // palabra troceada en spans de una letra (1.3.1): rompe traducción,
  // label-in-name y lectura palabra a palabra
  for (const el of deepQ('body *')) {
    if (out.letterSplit.length >= 6) break;
    if (!vis(el) || el.closest('[aria-hidden="true"]')) continue;
    if ((el.childElementCount || 0) < 4) continue;
    let run = 0, word = '', flagged = false;
    let prevWasCandidate = false;
    for (const node of el.childNodes) {
      if (node.nodeType === 3) {
        if ((node.nodeValue || '').trim()) { run = 0; word = ''; prevWasCandidate = false; }
        continue;
      }
      if (node.nodeType !== 1) continue;
      const t = (node.textContent || '').trim();
      const isCandidate = t.length === 1 && node.getAttribute('aria-hidden') !== 'true'
        && !node.querySelector('img,svg,br');
      if (isCandidate) { run++; word += t; }
      else { run = 0; word = ''; }
      if (run >= 4 && !flagged) {
        out.letterSplit.push(path(el) + ' («' + word.slice(0, 12) + '…»)');
        flagged = true;
      }
    }
  }
  // 1.4.10: detectar recorte real. Un control de expansión visible y
  // alcanzable asociado al bloque se deja fuera de esta heurística.
  const disclosureTargets = new Set();
  for (const control of deepQ('[aria-controls]')) {
    if (!control.matches('button, input[type="button"], a[href], [role="button" i]')
        || control.tabIndex < 0 || !vis(control) || hiddenStatic(control)
        || control.matches(':disabled, [aria-disabled="true" i]')) continue;
    const root = control.getRootNode();
    for (const id of control.getAttribute('aria-controls').trim().split(/\s+/)) {
      const target = root.getElementById(id);
      if (target) disclosureTargets.add(target);
    }
  }
  for (const el of deepQ('body *', '*')) {
    if (disclosureTargets.has(el) || !vis(el)) continue;
    const s = getComputedStyle(el);
    const standardClamp = parseInt(s.getPropertyValue('line-clamp'), 10) > 0;
    const legacyClamp = parseInt(s.webkitLineClamp, 10) > 0 && s.webkitBoxOrient === 'vertical';
    if ((!standardClamp && !legacyClamp) || hiddenStatic(el)) continue;
    const horizontal = s.writingMode.startsWith('horizontal');
    const overflow = horizontal ? s.overflowY : s.overflowX;
    if (overflow !== 'hidden' && overflow !== 'clip') continue;
    if (!hasVisibleText(el)) continue;
    // Con el límite desactivado se mide cuánto texto vuelve a caber. El
    // scrollHeight por sí solo también incluye desbordes ajenos al clamp.
    const before = horizontal ? el.clientHeight : el.clientWidth;
    const originalStyle = el.getAttribute('style');
    let after;
    try {
      if (standardClamp) el.style.setProperty('line-clamp', 'none', 'important');
      if (legacyClamp) el.style.setProperty('-webkit-line-clamp', 'none', 'important');
      after = horizontal ? el.clientHeight : el.clientWidth;
    } finally {
      if (originalStyle === null) el.removeAttribute('style');
      else el.setAttribute('style', originalStyle);
    }
    const lost = after - before;
    if (lost < 2) continue;
    out.lineClampCount++;
    if (out.lineClampTrunc.length < 12)
      out.lineClampTrunc.push(path(el) + ' (+' + lost + ' px)');
  }
  // tabla despellejada por CSS (1.3.1): display block/flex/grid sobre la
  // tabla entera (la semántica desaparece del AX tree) o sobre la mitad de
  // sus celdas (el patrón «tabla apilada» responsive). role=table/grid
  // explícito = el autor re-declaró la semántica: exento
  for (const t of deepQ('table')) {
    if (t.getAttribute('role') || !vis(t)) continue;
    const td = getComputedStyle(t).display;
    if (td !== 'table' && td !== 'inline-table') {
      if (out.tableStripped.length < 12) out.tableStripped.push(path(t) + ' (display:' + td + ')');
      continue;
    }
    const cells = t.querySelectorAll('tr > td, tr > th');
    if (cells.length >= 3) {
      let stripped = 0;
      for (const c of cells) {
        const cd = getComputedStyle(c).display;
        if (cd === 'block' || cd === 'flex' || cd === 'grid') stripped++;
      }
      if (stripped >= Math.max(3, Math.ceil(cells.length / 2)) && out.tableStripped.length < 12)
        out.tableStripped.push(path(t) + ' (' + stripped + '/' + cells.length + ' celdas block)');
    }
  }
  // base-select (4.1.2): opciones del select personalizable sin nombre
  // (solo icono): la opción es un fantasma en la lista
  for (const sel of deepQ('select')) {
    if (getComputedStyle(sel).appearance !== 'base-select') continue;
    for (const opt of sel.querySelectorAll('option')) {
      if (!nameOf(opt) && out.baseSelectUnnamed.length < 12)
        out.baseSelectUnnamed.push(path(opt));
    }
  }
  // img_no_alt con las reglas del ESTÁTICO (a11yaudit.py, imgs_all): oculto,
  // presentation/none (salvo img enfocable: sigue en el orden de tab y
  // necesita nombre), alt presente (con texto = nombre; exactamente "" =
  // decorativa) y nombre por aria-label / aria-labelledby / title (nameOf).
  // Antes se exigía el atributo alt y los dos pases se contradecían en la
  // misma imagen.
  // svg[role=img] entra con las MISMAS reglas (ACT 23a2a8: el svg con rol
  // explícito de imagen es una imagen semántica; el <svg> sin role es
  // graphics-document y no se le exige nombre — iconos decorativos). Su
  // <title> hijo ES su nombre (accname), como en el estático (_svg_titles).
  // Resolve fallback tokens before testing graphical containers. Only
  // native HTML images can use alt, including the decorative empty value.
  for (const el of deepQ('img, svg[role], div[role], span[role]')) {
    const nativeImage = el.tagName === 'IMG';
    const imageRole = explicitRole(el);
    if (!nativeImage && imageRole !== 'img') continue;
    if (hiddenStatic(el) || notRendered(el)) continue;
    const _ti = (el.getAttribute('tabindex') || '').trim();
    if ((imageRole === 'presentation' || imageRole === 'none')
        && !(/^\d+$/.test(_ti) && parseInt(_ti, 10) >= 0)) continue;
    if (nativeImage && el.hasAttribute('alt')
        && (el.getAttribute('alt').trim() || el.getAttribute('alt') === '')) continue;
    let _nom = nameOf(el);
    const _svg = el.tagName.toLowerCase() === 'svg';
    if (!_nom && _svg) {
      const _st = el.querySelector('title');
      _nom = _st ? _st.textContent.trim() : '';
    }
    if (!_nom) {
      out.imgsTotal++;
      if (out.imgs.length < 30)
        out.imgs.push(nativeImage ? (el.getAttribute('src') || '') : el.localName + '[role=img]');
    }
  }
  // canvas: el pase rendered es el JUEZ del nombre computado (el estático es
  // filtro — la capa suele inyectarse por JS al renderizar el gráfico)
  for (const el of deepQ('canvas')) {
    if (!vis(el)) continue;
    const _role = (el.getAttribute('role') || '').toLowerCase();
    if (_role === 'presentation' || _role === 'none') continue;
    if (el.closest('[aria-hidden="true"]')) continue;
    const _fallback = (el.textContent || '').trim();
    if (!nameOf(el) && !_fallback) {
      out.canvasNoNameTotal++;
      if (out.canvasNoName.length < 20) out.canvasNoName.push(path(el));
    }
  }
  // charts CON nombre: ¿hay equivalente de datos visible para la máquina?
  // (aria-details / aria-describedby resolubles, o una tabla en el entorno).
  // Hallazgo de REVISIÓN (low): si los datos viven en prosa cercana, pasa.
  const _chartName = el => (el.getAttribute('aria-label') || '').trim()
    || (el.getAttribute('title') || '').trim()
    || [...el.querySelectorAll('title')].map(t => t.textContent.trim())[0]
    || ((el.getAttribute('aria-labelledby') || '').split(/\s+/)
        .filter(Boolean).some(id => document.getElementById(id)) ? 'named' : '');
  for (const el of deepQ('canvas, svg[role="img"]')) {
    if (!vis(el)) continue;
    if (el.closest('[aria-hidden="true"]')) continue;
    const _r = (el.getAttribute('role') || '').toLowerCase();
    if (el.tagName.toLowerCase() === 'svg' && _r !== 'img') continue;
    const name = _chartName(el);
    if (!name) continue;   // sin nombre: ya lo acusan las señales de nombre
    const markers = [name, el.id, el.getAttribute('class') || ''].join(' ');
    if (!/(?:^|[^\p{L}])(?:chart|graphs?|plot|histogram|diagram|gráfic[oa]|diagrama|histograma)s?(?:$|[^\p{L}])/iu.test(markers)
        && !el.closest('[data-chart]')) continue;
    let _equiv = [...(el.getAttribute('aria-details') || '').split(/\s+/),
                  ...(el.getAttribute('aria-describedby') || '').split(/\s+/)]
                 .filter(Boolean).some(id => document.getElementById(id));
    if (!_equiv) {
      // solo el entorno SEMÁNTICO (figure/section/celda/lista) cuenta como
      // "cerca" — el parent genérico contaminaría (la tabla de OTRO chart
      // en el mismo main haría pasar a todos)
      const _scope = el.closest('figure, section, td, li');
      _equiv = !!(_scope && _scope.querySelector('table'));
    }
    if (!_equiv) {
      out.chartsNoEquivTotal++;
      if (out.chartsNoEquiv.length < 15) out.chartsNoEquiv.push(path(el));
    }
  }
  // iframe_title con las exenciones del ESTÁTICO (a11yaudit.py, iframes_all):
  // oculto, tabindex=-1 (fuera del orden de tab) y role=none/presentation
  // (ACT cae760); el nombre es title, aria-label o aria-labelledby (nameOf).
  // Antes el renderizado acusaba a los exentos.
  // Questions only. Keep URLs, srcdoc contents and image text inside the page.
  out.reviewPrompts = [];
  out.reviewPromptTotal = 0;
  const ask = (kind, targets) => {
    out.reviewPromptTotal++;
    if (out.reviewPrompts.length < 20)
      out.reviewPrompts.push({kind, targets: targets.map(nameTarget)});
  };
  const explicitTabIndex = el => Number(/^[\t\n\f\r ]*([+-]?\d+)/.exec(el.getAttribute('tabindex') || '')?.[1]);
  const frameNames = new Map();
  for (const el of deepQ('iframe')) {
    if (hiddenStatic(el) || notRendered(el)) continue;
    const name = nameOf(el).replace(/\s+/g, ' ').trim();
    if (name && !hiddenInDetails(el) && computedRoleOf(el) !== 'none') {
      const source = el.hasAttribute('srcdoc') ? 'inline:' + el.srcdoc
        : 'url:' + ((el.getAttribute('src') || '').trim() ? el.src : 'about:blank');
      const prior = frameNames.get(name);
      if (!prior) frameNames.set(name, {source, el});
      else if (prior.source !== source && !prior.asked) {
        ask('frame_resource', [prior.el, el]);
        prior.asked = true;
      }
    }
    const frameTabIndex = explicitTabIndex(el);
    if (frameTabIndex === -1) continue;
    const _role = (el.getAttribute('role') || '').trim().toLowerCase();
    // Match the source pass. The native iframe tabIndex defaults to zero.
    if ((_role === 'none' || _role === 'presentation')
        && !(frameTabIndex >= 0)
        && ![...globalAria].some(attr => (el.getAttribute(attr) || '').trim())) continue;
    if (!name) {
      out.iframesTotal++;
      if (out.iframes.length < 20) out.iframes.push(el.getAttribute('src') || '');
    }
  }

  for (const el of deepQ('img[aria-hidden="true" i][alt]')) {
    if (!el.alt.trim() || notRendered(el) || hiddenInDetails(el)
        || el.closest('[hidden],[inert],[role="presentation" i],[role="none" i]')
        || (el.checkVisibility && !el.checkVisibility({opacityProperty: true}))) continue;
    ask('hidden_image', [el]);
  }

  // Text stays in this document. Different language spans are sampled separately.
  const languageHints = new Map(Object.entries({
    en: 'the and this that these those for from with without have has will would should you your they their which there about into through',
    es: 'los las del con para por que una como este esta estos estas tiene desde sin entre también puede pueden cuando donde',
    fr: 'les des une avec dans pour est cette ces sont votre vous nous sur aux pas mais comme sans quand plus',
    nl: 'het een van met voor niet zijn wordt deze dit dat hij zij wij bij naar uit door ook hebben geen op',
    de: 'der die das den dem und mit für von eine einer einem nicht sind ist wird werden aus auf auch bei sich',
    it: 'gli della delle degli alla nella che per con una sono questo questa anche come non può senza tra più',
    pt: 'dos das uma com para que não por este esta são mais como também entre pode sem quando pela pelo'
  }).map(([code, words]) => [code, new Set(words.split(' '))]));
  const primaryLanguage = el => (el.closest('[lang]')?.getAttribute('lang') || '')
    .trim().toLowerCase().split('-')[0];
  const sampled = new WeakSet();
  for (const root of roots) {
    const walker = document.createTreeWalker(root.body || root, NodeFilter.SHOW_TEXT);
    let node, budget = 2048;
    while (budget-- && (node = walker.nextNode())) {
      const el = node.parentElement;
      if (!el || sampled.has(el) || el.closest('script,style,noscript,code,pre,textarea,[contenteditable]')) continue;
      const declared = primaryLanguage(el);
      if (!languageHints.has(declared)) continue;
      const words = node.data.slice(0, 512).toLowerCase().match(/\p{L}+/gu) || [];
      if (words.length < 6) continue;
      const unique = new Set(words);
      const hits = code => {
        let count = 0;
        for (const word of languageHints.get(code)) if (unique.has(word)) count++;
        return count;
      };
      if (hits(declared) || !vis(el) || hiddenStatic(el) || hiddenInDetails(el)) continue;
      if ([...languageHints.keys()].filter(code => hits(code) >= 3).length === 1) {
        ask('language_text', [el]);
        sampled.add(el);
      }
    }
  }
  for (const el of deepQ('[aria-labelledby]')) {
    if (!primaryLanguage(el) || hiddenStatic(el) || notRendered(el) || hiddenInDetails(el)) continue;
    for (const id of el.getAttribute('aria-labelledby').trim().split(/\s+/).slice(0, 32)) {
      const label = el.getRootNode().getElementById(id);
      if (label && label.hasAttribute('lang') && primaryLanguage(label)
          && primaryLanguage(label) !== primaryLanguage(el) && label.textContent.trim()) {
        ask('language_label', [el, label]);
        break;
      }
    }
  }
  for (const el of deepQ('video[controls],audio[controls]')) {
    if (hiddenStatic(el) || !vis(el) || hiddenInDetails(el)) continue;
    for (const other of [el.previousElementSibling, el.nextElementSibling]) {
      if (!other || hiddenStatic(other) || !vis(other) || hiddenInDetails(other)) continue;
      if (other.matches('p,figcaption,blockquote') && hasVisibleText(other))
        ask('media_text', [el, other]);
      else if (el.localName === 'video' && other.matches('audio[controls]'))
        ask('media_audio', [el, other]);
    }
  }

  // Localise candidates by node. The display path may match several controls.
  {
    const FOCUSABLE = 'a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"])';
    const modal = openModal();
    for (const el of deepQ(SEQ_SEL)) {
      if (!inSeqFocus(el, modal)) continue;
      for (let a = el; a; a = a.assignedSlot || a.parentElement || hostOf(a)) {
        const cs = getComputedStyle(a);
        if ((cs.maskImage && cs.maskImage !== 'none')
            || (cs.webkitMaskImage && cs.webkitMaskImage !== 'none')
            || (cs.clipPath && cs.clipPath !== 'none')) {
          out.maskTotal++;
          if (maskNodes.length < /*__MASK_LIMIT__*/) {
            maskNodes.push(el);
            out.maskCandidates.push(path(el));
          }
          break;
        }
      }
    }
    // 1.3.2: reading-flow separa el orden VISUAL del DOM. No medimos el
    // orden aquí: el dato es que el autor lo declaró y la revisión debe
    // comprobar que el recorrido por teclado siga el visual
    for (const el of deepQ('*')) {
      if (out.readingFlow.length >= 5) break;
      const rf = getComputedStyle(el).getPropertyValue('reading-flow');
      if (!rf || rf === 'none' || rf === 'normal') continue;   // 'normal' es el valor inicial
      const n = el.querySelectorAll(FOCUSABLE).length;
      if (n >= 2) out.readingFlow.push({ selector: path(el), flow: rf.trim(), focusables: n });
    }
  }

  // ---- estructura ----
  // (auditoría 27-dic, A4) Las señales estructurales miden lo que está en el
  // árbol de accesibilidad: una cabecera, dl o tabindex bajo display:none no
  // existe para el lector. structHidden define la ocultación real.
  for (const h of deepQ('h1,h2,h3,h4,h5,h6')) {
    if (structHidden(h)) continue;
    out.headings.push({ lvl: +h.tagName[1], text: (h.innerText || '').trim().slice(0, 80) });
  }
  // 1.3.1 / ACT definition-list: dt y dd solo dentro de dl, en grupos
  // ordenados y con al menos un dd por grupo. Un div envolvente es válido.
  // El pase estático aplica la misma regla sobre el HTML fuente; el
  // renderizado la repite para que a11y_audit_dom no dependa del estático.
  {
    const _dlBad = el => {
      out.dlBadTotal++;
      if (out.dlBad.length < 30) out.dlBad.push(path(el));
    };
    const _dlSkipped = el => {
      const role = (el.getAttribute('role') || '').trim().toLowerCase();
      if (role && role !== 'list' && role !== 'presentation'
          && role !== 'none') return true;
      return structHidden(el);
    };
    const _walkDl = (parent, allowWrappers) => {
      const state = {dt: false, dd: false, lastDt: null};
      for (const kid of parent.children) {
        if (_dlSkipped(kid)) continue;
        const tag = kid.tagName.toLowerCase();
        if (tag === 'script' || tag === 'template') continue;
        if (tag === 'div' && allowWrappers) { _walkDl(kid, false); continue; }
        if (tag === 'dt') {
          if (!state.dt || state.dd) state.lastDt = kid;
          state.dt = true; state.dd = false;
        } else if (tag === 'dd') {
          if (!state.dt) _dlBad(kid);
          else state.dd = true;
        } else {
          _dlBad(kid);
        }
      }
      if (state.dt && !state.dd) _dlBad(state.lastDt);
    };
    for (const dl of deepQ('dl')) {
      if (_dlSkipped(dl)) continue;
      _walkDl(dl, true);
    }
    for (const item of deepQ('dt,dd')) {
      if (structHidden(item)) continue;
      if (!item.parentElement || !item.parentElement.closest('dl')) _dlBad(item);
    }
  }
  for (const el of deepQ('[tabindex]')) {
    if (structHidden(el)) continue;
    const t = explicitTabIndex(el);
    if (t > 0) {
      out.tabindexTotal++;
      if (out.tabindex.length < 20) out.tabindex.push(path(el));
    }
  }
  // 4.1.2 / ACT 6cfa84: el descendiente debe entrar de VERDAD en la
  // navegación secuencial, no solo portar un tabindex. inSeqFocus excluye
  // tabindex negativo, disabled, inert, details cerrado, modal y caja no
  // renderizada. Antes bastaba tabindex != -1: un botón disabled, un
  // tabindex=-2 o un panel display:none generaban falsos positivos.
  {
    const ariaModal = openModal();
    for (const r of roots) {
      for (const el of r.querySelectorAll('[aria-hidden="true"]')) {
        if (el.closest('[inert]') || inInert(el)) continue;
        const candidates = el.matches(INTER) ? [el] : [...el.querySelectorAll(INTER)];
        if (candidates.some(d => {
          if (!inSeqFocus(d, ariaModal)) return false;
          // exposición REAL: al enfocar el candidato, el foco debe QUEDARSE
          // en él. Un centinela que redirige al diálogo (patrón ACT 6cfa84)
          // lo saca del árbol efectivo: no se acusa (revisión externa 8-dic)
          try { d.focus(); } catch (e) { return false; }
          // activeEl se declara más abajo en este script (TDZ): resolución
          // inline a través del shadow
          let act = document.activeElement;
          while (act && act.shadowRoot && act.shadowRoot.activeElement) {
            act = act.shadowRoot.activeElement;
          }
          return act === d;
        })) {
          out.ariaHiddenTotal++;
          if (out.ariaHidden.length < 60) out.ariaHidden.push(path(el));
        }
      }
    }
  }
  for (const el of deepQ('a[target="_blank"]')) {
    if (structHidden(el)) continue;   // A4: un enlace oculto no es aviso
    // title NO cuenta: hover-only, invisible para quien navega con teclado
    const t = (el.innerText || '') + ' ' + (el.getAttribute('aria-label') || '');
    if (!/(nueva|nuevo|ventana|pesta|tab\b|window|external|externo|exterior)/i.test(t)) out.blank++;
  }
  const hasTextTrack = el => [...el.children].some(child => child.localName === 'track'
    && (child.getAttribute('src') || '').trim()
    && ['captions', 'subtitles'].includes((child.getAttribute('kind') ?? 'subtitles').toLowerCase()));
  for (const el of deepQ('video')) {
    if (el.hasAttribute('muted') || paintedHidden(el)) continue;
    out.videos++;
    if (hasTextTrack(el)) out.videoSubs++;
    else if (out.videoReview.length < 6) out.videoReview.push(path(el));
  }
  for (const el of deepQ('audio[controls]')) {
    if (paintedHidden(el)) continue;
    const textTrack = hasTextTrack(el);
    const described = (el.getAttribute('aria-describedby') || '').split(/\s+/)
      .some(id => {
        const ref = id && el.getRootNode().getElementById(id);
        if (!ref || ref.matches('script,style,template,noscript')) return false;
        const walker = document.createTreeWalker(ref, NodeFilter.SHOW_TEXT);
        let text;
        while ((text = walker.nextNode())) {
          if (text.data.trim() && !text.parentElement.closest('script,style,template,noscript')) return true;
        }
        return false;
      });
    if (textTrack || described) continue;
    out.audioReviewTotal++;
    if (out.audioReview.length < 6) out.audioReview.push(path(el));
  }
  for (const el of deepQ('svg')) {
    // Standalone graphics only. Unnamed is a prompt, never proof of meaning.
    if (el.hasAttribute('role') || hiddenStatic(el) || !vis(el)
        || el.parentElement?.closest('svg,a,button,[role="button"],[role="link"],[role="img"]')
        || el.querySelector('title,desc,text') || nameOf(el)) continue;
    // A group of separately named symbols already exposes its own parts.
    // Keep the prompt if even one visible shape remains unnamed.
    const shapes = [...el.querySelectorAll('path,polygon,polyline,rect,circle,ellipse,image,use')]
      .filter(shape => !shape.closest('defs,clipPath,mask,symbol') && vis(shape));
    if (!shapes.length || shapes.every(shape => nameOf(shape))) continue;
    out.svgReviewTotal++;
    if (out.svgReview.length < 6) out.svgReview.push(path(el));
  }
  for (const el of deepQ('table')) {
    if (paintedHidden(el) || computedRoleOf(el) === 'none') continue;
    out.tables++;
    // th o celdas con rol de encabezado: ARIA permite columnheader/rowheader
    // sobre td (ronda 34: fixtures oficiales axe td-has-header pass4/pass5)
    if ([...el.querySelectorAll('th, [role="columnheader"], [role="rowheader"]')]
        .some(h => h.closest('table') === el)) out.tableTh++;
  }
  for (const r of roots) {
    for (const el of r.querySelectorAll('[id]')) out.ids[el.id] = (out.ids[el.id] || 0) + 1;
  }
  // ids cuyo duplicado rompe asociaciones reales: labelable con id (for=),
  // o id citada por for=/headers=/referencias ARIA (todo resuelve al primero)
  out.idRefs = [];
  out.idControls = [];
  const HARM = new Set(['input', 'select', 'textarea', 'button', 'output', 'meter', 'progress']);
  const REFATTRS = ['aria-labelledby', 'aria-describedby', 'aria-owns', 'aria-controls', 'aria-flowto', 'headers'];
  for (const r of roots) {
    for (const el of r.querySelectorAll('[id]')) {
      if (HARM.has(el.tagName.toLowerCase())) out.idControls.push(el.id);
    }
    for (const el of r.querySelectorAll('[for],[headers],' + REFATTRS.map(a => '[' + a + ']').join(','))) {
      for (const a of REFATTRS) {
        const v = el.getAttribute(a);
        if (v) out.idRefs.push(...v.trim().split(/\\s+/));
      }
      const f = el.getAttribute('for');
      if (f) out.idRefs.push(f.trim());
    }
  }
  out.standaloneSvg = document.documentElement instanceof SVGSVGElement;
  out.lang = document.documentElement.getAttribute('lang');
  out.title = document.title || '';
  const viewports = document.querySelectorAll('meta[name="viewport" i]');
  const vp = viewports[viewports.length - 1];
  out.viewport = vp ? vp.getAttribute('content') : null;
  // TODOS los meta refresh, en orden de documento: decide Python con la regla
  // del estático (gana el 1.º que parsea, 0 < segundos <= 72000)
  out.refresh = [...document.querySelectorAll('meta[http-equiv="refresh" i]')]
    .map(m => m.getAttribute('content'));
  out.main = !!document.querySelector('main, [role="main"]');
  out.skip = !!document.querySelector('a[href^="#"]');

  // ---- marcas para contrastar estados (:hover) desde Python ----
  let mi = 0;
  for (const el of deepQ(INTER)) {
    if (mi >= 25) break;
    if (el.type === 'hidden' || !vis(el) || hiddenInDetails(el)) continue;
    try { el.setAttribute('data-a11yidx', String(mi)); } catch (e) { continue; }
    mi++;
  }
  out.marks = mi;

  // ---- foco: indicador visible (heurístico) + contraste en estado focus ----
  const hiddenEl = el => { const r = el.getBoundingClientRect();
    return (r.width <= 2 && r.height <= 2); };
  // Content that is NOT rendered although it keeps layout boxes: the content
  // of a closed <details> (Chromium keeps real rects, so vis() lets it
  // through) and anything under content-visibility:hidden. It cannot take
  // focus now, and that is hidden content, not a failure — it turns into a
  // real control when the user opens it. A closed <summary> IS rendered.
  const hiddenContent = el => {
    let inSummary = false;
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const tag = n.tagName;
      if (tag === 'SUMMARY') inSummary = true;
      else if (tag === 'DETAILS') {
        if (!n.open && !inSummary) return true;
        inSummary = false;
      } else if (getComputedStyle(n).contentVisibility === 'hidden') return true;
    }
    return false;
  };
  // paradas del orden de foco SECUENCIAL (ACT oj04fd): tabindex ≥ 0 ya
  // parseado (tabindex="-2" tampoco está en el orden). Los role=button/link SIN
  // tabindex siguen entrando para que focus_not_focusable los vea. Fuera: lo
  // inert o bloqueado por un diálogo modal (no es un defecto: ahora no puede
  // recibir foco) y los iframes, cuyo anillo del navegador solo sale con el
  // teclado — el foco por script no lo muestra y aquí no se puede medir
  const modalNow = openModal();
  const stops = deepQ(INTER)
    .filter(el => vis(el) && !hiddenContent(el) && !el.disabled && !hiddenEl(el)
                  && el.tagName !== 'IFRAME' && el.tagName !== 'FRAME'
                  && !inInert(el) && !(modalNow && !modalNow.contains(el))
                  && (el.tabIndex >= 0 || (!el.hasAttribute('tabindex')
                                           && el.matches('[role="button"],[role="link"]')))).slice(0, 40);
  const activeEl = () => { let a = document.activeElement;
    while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
    return a; };
  // firma de la APARIENCIA relevante para el foco (outline/sombra/bordes):
  // comparar reposo vs foco distingue un indicador REAL (aparece/cambia al
  // enfocar) de un borde PERMANENTE que estaba ahí antes y seguirá ahí
  // después — la revisión externa 2026-11-22 cazó un botón con borde 2px y
  // outline:none puntuando como foco visible
  const sigOf = el => { const s = getComputedStyle(el);
    return [s.outlineStyle + '/' + s.outlineWidth, s.boxShadow || '',
            ['Top', 'Right', 'Bottom', 'Left'].map(
              k => s['border' + k + 'Width'] + s['border' + k + 'Style'] + s['border' + k + 'Color']).join(';')].join('|');
  };
  const prevFocus = activeEl();
  // la firma de reposo se toma SIN foco: un elemento que ya estaba enfocado al
  // llegar aquí (autofocus, diálogo modal) tenía su indicador puesto ya en
  // «before» y su anillo real salía como decoración permanente
  if (prevFocus && prevFocus !== document.body && prevFocus !== document.documentElement
      && prevFocus.blur) { try { prevFocus.blur(); } catch (e) { /* sin blur */ } }
  // candidatos al sondeo de PÍXELES (ACT oj04fd: basta UN píxel del viewport
  // que cambie al enfocar, sea donde sea). El estilo computado solo mira el
  // outline/sombra/borde del propio elemento: un cambio de fondo
  // (a:focus{outline:none;background:#ffd700}) o un indicador puesto por un
  // manejador en otro nodo salían como focus_invisible sin serlo. Se marcan con
  // data-a11yfp=<i> y Python decide con capturas del viewport en reposo,
  // enfocado y en reposo otra vez (_probe_focus_pixels)
  const probe = (el, kind) => {
    if (out.focusProbe.length >= 16) return;
    const i = out.focusProbe.length;
    try { el.setAttribute('data-a11yfp', String(i)); } catch (e) { return; }
    out.focusProbe.push({ i, kind, example: path(el) });
  };
  // 2.4.11: una capa rectangular de fondo opaco debe cubrir toda la caja
  // visible y quedar encima de ella. Una imagen CSS no acredita opacidad.
  const opaqueCover = layer => {
    const paint = getComputedStyle(layer);
    if (!/^rgba?\(/.test(paint.backgroundColor) || alphaOf(paint.backgroundColor) !== 1
        || paint.backgroundClip !== 'border-box'
        || [paint.borderTopLeftRadius, paint.borderTopRightRadius,
            paint.borderBottomLeftRadius, paint.borderBottomRightRadius].some(r => parseFloat(r))) return false;
    for (const n of chain(layer)) {
      const s = getComputedStyle(n);
      if (s.opacity !== '1' || s.visibility !== 'visible' || s.filter !== 'none'
          || s.clipPath !== 'none' || (s.maskImage && s.maskImage !== 'none')
          || s.mixBlendMode !== 'normal') return false;
    }
    return true;
  };
  const coverPaintsAbove = (layer, points) => {
    // elementFromPoint excluye pointer-events:none aunque la capa pinte.
    // Activarlo solo durante el sondeo conserva el orden de apilamiento.
    const pointerless = getComputedStyle(layer).pointerEvents === 'none';
    const style = layer.getAttribute('style');
    try {
      if (pointerless) layer.style.setProperty('pointer-events', 'auto', 'important');
      return points.every(([x, y]) => {
        const top = document.elementFromPoint(x, y);
        return top && (top === layer || layer.contains(top));
      });
    } finally {
      if (pointerless) {
        if (style === null) layer.removeAttribute('style');
        else layer.setAttribute('style', style);
      }
    }
  };
  const obscuredBy = el => {
    const r = el.getBoundingClientRect();
    const vw = window.innerWidth || 0, vh = window.innerHeight || 0;
    const L = Math.max(r.left, 0), T = Math.max(r.top, 0);
    const R = Math.min(r.right, vw), B = Math.min(r.bottom, vh);
    if (R - L < 1 || B - T < 1) return null;
    for (const f of fixed_els) {
      if (f === el || f.contains(el) || el.contains(f)) continue;
      const fr = f.getBoundingClientRect();
      if (fr.left > L || fr.right < R || fr.top > T || fr.bottom < B || !opaqueCover(f)) continue;
      const points = [[L + 0.25, T + 0.25], [R - 0.25, T + 0.25], [L + 0.25, B - 0.25],
                      [R - 0.25, B - 0.25], [(L + R) / 2, (T + B) / 2]];
      if (coverPaintsAbove(f, points)) return {cover: path(f), overlap: 100};
    }
    return null;
  };
  for (const el of stops) {
    const before = sigOf(el);
    try { el.focus(); } catch (e) { /* no enfocable */ }
    if (activeEl() !== el) {
      out.focusFail.push({ example: path(el), why: 'nofocus' });
      continue;
    }
    const _obs = obscuredBy(el);
    if (_obs) out.focusObscured.push({ example: path(el), ..._obs });
    const s = getComputedStyle(el);
    const changed = sigOf(el) !== before;
    const outline = s.outlineStyle !== 'none' && parseFloat(s.outlineWidth || '0') > 0;
    const shadow = s.boxShadow && s.boxShadow !== 'none';
    const edgePx = ['Top', 'Right', 'Bottom', 'Left'].some(
      k => parseFloat(s['border' + k + 'Width'] || '0') >= 2
           && s['border' + k + 'Style'] !== 'none');
    if (!outline && !shadow && !edgePx) { out.focus.push(path(el)); probe(el, 'none'); }
    else if (!changed && out.focusReview.length < 20) {
      out.focusReview.push({ example: path(el), why: 'static-appearance' });
      probe(el, 'static');
    }
    const fgf = parseCol(s.color);
    const bgf = bgOf(el);
    if (fgf && !bgf.image) {
      const fs = parseFloat(s.fontSize) || 16;
      const isLarge = fs >= 24 || (fs >= 18.66 && (parseInt(s.fontWeight) || 400) >= 700);
      const hasText = hasVisibleText(el);
      const threshold = !hasText ? 3.0 : (isLarge ? 3.0 : 4.5);
      const rf2 = ratioOf(over(fgf, bgf), bgf);
      if (rf2 < threshold && out.focusContrast.length < 20)
        out.focusContrast.push({ example: path(el), ratio: Math.round(rf2 * 100) / 100 });
    }
    // (2.4.11 por parada se cubre abajo con la causa raíz)
  }
  // 2.4.11 sin evidencia real: una cabecera fija alta y un scroll-padding-top
  // pequeño son un RIESGO, no un fallo demostrado. Antes esta geometría se
  // publicaba como finding medium y en Gutenberg marcó 84 paradas de foco que
  // eran visibles. Ahora es dato de revisión (low), y el fallo medium exige
  // la oclusión comprobada de arriba.
  if (fixed_els.length && out.focusObscured.length === 0) {
    const sp = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
    const top_fixed = fixed_els.map(f => f.getBoundingClientRect()).filter(q => q.top <= 20);
    const hmax = top_fixed.length ? Math.max(...top_fixed.map(q => q.height)) : 0;
    if (hmax > sp + 4)
      out.focusObscuredReview.push({ h: Math.round(hmax), sp: Math.round(sp) });
  }
  if (prevFocus?.isConnected && prevFocus.focus) { try { prevFocus.focus({preventScroll:true}); } catch (e) {} }

  // ---- zona desplazable a la que el teclado no llega (ACT 0ssw9k, 2.1.1) ----
  // Aplica a un elemento con hijos visibles cuyo recorrido de desplazamiento
  // (scrollWidth − clientWidth con overflow auto/scroll) supera su padding, y
  // que ni él ni ningún descendiente está en el orden de foco secuencial. Un
  // <div> vacío y transparente no es contenido visible; el desplazamiento de la
  // raíz (html/body) siempre responde al teclado; un iframe no desplaza su
  // contenido, lo desplaza el documento que embebe. Los helpers (visibleBox,
  // inSeqFocus, hasInk…) ya están empalmados más arriba, antes del bloque de foco
  {
    const modal = openModal();
    const NESTED = new Set(['IFRAME', 'FRAME', 'OBJECT', 'EMBED', 'PORTAL', 'FENCEDFRAME']);
    const hasValidTabIndex = el => {
      const attr = el.getAttribute('tabindex');
      if (attr === null) return false;
      // HTML analiza un entero con signo de 32 bits. Un valor inválido deja activo el foco nativo.
      const value = explicitTabIndex(el);
      return Number.isInteger(value) && value >= -2147483648 && value <= 2147483647;
    };
    const hasFocusStop = el =>
      (el.matches(NATIVE_SEQ_SEL) || hasValidTabIndex(el)) && inSeqFocus(el, null);
    const seqDescendant = el => {
      const pending = [...flatKids(el)];
      while (pending.length) {
        const node = pending.pop();
        if (node.nodeType !== 1 || node.hasAttribute('inert')) continue;
        if (hasFocusStop(node)) return true;
        for (const child of flatKids(node)) pending.push(child);
      }
      return false;
    };
    const available = el => {
      for (let node = el; node; node = node.assignedSlot || node.parentElement || hostOf(node)) {
        if (node.hasAttribute('inert')) return false;
        if (node === modal) return true;
      }
      return !modal;
    };
    const nativeScrollFocus = el => {
      if (hasValidTabIndex(el) || typeof el.focus !== 'function') return false;
      const before = activeEl();
      try {
        el.focus({preventScroll: true});
        return activeEl() === el;
      } catch (e) {
        return false;
      } finally {
        if (activeEl() !== before) {
          if (before && before !== document.body) before.focus({preventScroll: true});
          else activeEl()?.blur();
        }
      }
    };
    for (const el of deepQ('*')) {
        if (NESTED.has(el.tagName) || el.tagName === 'HTML' || el.tagName === 'BODY') continue;
        if (hiddenContent(el)) continue;
        const s = getComputedStyle(el);
        const sx = s.overflowX === 'auto' || s.overflowX === 'scroll';
        const sy = s.overflowY === 'auto' || s.overflowY === 'scroll';
        if (!sx && !sy) continue;
        if (!visibleBox(el) || !reachable(el)) continue;
        const dx = sx ? el.scrollWidth - el.clientWidth : 0;
        const dy = sy ? el.scrollHeight - el.clientHeight : 0;
        if (dx <= Math.max(parseFloat(s.paddingLeft) || 0, parseFloat(s.paddingRight) || 0)
            && dy <= Math.max(parseFloat(s.paddingTop) || 0, parseFloat(s.paddingBottom) || 0)) continue;
        let ink = false;
        for (const kid of flatKids(el)) if (hasInk(kid, 0)) { ink = true; break; }
        if (!ink) continue;
        // Los slots cuentan como parte del árbol renderizado. El foco que
        // proporciona el navegador por defecto es evidencia de compatibilidad.
        out.actTargets['0ssw9k']++;
        // An open modal can temporarily block focus without removing
        // the scrollable content underneath it.
        if (!available(el)) continue;
        if (hasFocusStop(el) || seqDescendant(el)) continue;
        const key = nativeScrollFocus(el) ? 'scrollNativeFocus' : 'scrollUnfocusable';
        out[key + 'Total']++;
        if (out[key].length < 20) out[key].push(where(el) + ' (' + Math.max(dx, dy) + 'px)');
    }
  }

  // ---- campos de formulario fuera del orden de Tab (hueco del panel
  // microsoft/a11y-llm-eval fail-not-focusable, 2.1.1). Solo el documento
  // principal: los iframes excluidos del tab ya tienen su señal (akn7bn) y
  // el paseo de Tab desde Python no atraviesa marcos. Excluidos a propósito:
  // roles roving (pestañas inactivas, opciones), input file (el botón
  // asociado lleva el foco) y lo oculto al AT (aria-hidden/inert/hidden). ----
  {
    out.fieldTabCandidates = [];
    out.fieldTabTotal = 0;
    if (window.self === window.top) {
      const modalTab = openModal();
      const ROVING = new Set(['tab', 'option', 'menuitem', 'menuitemradio',
        'menuitemcheckbox', 'gridcell', 'rowheader', 'columnheader', 'treeitem', 'row']);
      for (const el of deepQ('input,select,textarea,button')) {
        if (explicitTabIndex(el) !== -1) continue;
        if (el.tagName === 'INPUT' && (el.type === 'hidden' || el.type === 'file')) continue;
        if (el.disabled || el.matches(':disabled')) continue;
        if (ROVING.has(computedRoleOf(el))) continue;
        if (hiddenStatic(el) || notRendered(el) || visibleBox(el) === null) continue;
        if (modalTab && !modalTab.contains(el)) continue;
        out.fieldTabTotal++;
        if (out.fieldTabCandidates.length < 20) {
          fieldTabNodes.push(el);
          out.fieldTabCandidates.push({path: path(el), i: fieldTabNodes.length - 1});
        }
      }
    }
  }
  // ---- texto de ayuda pegado al campo sin atar (pregunta, sin nota): un
  // elemento de texto corto justo después de un campo sin aria-describedby.
  // No afirma que SEA ayuda: pregunta si lo es y cómo se ha de atar.
  // Exclusiones: la asociación puede vivir a nivel de GRUPO (un ancestro con
  // aria-describedby cubre al campo: fieldset, radiogroup, wrappers con la
  // ayuda atada al grupo) y el texto seguido de OTRO campo es nota entre
  // campos (p. ej. una nota global de requeridos), no ayuda del campo. ----
  for (const el of deepQ('input,select,textarea')) {
    if (el.tagName === 'INPUT' && (el.type === 'hidden' || el.type === 'file')) continue;
    if ((el.getAttribute('aria-describedby') || '').trim()) continue;
    let groupDescribed = false;
    for (let n = el.parentElement; n; n = n.parentElement) {
      if ((n.getAttribute('aria-describedby') || '').trim()) { groupDescribed = true; break; }
    }
    if (groupDescribed) continue;
    if (hiddenStatic(el) || notRendered(el)) continue;
    const sib = el.nextElementSibling;
    if (!sib) continue;
    // la etiqueta <label> ya ES la asociación del campo: jamás es «ayuda sin atar»
    if (sib.tagName === 'LABEL') continue;
    // mensajes de error y pistas ocultas hasta el fallo (display:none) no son
    // texto de ayuda visible: medir el hermano, no solo el campo
    if (notRendered(sib)) continue;
    const txt = (sib.textContent || '').replace(/\s+/g, ' ').trim();
    if (!txt || txt.length > 160) continue;
    if (sib.querySelector('input,select,textarea,button,a[href],iframe,svg')) continue;
    if (sib.nextElementSibling && sib.nextElementSibling.matches('input,select,textarea')) continue;
    ask('field_helper', [el, sib]);
  }

  // Cobertura del selector de diagnóstico `body, body *` fuera: se corta a
  // propósito en 200 nombres y no representa un hallazgo. El resto queda en el
  // informe para que un presupuesto agotado nunca sea invisible.
  out.coverage = [...coverage.values()].filter(
    c => c.selector !== 'body, body *' && c.selector !== 'body *');
  out.coverageTruncated = out.coverage.some(c => c.truncated);
  return out;
}'''  # /*__NAMEOF__*/ is spliced in below — keep nameOf in _JS_NAMEOF only
_JS = _JS.replace('/*__LOOP_STATE__*/', _JS_LOOP_STATE)
_JS = _JS.replace('/*__MASK_LIMIT__*/', str(_MASK_LIMIT))
_JS = _JS.replace('/*__NAMEOF__*/', _JS_NAMEOF.strip('\n'))
_JS = _JS.replace('/*__ROLEOF__*/', _JS_ROLEOF.strip('\n'))
_JS = _JS.replace('/*__NAME_TARGET__*/', _JS_NAME_TARGET)
_JS = _JS.replace('/*__ACT_STRUCTURE__*/', _JS_ACT_STRUCTURE.strip('\n'))
_JS = _JS.replace('/*__MAX_CANDIDATES__*/', str(MAX_CANDIDATES))
_JS = _JS.replace('/*__CANDIDATE_TIME_MS__*/', str(CANDIDATE_TIME_MS))
_JS = _JS.replace('/*__SEQHELPERS__*/', _JS_SEQ_HELPERS.strip('\n'))


def _add(findings, lang, severity, code, key, examples=None, **fmt):
    h = {'severity': severity, 'criterion': CRIT.get(lang, CRIT['en']).get(code, code),
         'signal': key,
         'issue': _t(lang, key, n=fmt.get('n')).format(**fmt),
             'remediation': _t(lang, key + '_rem').format(**fmt)}
    if examples:
        h['examples'] = examples[:MAX_EXAMPLES]
    # total instances: the examples are capped, the count is not — the
    # instance budget compares totals (8 vs 11 images), never the 6 shown.
    # Same line as add() in a11yaudit.py: no rendered report carried it.
    if type(fmt.get('n')) is int and fmt['n'] > 0:
        h['count'] = fmt['n']
    findings.append(mark_review(h))


def _stop_label(lang, i):
    """Etiqueta de una parada de Tab sin ruta establecida (texto del catálogo)."""
    return _t(lang, 'tab_stop_nota').format(i=i)


def audit_dom(data, url='(rendered)', lang='en', color_scheme='light', browser=None,
              browser_version=None):
    """Agrega los datos JS del DOM en un informe con la misma forma que audit_html.

    `aaa` es una lista aparte (misma forma que un hallazgo, severidad 'info'):
    nivel AAA, informa sin penalizar — findings, summary y score no la miran."""
    findings = []
    aaa = []

    # 1. Contraste real
    failures = data.get('contrast') or []
    if failures:
        det = '; '.join(f"{f['fg']} vs {f['bg']} = {f['ratio']}:1"
                        + (' ' + _t(lang, 'contrast_large_nota') if f['large'] else '') + f" ×{f['n']}"
                        for f in failures[:4])
        _over, _eg = ('sobre', 'p. ej.') if lang == 'es' else ('over', 'e.g.')
        examples = [f"{f['fg']} {_over} {f['bg']} → {f['ratio']}:1 ({_eg} {f['example']})" for f in failures]
        _ct = data.get('contrastTotal')
        if not isinstance(_ct, int) or _ct <= 0:
            _ct = sum(f.get('n', 1) for f in failures)
        _add(findings, lang, 'high', '1.4.3', 'contrast_fail',
                examples=examples, n=_ct, det=det)
        # cada elemento que falla, hasta MAX_CONTRAST_PATHS: los ejemplos
        # nombran uno por pareja de color y count trae el total
        _paths = [p for f in failures for p in f.get('elements') or []]
        if _paths:
            findings[-1]['paths'] = _paths[:MAX_CONTRAST_PATHS]
    measured = data.get('contrastMeasured') or []
    if measured:
        offenders = [m for m in measured
                 if m['measured']['worst_ratio'] < (3.0 if m.get('large') else 4.5)]
        if offenders:
            # el texto del detalle nace del catálogo (antes: «worst… passes AA» fijo)
            det = '; '.join(_t(lang, 'contrast_image_det_nota').format(
                example=m['example'], worst=m['measured']['worst_ratio'],
                pct=m['measured']['area_passes_aa_normal_text_4_5']) for m in offenders[:4])
            _add(findings, lang, 'high', '1.4.3', 'contrast_image_fail',
                    examples=[_t(lang, 'contrast_image_ej_nota').format(
                        example=m['example'], worst=m['measured']['worst_ratio'])
                        for m in offenders],
                    n=len(offenders), det=det)
    # las zonas medidas salen del contador de "revisar" (ya están juzgadas)
    remaining = max(0, data.get('contrastReview', 0) - len(measured))
    if remaining:
        _add(findings, lang, 'low', '1.4.3', 'contrast_review', n=remaining)

    # 1a. Contraste mejorado (1.4.6, nivel AAA — ACT 09o5cg): INFORMA, no
    # penaliza. Va en 'aaa', nunca en findings: findings, summary y score no
    # cambian. Solo lo que YA cumple 1.4.3 — el mismo cálculo con 7:1 (texto
    # normal) y 4,5:1 (texto grande); lo que suspende 1.4.3 ya está arriba, en
    # contrast_fail / contrast_image_fail, y no se duplica
    enhanced = data.get('contrastEnhanced') or []
    over_zones = [m for m in measured
                  if (3.0 if m.get('large') else 4.5) <= m['measured']['worst_ratio']
                  < (4.5 if m.get('large') else 7.0)]
    if enhanced or over_zones:
        _over, _eg = ('sobre', 'p. ej.') if lang == 'es' else ('over', 'e.g.')
        examples = [f"{f['fg']} {_over} {f['bg']} → {f['ratio']}:1 ({_eg} {f['example']})" for f in enhanced]
        examples += [_t(lang, 'contrast_image_ej_nota').format(
            example=m['example'], worst=m['measured']['worst_ratio']) for m in over_zones]
        det = '; '.join([f"{f['fg']} vs {f['bg']} = {f['ratio']}:1" for f in enhanced[:3]]
                        + [_t(lang, 'contrast_image_ej_nota').format(
                            example=m['example'], worst=m['measured']['worst_ratio'])
                           for m in over_zones[:2]])
        _add(aaa, lang, 'info', '1.4.6', 'contrast_enhanced_fail',
             examples=examples, n=len(enhanced) + len(over_zones), det=det)
        # misma forma que un hallazgo del estático: rutas de los elementos
        aaa[-1]['paths'] = ([f['example'] for f in enhanced]
                            + [m['example'] for m in over_zones])[:5]
        # «1.4.6 Contraste (mejorado)» como en el resto de hallazgos (CRIT solo
        # nombra los criterios A/AA)
        from .a11ycrit import _C
        aaa[-1]['criterion'] = '1.4.6 ' + _C['1.4.6'][1][lang][0]

    # 1b. Contraste del placeholder (::placeholder): el gris típico sobre
    # blanco falla 1.4.3 y el AT lo lee como texto real. Severidad de
    # contrast_fail (medium: la misma clase de texto que falla, no grave
    # como un bloqueo de uso).
    ph_failures = data.get('placeholderContrast') or []
    if ph_failures:
        det = '; '.join(
            f"{f['fg']} vs {f['bg']} = {f['ratio']}:1 ({f['example']})"
            for f in ph_failures[:4])
        _add(findings, lang, 'medium', '1.4.3', 'placeholder_contrast',
             examples=[f"{f['example']} → {f['fg']} vs {f['bg']} = {f['ratio']}:1"
                       for f in ph_failures],
             n=data.get('placeholderTotal') or len(ph_failures), det=det)

    # 2. Target size 2.5.8. La aplicabilidad (orden de tabulación, texto
    #    alrededor) y la geometría del círculo de 24 px ya se resuelven en el
    #    JS; aquí solo se presentan los fallos con evidencia. Siempre medium:
    #    un enlace inline exento no llega a esta lista.
    targets = data.get('targets') or []
    if targets:
        det = ', '.join(f"{t['example']} ({t['w']}×{t['h']})" for t in targets[:4])
        _add(findings, lang, 'medium', '2.5.8',
                'target_small',
                examples=[f"{t['example']} ({t['w']}×{t['h']}px"
                          + (' ' + _t(lang, 'target_spacing_nota').format(s=t['spacing'])
                             if t.get('spacing') is not None else '')
                          + ')' for t in targets],
                n=data.get('targetsTotal') or len(targets), det=det)
    # ronda 34: controles nativos con tamaño del user agent — revisión, no
    # fallo (2.5.8 los exenta; el autor que reduzca por CSS sí falla)
    ua_targets = data.get('targetsUA') or []
    if ua_targets:
        _add(findings, lang, 'low', '2.5.8', 'target_size_ua_review',
             examples=ua_targets, n=data.get('targetsUATotal') or len(ua_targets))

    # 2.bis Estados focus/hover
    states = list(data.get('focusContrast') or []) + list(data.get('hover') or [])
    if states:
        det = ', '.join(f"{e['example']} = {e['ratio']}:1" for e in states[:4])
        _add(findings, lang, 'medium', '1.4.3', 'state_contrast',
                examples=[f"{e['example']} = {e['ratio']}:1" for e in states],
                n=len(states), det=det)

    # 2.ter 2.4.11 foco ocultado por fixed_els. El JS manda dos formatos:
    #   {example, cover, overlap} → oclusión comprobada con elementFromPoint
    #   {h, sp} (legado) → geometría de cabecera, hoy solo en Review
    if data.get('focusObscured'):
        _obscured = []
        for o in data['focusObscured']:
            if isinstance(o, dict) and 'example' in o and 'cover' in o:
                _obscured.append(_t(lang, 'focus_obscured_cover').format(
                    example=o['example'], cover=o['cover'],
                    overlap=o.get('overlap', 100)))
            elif isinstance(o, dict) and 'h' in o and 'sp' in o:
                _obscured.append(_t(lang, 'focus_obscured_cause').format(
                    h=o['h'], sp=o['sp']))
            else:
                _obscured.append(str(o))
        _add(findings, lang, 'medium', '2.4.11', 'focus_obscured',
                examples=_obscured, n=len(_obscured),
                det=', '.join(_obscured[:3]))
    # geometría de cabecera fija sin oclusión demostrada: dato de revisión, no
    # fallo (Gutenberg tenía 84 paradas visibles y se publicaba como medium)
    if data.get('focusObscuredReview'):
        _rev = [_t(lang, 'focus_obscured_cause').format(h=o['h'], sp=o['sp'])
                for o in data['focusObscuredReview'] if isinstance(o, dict)]
        if _rev:
            _add(findings, lang, 'low', '2.4.11', 'focus_obscured_review',
                    examples=_rev, n=len(_rev), det=', '.join(_rev[:3]))

    # v3.12 rendered-only partial signals (review-severity honesty)
    if data.get('colorOnly'):
        _add(findings, lang, 'low', '1.4.1', 'color_only_link',
                examples=data['colorOnly'],
                n=data.get('colorOnlyTotal') or len(data['colorOnly']))
    if data.get('orderInversions'):
        _add(findings, lang, 'low', '1.3.2', 'dom_visual_order',
                n=data['orderInversions'])
    if data.get('loopingAnims'):
        _add(findings, lang, 'low', '2.2.2', 'motion_moving',
                examples=[], n=data['loopingAnims'],
                example='CSS · animation-iteration-count: infinite')
    if data.get('spacingClipped'):
        _add(findings, lang, 'medium', '1.4.12', 'text_spacing_clip',
                examples=data['spacingClipped'], n=len(data['spacingClipped']))

    # 3. Foco
    if data.get('focus'):
        _add(findings, lang, 'medium', '2.4.7', 'focus_invisible',
                examples=data['focus'], n=len(data['focus']),
                det=', '.join(data['focus'][:4]))
    if data.get('focusFail'):
        _add(findings, lang, 'low', '2.4.7', 'focus_not_focusable',
                examples=[f['example'] for f in data['focusFail']],
                n=len(data['focusFail']), det=', '.join(f['example'] for f in data['focusFail'][:4]))
    # 3b. indicador AMBIGUO: hay borde/sombra/outline pero NO cambia al enfocar
    # — decoración permanente, no indicador demostrado. Reseña (low), no fallo:
    # el foco programático no dispara :focus-visible y el veredicto se reserva
    if data.get('focusReview'):
        _add(findings, lang, 'low', '2.4.7', 'focus_static_indicator',
                examples=[f['example'] for f in data['focusReview']],
                n=len(data['focusReview']), det=', '.join(f['example'] for f in data['focusReview'][:4]))
    # 3c. 2.1.1 por reglas ACT renderizadas: un iframe sacado del orden de tab
    # cuyos controles visibles quedan fuera del alcance del teclado (akn7bn), y
    # una zona desplazable en la que ni ella ni un descendiente recibe foco
    # (0ssw9k)
    if data.get('iframeTabExcluded'):
        _add(findings, lang, 'high', '2.1.1', 'iframe_taborder_excluded',
             examples=data['iframeTabExcluded'], n=len(data['iframeTabExcluded']),
             det=', '.join(data['iframeTabExcluded'][:2]))
        if data.get('iframeOwnerPaths'):
            findings[-1]['paths'] = data['iframeOwnerPaths']
    if data.get('scrollUnfocusable'):
        _add(findings, lang, 'medium', '2.1.1', 'scroll_region_unfocusable',
             examples=data['scrollUnfocusable'],
             n=data.get('scrollUnfocusableTotal') or len(data['scrollUnfocusable']),
             det=', '.join(data['scrollUnfocusable'][:3]))
    if data.get('scrollNativeFocus'):
        _add(findings, lang, 'low', '2.1.1', 'scroll_region_native_focus',
             examples=data['scrollNativeFocus'],
             n=data.get('scrollNativeFocusTotal') or len(data['scrollNativeFocus']),
             det=', '.join(data['scrollNativeFocus'][:3]))
    # AA concerns total obscuration. A partial loss is a review hint.
    _mask_total = data.get('maskProbes') or []
    _mask_complete = [p2['path'] for p2 in _mask_total if p2['verdict'] == 'complete']
    _mask_partial = [p2['path'] for p2 in _mask_total if p2['verdict'] == 'partial']
    if _mask_complete:
        _add(findings, lang, 'high', '2.4.11', 'focus_masked_out',
             examples=_mask_complete[:5], n=len(_mask_complete),
             det=', '.join(_mask_complete[:3]))
    if _mask_partial:
        _add(findings, lang, 'low', '2.4.11', 'focus_masked_partial',
             examples=_mask_partial[:5], n=len(_mask_partial),
             det=', '.join(_mask_partial[:3]))
    # 1.3.2: reading-flow declarado — el orden visual se separa del DOM y la
    # revisión debe comprobar que el recorrido por teclado siga el visual
    if data.get('readingFlow'):
        _rf = data['readingFlow']
        _add(findings, lang, 'low', '1.3.2', 'reading_flow_reorder',
             examples=[r.get('selector') for r in _rf[:5]],
             n=len(_rf),
             det=', '.join('%s (%s)' % (r.get('selector'), r.get('focusables')) for r in _rf[:3]))
    # caret oculto (2.4.7): quien teclea no ve el indicador de escritura
    if data.get('caretHidden'):
        _add(findings, lang, 'medium', '2.4.7', 'caret_hidden',
             examples=data['caretHidden'], n=len(data['caretHidden']),
             det=', '.join(data['caretHidden'][:3]))
    if data.get('roleOrphans'):
        _add(findings, lang, 'medium', '1.3.1', 'role_orphan',
             examples=data['roleOrphans'], n=data.get('roleOrphansTotal', len(data['roleOrphans'])),
             example=', '.join(data['roleOrphans'][:3]))
    if data.get('badOwned'):
        _add(findings, lang, 'medium', '1.3.1', 'aria_owned_invalid',
             examples=data['badOwned'], n=data.get('badOwnedTotal', len(data['badOwned'])),
             det=', '.join(data['badOwned'][:3]))
    if data.get('badGlobals'):
        _add(findings, lang, 'low', '1.3.1', 'aria_global_prohibited',
             examples=data['badGlobals'], n=data.get('badGlobalsTotal', len(data['badGlobals'])),
             det=', '.join(data['badGlobals'][:3]))
    if data.get('unassignedHeaders'):
        _add(findings, lang, 'medium', '1.3.1', 'table_header_unassigned',
             examples=data['unassignedHeaders'], n=data.get('unassignedHeadersTotal', len(data['unassignedHeaders'])),
             det=', '.join(data['unassignedHeaders'][:3]))
    # tabla despellejada por CSS (1.3.1): display mata la semántica de tabla
    if data.get('tableStripped'):
        _add(findings, lang, 'medium', '1.3.1', 'table_display_stripped',
             examples=data['tableStripped'], n=len(data['tableStripped']),
             det=', '.join(data['tableStripped'][:3]))
    # opciones sin nombre en select personalizable (4.1.2)
    if data.get('baseSelectUnnamed'):
        _add(findings, lang, 'medium', '4.1.2', 'base_select_unnamed',
             examples=data['baseSelectUnnamed'], n=len(data['baseSelectUnnamed']),
             det=', '.join(data['baseSelectUnnamed'][:3]))
    # diálogos sin nombre (4.1.2): al contrario que las regiones vivas,
    # aquí exigir nombre NO fabrica falsos positivos
    if data.get('unnamedDialogs'):
        _add(findings, lang, 'high', '4.1.2', 'dialog_unnamed',
             examples=data['unnamedDialogs'], n=len(data['unnamedDialogs']),
             det=', '.join(data['unnamedDialogs'][:3]))
    # caret de bajo contraste (1.4.11)
    if data.get('caretContrast'):
        _add(findings, lang, 'medium', '1.4.11', 'caret_contrast_fail',
             examples=data['caretContrast'], n=len(data['caretContrast']),
             det=', '.join(data['caretContrast'][:3]))
    # contenido CSS generado sin alternativa (1.1.1): revisión honesta
    if data.get('cssContentNoAlt'):
        _add(findings, lang, 'low', '1.1.1', 'css_content_no_alt',
             examples=data['cssContentNoAlt'], n=len(data['cssContentNoAlt']),
             det=', '.join(data['cssContentNoAlt'][:3]))
    # palabra troceada en spans de una letra (1.3.1)
    if data.get('letterSplit'):
        _add(findings, lang, 'low', '1.3.1', 'letter_split_text',
             examples=data['letterSplit'], n=len(data['letterSplit']),
             det=', '.join(data['letterSplit'][:3]))
    # line-clamp que corta contenido real (1.4.10, revisión)
    if data.get('lineClampTrunc'):
        _add(findings, lang, 'low', '1.4.10', 'line_clamp_truncation',
             examples=data['lineClampTrunc'], n=data.get('lineClampCount', len(data['lineClampTrunc'])),
             det=', '.join(data['lineClampTrunc'][:3]))
    # 3d. 59br37 (1.4.4): líneas de texto cortadas por overflow hidden/clip al
    # 200 %. El JS devuelve DATOS ({e, x, y}); el texto nace aquí, del catálogo
    if data.get('textClippedZoom'):
        _axes = {a: _t(lang, 'text_clipped_zoom_%s_nota' % a) for a in ('x', 'y')}
        _labels = ['{} ({})'.format(f.get('e', ''), ' + '.join(_axes[a] for a in ('x', 'y') if f.get(a)))
                   for f in data['textClippedZoom'] if isinstance(f, dict)]
        if _labels:
            _add(findings, lang, 'medium', '1.4.4', 'text_clipped_zoom',
                 examples=_labels, n=len(_labels), det=', '.join(_labels[:3]))

    # 4. Resto de señales (renderizadas)
    if data.get('labelInName'):
        labels = data['labelInName']
        examples = [f"«{item['visible']}» ≠ «{item['name']}»" for item in labels]
        _add(findings, lang, 'medium', '2.5.3', 'label_in_name',
             examples=examples, n=data.get('labelInNameTotal') or len(labels),
             example=examples[0])
        findings[-1]['paths'] = [item['example'] for item in labels[:5]]
    if data.get('unnamed'):
        _add(findings, lang, 'high', '4.1.2', 'ctrl_name',
                examples=data['unnamed'],
                n=data.get('unnamedTotal') or len(data['unnamed']), tag='control')
    if data.get('fields'):
        _add(findings, lang, 'high', '4.1.2', 'field_name_missing',
                examples=data['fields'],
                n=data.get('fieldsTotal') or len(data['fields']), example=', '.join(data['fields'][:3]))
    if data.get('orientationRotation'):
        _add(findings, lang, 'medium', '1.3.4', 'orientation_rotation',
             examples=data['orientationRotation'], n=1, example=data['orientationRotation'][0])
    if data.get('imgs'):
        _add(findings, lang, 'high', '1.1.1', 'img_no_alt',
                examples=data['imgs'],
                n=data.get('imgsTotal') or len(data['imgs']))
    if data.get('canvasNoName'):
        _add(findings, lang, 'high', '1.1.1', 'canvas_no_accessible_layer',
                examples=data['canvasNoName'],
                n=data.get('canvasNoNameTotal') or len(data['canvasNoName']))
    if data.get('chartsNoEquiv'):
        _add(findings, lang, 'low', '1.1.1', 'chart_no_data_equivalent',
                examples=data['chartsNoEquiv'],
                n=data.get('chartsNoEquivTotal') or len(data['chartsNoEquiv']))
    if data.get('ariaHidden'):
        _add(findings, lang, 'high', '4.1.2', 'aria_hidden_focusable',
                n=data.get('ariaHiddenTotal') or len(data['ariaHidden']), tag='control')
    html_document = not data.get('standaloneSvg')
    if html_document and not (data.get('lang') or '').strip():
        _add(findings, lang, 'medium', '3.1.1', 'lang_missing')
    if html_document and not (data.get('title') or '').strip():
        _add(findings, lang, 'medium', '2.4.2', 'title_missing')
    if data.get('iframes'):
        _add(findings, lang, 'medium', '4.1.2', 'iframe_title',
                examples=data['iframes'],
                n=data.get('iframesTotal') or len(data['iframes']))
    if data.get('audioReview'):
        _add(findings, lang, 'low', '1.2.1', 'audio_no_transcript',
             examples=data['audioReview'], n=data['audioReviewTotal'])
    if data.get('svgReview'):
        _add(findings, lang, 'low', '1.1.1', 'svg_purpose_review',
             examples=data['svgReview'], n=data['svgReviewTotal'])
    videos, subframes = data.get('videos', 0), data.get('videoSubs', 0)
    if videos and subframes < videos:
        _add(findings, lang, 'medium', '1.2.2', 'video_captions',
             examples=data.get('videoReview'), n=videos - subframes)
        findings[-1]['requires_media_review'] = True
    disabled, maximum = _zoom_restrictions(data.get('viewport'))
    if disabled:
        _add(findings, lang, 'high', '1.4.4', 'zoom_no')
    if maximum is not None:
        _add(findings, lang, 'high', '1.4.4', 'zoom_max', v=maximum)
    # meta refresh (2.2.1) con la regla del ESTÁTICO (a11yaudit.py): gana el
    # PRIMER meta que parsea (dígitos + ; , o fin: un «0: url» NO parsea) y
    # solo acusa con 0 < segundos <= 72000 — 0 es redirección inmediata (exenta)
    # y más de 20 h también. Antes no había topes, el 0 salía como hallazgo
    # bajo y el JS solo miraba el primer meta aunque no parseara.
    _refresh = data.get('refresh')
    _refresh = [_refresh] if isinstance(_refresh, str) else (_refresh or [])
    for _content in _refresh:
        delay = _refresh_delay(str(_content or ''))
        if delay is None:
            continue
        segs, _ = delay
        if 0 < segs <= 72000:
            _add(findings, lang, 'medium', '2.2.1', 'meta_refresh', v=segs)
        break
    if data.get('tabindex'):
        _add(findings, lang, 'medium', '2.4.3', 'tabindex_pos',
                examples=data['tabindex'],
                n=data.get('tabindexTotal') or len(data['tabindex']))
    if data.get('fieldTabExcluded') and (data.get('fieldTabWalk') or {}).get('complete'):
        _add(findings, lang, 'medium', '2.1.1', 'field_taborder_excluded',
                examples=data['fieldTabExcluded'][:5],
                n=len(data['fieldTabExcluded']),
                det=', '.join(data['fieldTabExcluded'][:3]))
    if data.get('dlBad'):
        _add(findings, lang, 'medium', '1.3.1', 'dl_structure',
                examples=data['dlBad'],
                n=data.get('dlBadTotal') or len(data['dlBad']))
    if html_document and not (data.get('main') or data.get('skip')):
        _add(findings, lang, 'low', '2.4.1', 'no_bypass')

    levels = [h['lvl'] for h in (data.get('headings') or []) if h['text']]
    h1s = sum(1 for h in data.get('headings') or [] if h['lvl'] == 1 and h['text'])
    empties = sum(1 for h in data.get('headings') or [] if not h['text'])
    raw_levels = [h['lvl'] for h in (data.get('headings') or [])]
    if levels:
        if h1s == 0:
            _add(findings, lang, 'low', '1.3.1', 'no_h1')
        elif h1s > 1:
            _add(findings, lang, 'low', '1.3.1', 'multi_h1', n=h1s)
        if h1s and raw_levels and raw_levels[0] != 1:
            # F03/F30: primera cabecera cruda sin h1. El hero con h1 oculto
            # no dispara: raw_levels[0] seguiría siendo 1.
            _add(findings, lang, 'low', '1.3.1', 'h1_not_first', n=raw_levels[0])
        prev, jumps = 0, []
        for n in levels:
            if prev and n > prev + 1:
                jumps.append(f'h{prev}→h{n}')
            prev = n
        if jumps:
            _add(findings, lang, 'low', '1.3.1', 'heading_skips',
                    skips=', '.join(jumps[:5]))
    elif html_document:
        _add(findings, lang, 'low', '1.3.1', 'no_headings')
    if empties:
        _add(findings, lang, 'low', '1.3.1', 'empty_heading', n=empties)
    tables, con_th = data.get('tables', 0), data.get('tableTh', 0)
    if tables and con_th < tables:
        _add(findings, lang, 'medium', '1.3.1', 'table_no_th', n=tables - con_th)
    if data.get('blank'):
        _add(findings, lang, 'low', '3.2.5', 'blank_no_warning', n=data['blank'])
    dups = {k: v for k, v in (data.get('ids') or {}).items() if v > 1}
    refs = set(data.get('idRefs') or [])
    controls = set(data.get('idControls') or [])
    harmful = {k: v for k, v in dups.items() if k in refs or k in controls}
    if harmful:
        _add(findings, lang, 'high', '4.1.2', 'dup_id_referenced',
             n=len(harmful),
             examples=[f'"{k}" ×{v}' for k, v in list(harmful.items())[:4]])
    plain = sorted(set(dups) - set(harmful))
    if plain:
        _add(findings, lang, 'low', '4.1.2', 'dup_ids',
             n=len(plain), examples=[f'"{k}" ×{dups[k]}' for k in plain[:4]])

    order = {'high': 0, 'medium': 1, 'low': 2}
    findings.sort(key=lambda h: order[h['severity']])
    summary = {s: sum(1 for h in findings if h['severity'] == s)
               for s in ('high', 'medium', 'low')}
    return {
        'url': url,
        'mode': 'rendered',
        # procedencia: motor, versión y MOTOR DE NAVEGACIÓN real (el que
        # lanzó el pool, no el pedido: auto puede caer más abajo en la
        # cadena). Una medición que no dice en qué corrió no se reproduce.
        'engine': 'achander',
        'engine_version': _ENGINE_VERSION,
        **({'browser': browser} if browser else {}),
        **({'browser_version': browser_version} if browser_version else {}),
        **({'state_probe_errors': data['stateProbeErrors']} if data.get('stateProbeErrors') else {}),
        **({'review_prompts': [
            dict(item, question=_t(lang, 'review_' + item['kind']))
            for item in data['reviewPrompts']],
            'review_prompt_count': data['reviewPromptTotal']}
           if data.get('reviewPrompts') else {}),
        'computed_names': data.get('named') or [],
        'computed_roles': data.get('roles') or [],
        **({'act_targets': data['actTargets']} if 'actTargets' in data else {}),
        **({'act_skipped': data['actSkipped']} if data.get('actSkipped') else {}),
        'color_scheme': color_scheme,
        'nested_iframes': data.get('nested_iframes', 0),
        'shadow_roots': data.get('shadow_roots', 0),
        # colores computados que ningún parser pudo convertir a sRGB (color
        # spaces exóticos): DECLARADOS, jamás omitidos en silencio
        **({'unparsed_colors': data['colorUnparsed']}
           if data.get('colorUnparsed') else {}),
        'score': compute_score(findings),
        'score_note': _t(lang, 'score_note_rendered'),
        'interactive_elements': data.get('elements', 0),
        'summary': summary,
        'findings': findings,
        # Cobertura del recolector: qué selectores se examinaron, cuántos
        # candidatos había y si el presupuesto cortó alguno. Sin esto, un tope
        # de candidatos podía ocultar hallazgos en silencio.
        'coverage': data.get('coverage') or [],
        **({'frame_coverage': data['frame_coverage']} if 'frame_coverage' in data else {}),
        **({'coverage_truncated': True} if data.get('coverageTruncated') else {}),
        # nivel AAA (1.4.6): informa, no penaliza — siempre una lista
        'aaa': aaa,
        'limits': _t(lang, 'limits'),
    }


_JS_FORM_FILL = r'''(pre) => {
  // Fill every validatable field with INVALID data, then submit. Returns what we touched.
  const FIELDS_JS = 'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]):not([type=image]), select, textarea';
  const invalidItems = {email: 'not-an-email', url: 'not-a-url', number: 'abc', tel: 'no-phone'};
  const touched_els = [];
  for (const f of document.querySelectorAll('form')) {
    const start = touched_els.length;
    for (const el of Array.from(f.elements)) {
      if (!el.matches(FIELDS_JS) || el.matches(':disabled') || el.readOnly) continue;
      const kindV = (el.type || el.tagName.toLowerCase()).toLowerCase();
      const needs = el.required || el.getAttribute('aria-required') === 'true'
        || el.hasAttribute('pattern') || el.hasAttribute('minlength') || el.hasAttribute('min');
      let val = '';
      if (invalidItems[kindV]) val = invalidItems[kindV];
      else if (kindV === 'checkbox' || kindV === 'radio') { continue; }
      else if (!needs) continue;
      else val = kindV === 'number' ? 'abc' : '';
      // Tel, min and pattern alone may accept the empty value.
      // Avoid changing a live field when the probe would be valid.
      if (kindV !== 'email' && kindV !== 'url') {
        if (el.getAttribute('aria-required') === 'true') val = '';
        else {
          const probe = el.cloneNode(el.tagName === 'SELECT');
          probe.value = val;
          if (!probe.willValidate || probe.validity.valid) continue;
        }
      }
      pre.touched.add(el);
      el.value = val;
      el.dispatchEvent(new Event('input', {bubbles: true}));
      el.dispatchEvent(new Event('change', {bubbles: true}));
      touched_els.push({form: f.id || f.action || f.getAttribute('class') || 'form',
                    campo: (el.name || el.id || kindV).toString().slice(0, 40)});
    }
    if (start === touched_els.length) continue;
    const btn = Array.from(f.elements).find(el => el.type === 'submit' && !el.matches(':disabled'));
    if (btn?.formNoValidate) pre.skipNative.add(f);
    if (btn) btn.click(); else if (f.requestSubmit) f.requestSubmit();
  }
  return touched_els;
}'''

_JS_FORM_PRE = r'''() => {
  // Retain identity in the page across edits, including fields sharing a name.
  const messages = el => {
    const refs = new Map();
    const invalid = (el.getAttribute('aria-invalid') || '').toLowerCase();
    for (const attr of ['aria-describedby', 'aria-errormessage']) {
      if (attr === 'aria-errormessage' && (!invalid || invalid === 'false')) continue;
      for (const id of (el.getAttribute(attr) || '').split(/\s+/).filter(Boolean)) {
        const node = el.getRootNode().getElementById(id);
        if (!node || !node.getClientRects().length || getComputedStyle(node).visibility === 'hidden') continue;
        const text = (node.innerText || '').trim();
        if (text) refs.set(attr + ':' + id, text);
      }
    }
    return refs;
  };
  const pre = {alerts: new WeakMap(), fields: new WeakMap(), touched: new Set(),
               skipNative: new Set(), messages};
  for (const a of document.querySelectorAll('[role=alert], [aria-live]')) {
    pre.alerts.set(a, (a.innerText || '').trim());
  }
  for (const el of document.querySelectorAll('input, select, textarea')) {
    const nearby = el.closest('div, p, li, td, fieldset');
    pre.fields.set(el, {owner: el.form, refs: messages(el), ctx: nearby ? (nearby.innerText || '').trim().slice(0, 400) : ''});
  }
  return pre;
}'''

_JS_FORM_BLUR = r'''(pre) => {
  const errorText = /(error|invalid|required|obligatorio|requerido|inv[áa]lido|incorrecto|falta|requerid)/i;
  const evid = el => [...pre.messages(el)].filter(([key, text]) =>
    key.startsWith('aria-errormessage:') || errorText.test(text)).map(([, text]) => text).join(' ');
  const cand = [...pre.touched].filter(el => el.isConnected && !el.disabled && evid(el)).slice(0, 6);
  return (async () => {
    const lost = [];
    for (const el of cand) {
      const before = evid(el);
      try { el.focus(); } catch (e) { continue; }
      await new Promise(r => setTimeout(r, 120));
      try { el.blur(); } catch (e) { continue; }
      await new Promise(r => setTimeout(r, 250));
      if (before && !evid(el)) lost.push(el.name || el.id || el.type);
    }
    return lost;
  })();
}'''

_JS_FORM_STATE = r'''(pre) => {
  // After submit: how were errors identified and announced?
  // Identificación = lo NUEVO tras el envío (aria-invalid, text_ cambiado en
  // un nodo referido, semántica de alerta) — la ayuda previa NO cuenta.
  const RX_ERR = /(error|invalid|required|obligatorio|requerido|inv[áa]lido|incorrecto|falta|requerid)/i;
  const RX_SUG = /(format|example|ejemplo|usa |use |dd\/mm|mm\/dd|pattern|como |like |must be|debe)/i;
  const out = { forms: [], samples: [], alerts: 0, missing: 0, formCount: document.forms.length };
  const alerts = new Set();
  for (const a of document.querySelectorAll('[role=alert], [aria-live]')) {
    const t = (a.innerText || '').trim();
    if (t && RX_ERR.test(t) && pre.alerts.get(a) !== t && a.getClientRects().length
        && getComputedStyle(a).visibility !== 'hidden') {
      alerts.add(a.closest('form'));
      out.alerts++;
    }
  }
  const touchedForms = new Set([...pre.touched].map(el => el.form).filter(Boolean));
  for (const f of touchedForms) {
    const info = { form: f.id || f.action || 'form', fields: 0, identified: 0,
                   suggested: 0, native: 0, alert: alerts.has(f) ||
                     (touchedForms.size === 1 && alerts.has(null)) };
    for (const el of Array.from(f.elements)) {
      if (!pre.touched.has(el) || !el.isConnected || !pre.fields.has(el)) continue;
      const shot_before = pre.fields.get(el);
      if (shot_before.owner !== f) continue;
      info.fields++;
      const sources = new Set();
      let suggested = false;
      for (const [key, text_] of pre.messages(el)) {
        if (shot_before.refs.get(key) === text_) continue;
        sources.add(key.split(':', 1)[0]);
        if (RX_SUG.test(text_)) suggested = true;
      }
      const nearby = el.closest('div, p, li, td, fieldset');
      const ctxNow = nearby ? (nearby.innerText || '').trim().slice(0, 400) : '';
      // A shared wrapper cannot associate a message with a particular field.
      const isolated = nearby && nearby.querySelectorAll('input:not([type=hidden]), textarea, select').length === 1;
      if (isolated && RX_ERR.test(ctxNow) && !RX_ERR.test(shot_before.ctx || '')) {
        sources.add('context');
        const newPart = ctxNow.replace((shot_before.ctx || ''), '');
        if (RX_SUG.test(newPart)) suggested = true;
      }
      // native validation only identifies errors when the form lets it fire
      // (a novalidate form never shows the browser message — the API lying ≠ UX)
      if (!f.noValidate && !pre.skipNative.has(f) && el.willValidate && el.validity?.valid === false && el.validationMessage) {
        sources.add('native'); info.native++;
      }
      if (sources.size) info.identified++;
      if (suggested) info.suggested++;
      if (out.samples.length < 20) out.samples.push({
        formIndex: out.forms.length, fieldIndex: info.fields - 1, sources: [...sources], suggested
      });
    }
    out.forms.push(info);
  }
  out.missing = pre.touched.size - out.forms.reduce((n, form) => n + form.fields, 0);
  return out;
}'''

# 18-nov: label→foco. Click en un <label> asociado debe enfocar su campo:
# es comportamiento nativo del spec, así que si falla solo puede ser JS
# saboteándolo (preventDefault de date-pickers y amigos). DATO, no hallazgo:
# hasta calibrar la prevalencia real, la honesty manda (filter, not verdict).
_JS_LABEL_FOCUS = r'''() => {
  const out = {checked: 0, failures: []};
  for (const lb of document.querySelectorAll('label')) {
    if (out.checked >= 8) break;
    const ctl = lb.control
      || (lb.getAttribute('for') ? document.getElementById(lb.getAttribute('for')) : null);
    if (!ctl) continue;
    const tag = ctl.tagName.toLowerCase();
    const type = (ctl.getAttribute('type') || '').toLowerCase();
    if (tag === 'button' || tag === 'a'
        || (tag === 'input' && ['submit', 'button', 'reset', 'image'].includes(type)))
      continue;                       // click podría ENVIAR: fuera del alcance
    if (ctl.disabled) continue;
    if (!ctl.getClientRects().length || getComputedStyle(ctl).visibility === 'hidden'
        || ctl.closest('[inert]') || ctl.matches(':disabled')) continue;
    out.checked++;
    const sel = 'label' + (lb.htmlFor ? '[for="' + lb.htmlFor + '"]' : ':nth-of-type(1)');
    lb.click();
    const ae = document.activeElement;
    if (!(ae === ctl || (ae && ctl.contains(ae))))
      out.failures.push(sel + ' → ' + tag + (type ? '[type=' + type + ']' : ''));
    try { ctl.blur(); } catch (e) {}
  }
  return out;
}'''

def audit_forms(url, timeout=45, lang='en', auth_state=None, browser='auto'):
    """3.3.1 Error Identification / 3.3.3 Error Suggestion — the guided flow:
    fill every validatable field with INVALID data, really submit, then judge
    how errors are identified and announced in the post-submit DOM."""
    nav = _get_browser(preferred=browser)
    browser_kind = nav.kind if isinstance(nav, _NoPoolBrowser) else _POOL['type']
    page, close_page = _pooled_page(nav, auth_state)
    try:
        try:
            _load_page(page, url, timeout * 1000)
            page.wait_for_timeout(400)
        except Exception as e:  # noqa: BLE001
            return _load_error(e, lang, _t(lang, 'fetch_error'))
        url_before = page.url
        gaps = []
        try:
            label_focus = page.evaluate(_JS_LABEL_FOCUS)
        except Exception:  # noqa: BLE001 — página hostil: sin dato, sin excusa
            gaps.append('label_focus')
            label_focus = {'checked': 0, 'failures': []}
        try:
            pre = page.evaluate_handle(_JS_FORM_PRE)
            touched = page.evaluate(_JS_FORM_FILL, pre)
            page.wait_for_timeout(900)
            navigated = page.url.split('#')[0] != url_before.split('#')[0]
            state = None if navigated else page.evaluate(_JS_FORM_STATE, pre)
        except Exception as exc:
            # Even a same-URL reload can destroy the original document.
            return _load_error(exc, lang, _t(lang, 'fetch_error'))
        # 3.3.1: ¿el error PERSISTE al salir del campo? (el bug clásico de
        # plugins de formularios: el aviso vivía solo mientras el foco
        # estaba en el campo). Solo campos con TEXTO de error vía
        # aria-describedby: que el texto DESAPAREZCA tras el blur es medible;
        # aria-invalid solo no basta para afirmar pérdida
        error_vanished = []
        if state is not None and any(f['identified'] for f in state['forms']):
            try:
                error_vanished = page.evaluate(_JS_FORM_BLUR, pre) or []
            except Exception:  # noqa: BLE001 — página viva que reacciona mal: sin dato
                gaps.append('blur')
    finally:
        close_page()

    findings = []

    def add(sev, code, key, **fmt):
        findings.append({'severity': sev, 'criterion': CRIT.get(lang, CRIT['en']).get(code, code),
                          'signal': key, 'issue': _t(lang, key, n=fmt.get('n')).format(**fmt),
                          'remediation': _t(lang, key + '_rem').format(**fmt)})

    if navigated:
        add('low', '3.3.1', 'form_navigated', example='submit')
    elif touched and state is not None:
        unidentified = [f['form'] for f in state['forms']
                           if f['fields'] and f['identified'] == 0 and f['native'] == 0
                           and not f['alert']]
        if unidentified:
            add('high', '3.3.1', 'form_error_missing', n=len(unidentified))
        # A summary or one identified field does not prove that each
        # invalid field is described. Surface gaps without grading them.
        for form in state['forms']:
            if form['fields'] > form['identified'] and (form['alert'] or form['identified']):
                form['fields_for_review'] = form['fields'] - form['identified']
        if any(f.get('fields_for_review') for f in state['forms']):
            gaps.append('field_error_association')
        error_fields = sum(f['identified'] for f in state['forms'])
        suggested_fields = sum(f['suggested'] for f in state['forms'])
        if error_fields > 0 and suggested_fields == 0:
            add('low', '3.3.3', 'form_error_no_suggestion', n=error_fields)
        if error_vanished:
            add('medium', '3.3.1', 'error_not_persistent',
                n=len(error_vanished), example=', '.join(error_vanished[:3]))
    elif not touched and state is not None and state['formCount']:
        # alcance declarado (revisión externa, 3ª pasada): un formulario sin
        # NINGÚN campo rellenable con dato inválido (solo casillas/radios)
        # devolvía 100 sin haber probado nada — esto es una reseña de alcance,
        # no una aprobación
        add('low', '3.3.1', 'form_untestable', n=state['formCount'])

    if navigated:
        gaps.append('navigation')
    elif state['missing']:
        gaps.append('unmatched_fields')
    from .a11yaudit import compute_score
    return {
        'url': url, 'mode': 'forms',
        'engine': 'achander',
        'engine_version': _ENGINE_VERSION,
        'browser': browser_kind,
        'invalid_fields': len(touched),
        'form_evidence': state,
        'measurement_gaps': gaps,
        'measurement_status': ('incomplete' if gaps
                               else 'measured' if touched else 'untested'),
        **({'coverage_truncated': True} if gaps or not touched else {}),
        'label_focus': label_focus,
        'detail': touched[:10],
        'score': compute_score(findings),
        'summary': {s_: sum(1 for h in findings if h['severity'] == s_)
                    for s_ in ('high', 'medium', 'low')},
        'findings': findings,
        'limits': _t(lang, 'limits') + ' ' + _t(lang, 'label_focus_note'),
    }


# Joya 3 (oro-extra 3): transcript ESTRUCTURADO. La lista plana de anuncios
# no separa ejes: navegación estructural y lectura lineal. Los pasos con tipo
# (Text/Element/Start/End, profundidad) declaran apertura y cierre de
# contenedores, y las listas de navegación dicen qué encontraría un lector
# por encabezados, landmarks, enlaces, campos y tablas, en orden de lectura.
_SR_LINE = _re.compile(r'^( *)- (\S+)(?: "((?:[^"\\]|\\.)*)")?(?: \[([^\]]*)\])?$')
_SR_TEXT = _re.compile(r'^( *)- text: (.+?)\s*$')
_SR_LANDMARKS = frozenset((
    'banner', 'complementary', 'contentinfo', 'main', 'nav', 'region',
    'form', 'search'))
_SR_FIELDS = frozenset((
    'textbox', 'checkbox', 'radio', 'combobox', 'listbox', 'spinbutton',
    'slider', 'switch'))

def sr_steps(tree):
    """Pasos estructurados + listas de navegación a partir de un
    aria_snapshot: [(tipo, rol, nombre/estado, profundidad)] → dict con
    steps (Text/Element/Start/End) y nav (headings/landmarks/links/
    fields/tables, orden de lectura). Puro: sin navegador, testeable."""
    nodes = []
    for line in (tree or '').split('\n'):
        m = _SR_TEXT.match(line)
        if m:
            nodes.append({'depth': len(m.group(1)) // 2, 'role': 'text',
                          'name': m.group(2).strip(), 'states': ''})
            continue
        m = _SR_LINE.match(line)
        if m and m.group(2):
            nodes.append({'depth': len(m.group(1)) // 2, 'role': m.group(2),
                          'name': (m.group(3) or '').strip(),
                          'states': (m.group(4) or '').strip()})
    steps = []
    for i, n in enumerate(nodes):
        nxt = nodes[i + 1]['depth'] if i + 1 < len(nodes) else 0
        if n['role'] == 'text':
            steps.append({'type': 'Text', 'text': n['name'], 'depth': n['depth']})
            continue
        base = {'role': n['role'], 'name': n['name'], 'depth': n['depth']}
        if n['states']:
            base['states'] = n['states']
        if nxt > n['depth']:
            # contenedor: cierra cuando la lectura vuelve a su nivel
            j = i + 1
            while j < len(nodes) and nodes[j]['depth'] > n['depth']:
                j += 1
            steps.append({'type': 'Start', **base, '_close_after': j - 1})
        else:
            steps.append({'type': 'Element', **base})
    # End en el orden natural de cierre: un contenedor cierra cuando la
    # lectura pasa su último descendiente (el interior siempre antes)
    out, stack = [], []
    for k, s in enumerate(steps):
        while stack and stack[-1][1] < k:
            _d, _ka, _r = stack.pop()
            out.append({'type': 'End', 'role': _r, 'depth': _d})
        if s['type'] == 'Start':
            stack.append((s['depth'], s.pop('_close_after'), s['role']))
        out.append(s)
    while stack:
        _d, _ka, _r = stack.pop()
        out.append({'type': 'End', 'role': _r, 'depth': _d})
    nav = {'headings': [], 'landmarks': [], 'links': [], 'fields': [], 'tables': []}
    for s in out:
        if s['type'] not in ('Element', 'Start') or not s.get('role'):
            continue
        r = s['role']
        if r == 'heading':
            lvl = next((x.split('=', 1)[1] for x in (s.get('states') or '').split()
                        if x.startswith('level=')), '')
            nav['headings'].append({'name': s.get('name', ''), 'level': lvl})
        elif r in _SR_LANDMARKS:
            nav['landmarks'].append({'role': r, 'name': s.get('name', '')})
        elif r == 'link':
            nav['links'].append(s.get('name', ''))
        elif r in _SR_FIELDS:
            nav['fields'].append({'role': r, 'name': s.get('name', '')})
        elif r in ('table', 'grid'):
            nav['tables'].append({'role': r, 'name': s.get('name', '')})
    return {'steps': out, 'nav': {k: v[:50] for k, v in nav.items()}}

def sr_transcript(url, timeout=45, lang='en', auth_state=None, browser='auto'):
    """Screen reader transcript: what a blind user HEARS on this page.

    Walks the accessibility tree linearly (the order a screen reader reads)
    and outputs the announcement text with roles, names and states — the
    linearized reading experience. This is what `a11y_snapshot` captures as
    structure; this function returns it as prose an agent can READ and
    understand from a blind user's perspective.
    """
    # J4 (ronda 4): el driver de playwright NUNCA se paraba — una fuga de
    # proceso por llamada en un servidor MCP de larga vida. Hoy el POOL posee
    # el driver (browser y playwright mueren juntos en _close_pool, atexit
    # incluido): esta función solo pide prestado y devuelve la página.
    nav = _get_browser(preferred=browser)
    browser_kind = nav.kind if isinstance(nav, _NoPoolBrowser) else _POOL['type']
    page, close_page = _pooled_page(nav, auth_state)
    try:
        try:
            _load_page(page, url, timeout * 1000)
            page.wait_for_timeout(400)
        except Exception as e:
            return _load_error(e, lang, '{e!s:.100}')

        try:
            tree = page.locator('body').aria_snapshot()
        except Exception:
            tree = None
    finally:
        close_page()

    if not tree:
        return {'url': url, 'mode': 'sr-transcript',
        'engine': 'achander',
            'engine_version': _ENGINE_VERSION,
            'browser': browser_kind,
                'error': 'accessibility tree not available (Playwright >= 1.49 required)'}

    # parse the YAML-like snapshot into linearized announcements
    announcements = []
    for line in tree.split('\n'):
        stripped = line.strip()
        if not stripped.startswith('- '):
            continue
        # quitar el guion inicial; el resto es el anuncio
        announcement = stripped[2:].rstrip(':')
        if announcement:
            announcements.append(announcement)

    structured = sr_steps(tree)
    return {
        'url': url,
        'mode': 'sr-transcript',
        'engine': 'achander',
        'engine_version': _ENGINE_VERSION,
        'browser': browser_kind,
        'announcements': announcements[:200],  # cap
        'total': len(announcements),
        'steps': structured['steps'][:400],
        'nav': structured['nav'],
        'arbol_raw': tree[:5000] if len(tree) > 5000 else tree,
        'note': ('Structured reading steps (Text/Element/Start/End with depth) '
                 'plus the structural-navigation lists (headings, landmarks, '
                 'links, fields, tables). Linearized announcements kept as the '
                 'plain reading order. Compare two transcripts with '
                 'a11ydiff.transcript_diff.'),
    }
# (6a pasada) identidad de los tooltips visibles AHORA: una sola
# definicion para antes/durante/despues, en vez de tres literales
_TOOLTIPS_VISIBLE_JS = (
    "() => [...document.querySelectorAll("
    "'[role=tooltip], [class*=tooltip], [class*=popover]')]"
    ".filter(el => {"
    "  if (el.checkVisibility) "
    "    return el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true});"
    "  const s = getComputedStyle(el);"
    "  const box = el.getBoundingClientRect();"
    "  return el.offsetParent !== null && s.visibility !== 'hidden'"
    "         && parseFloat(s.opacity || '1') > 0.01 && box.width > 0;"
    "})"
    ".map(el => el.tagName + '#' + (el.id || '') + '.' + (el.className.toString().slice(0, 30)))")

_JS_HOVER_TEST = r'''() => {
  // find elements that show tooltips/overlays on hover. (6a pasada) cada
  // candidato se SELLA con data-a11yhover=<i>: el hover va a ESTE nodo --
  // el selector tag/id antiguo probaba el PRIMER nodo homonimo dos veces
  // y se perdia el tooltip persistente del segundo
  const candidates = [];
  let n = 0;
  for (const el of document.querySelectorAll('[title], [data-tooltip], [aria-describedby]')) {
    if (candidates.length >= 10) break;
    const r = el.getBoundingClientRect();
    if (r.width > 10 && r.height > 10 && r.top >= 0 && r.top < innerHeight) {
      el.setAttribute('data-a11yhover', String(n));
      candidates.push({
        tag: el.tagName.toLowerCase(),
        id: el.id || '',
        idx: n,
        desc: el.getAttribute('aria-describedby') || el.getAttribute('title') || '',
        rect: {x: r.x, y: r.y, w: r.width, h: r.height}
      });
      n++;
    }
  }
  return candidates;
}'''

def audit_hover(url, timeout=45, lang='en', auth_state=None, browser='auto'):
    """1.4.13 Content on Hover or Focus: do tooltips dismiss on Escape?"""
    nav = _get_browser(preferred=browser)
    browser_kind = nav.kind if isinstance(nav, _NoPoolBrowser) else _POOL['type']
    page, close_page = _pooled_page(nav, auth_state)
    try:
        try:
            _load_page(page, url, timeout * 1000)
            page.wait_for_timeout(400)
        except Exception as e:
            return _load_error(e, lang, '{e!s:.100}')
        # tooltips visibles ANTES de tocar nada: los preexistentes (ajenos)
        # jamas se atribuyen a un control por el mero hecho de hoverear
        _preexisting_tips = page.evaluate(_TOOLTIPS_VISIBLE_JS)

        candidates = page.evaluate(_JS_HOVER_TEST)
        no_dismissibles = []
        try:
            for c in candidates[:8]:
                try:
                    # (6a pasada) hover sobre ESTE nodo por su sello; y solo
                    # cuentan los tooltips que APARECEN al activarlo -- un
                    # tooltip ajeno ya visible no se atribuye al control
                    page.hover(f'[data-a11yhover="{c["idx"]}"]', timeout=2000)
                    page.wait_for_timeout(400)
                    _during = page.evaluate(_TOOLTIPS_VISIBLE_JS)
                    _new_tips = [t for t in _during if t not in _preexisting_tips]
                    if not _new_tips:
                        continue  # este control no mostro nada nuevo: no aplica
                    page.keyboard.press('Escape')
                    page.wait_for_timeout(300)
                    _after_esc = page.evaluate(_TOOLTIPS_VISIBLE_JS)
                    if set(_new_tips) <= set(_after_esc):
                        # los mismos (o mas) siguen visibles: no se cerro
                        no_dismissibles.append(f'{c["tag"]}#{c["id"] or "no-id"}')
                except Exception:
                    continue
        finally:
            # limpiar los sellos: la pagina queda como estaba
            page.evaluate(
                "() => document.querySelectorAll('[data-a11yhover]')"
                ".forEach(el => el.removeAttribute('data-a11yhover'))")
    finally:
        close_page()

    findings = []
    if no_dismissibles:
        from .a11yaudit import compute_score
        findings.append({
            'severity': 'low', 'criterion': CRIT.get(lang, CRIT['en']).get('1.4.13', '1.4.13'),
            'signal': 'hover_not_dismissible',
            'issue': _t(lang, 'hover_not_dismissible').format(n=len(no_dismissibles)),
            'remediation': _t(lang, 'hover_not_dismissible_rem'),
            'examples': no_dismissibles[:4]})
        return {'url': url, 'mode': 'hover', 'score': compute_score(findings),
        'engine': 'achander',
        'engine_version': _ENGINE_VERSION,
        'browser': browser_kind,
                'summary': {'high': 0, 'medium': 0, 'low': len(findings)},
                'findings': findings}
    return {'url': url, 'mode': 'hover', 'score': 100,
        'engine': 'achander',
           'engine_version': _ENGINE_VERSION,
           'browser': browser_kind,
            'summary': {'high': 0, 'medium': 0, 'low': 0}, 'findings': []}


_JS_SPACING = r'''() => {
  // WCAG 1.4.12 (5a pasada): ANTES y DESPUES de inyectar los overrides, y
  // el recorte del CONTENEDOR (propio o de cualquier ancestro con overflow
  // hidden O clip) -- antes: una sola medicion acusaba parrafos ya recortados
  // de antes y no veia los que empezaban a recortarse con el espaciado.
  const SEL = 'p, li, h1, h2, h3, h4, h5, h6, a, span, label';
  const clippedBy = el => {
    let n = el;
    while (n && n !== document.body) {
      const s = getComputedStyle(n);
      const modes = [s.overflow, s.overflowY, s.overflowX];
      if (modes.includes('hidden') || modes.includes('clip')) {
        const rb = n.getBoundingClientRect(), re = el.getBoundingClientRect();
        if (n === el) {
          // (7a pasada) el elemento recortado por SU PROPIA caja (clip no
          // crea contenedor de scroll: scrollHeight no sirve): un Range
          // mide el TEXTO real — comparar la caja consigo misma daba falso
          const rg = document.createRange();
          rg.selectNodeContents(el);
          const rt = rg.getBoundingClientRect();
          return rt.bottom > rb.bottom + 3 || rt.right > rb.right + 3;
        }
        if (re.bottom > rb.bottom + 3 || re.right > rb.right + 3) return true;
        return false;   // ancestro recortante y el elemento dentro: no clip
      }
      n = n.parentElement;
    }
    return false;
  };
  const snap = {};
  document.querySelectorAll(SEL).forEach((el, i) => {
    if (!el.offsetParent) return;
    snap[i] = clippedBy(el);
  });
  const css = document.createElement('style');
  css.id = 'a11y-spacing-1412';
  css.textContent = '*{line-height:1.5!important;letter-spacing:0.12em!important;'
    + 'word-spacing:0.16em!important} p{margin-bottom:2em!important}';
  // Scripts can remove head before the scan. Always restore the page.
  const clip = [];
  (document.head || document.documentElement).appendChild(css);
  try {
    document.querySelectorAll(SEL).forEach((el, i) => {
      if (clip.length >= 15) return;
      if (!el.offsetParent) return;
      if (!snap[i] && clippedBy(el))
        clip.push(el.tagName.toLowerCase() + (el.id ? '#' + el.id : ''));
    });
  } finally {
    css.remove();
  }
  return clip;
}'''

_JS_HOVER = r'''(i) => {
  const el = document.querySelector('[data-a11yidx="' + i + '"]');
  if (!el) return null;
  const parseCol = c => { const m = /rgba?\(([^)]+)\)/.exec(c || '');
    if(!m){const m3=/color\(\s*srgb\s+([^)]+)\)/.exec(c||'');if(m3){const ps=m3[1].split('/');const rgb=ps[0].trim().split(/\s+/);const cv=v=>v.endsWith('%')?parseFloat(v)*2.55:parseFloat(v)*255;const al=ps.length>1?(ps[1].trim().endsWith('%')?parseFloat(ps[1])/100:parseFloat(ps[1])):1;if(rgb.length>=3&&isFinite(cv(rgb[0]))&&isFinite(cv(rgb[1]))&&isFinite(cv(rgb[2]))&&isFinite(al))return{r:Math.round(cv(rgb[0])),g:Math.round(cv(rgb[1])),b:Math.round(cv(rgb[2])),a:al};}return null;}
    if (!m) return null;
    const p = m[1].split(',').map(x => parseFloat(x));
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  const over = (fg, bg) => ({ r: Math.round(fg.r * fg.a + bg.r * (1 - fg.a)),
    g: Math.round(fg.g * fg.a + bg.g * (1 - fg.a)),
    b: Math.round(fg.b * fg.a + bg.b * (1 - fg.a)), a: 1 });
  const bgOf = el => { const stack = []; let n = el;
    while (n) {
      const style = getComputedStyle(n);
      if (style.backgroundImage && style.backgroundImage !== 'none') return {image: true};
      const c = parseCol(style.backgroundColor);
      if (c && c.a > 0) { stack.push(c); if (c.a >= 1) break; }
      if (n === document.documentElement) break;
      n = n.assignedSlot || n.parentElement || n.getRootNode().host; }
    let color = { r: 255, g: 255, b: 255, a: 1 };
    for (const c of stack.reverse()) color = over(c, color);
    return color; };
  const lum = c => { const f = v => { v /= 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const s = getComputedStyle(el);
  const fg = parseCol(s.color);
  if (!fg) return null;
  const bg = bgOf(el);
  if (bg.image) return null;
  const x = lum(fg), y = lum(bg);
  const l1 = Math.max(x, y), l2 = Math.min(x, y);
  return { fg: `rgb(${fg.r},${fg.g},${fg.b})`, bg: `rgb(${bg.r},${bg.g},${bg.b})`,
           ratio: Math.round(((l1 + 0.05) / (l2 + 0.05)) * 100) / 100 };
}'''

# ------------------------------------------------------------------ ACT -----
# akn7bn (2.1.1): un <iframe tabindex="-1"> cuyo documento contiene elementos
# visibles en el orden de foco secuencial deja esos controles fuera del alcance
# del teclado — el orden de cada documento se suma al de la página SOLO si el
# iframe está en el orden del padre. Aplicabilidad: el iframe no es inert (ni
# por atributo propio/heredado ni bloqueado por un diálogo modal) y su
# contenido se ve (marco renderizado y con más de 1 px: un marco de 1 px no
# muestra nada). El documento del marco se lee desde el propio marco
# (Playwright entra en cualquier marco, mismo origen o no); el iframe, desde su
# documento dueño. Los helpers se empalman desde _JS_SEQ_HELPERS
_JS_FRAME_OWNER = r'''(f) => {
  /*__SEQHELPERS__*/
  const modal = openModal();
  const box = visibleBox(f);
  const src = f.hasAttribute('srcdoc') ? 'srcdoc' : 'src=' + (f.getAttribute('src') || '').slice(0, 60);
  return { ti: f.tabIndex, inert: inInert(f) || !!(modal && !modal.contains(f)),
           shown: !!(box && box.w >= 2 && box.h >= 2 && reachable(f)),
           selector: where(f), label: where(f) + ' [' + src + ']' };
}'''

_JS_FRAME_SEQ = r'''() => {
  /*__SEQHELPERS__*/
  const de = document.documentElement;
  const vw = de ? de.clientWidth : 0, vh = de ? de.clientHeight : 0;
  // un marco de 1 px (píxel de seguimiento) no muestra contenido
  if (vw < 2 || vh < 2) return { n: 0, examples: [] };
  const modal = openModal();
  const roots = [document];
  const collect = (base, prof) => {
    if (prof > 4 || roots.length >= 20) return;
    for (const el of base.querySelectorAll('*'))
      if (el.shadowRoot) { roots.push(el.shadowRoot); collect(el.shadowRoot, prof + 1); }
  };
  try { collect(document, 0); } catch (e) { /* sin raíces */ }
  let n = 0;
  const examples = [];
  for (const root of roots)
    for (const el of root.querySelectorAll(SEQ_SEL)) {
      if (!inSeqFocus(el, modal) || !reachable(el)) continue;
      n++;
      if (examples.length < 3) examples.push(where(el));
    }
  return { n, examples };
}'''
_JS_FRAME_OWNER = _JS_FRAME_OWNER.replace('/*__SEQHELPERS__*/', _JS_SEQ_HELPERS.strip('\n'))
_JS_FRAME_SEQ = _JS_FRAME_SEQ.replace('/*__SEQHELPERS__*/', _JS_SEQ_HELPERS.strip('\n'))


def _iframes_excluded_from_tab(page, data):
    """akn7bn: iframes con tabindex negativo cuyo documento trae controles
    visibles en su orden de foco (el teclado nunca llega a ellos)."""
    excluded = []
    owner_paths = []
    data.setdefault('actTargets', {})['akn7bn'] = 0
    try:
        frames = page.frames[1:21]
    except Exception:  # noqa: BLE001 — sin lista de marcos: nada que afirmar
        return
    for frame in frames:
        try:
            owner = frame.frame_element().evaluate(_JS_FRAME_OWNER)
            if not owner or owner.get('inert') or not owner.get('shown'):
                continue
            inner = frame.evaluate(_JS_FRAME_SEQ)
            if inner and inner.get('n'):
                data['actTargets']['akn7bn'] += 1
                if owner.get('ti', 0) >= 0:
                    continue
                label = owner.get('label') or 'iframe'
                if inner.get('examples'):
                    label += ' → ' + ', '.join(inner['examples'][:2])
                excluded.append(label)
                owner_paths.append(owner.get('selector') if frame.parent_frame == page.main_frame else None)
        except Exception:  # noqa: BLE001 — marco desmontado o no legible: se salta
            continue
    if excluded:
        data['iframeTabExcluded'] = excluded[:10]
        if all(owner_paths[:10]):
            data['iframeOwnerPaths'] = owner_paths[:10]


# 59br37 (1.4.4): texto que al 200 % (viewport de 640×512 = 1280×1024 ampliado)
# queda CORTADO por una caja con overflow hidden o clip. Aplicabilidad de la
# regla: nodo de texto visible, con elemento HTML como padre en el flat tree,
# con un ancestro overflow-x/y hidden|clip y sin ancestro aria-hidden="true".
# Un texto está cortado cuando una de sus líneas queda a caballo del borde de
# recorte de un ancestro hidden/clip (≥2 px visibles y algo perdido que un
# ancestro desplazable —auto/scroll— NO ocultaría): lo que recorta una caja
# desplazable se alcanza desplazando («visible» según ACT), y lo que queda
# entero fuera (una diapositiva fuera de vista, un panel colapsado) es contenido
# oculto, no texto truncado — por eso solo se acusa el corte PARCIAL, más
# estricto que la regla. Excepciones de la regla: horizontal, la caja que
# corta tiene white-space nowrap y text-overflow distinto de clip (elipsis);
# vertical, el corte cae ENTRE líneas — la caja del glifo es la caja inline
# del texto cuando line-height es menor que la caja de la fuente (height:16px;
# line-height:16px corta 1px de las colas de los descendentes: corte limpio de
# una línea, que la regla exime; con line-height normal una caja de 10px
# corta una línea de 18px por la mitad). Un overflow recorta salvo a los
# descendientes position:absolute/fixed cuyo containing block queda por ENCIMA
# de él (CSS 2.1 §11.1.1: la insignia absoluta de una tarjeta no la corta un
# wrapper con overflow:hidden). El overflow de html/body (el viewport) no
# cuenta como caja de recorte: congela páginas con un modal abierto y corta
# desbordes horizontales, y acusarlo sería ruido. Devuelve {e, x, y} por texto.
_JS_TEXT_CLIP = r'''() => {
  const HTML_NS = 'http://www.w3.org/1999/xhtml';
  // boxes where overflow does not apply (a row or a column grows with its cells)
  const NO_CLIP = new Set(['contents', 'inline', 'table-row', 'table-row-group', 'table-header-group',
                           'table-footer-group', 'table-column', 'table-column-group', 'ruby', 'ruby-text',
                           'ruby-base', 'ruby-base-container', 'ruby-text-container']);
  const out = [];
  const hostOf = n => (n && n.getRootNode && n.getRootNode().host) || null;
  const chain = function* (el) {
    for (let n = el; n && n.nodeType === 1; n = n.parentElement || hostOf(n)) yield n;
  };
  const alphaOf = c => { const m = /rgba?\(([^)]+)\)/.exec(String(c || ''));
    if (!m) return 1; const p = m[1].split(','); return p.length > 3 ? parseFloat(p[3]) : 1; };
  const where = el => {
    if (el.id) return '#' + el.id;
    let p = el.tagName.toLowerCase(), n = el, depth = 0;
    while (n.parentElement && depth < 3) {
      n = n.parentElement;
      p = n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + ' > ' + p;
      depth++;
    }
    return p;
  };
  const styles = new Map();
  const styleOf = el => { let s = styles.get(el); if (!s) { s = getComputedStyle(el); styles.set(el, s); } return s; };
  // rendered, and its text has ink (size, colour)
  const painted = el => {
    let inSummary = false;
    for (let n = el; n && n.nodeType === 1; n = n.parentElement || hostOf(n)) {
      const s = styleOf(n);
      if (s.display === 'none' || parseFloat(s.opacity || '1') <= 0.05) return false;
      if (n.tagName === 'DETAILS') { if (!n.open && !inSummary) return false; inSummary = false; }
      else if (n.tagName === 'SUMMARY') inSummary = true;
      if (s.contentVisibility === 'hidden') return false;
    }
    const s = styleOf(el);
    if (s.visibility === 'hidden' || s.visibility === 'collapse') return false;
    if (!(parseFloat(s.fontSize) > 0)) return false;
    if (alphaOf(s.color) <= 0.02 || alphaOf(s.webkitTextFillColor) <= 0.02) return false;
    const ti = parseFloat(s.textIndent) || 0;
    return !(ti < -100 && /hidden|clip/.test(s.overflow + s.overflowX + s.overflowY));
  };
  // CSS 2.1 §11.1.1: overflow ignores position:absolute/fixed descendants whose
  // containing block is the viewport or lies above the clipping element
  const transforms = s => s.transform !== 'none' || s.perspective !== 'none'
                         || (s.filter && s.filter !== 'none') || /paint|strict/.test(s.contain)
                         || /transform/.test(s.willChange);
  const within = (el, anc) => { for (let n = el; n; n = n.parentElement || hostOf(n)) if (n === anc) return true; return false; };
  const clippedBy = (clipper, el) => {
    let n = el;
    while (n && n !== clipper) {
      const s = styleOf(n);
      if (s.position === 'absolute' || s.position === 'fixed') {
        let cb = null;
        for (let a = n.parentElement || hostOf(n); a; a = a.parentElement || hostOf(a)) {
          const t = styleOf(a);
          if (s.position === 'fixed' ? transforms(t) : (transforms(t) || t.position !== 'static')) { cb = a; break; }
        }
        if (!cb) return false;                                   // the viewport contains it
        if (cb !== clipper && within(clipper, cb)) return false; // containing block above the clipper
        n = cb;
        continue;
      }
      n = n.parentElement || hostOf(n);
    }
    return true;
  };
  // clipping ancestors of an element, nearest first: padding box (borders
  // removed, plus overflow-clip-margin when clip)
  const clipCache = new Map();
  const clippersOf = el => {
    let list = clipCache.get(el);
    if (list) return list;
    list = [];
    for (const n of chain(el)) {
      if (n === document.documentElement || n === document.body) continue;
      const s = styleOf(n);
      if (NO_CLIP.has(s.display)) continue;
      const hx = s.overflowX === 'hidden' || s.overflowX === 'clip';
      const hy = s.overflowY === 'hidden' || s.overflowY === 'clip';
      const sx = s.overflowX === 'auto' || s.overflowX === 'scroll';
      const sy = s.overflowY === 'auto' || s.overflowY === 'scroll';
      if (!(hx || hy || sx || sy) || !clippedBy(n, el)) continue;
      const r = n.getBoundingClientRect();
      const bl = parseFloat(s.borderLeftWidth) || 0, bt = parseFloat(s.borderTopWidth) || 0;
      const br = parseFloat(s.borderRightWidth) || 0, bb = parseFloat(s.borderBottomWidth) || 0;
      const mx = s.overflowX === 'clip' ? (parseFloat(s.overflowClipMargin) || 0) : 0;
      const my = s.overflowY === 'clip' ? (parseFloat(s.overflowClipMargin) || 0) : 0;
      list.push({ hx, hy, sx, sy, L: r.left + bl - mx, T: r.top + bt - my,
                  R: r.right - br + mx, B: r.bottom - bb + my, ws: s.whiteSpace, to: s.textOverflow });
    }
    clipCache.set(el, list);
    return list;
  };
  let seen = 0, targets = 0;
  const walk = root => {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      if (++seen > 8000 || out.length >= 20) return;
      const p = node.parentElement;
      if (!p || p.namespaceURI !== HTML_NS) continue;
      const tag = p.tagName;
      if (tag === 'TEXTAREA' || tag === 'SELECT' || tag === 'OPTION') continue;
      const txt = node.nodeValue || '';
      const a = txt.search(/\S/);
      if (a < 0) continue;
      let b = txt.length;
      while (b > a && !/\S/.test(txt[b - 1])) b--;
      if (!painted(p)) continue;
      let ariaHidden = false;
      for (const n of chain(p))
        if ((n.getAttribute('aria-hidden') || '').trim().toLowerCase() === 'true') { ariaHidden = true; break; }
      if (ariaHidden) continue;
      const clippers = clippersOf(p);
      if (!clippers.some(c => c.hx || c.hy)) continue;
      let visibleTarget = false;
      const rg = document.createRange();
      rg.setStart(node, a); rg.setEnd(node, b);
      for (const r of rg.getClientRects()) {
        if (!(r.width > 0 && r.height > 0)) continue;
        // glyph box: the text's inline box when line-height is tighter than the
        // font box (a clean single-line cut, which the rule exempts); with
        // line-height normal the glyphs fill the content area
        const plh = parseFloat(styleOf(p).lineHeight);
        const over = (isFinite(plh) && plh > 0 && plh < r.height) ? (r.height - plh) / 2 : 0;
        const top = r.top + over, bottom = r.bottom - over;
        // [L,R]×[T,B]: what every clipping ancestor leaves; [L2,R2]×[T2,B2]:
        // what the scrollable ones alone would leave
        let L = r.left, T = top, R = r.right, B = bottom;
        let L2 = r.left, T2 = top, R2 = r.right, B2 = bottom;
        let bindX = null;
        for (const c of clippers) {
          if (c.hx || c.sx) {
            if (c.L > L) { L = c.L; if (c.hx) bindX = c; }
            if (c.R < R) { R = c.R; if (c.hx) bindX = c; }
          }
          if (c.hy || c.sy) {
            if (c.T > T) T = c.T;
            if (c.B < B) B = c.B;
          }
          if (c.sx) { if (c.L > L2) L2 = c.L; if (c.R < R2) R2 = c.R; }
          if (c.sy) { if (c.T > T2) T2 = c.T; if (c.B < B2) B2 = c.B; }
        }
        if (!visibleTarget && R - L >= 2 && B - T >= 2) {
          targets++;
          visibleTarget = true;
        }
        // partially cut (>=2 px visible, more than 1 px lost) by a hidden/clip
        // ancestor: what a scrollable box cuts is reached by scrolling
        const lostX = Math.max(0, L - r.left, r.right - R);
        const lostY = Math.max(0, T - top, bottom - B);
        let clipX = (R - L) >= 2 && lostX > 1 && (R2 - L2) > (R - L) + 0.5;
        const clipY = (B - T) >= 2 && lostY > 1 && (B2 - T2) > (B - T) + 0.5;
        if (clipX && bindX && bindX.ws === 'nowrap' && bindX.to !== 'clip') clipX = false;
        if (!clipX && !clipY) continue;
        out.push({ e: where(p) + ' \u00ab' + txt.slice(a, a + 48).replace(/\s+/g, ' ') + '\u00bb',
                   x: clipX, y: clipY });
        break;
      }
    }
  };
  walk(document.body || document.documentElement);
  const roots = [];
  const collect = (base, prof) => {
    if (prof > 4 || roots.length >= 20) return;
    for (const el of base.querySelectorAll('*'))
      if (el.shadowRoot) { roots.push(el.shadowRoot); collect(el.shadowRoot, prof + 1); }
  };
  try { collect(document, 0); } catch (e) { /* sin raíces */ }
  for (const rt of roots) walk(rt);
  return {findings: out, targets};
}'''

# Only resize for a readable orientation-dependent rule on the document
# roots. The browser resolves the cascade, units, variables and !important.
_JS_ORIENTATION_CANDIDATE = r'''() => {
  const roots = [document.documentElement, document.body].filter(Boolean);
  const stack = [];
  const conditional = value => /\borientation\s*:\s*(portrait|landscape)\b/i.test(value || '');
  for (const sheet of [...document.styleSheets, ...(document.adoptedStyleSheets || [])]) {
    if (!sheet.disabled) stack.push([sheet, conditional(sheet.media?.mediaText)]);
  }
  let budget = 6000;
  while (stack.length) {
    const [group, inherited] = stack.pop();
    let rules;
    try { rules = group.cssRules; } catch { continue; }
    for (const rule of rules || []) {
      if (--budget < 0) return false;
      const active = inherited || conditional(rule.media?.mediaText);
      if (rule.cssRules?.length) stack.push([rule, active]);
      if (!active || !(rule.style?.transform || rule.style?.rotate) || !rule.selectorText) continue;
      try { if (roots.some(el => el.matches(rule.selectorText))) return true; } catch {}
    }
  }
  return false;
}'''

_JS_ORIENTATION_SAMPLE = r'''() => {
  if (!document.body || !document.body.innerText.trim()) return null;
  const roots = [document.documentElement, document.body];
  const values = [];
  for (const el of roots) {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility !== 'visible' || s.contentVisibility === 'hidden'
        || Number(s.opacity) === 0 || !el.getClientRects().length || el.getAnimations().length
        || (s.scale && s.scale !== 'none') || s.perspective !== 'none') return null;
    const m = s.transform === 'none' ? new DOMMatrixReadOnly() : new DOMMatrixReadOnly(s.transform);
    if (!m.is2D) return null;
    values.push({matrix: [m.a, m.b, m.c, m.d], rotate: s.rotate || 'none'});
  }
  return {portrait: matchMedia('(orientation: portrait)').matches, values};
}'''


def _page_rotation(sample):
    if not sample:
        return None
    angle = 0.0
    for root in sample['values']:
        transform = _css_matrix_deg(*root['matrix'])
        rotate = _css_rotate_prop_deg(root['rotate'])
        if transform is None or rotate is None:
            return None
        angle += transform + rotate
    return angle % 360


def _probe_orientation(page, data):
    """Compare net page rotation and require the starting state to return."""
    size = page.viewport_size
    if not size or size['width'] == size['height'] or not page.evaluate(_JS_ORIENTATION_CANDIDATE):
        return
    initial = page.evaluate(_JS_ORIENTATION_SAMPLE)
    first = _page_rotation(initial)
    if first is None:
        return
    original_url = page.url
    other = {'width': size['height'], 'height': size['width']}
    try:
        page.set_viewport_size(other)
        page.wait_for_timeout(100)
        changed = page.evaluate(_JS_ORIENTATION_SAMPLE)
        second = _page_rotation(changed)
        if second is None or initial['portrait'] == changed['portrait']:
            return
        delta = (second - first) % 360
        if min(abs(delta - 90), abs(delta - 270)) > _ORIENTATION_TOLERANCE_DEG:
            return
        # A width breakpoint can coincide with a viewport swap. Recheck
        # the same orientations with width and height held fixed in turn.
        for axis in ('width', 'height'):
            probe = dict(other)
            probe[axis] = size[axis]
            if axis == 'width':
                probe['height'] = round(size[axis] * (1.25 if changed['portrait'] else 0.8))
            else:
                probe['width'] = round(size[axis] * (0.8 if changed['portrait'] else 1.25))
            page.set_viewport_size(probe)
            measured = page.evaluate(_JS_ORIENTATION_SAMPLE)
            angle = _page_rotation(measured)
            if angle is None or measured['portrait'] != changed['portrait'] or (
                    abs((angle - second + 180) % 360 - 180) > _ORIENTATION_TOLERANCE_DEG):
                return
    finally:
        page.set_viewport_size(size)
    page.wait_for_timeout(100)
    if page.url != original_url or page.evaluate(_JS_ORIENTATION_SAMPLE) != initial:
        return
    data['orientationRotation'] = [
        f"{size['width']}×{size['height']} {first:.2f}° → {other['width']}×{other['height']} {second:.2f}°"]


_ZOOM_VIEWPORT = {'width': 640, 'height': 512}   # 1280×1024 al 200 % (ACT 59br37)


def _text_clipped_at_zoom(page, data):
    """59br37 (1.4.4): reordena la página a 640×512 (1280×1024 al 200 %) y
    recoge las líneas de texto cortadas por una caja overflow hidden/clip.
    Corre la ÚLTIMA y restaura el viewport: nada medido antes se altera. Sin
    viewport fijo (page.viewport_size None) no se mide."""
    viewport = page.viewport_size
    if not viewport or not isinstance(viewport.get('width'), int):
        return
    try:
        page.set_viewport_size(_ZOOM_VIEWPORT)
        page.wait_for_timeout(150)
        measured = page.evaluate(_JS_TEXT_CLIP)
        counts = data.setdefault('actTargets', {})
        counts['59br37'] = measured['targets']
        found = measured['findings']
        for frame in page.frames[1:5]:
            try:
                measured = frame.evaluate(_JS_TEXT_CLIP)
                counts['59br37'] += measured['targets']
                found += [dict(f, e='iframe: ' + str(f.get('e', ''))) for f in measured['findings']]
            except Exception:  # noqa: BLE001 — marco desmontado o no legible: se salta
                continue
        if found:
            data['textClippedZoom'] = found[:20]
    finally:
        try:
            page.set_viewport_size(viewport)
        except Exception:  # noqa: BLE001 — la página se fue durante la medición
            pass


# oj04fd (2.4.7): la expectación de la regla es de PÍXELES — al enfocar, al
# menos un píxel del viewport cambia de color, SEA DONDE SEA (el propio
# elemento, su padre, un indicador lejano, el fondo…). El estilo computado solo
# ve el outline/sombra/borde del propio elemento, así que un cambio de fondo
# (a:focus{outline:none;background:#ffd700}) o un indicador puesto por un
# manejador en otro nodo salían como focus_invisible sin serlo. Para cada
# candidato se comparan tres capturas del viewport: reposo, enfocado y reposo
# otra vez. Cambia algo al enfocar → hay indicador visible y el candidato se
# retira; no cambia nada → se mantiene el veredicto del estilo. Lo que ya se
# movía sola la página entre las dos capturas de reposo (animaciones, vídeo) se
# descarta en bloques de 32 px: ahí los píxeles no hablan del foco. El diff se
# calcula en una página aparte limpia (about:blank): ni el CSP de la página
# auditada ni su JS pueden torcer el canvas
_JS_FOCUS_STEP = r'''(arg) => {
  const op = arg[0], i = arg[1];
  const activeEl = () => { let a = document.activeElement;
    while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement; return a; };
  const blurAll = () => { const ae = document.activeElement;
    if (ae && ae !== document.body && ae !== document.documentElement && ae.blur) { try { ae.blur(); } catch (e) {} } };
  if (op === 'cleanup') {
    for (const e of document.querySelectorAll('[data-a11yfp]')) e.removeAttribute('data-a11yfp');
    blurAll();
    return true;
  }
  const el = document.querySelector('[data-a11yfp="' + i + '"]');
  if (!el) return null;
  if (op === 'focus') {
    try { el.focus({ preventScroll: true }); } catch (e) { try { el.focus(); } catch (e2) { /* no enfocable */ } }
    return activeEl() === el;
  }
  if (op === 'blinks') {
    // el careto de un campo de texto parpadea (500 ms): hace falta una 2.ª muestra
    return el.tagName === 'TEXTAREA' || el.isContentEditable
           || (el.tagName === 'INPUT'
               && !/^(button|checkbox|color|file|hidden|image|radio|range|reset|submit)$/i.test(el.type));
  }
  blurAll();
  try { el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' }); }
  catch (e) { el.scrollIntoView(); }
  let finite = 0;
  if (document.getAnimations)
    for (const a of document.getAnimations()) {
      if (a.playState !== 'running') continue;
      let end = 0;
      try { end = a.effect.getComputedTiming().endTime; } catch (e) { /* sin efecto */ }
      if (end !== Infinity) finite++;
    }
  return { settle: finite };
}'''

# [reposo, enfocado, reposo de nuevo] → píxeles que cambian al enfocar FUERA de
# los bloques donde la página ya se movía sola entre las dos capturas de reposo
# (animaciones, vídeo): ahí los píxeles no dicen nada sobre el foco
_JS_PXDIFF = r'''async (trio) => {
  const load = src => new Promise((res, rej) => {
    const im = new Image();
    im.onload = () => res(im);
    im.onerror = () => rej(new Error('decode'));
    im.src = 'data:image/png;base64,' + src;
  });
  let a, b, c;
  try { [a, b, c] = await Promise.all(trio.map(load)); } catch (e) { return null; }
  const w = Math.min(a.naturalWidth, b.naturalWidth, c.naturalWidth);
  const h = Math.min(a.naturalHeight, b.naturalHeight, c.naturalHeight);
  if (!w || !h) return null;
  const cv = document.createElement('canvas');
  cv.width = w; cv.height = h;
  const x = cv.getContext('2d');
  if (!x) return null;
  const diffOf = (p, q) => {
    x.globalCompositeOperation = 'source-over';
    x.clearRect(0, 0, w, h);
    x.drawImage(p, 0, 0);
    x.globalCompositeOperation = 'difference';
    x.drawImage(q, 0, 0);
    return x.getImageData(0, 0, w, h).data;
  };
  const B = 32, gw = Math.ceil(w / B), gh = Math.ceil(h / B);
  const noisy = new Uint8Array(gw * gh);
  const noise = diffOf(a, c);
  for (let i = 0; i < noise.length; i += 4) {
    if (noise[i] + noise[i + 1] + noise[i + 2] < 12) continue;
    const p = i >> 2;
    noisy[(((p / w) | 0) / B | 0) * gw + ((p % w) / B | 0)] = 1;
  }
  const d = diffOf(a, b);
  let n = 0;
  for (let i = 0; i < d.length; i += 4) {
    if (d[i] + d[i + 1] + d[i + 2] < 12) continue;
    const p = i >> 2;
    if (noisy[(((p / w) | 0) / B | 0) * gw + ((p % w) / B | 0)]) continue;
    n++;
  }
  return n;
}'''


def _pixels_changed(lab, rest, focused, rest_again):
    """Píxeles que cambian entre el reposo y el foco, fuera de lo que ya se
    movía solo (None: el diff no se pudo calcular)."""
    import base64
    try:
        return lab.evaluate(_JS_PXDIFF, [base64.b64encode(png).decode('ascii')
                                         for png in (rest, focused, rest_again)])
    except Exception:  # noqa: BLE001
        return None


_JS_PAUSE_BACKGROUND_ANIMATIONS = r'''() => {
  const paused = [];
  for (const animation of document.getAnimations?.() || []) {
    try {
      const time = animation.currentTime;
      if (animation.playState !== 'running' || typeof time !== 'number'
          || animation.effect?.getComputedTiming().endTime !== Infinity) continue;
      animation.pause();
      paused.push(animation);
      animation.currentTime = time;
    } catch (e) { /* efecto retirado */ }
  }
  return paused;
}'''


def _probe_focus_pixels(nav, page, data):
    """oj04fd: retira de focus / focusReview los candidatos con indicador
    visible (algún píxel del viewport cambia al enfocar). Si el sondeo no puede
    correr (sin candidatos, página hostil) manda el estilo computado: los
    candidatos se quedan donde el estilo los puso."""
    probes = [p for p in (data.get('focusProbe') or []) if isinstance(p, dict)][:16]
    if not probes:
        return
    origin = None
    lab = None
    paused = None
    cleared = []

    def step(op, i):
        return page.evaluate(_JS_FOCUS_STEP, [op, i])

    def shot():
        return page.screenshot(caret='initial')

    def quiet(i):
        """En reposo (desenfocado, en su sitio de scroll) y sin transiciones
        finitas en curso; None si no se aquieta en 1 s."""
        state = step('prep', i)
        for _ in range(10):
            if not state or not state.get('settle'):
                break
            page.wait_for_timeout(100)
            state = step('prep', i)
        return state

    def measure(i, rest, wait):
        """Enfoca, captura a los `wait` ms, desenfoca y compara contra `rest`."""
        if not step('focus', i):
            return None
        page.wait_for_timeout(wait)
        focused = shot()
        state = quiet(i)
        if not state or state.get('settle'):
            return None
        return _pixels_changed(lab, rest, focused, shot())

    try:
        origin = page.evaluate('() => [window.scrollX, window.scrollY]')
        # página aparte para el diff: browser.new_page() (el contexto implícito
        # de la página prestada no admite más páginas); se cierra en finally
        lab = nav.new_page()
        for p in probes:
            try:
                i = p.get('i')
                state = quiet(i)
                if not state or state.get('settle'):
                    continue          # no se aquieta: los píxeles no deciden
                if paused is None:
                    # Dos capturas en reposo pueden caer en la misma fase de
                    # una animación en bucle y dejar pasar su movimiento al
                    # enfocar. Pausamos las que ya corrían sin foco.
                    paused = page.evaluate_handle(_JS_PAUSE_BACKGROUND_ANIMATIONS)
                rest = shot()
                changed = measure(i, rest, 80)
                if changed == 0 and step('blinks', i):
                    changed = measure(i, rest, 580)   # el careto parpadea: 2.ª muestra
                if changed:   # la regla exige UN píxel que cambie, nada más
                    cleared.append(p.get('example'))
            except Exception:  # noqa: BLE001 — este candidato se queda como estaba
                continue
    finally:
        try:
            step('cleanup', None)
            if origin:
                page.evaluate('o => window.scrollTo(o[0], o[1])', origin)
        except Exception:  # noqa: BLE001
            pass
        if paused is not None:
            try:
                paused.evaluate('animations => { for (const animation of animations) { '
                                'try { if (animation.playState === "paused") animation.play(); } '
                                'catch (e) {} } }')
            except Exception:  # noqa: BLE001 — la página puede haber navegado
                pass
            try:
                paused.dispose()
            except Exception:  # noqa: BLE001
                pass
        if lab is not None:
            try:
                lab.close()
            except Exception:  # noqa: BLE001
                pass
    if not cleared:
        return
    for key in ('focus', 'focusReview'):
        kept = []
        for item in data.get(key) or []:
            name = item if isinstance(item, str) else item.get('example')
            if name in cleared:
                cleared.remove(name)
                continue
            kept.append(item)
        data[key] = kept


_MASK_STATE = r'''el => {
  const layers = [];
  for (let n = el; n; n = n.assignedSlot || n.parentElement || n.getRootNode().host) {
    const s = getComputedStyle(n);
    if ([s.maskImage, s.webkitMaskImage, s.clipPath].some(v => v && v !== 'none'))
      layers.push(n);
  }
  const saved = Array.from(new Set([el, ...layers]), n => [n, n.getAttribute('style')]);
  return {el, layers, saved};
}'''

_MASK_CHANGE = r'''({el, layers, saved}, mode) => {
  for (const [n, value] of saved) {
    if (n.getAttribute('style') === value) continue;
    if (value === null) n.removeAttribute('style');
    else n.setAttribute('style', value);
  }
  if (mode === 'restore') return;
  if (mode.startsWith('clear')) {
    for (const n of layers) {
      for (const prop of ['mask-image', '-webkit-mask-image', 'clip-path'])
        n.style.setProperty(prop, 'none', 'important');
      const s = getComputedStyle(n);
      if ([s.maskImage, s.webkitMaskImage, s.clipPath].some(v => v && v !== 'none'))
        return false;
    }
  }
  if (mode.endsWith('hidden')) {
    el.style.setProperty('opacity', '0', 'important');
    if (getComputedStyle(el).opacity !== '0') return false;
  }
  return true;
}'''

_MASK_FOCUSED = '''el => el.isConnected && el.ownerDocument.hasFocus()
    && el.getRootNode().activeElement === el'''


def _same_mask_paint(first, repeat, background):
    """Allow one level of RGB rounding only on pixels that stay painted.

    Chromium may round the same antialiased edge differently after restoring
    opacity. Never ignore a pixel that appeared or vanished against the background.
    """
    if len(first) != len(repeat) or len(first) != len(background):
        return False
    if first == repeat:
        return True
    for i, (a, b) in enumerate(zip(first, repeat)):
        if a == b:
            continue
        start = i - i % 3
        rgb_slice = slice(start, start + 3)
        if abs(a - b) > 1 or background[rgb_slice] in (first[rgb_slice], repeat[rgb_slice]):
            return False
    return True


def _mask_verdict(page, el):
    """Compare the focused component's contribution with/without the clip.

    A plain colour can be a fully visible swatch. A patterned background
    can hide an entire button. Subtract the matching background in each
    state, keeping layout, keyboard focus and the exact node fixed.
    """
    el.focus()
    page.keyboard.press('Shift+Tab')
    page.keyboard.press('Tab')
    if not el.evaluate(_MASK_FOCUSED):
        return None
    state = el.evaluate_handle(_MASK_STATE)
    try:
        if not state.evaluate('s => s.layers.length'):
            return 'visible'  # e.g. a skip link revealed on focus
        box = el.bounding_box()
        viewport = page.viewport_size
        if (not box or not viewport or min(box.values()) < 0
                or min(box['width'], box['height']) < 2
                or box['width'] * box['height'] > 500000
                or any(box[axis] + box[dim] > viewport[dim]
                       for axis, dim in (('x', 'width'), ('y', 'height')))):
            return None

        def shot(mode):
            if (not state.evaluate(_MASK_CHANGE, mode)
                    or not el.evaluate(_MASK_FOCUSED) or el.bounding_box() != box):
                raise ValueError('Unstable focus or geometry')
            rgb = decode_png(page.screenshot(clip=box, scale='css', timeout=1500))[2]
            if not el.evaluate(_MASK_FOCUSED) or el.bounding_box() != box:
                raise ValueError('Unstable capture')
            return rgb

        actual = shot('original')
        background = shot('hidden')
        clear = shot('clear')
        clear_background = shot('clear-hidden')
        if (len(actual) != len(clear)
                or not _same_mask_paint(clear, shot('clear'), clear_background)
                or not _same_mask_paint(actual, shot('original'), background)):
            return None
        if clear == clear_background:
            return None  # no positive control
        if actual == background:
            return 'complete'
        if actual != clear:
            ink = lost = 0
            for i in range(0, len(actual), 3):
                if clear[i:i+3] != clear_background[i:i+3]:
                    ink += 1
                    if actual[i:i+3] == background[i:i+3]:
                        lost += 1
            if lost * 4 >= ink:
                return 'partial'
        return 'visible'
    finally:
        try:
            state.evaluate(_MASK_CHANGE, 'restore')
        finally:
            state.dispose()


def _probe_masks(page, data, nodes):
    probes = data['maskProbes'] = []
    for i, path in enumerate(data['maskCandidates']):
        try:
            el = nodes.get_property(str(i)).as_element()
            verdict = _mask_verdict(page, el)
        except Exception:  # noqa: BLE001 — detached frames and failed shots are gaps
            verdict = None
        if verdict:
            probes.append({'path': path, 'verdict': verdict})
    found = data['maskTotal']
    missed = len(data['maskCandidates']) - len(probes)
    truncated = found != len(probes)
    data.setdefault('coverage', []).append({
        'selector': 'focus masks', 'found': found, 'examined': len(probes),
        'budget': _MASK_LIMIT, 'truncated': truncated, 'unavailable': missed,
        'skipped': found - len(data['maskCandidates']),
        'reason': 'unmeasured' if missed else ('count' if truncated else '')})
    if truncated:
        data['coverageTruncated'] = True


_FTAB_BUDGET = 60


def _probe_field_tab(page, data, nodes):
    """2.1.1: campos visibles y habilitados con tabindex="-1" que un paseo
    completo de Tab nunca alcanza. El paseo parte del body; el ciclo queda
    demostrado cuando una parada repite la primera (el foco dio la vuelta).
    Sin ciclo dentro del presupuesto no se acusa nada: cobertura truncada,
    jamás un silencio limpio."""
    candidates = data.get('fieldTabCandidates') or []
    total = data.get('fieldTabTotal', 0)
    probes = data['fieldTabProbes'] = []
    if not candidates:
        data['fieldTabWalk'] = {'complete': False, 'stops': 0}
        data.setdefault('coverage', []).append({
            'selector': 'field tab walk', 'found': total, 'examined': 0,
            'budget': _FTAB_BUDGET, 'truncated': False, 'unavailable': 0,
            'skipped': total, 'reason': 'no candidates'})
        return
    page.evaluate('(nodes) => nodes.forEach((el, i) => el.setAttribute("data-a11yftab", String(i)))', nodes)
    complete = False
    stops = 0
    try:
        page.evaluate("() => { const a = document.activeElement; "
                      "if (a && a !== document.body && a.blur) a.blur(); }")
        first = None
        try:
            for _ in range(_FTAB_BUDGET):
                page.keyboard.press('Tab')
                if first is None:
                    first = page.evaluate_handle('() => document.activeElement')
                info = page.evaluate("""first => {
                    const a = document.activeElement;
                    const marker = a && a.getAttribute('data-a11yftab');
                    return {same: !!a && a === first, m: marker == null ? null : Number(marker)};
                }""", first)
                stops += 1
                if info.get('m') is not None:
                    probes.append(info['m'])
                if stops > 1 and info['same']:
                    complete = True
                    break
        finally:
            if first is not None:
                first.dispose()
    finally:
        try:
            page.evaluate('(nodes) => nodes.forEach(el => el.removeAttribute("data-a11yftab"))', nodes)
        except Exception:  # noqa: BLE001 — la página pudo navegar: no resta nada
            pass
    data['fieldTabWalk'] = {'complete': complete, 'stops': stops}
    seen = set(probes)
    data['fieldTabExcluded'] = [c['path'] for c in candidates
                                if complete and c.get('i') not in seen]
    data.setdefault('coverage', []).append({
        'selector': 'field tab walk', 'found': total, 'examined': len(candidates),
        'budget': _FTAB_BUDGET, 'truncated': not complete, 'unavailable': 0,
        'skipped': max(0, total - len(candidates)),
        'reason': '' if complete else 'cycle'})
    if not complete:
        data['coverageTruncated'] = True


# Muestras acotadas por documento. Los totales se agregan por separado.
_IFRAME_LISTS = ('contrast', 'contrastEnhanced', 'targets', 'unnamed', 'fields', 'imgs', 'iframes',
                  'headings', 'tabindex', 'ariaHidden', 'scrollUnfocusable', 'scrollNativeFocus',
                  'caretHidden', 'tableStripped', 'baseSelectUnnamed',
                  'caretContrast', 'unnamedDialogs', 'cssContentNoAlt', 'letterSplit',
                  'lineClampTrunc', 'labelInName', 'dlBad', 'colorOnly',
                  'placeholderContrast', 'canvasNoName', 'chartsNoEquiv',
                  'readingFlow', 'roleOrphans', 'badOwned', 'badGlobals', 'unassignedHeaders',
                  'audioReview', 'videoReview', 'svgReview')
_IFRAME_COUNTERS = ('reviewPromptTotal', 'audioReviewTotal', 'svgReviewTotal', 'blank', 'videos', 'videoSubs', 'tables', 'tableTh',
                    'elements', 'contrastReview', 'lineClampCount',
                    'contrastTotal', 'contrastEnhancedTotal', 'placeholderTotal',
                    'targetsTotal', 'targetsUATotal', 'unnamedTotal', 'fieldsTotal', 'imgsTotal', 'iframesTotal',
                    'tabindexTotal', 'ariaHiddenTotal', 'scrollUnfocusableTotal', 'scrollNativeFocusTotal',
                    'labelInNameTotal', 'dlBadTotal', 'colorOnlyTotal',
                    'canvasNoNameTotal', 'chartsNoEquivTotal', 'roleOrphansTotal', 'badOwnedTotal',
                    'badGlobalsTotal', 'unassignedHeadersTotal')
_FRAME_LIMIT = 4


def _merge_iframes(data):
    """Merge frame samples, instance counts and coverage independently."""
    subframes = data.pop('iframes_data', [])
    data['nested_iframes'] = len(subframes)
    for i, sub in enumerate(subframes, 1):
        frame_index = sub.get('frameIndex', i)
        pref = 'iframe: '
        for probe in sub.get('maskProbes', []):
            data.setdefault('maskProbes', []).append(
                dict(probe, path=f'iframe {frame_index}: {probe["path"]}'))
        for prompt in sub.get('reviewPrompts', []):
            prompts = data.setdefault('reviewPrompts', [])
            if len(prompts) < 20:
                prompts.append(dict(prompt, frame=frame_index))
        for field in ('named', 'roles'):
            if sub.get(field):
                sample = data.setdefault(field, [])
                sample.extend(dict(item, target=f'iframe {frame_index}: {item["target"]}')
                              for item in sub[field][:max(0, 200 - len(sample))])
        for k in _IFRAME_LISTS:
            for item in (sub.get(k) or [])[:12]:
                if isinstance(item, dict):
                    item = dict(item, example=pref + str(item.get('example', item)))
                    if item.get('elements'):
                        item['elements'] = [pref + p for p in item['elements']]
                else:
                    item = pref + str(item)
                data.setdefault(k, [])
                if len(data[k]) < 40:
                    data[k].append(item)
        for field in ('actTargets', 'actSkipped'):
            for rule, n in (sub.get(field) or {}).items():
                counts = data.setdefault(field, {})
                counts[rule] = counts.get(rule, 0) + n
        for k in _IFRAME_COUNTERS:
            data[k] = data.get(k, 0) + (sub.get(k) or 0)
        if sub.get('coverage'):
            data.setdefault('coverage', []).extend(
                dict(row, frame=frame_index) for row in sub['coverage'])
        if sub.get('coverageTruncated'):
            data['coverageTruncated'] = True
    coverage = data.get('frame_coverage')
    if coverage and (coverage['skipped'] or coverage['unavailable']):
        data['coverageTruncated'] = True


_JS_OVERFLOW = r'''() => {
  const vw = document.documentElement.clientWidth;
  const offenders = [];
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.right > vw + 8 && r.width > 8) {
      const s = getComputedStyle(el);
      if (s.position === 'fixed' || s.position === 'absolute') continue;
      if (offenders.length < 8) offenders.push({ el: el.tagName.toLowerCase()
            + (el.id ? '#' + el.id : '')
            + (el.className && typeof el.className === 'string' ? '.' + el.className.split(' ')[0] : ''),
          w: Math.round(r.width) });
    }
  }
  return { vw, scroll: document.documentElement.scrollWidth, offenders };
}'''


_JS_TEXTSPACING = r"""() => {
  // BEFORE/AFTER state over the same DOM (a <style> injection changes layout,
  // not structure, so document order indexes align across both passes).
  const clipAll = [];
  const blocks = [];
  const all = document.querySelectorAll('body *');
  for (let i = 0; i < all.length && clipAll.length < 900; i++) {
    const el = all[i];
    const r = el.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) continue;
    const cs = getComputedStyle(el);
    const ov = cs.overflowX + '/' + cs.overflowY;
    const clipped = (ov.indexOf('hidden') >= 0 || ov.indexOf('clip') >= 0
      || ov.indexOf('auto') >= 0 || ov.indexOf('scroll') >= 0)
      && (el.scrollWidth > el.clientWidth + 4 || el.scrollHeight > el.clientHeight + 4);
    const tag = el.tagName.toLowerCase() + (el.id ? '#' + el.id : '')
      + (el.className && typeof el.className === 'string' ? '.' + el.className.split(' ')[0] : '');
    clipAll.push({ tag, clipped });
    const direct = el.childNodes && Array.prototype.some.call(el.childNodes,
      function (n) { return n.nodeType === 3 && n.textContent.trim(); });
    if (direct && blocks.length < 600) {
      blocks.push({ i: clipAll.length - 1, x: r.left, y: r.top, w: r.width, h: r.height });
    }
  }
  const overlaps = [];
  const touched = [];
  for (let a = 0; a < blocks.length; a++) {
    for (let b = a + 1; b < blocks.length; b++) {
      const A = blocks[a], B = blocks[b];
      const ix = Math.min(A.x + A.w, B.x + B.w) - Math.max(A.x, B.x);
      const iy = Math.min(A.y + A.h, B.y + B.h) - Math.max(A.y, B.y);
      // touched: raw geometric contact, ANY magnitude. A pair flagged after
      // the probe counts as new ONLY if the blocks did not touch at all
      // before it: "flagged because a threshold got easier to pass" is not
      // new overlap and saying so would lie.
      if (ix > 0 && iy > 0) touched.push([A.i, B.i]);
      if (ix > 4 && iy > 4 && ix * iy > 0.15 * Math.min(A.w * A.h, B.w * B.h))
        overlaps.push([A.i, B.i]);
    }
  }
  return { total: all.length, clipAll, blocks, overlaps, touched };
}"""

# The WCAG 1.4.12 probe: the community-standard override block (Understanding
# values) — line-height 1.5x, letter-spacing .12x, word-spacing .16x,
# paragraph spacing 2x.
# byte-identical to the rendered pass probe (_JS_SPACING): one methodology.
_TEXTSPACING_CSS = ('*{line-height:1.5!important;letter-spacing:0.12em!important;'
                    'word-spacing:0.16em!important} p{margin-bottom:2em!important}')


def audit_text_spacing(url, timeout=45, lang='en', auth_state=None, browser='auto'):
    """1.4.12 perturbation probe: inject the WCAG text-spacing overrides into
    the REAL layout and report only breakage that appears BECAUSE of them
    (new clipping, new text-on-text overlap). The page is measured twice,
    once without and once with the overrides; the delta is the finding.
    Pre-existing clipping or overlap is ignored: the criterion does not ask
    to fix unrelated layout."""
    nav = _get_browser(preferred=browser)
    browser_kind = nav.kind if isinstance(nav, _NoPoolBrowser) else _POOL['type']
    page, close_page = _pooled_page(nav, auth_state, viewport={'width': 1280, 'height': 800})
    findings = []
    try:
        try:
            _load_page(page, url, timeout * 1000)
            page.wait_for_timeout(300)
        except Exception as e:  # noqa: BLE001
            return _load_error(e, lang, _LOAD_ERR.get(lang, _LOAD_ERR['en']))
        before = page.evaluate(_JS_TEXTSPACING)
        page.evaluate("css => { const s = document.createElement('style');"
                      " s.id = 'a11y-text-spacing-probe'; s.textContent = css;"
                      " document.head.appendChild(s); }", _TEXTSPACING_CSS)
        page.wait_for_timeout(400)
        after = page.evaluate(_JS_TEXTSPACING)
    finally:
        close_page()

    # same finding shape as the rendered audit: count always, examples capped
    def add(sev, key, examples, **fmt):
        h = {'severity': sev,
             'criterion': CRIT.get(lang, CRIT['en']).get('1.4.12', '1.4.12'),
             'signal': key,
             'issue': _t(lang, key, n=fmt.get('n')).format(**fmt),
             'remediation': _t(lang, key + '_rem').format(**fmt)}
        if examples:
            h['examples'] = examples[:6]
        if type(fmt.get('n')) is int and fmt['n'] > 0:
            h['count'] = fmt['n']
        findings.append(h)

    new_clips = [c['tag'] for c, b in zip(after['clipAll'], before['clipAll'])
                 if c['clipped'] and not b['clipped']]
    if new_clips:
        add('medium', 'text_spacing_clip', new_clips, n=len(new_clips))
    touched_before = {tuple(p) for p in before['touched']}
    new_overlaps = [after['clipAll'][a]['tag'] + ' x ' + after['clipAll'][b]['tag']
                    for a, b in after['overlaps'] if (a, b) not in touched_before]
    if new_overlaps:
        add('medium', 'text_spacing_overlap', new_overlaps, n=len(new_overlaps),
            det=', '.join(new_overlaps[:3]))

    from .a11yaudit import compute_score
    return {
        'url': url,
        'mode': 'text-spacing',
        'engine': 'achander',
        'engine_version': _ENGINE_VERSION,
        'browser': browser_kind,
        'score': compute_score(findings),
        'summary': {s_: sum(1 for h in findings if h['severity'] == s_)
                    for s_ in ('high', 'medium', 'low')},
        'probe': {'line_height': 1.5, 'letter_spacing': '.12em',
                  'word_spacing': '.16em', 'paragraph_spacing': '2em',
                  'source': 'WCAG 2.2 Understanding 1.4.12'},
        'measurements': {'blocks_scanned': len(after['blocks']),
                         'elements_scanned': len(after['clipAll']),
                         'elements_total': after['total']},
        'coverage_truncated': after['total'] > len(after['clipAll']),
        'findings': findings,
        'limits': _t(lang, 'limits'),
    }


def audit_reflow(url, timeout=45, lang='en', auth_state=None, browser='auto', mode='reflow'):
    """Reflujo 320px — criterio 1.4.10 (AA), la comprobación que ni axe ni
    Lighthouse automatizan. Nota de método: el estándar define el reflujo como
    «320 CSS px, equivalente a 1280px al 400% de zoom», y el zoom real del
    navegador RE-HACE el layout a ese ancho — por eso la medición correcta es
    un viewport de 320px, no emular zoom con CSS (validado empíricamente:
    el truco de zoom CSS marca en falso páginas sanas porque no re-lleva a cabo
    el layout)."""
    if mode == 'text-spacing':
        return audit_text_spacing(url, timeout=timeout, lang=lang,
                                  auth_state=auth_state, browser=browser)
    nav = _get_browser(preferred=browser)
    browser_kind = nav.kind if isinstance(nav, _NoPoolBrowser) else _POOL['type']
    # auth_state aplica por fin aquí también (la revisión externa lo cazó:
    # el parámetro existía y se IGNORABA — con la cookie fuera, la pantalla
    # de login puntuaba 100); con sesión, el viewport viaja en el contexto
    page, close_page = _pooled_page(nav, auth_state, viewport={'width': 1280, 'height': 800})
    try:
        try:
            _load_page(page, url, timeout * 1000)
            page.wait_for_timeout(300)
        except Exception as e:  # noqa: BLE001
            return _load_error(e, lang, _LOAD_ERR.get(lang, _LOAD_ERR['en']))

        page.set_viewport_size({'width': 320, 'height': 800})
        page.wait_for_timeout(500)
        r320 = page.evaluate(_JS_OVERFLOW)
    finally:
        close_page()

    findings = []

    def add(sev, code, key, examples, **fmt):
        findings.append({'severity': sev, 'criterion': CRIT.get(lang, CRIT['en']).get(code, code),
                          'signal': key, 'issue': _t(lang, key, n=fmt.get('n')).format(**fmt),
                          'remediation': _t(lang, key + '_rem').format(**fmt),
                          'examples': examples[:6]})

    ok320 = r320['scroll'] <= r320['vw'] + 1
    if not ok320:
        add('high', '1.4.10', 'reflow_fail',
               [f"{m['el']} ({m['w']}px)" for m in r320['offenders']],
               n=len(r320['offenders']), w=r320['vw'],
               det=', '.join(f"{m['el']} ({m['w']}px)" for m in r320['offenders'][:3]))

    from .a11yaudit import compute_score
    return {
        'url': url,
        'mode': 'reflow',
        'engine': 'achander',
        'engine_version': _ENGINE_VERSION,
        'browser': browser_kind,
        'score': compute_score(findings),
        'summary': {s_: sum(1 for h in findings if h['severity'] == s_)
                    for s_ in ('high', 'medium', 'low')},
        'measurements': {'reflow_320': {'scroll': r320['scroll'], 'viewport': r320['vw'],
                                      'ok': ok320}},
        'findings': findings,
        'limits': _t(lang, 'limits'),
    }


_JS_STOP = r"""(i) => {
  let a = document.activeElement;
  while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
  if (a && a === window.__achanderTabBoundary) return 'boundary';
  if (!a || a === document.body || a === document.documentElement) return null;
  if (a.tagName === 'IFRAME') return 'iframe:' + ((a.src || '').slice(0, 50));
  if (!a.hasAttribute('data-a11ystop')) {
    a.setAttribute('data-a11ystop', String(i));
    const ruta = a.tagName.toLowerCase() + (a.id ? '#' + a.id : '')
      + (a.innerText && a.innerText.trim() ? ' "' + a.innerText.trim().slice(0, 24) + '"' : '');
    a.setAttribute('data-a11yruta', ruta);
    // 2.4.3: parada INVISIBLE en el momento del foco (rect ~0 u opacidad
    // ~0). Un skip link correcto se hace visible AL recibir foco (:focus
    // ya aplica aquí), así que medir EN el foco no lo acusa por error
    const r = a.getBoundingClientRect();
    const op = parseFloat(getComputedStyle(a).opacity);
    if (((r.width < 2 && r.height < 2) || op < 0.05)
        && (window.__a11yHiddenStops = window.__a11yHiddenStops || []).length < 12)
      window.__a11yHiddenStops.push(ruta);
  }
  return parseInt(a.getAttribute('data-a11ystop'), 10);
}"""

_STOP_META = r"""(i) => {
  const el = document.querySelector('[data-a11ystop="' + i + '"]');
  return el ? el.getAttribute('data-a11yruta') : null;
}"""

# 2.4.1 rendered: el primer skip link REAL (texto del vocabulario del patrón
# 3e12e1 + destino con id existente) se activa con un click de la acción por
# defecto (los handlers corren igual que con un usuario) y se comprueba que el
# destino quede EXPUESTO tras la activación. El foco NO se exige: los
# navegadores modernos mueven el inicio del recorrido secuencial al destino
# aunque no tenga tabindex=-1, así que exigir activeElement==destino sería
# fabricar falsos positivos (la recomendación del tabindex es de calidad, no
# de cumplimiento). Lo que sí es fallo real: el bypass lleva a contenido que
# sigue oculto (display:none, hidden, details cerrado, subárbol aria-hidden),
# es decir, el mecanismo no lleva a nada perceivable.
_SKIP_TEXT_JS = ('skip|jump to|saltar|ir al contenido|ir para o conte|'
                 'passer au contenu|main content|contenido principal')
_JS_SKIP_FIND = ('() => { const re = new RegExp(' + json.dumps(_SKIP_TEXT_JS) + ', "i");\n'
                 '  for (const a of document.querySelectorAll(\'a[href^="#"]\')) {\n'
                 '    const href = a.getAttribute("href"); const id = href.slice(1);\n'
                 '    if (!id) continue;\n'
                 '    if (!document.getElementById(id)) continue;\n'
                 '    const txt = ((a.textContent || "") + " " + (a.getAttribute("aria-label") || "")).trim();\n'
                 '    if (!re.test(txt)) continue;\n'
                 '    return {href: href, id: id, label: txt.slice(0, 40)};\n'
                 '  }\n'
                 '  return null; }')
_JS_SKIP_AFTER = r"""(id) => {
  const t = document.getElementById(id);
  if (!t) return {exposed: false, focus_path: null};
  let node = t, closed_details = false;
  while (node && node !== document.documentElement) {
    if (node.tagName === 'DETAILS' && !node.open) { closed_details = true; break; }
    node = node.parentElement;
  }
  let render_ok = true;
  if (typeof t.checkVisibility === 'function') {
    render_ok = t.checkVisibility({checkVisibilityCSS: true, checkOpacity: false});
  } else {
    let n = t;
    while (n && n !== document.documentElement) {
      const s = getComputedStyle(n);
      if (s.display === 'none' || s.visibility === 'hidden') { render_ok = false; break; }
      n = n.parentElement;
    }
  }
  const exposed = render_ok && !t.hidden && !closed_details
                  && t.closest('[aria-hidden="true"]') === null;
  const ae = document.activeElement;
  const focus_path = (ae && ae !== document.body && ae !== document.documentElement)
    ? (ae.tagName.toLowerCase() + (ae.id ? '#' + ae.id : '')) : null;
  return {exposed: exposed, focus_path: focus_path};
}"""


def _keyboard_exit(page, cycle, offset, key, limit):
    """Require a browser boundary or two stable laps. Other traces are unresolved."""
    stops = set(cycle)
    trace = []
    for step in range(limit):
        page.keyboard.press(key)
        page.wait_for_timeout(75)
        stop = page.evaluate(_JS_STOP, offset + step)
        if stop == 'boundary':
            return True
        if stop is None:
            return True if not page.evaluate('document.hasFocus()') else None
        if type(stop) is not int:
            return None
        trace.append(stop)
        if len(trace) == 2 * len(cycle) and set(trace) == stops:
            # A different order over the same elements can indicate a state
            # change. Require two complete laps in the tested direction.
            lap = trace[:len(cycle)]
            expected = list(reversed(cycle)) if key == 'Shift+Tab' else list(cycle)
            if lap != trace[len(cycle):]:
                return None
            return False if any(lap == expected[i:] + expected[:i]
                                for i in range(len(expected))) else None
    return None


def _programmatic_targets(page, limit):
    """Check negative tabindex candidates when Tab reached no document stop."""
    # Some browser settings skip links and buttons during Tab navigation.
    # An empty trace cannot prove inapplicability when such controls exist.
    if page.locator(
            'a[href],area[href],button,input,select,textarea,summary,iframe,[tabindex],[contenteditable]'
    ).evaluate_all("""elements => elements.some(el => el !== window.__achanderTabBoundary
            && (el.tabIndex >= 0 || el.isContentEditable)
            && !el.matches(':disabled') && !el.closest('[inert]')
            && el.getClientRects().length && getComputedStyle(el).visibility === 'visible')"""):
        return 0, False
    candidates = page.locator('[tabindex^="-"]')
    count = candidates.count()
    if count > limit:
        return 0, False
    tested = 0
    for i in range(count):
        focused = candidates.nth(i).evaluate(
            'el => { el.focus({preventScroll:true}); return el.getRootNode().activeElement === el; }',
            timeout=1000)
        if not focused:
            continue
        tested += 1
        page.keyboard.press('Tab')
        page.wait_for_timeout(75)
        if page.evaluate('document.hasFocus() && document.activeElement !== window.__achanderTabBoundary'):
            return tested, False
    return tested, True


def audit_keyboard(url, max_steps=60, lang='en', timeout=45, auth_state=None, browser='auto'):
    """Walk Tab and confirm a suspected cycle in both directions around Escape."""
    nav = _get_browser(preferred=browser)
    page, close_page = _pooled_page(nav, auth_state)
    try:
        try:
            _load_page(page, url, timeout * 1000)
            page.wait_for_timeout(400)
        except Exception as e:  # noqa: BLE001
            return _load_error(e, lang, _LOAD_ERR.get(lang, _LOAD_ERR['en']))

        page.evaluate("document.querySelectorAll('[data-a11ystop]').forEach(e => {"
                      " e.removeAttribute('data-a11ystop'); e.removeAttribute('data-a11yruta'); })")
        page.evaluate("window.__a11yHiddenStops = []")
        # Headless Firefox can wrap Tab directly from last to first. A
        # temporary end stop distinguishes native wrap from redirected focus.
        firefox = (nav.kind if isinstance(nav, _NoPoolBrowser) else _POOL['type']) == 'firefox'
        if firefox:
            page.evaluate("""() => {
                const end = document.createElement('span');
                end.tabIndex = 0;
                end.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;pointer-events:none';
                document.body.append(end);
                window.__achanderTabBoundary = end;
            }""")
        url_before = page.url
        seq = []
        reached_boundary = False
        paths = {}
        for i in range(max_steps):
            try:
                page.keyboard.press('Tab')
                # A blur handler may asynchronously send focus back.
                page.wait_for_timeout(75)
                stop = page.evaluate(_JS_STOP, i)
            except Exception:  # noqa: BLE001
                # execution context destroyed = LA NAVEGACIÓN OCURRIÓ al enfocar (3.2.1)
                break
            if stop == 'boundary':
                reached_boundary = True
                break
            if stop is None:
                try:
                    reached_boundary = not page.evaluate('document.hasFocus()')
                except Exception:
                    reached_boundary = False
                break
            seq.append(stop)
            if stop not in paths:
                # sin ruta establecida (null del JS): la etiqueta nace del catálogo
                paths[stop] = page.evaluate(_STOP_META, stop) or _stop_label(lang, stop)
        # detección de ciclo: el final de la secuencia se repite con periodo p.
        # El tope de periodo sale de la SECUENCIA OBSERVADA (len/2; con 2
        # repeticiones completas exigidas ya no puede afirmar un periodo que
        # no ocurrió dos veces) — el tope fijo de 12 dejaba trampas de 13+
        # paradas sin hallazgo consumiendo el presupuesto entero (revisión
        # externa, 3ª pasada)
        cycle = None
        for p_ in range(1, len(seq) // 2 + 1):
            if seq[-p_:] == seq[-2 * p_:-p_] and len(set(seq[-p_:])) >= 1:
                # needs al menos 2 repeticiones completas del periodo
                reps = sum(1 for k in range(len(seq) - p_, 0, -p_)
                           if seq[k:k + p_] == seq[-p_:])
                if reps >= 2:
                    cycle = seq[-p_:]
                    break
        # presupuesto agotado sin círculo completo: el veredicto de trampa es
        # INDECISO, no «sin trampa» — se declara
        budget_exhausted = (cycle is None and len(seq) >= max_steps)
        # 2.4.3: paradas invisibles registradas por _JS_STOP al vuelo
        try:
            hidden_stops = page.evaluate('window.__a11yHiddenStops || []')
        except Exception:  # noqa: BLE001 — contexto destruido (navegación): sin dato
            hidden_stops = []

        # 3.2.1: ¿el foco provocó navegación? (context destroyed = navegación)
        focus_navigated = None
        try:
            if page.url != url_before:
                focus_navigated = page.url
        except Exception:
            focus_navigated = url_before + ' → (navigated away)'

        # Verify exits before unrelated select and skip-link probes move focus.
        targets = len(set(seq))
        reverse_releases = esc_releases = reverse_after_escape = None
        resolved = reached_boundary and not budget_exhausted
        if any(type(stop) is not int for stop in seq) or focus_navigated or (not cycle and not resolved):
            resolved = False
        elif cycle:
            try:
                if firefox:
                    page.evaluate("document.body.prepend(window.__achanderTabBoundary)")
                reverse_releases = _keyboard_exit(page, cycle, len(seq), 'Shift+Tab', max_steps)
                if reverse_releases is False:
                    page.keyboard.press('Escape')
                    page.wait_for_timeout(150)
                    if firefox:
                        page.evaluate("document.body.append(window.__achanderTabBoundary)")
                    esc_releases = _keyboard_exit(page, cycle, len(seq), 'Tab', max_steps)
                    if esc_releases is False:
                        if firefox:
                            page.evaluate("document.body.prepend(window.__achanderTabBoundary)")
                        reverse_after_escape = _keyboard_exit(page, cycle, len(seq), 'Shift+Tab', max_steps)
                resolved = (reverse_releases is True or esc_releases is True
                            or reverse_after_escape is not None)
                # Activating a dialog control may close it. Do not click
                # arbitrary buttons to settle this question.
                if reverse_after_escape is False and page.evaluate(
                        """() => !!document.activeElement?.closest(
                          'dialog,[role="dialog"],[role="alertdialog"],[aria-modal="true"]')"""):
                    resolved = False
            except Exception:
                resolved = False
        elif not seq and reached_boundary:
            try:
                targets, resolved = _programmatic_targets(page, max_steps)
            except Exception:
                resolved = False
        if firefox and not page.is_closed() and page.url == url_before:
            page.evaluate("window.__achanderTabBoundary?.remove(); delete window.__achanderTabBoundary")
        if not page.is_closed() and page.url != url_before:
            focus_navigated = page.url
            resolved = False

        # 3.2.2: ¿un select provoca navegación al cambiar? (6a pasada) TODOS
        # los selects (hasta 3), y el AVISO PREVIO se juzga aparte de la
        # observación: un aria-describedby que anuncia el cambio EXIME; la
        # navegación silenciosa se registra por CONTROL — antes solo se
        # probaba el primer select y uno CON aviso disparaba el hallazgo
        input_navigated = None
        input_elem = None
        select_observations = []
        if not focus_navigated:
            try:
                url_pre = page.url
                for sel in page.query_selector_all('select')[:3]:
                    opts = sel.query_selector_all('option')
                    if len(opts) <= 1:
                        continue
                    _advisory = sel.evaluate(
                        'el => { const db = el.getAttribute("aria-describedby");'
                        ' if (!db) return false;'
                        ' const AVISO = /naviga|ir[áa]s|ir a|go(es)? to|take(s)? you|'
                        'p[áa]gina|page|redirect|redirig|cambiar[áa]|change|jump|salta|'
                        'send|llevar|abrir|open|visit|visita/i;'
                        ' return db.split(/\\s+/).some(id => {'
                        '   const r = document.getElementById(id);'
                        '   const t = r ? (r.innerText || "").trim() : "";'
                        '   return t && AVISO.test(t); }); }')
                    _name = (sel.get_attribute('aria-label')
                             or sel.get_attribute('id') or 'select')[:40]
                    try:
                        sel.select_option(index=1)
                    except Exception:  # noqa: BLE001
                        continue
                    page.wait_for_timeout(600)
                    if page.url.split('#')[0] != url_pre.split('#')[0]:
                        input_navigated = page.url
                        input_elem = _name
                        select_observations.append(
                            {'control': _name, 'navigated': True,
                             'prior_advisory': bool(_advisory)})
                        break   # la página ya no está: no hay más que probar
                    select_observations.append(
                        {'control': _name, 'navigated': False,
                         'prior_advisory': bool(_advisory)})
            except Exception:  # noqa: BLE001
                pass

        # 2.4.1 rendered: un skip link real debe llevar a contenido expuesto
        skip = {'checked': 0, 'label': None, 'target_exposed': None,
                'focus_after': None, 'broken': []}
        if not focus_navigated:
            try:
                found = page.evaluate(_JS_SKIP_FIND)
                if found:
                    skip['checked'] = 1
                    skip['label'] = found.get('label')
                    # click por acción por defecto (clip del texto visible o
                    # no, el hash navigation y los handlers corren igual)
                    page.evaluate(
                        "h => { for (const a of document.querySelectorAll('a[href]')) {"
                        " if (a.getAttribute('href') === h) { a.click(); return true; } }"
                        " return false; }", found['href'])
                    page.wait_for_timeout(350)
                    after = page.evaluate(_JS_SKIP_AFTER, found['id'])
                    skip['target_exposed'] = after.get('exposed')
                    skip['focus_after'] = after.get('focus_path')
                    if not after.get('exposed'):
                        skip['broken'].append(found['id'])
            except Exception:  # noqa: BLE001 — SPA o contexto destruido: sin dato
                pass
    finally:
        close_page()

    # una sola fuente para los elementos del ciclo (trampa, pregunta y cycle)
    cycle_elems = [paths.get(i, _stop_label(lang, i)) for i in cycle] if cycle else []
    findings = []
    if focus_navigated:
        findings.append({
            'severity': 'high', 'criterion': CRIT.get(lang, CRIT['en']).get('3.2.1', '3.2.1'),
            'signal': 'focus_navigates',
            'issue': _t(lang, 'focus_navigates').format(example=_t(lang, 'example_an_element'), url=focus_navigated[:60]),
            'remediation': _t(lang, 'focus_navigates_rem')})
    if input_navigated and not any(o['prior_advisory'] for o in select_observations
                                    if o['control'] == input_elem):
        # navegación REAL sin aviso previo asociado al control que navegó
        findings.append({
            'severity': 'high', 'criterion': CRIT.get(lang, CRIT['en']).get('3.2.2', '3.2.2'),
            'signal': 'input_navigates',
            'issue': _t(lang, 'input_navigates').format(example=input_elem, url=input_navigated[:60]),
            'remediation': _t(lang, 'input_navigates_rem')})
    if resolved and reverse_after_escape is False:
        elems = cycle_elems
        findings.append({
            'severity': 'high', 'criterion': CRIT.get(lang, CRIT['en']).get('2.1.2', '2.1.2'),
            'signal': 'kbd_trap', 'issue': _t(lang, 'kbd_trap').format(
                n=len(cycle), cycle=' ↔ '.join(elems)),
            'remediation': _t(lang, 'kbd_trap_rem'),
            'examples': elems,
        })
    if skip['broken']:
        findings.append({
            'severity': 'medium', 'criterion': CRIT.get(lang, CRIT['en']).get('2.4.1', '2.4.1'),
            'signal': 'skip_target_hidden',
            'issue': _t(lang, 'skip_target_hidden').format(
                label=skip.get('label') or 'skip link', id=', '.join(skip['broken'])),
            'remediation': _t(lang, 'skip_target_hidden_rem')})
    if hidden_stops:
        findings.append({
            'severity': 'medium', 'criterion': CRIT.get(lang, CRIT['en']).get('2.4.3', '2.4.3'),
            'signal': 'hidden_tab_stop',
            'issue': _t(lang, 'hidden_tab_stop').format(
                n=len(hidden_stops), example=', '.join(hidden_stops[:3])),
            'remediation': _t(lang, 'hidden_tab_stop_rem'),
            'examples': hidden_stops[:5]})
    from .a11yaudit import compute_score
    return {
        'url': url,
        'mode': 'keyboard',
        'engine': 'achander',
        'engine_version': _ENGINE_VERSION,
        'browser': nav.kind if isinstance(nav, _NoPoolBrowser) else _POOL['type'],
        'act_targets': {'a1b64e': targets},
        'act_skipped': {} if resolved else {'a1b64e': 1},
        'score': compute_score(findings),
        'summary': {s_: sum(1 for h in findings if h['severity'] == s_)
                    for s_ in ('high', 'medium', 'low')},
        'steps': len(seq),
        'select_observations': select_observations,
        'tab_stops': [paths.get(i, _stop_label(lang, i)) for i in seq],
        # ACT 80af7b (2.1.1): un ciclo de navegación estándar que no es
        # trampa CONFIRMADA se PREGUNTA (revisión humana, sin efecto en la
        # nota): la salida puede ser un atajo sin documentar o un patrón de
        # componente; en el corpus pineado la observación apareció en 5/5
        # fallos y 3/7 pases, así que es pregunta, jamás hallazgo.
        **({'review_prompts': [{
                'kind': 'kbd_cycle',
                'question': _t(lang, 'review_kbd_cycle'),
                'elements': cycle_elems,
                **({'released_by': 'shift_tab'} if reverse_releases is True
                   else {'released_by': 'escape'} if esc_releases is True
                   else {})}]}
           if cycle and not (resolved and reverse_after_escape is False) else {}),
        'cycle': {'detected': bool(cycle),
                  'budget_exhausted': budget_exhausted,
                  'elements': cycle_elems,
                  'reverse_releases': reverse_releases,
                  'reverse_after_escape': reverse_after_escape,
                  'escape_releases': esc_releases},
        'skip_link': {'checked': skip['checked'], 'label': skip.get('label'),
                      'target_exposed': skip.get('target_exposed'),
                      'focus_after': skip.get('focus_after')},
        'findings': findings,
        'limits': _t(lang, 'keyboard_limits').format(n=max_steps),
    }


# La captura del FONDO real: el text_ se vuelve transparente durante el
# screenshot (los glyphs desaparecen y queda el fondo puro, sin bordes de
# antialiasing que sesguen el muestreo); después se restaura. La imagen se
# recorta geométricamente al rect real (Playwright redondea el clip: floor de
# x/y, ceil de ancho/alto — las filas/columnas de "sliver" quedan fuera).
_JS_BACKGROUND = ("el => { el.__a11y_color = el.style.getPropertyValue('color'); "
             "el.__a11y_fill = el.style.getPropertyValue('-webkit-text-fill-color'); "
             "el.style.setProperty('color', 'transparent', 'important'); "
             "el.style.setProperty('-webkit-text-fill-color', 'transparent', 'important'); }")
_JS_RESTORE = ("el => { if (el.__a11y_color !== undefined) { "
                "el.style.setProperty('color', el.__a11y_color); "
                "el.style.removeProperty('-webkit-text-fill-color'); "
                "if (el.__a11y_fill) el.style.setProperty('-webkit-text-fill-color', el.__a11y_fill); } }")


def _covered_fraction(start, tam, p):
    """Fracción del intervalo [p, p+1) cubierta por [ini, ini+tam)."""
    return max(0.0, min(p + 1.0, start + tam) - max(p, start))


def _clip_rect(rgb, w, h, rect):
    """Descarta las filas/columnas del sliver de redondeo del screenshot.

    rect = {'x', 'y', 'width', 'height'} (coordenadas fraccionales del
    elemento). Devuelve (rw, rh, bytes) o None si no queda nada medible."""
    import math
    x0, y0 = math.floor(rect['x']), math.floor(rect['y'])
    top = 0
    while top < h and _covered_fraction(rect['y'], rect['height'], y0 + top) < 0.5:
        top += 1
    bot = 0
    while bot < h - top and _covered_fraction(rect['y'], rect['height'], y0 + h - 1 - bot) < 0.5:
        bot += 1
    left = 0
    while left < w and _covered_fraction(rect['x'], rect['width'], x0 + left) < 0.5:
        left += 1
    right = 0
    while right < w - left and _covered_fraction(rect['x'], rect['width'], x0 + w - 1 - right) < 0.5:
        right += 1
    rw, rh = w - left - right, h - top - bot
    if rw < 3 or rh < 3:
        return None
    clip = bytearray(rw * rh * 3)
    for j in range(rh):
        o = ((top + j) * w + left) * 3
        clip[j * rw * 3:(j + 1) * rw * 3] = rgb[o:o + rw * 3]
    return rw, rh, bytes(clip)


def _samples_background(loc, rect, c):
    """Fondo real de `loc` medido SOLO donde hay glyphs (afw4f7).

    Dos capturas (normal y con el text_ transparente): los píxeles que
    difieren son los glyphs; el fondo se muestrea en exactamente esos
    puntos — un degradado que solo pisa al text_ por su parte clara no
    puede acusarse por la parte oscura donde no hay text_. Sin glyphs
    detectables, cae al muestreo de toda la región."""
    try:
        shot_before = loc.screenshot()
        loc.evaluate(_JS_BACKGROUND)
        png = loc.screenshot()
    finally:
        try:
            loc.evaluate(_JS_RESTORE)
        except Exception:  # noqa: BLE001
            pass
    w, h, rgb = decode_png(png)
    clip = _clip_rect(rgb, w, h, rect)
    if not clip:
        return None
    try:
        wA, hA, rgbA = decode_png(shot_before)
        clipA = _clip_rect(rgbA, wA, hA, rect)
    except Exception:  # noqa: BLE001
        clipA = None
    return _sample_clips(clipA, clip, c)


def _sample_clips(clipA, clip, c):
    """Compare the same rectangle with and without its text."""
    rw, rh, rgb2 = clip
    try:
        if clipA and (clipA[0], clipA[1]) == (rw, rh):
            glyphs = []
            for o in range(0, rw * rh):
                x3, a3 = o * 3, o * 3
                d = abs(rgb2[x3] - clipA[2][a3]) + abs(rgb2[x3 + 1] - clipA[2][a3 + 1]) \
                    + abs(rgb2[x3 + 2] - clipA[2][a3 + 2])
                if d > 90:
                    glyphs.append(o)
            if len(glyphs) >= 8:
                lt = luminance(c)
                ratios = []
                for o in glyphs[::max(1, len(glyphs) // 600)]:
                    background_rgb = {'r': rgb2[o * 3], 'g': rgb2[o * 3 + 1], 'b': rgb2[o * 3 + 2]}
                    lb = luminance(background_rgb)
                    if c.get('a', 1) < 1:
                        lt = luminance(composite(c, background_rgb))
                    l1, l2 = max(lt, lb), min(lt, lb)
                    ratios.append((l1 + 0.05) / (l2 + 0.05))
                ratios.sort()
                p95 = ratios[max(0, int(len(ratios) * 0.95) - 1)]
                return {'worst_ratio': reported_ratio(ratios[0]),
                        'median_ratio': reported_ratio(ratios[len(ratios) // 2]),
                        'p95_ratio': reported_ratio(p95),
                        'area_passes_aa_normal_text_4_5': _area_percent(
                            sum(1 for r in ratios if r >= 4.5), len(ratios)),
                        'area_passes_aa_min_3_0': _area_percent(
                            sum(1 for r in ratios if r >= 3.0), len(ratios)),
                        'sampled_pixels': len(ratios),
                        'method': 'glyph-diff'}
    except Exception:  # noqa: BLE001
        pass
    region = sample_rgb(rw, rh, rgb2, c)
    if region:
        region['method'] = 'region'
    return region


def audit_forced_colors(url, timeout=45, lang='en', auth_state=None, browser='auto'):
    """1.4.3/1.4.12-adjacente — ¿sobrevive el contenido a forced-colors: active?

    Los usuarios de Windows High Contrast Mode (ahora forced-colors CSS) ven
    la paleta del sistema: los colores del autor desaparecen. Lo que se
    rompe: text_ pintado con color sobre fondo pintado (los DOS pasan al
    esquema del sistema, el contraste del autor ya no aplica — pero los
    iconos SVG con fill coloreado y las imágenes informativas PNG que
    dependen del color del autor pueden quedar invisible_els sobre el fondo
    del sistema), y bordes usados como único indicador visual. Nadie más
    lo automatiza."""
    _JS_FC = r'''state => {
      const invisible_els = [];
      let n = 0;
      for (const el of document.querySelectorAll('svg, img, [role=img], canvas')) {
        if (n >= 400) break;
        n++;
        const r = el.getBoundingClientRect();
        if (r.width <= 2 || r.height <= 2) continue;
        const cs = getComputedStyle(el);
        if (cs.visibility === 'hidden' || cs.display === 'none') continue;
        // con forced-colors, fill/stroke coloreados del autor caen a heredado
        // salvo que usen los keywords del sistema; detectar fill coloreado
        // hardcoded en SVG (ni currentColor ni CanvasText)
        if (el.tagName.toLowerCase() === 'svg') {
          const fills = [...el.querySelectorAll('[fill]')].map(x => x.getAttribute('fill'));
          if (el.getAttribute('fill')) fills.push(el.getAttribute('fill'));
          const col = fills.find(f => f && !['currentColor', 'CanvasText', 'Canvas', 'none',
                                          'inherit', 'transparent'].includes(f)
                                  && !f.startsWith('url('));
          // solo el DATO (el fill): el texto lo redacta Python con el catálogo
          if (col) invisible_els.push(col);
        }
      }
      // imágenes informativas sin forced-color-adjust: en HCM Windows las
      // oscurece; si el PNG es oscuro, desaparece. Señal de revisión si hay
      // PNG con clase de icono (heurística humilde)
      const icons = document.querySelectorAll('img[class*=icon i], svg[class*=icon i]').length;
      // 2.4.7 (revisión externa 12-dic): estilos de :focus de los primeros
      // enfocables, LEÍDOS con el elemento enfocado. Se llama DOS veces (modo
      // normal y emulación): la comparación la hace Python. Bajo forced-colors
      // el estilo computado de la sombra del autor cae a none (medido en
      // Chromium 147): un indicador que SOLO era box-shadow desaparece.
      const focusStyles = [];
      const focusable = 'a[href],button,input,select,textarea,[tabindex],summary,[contenteditable]';
      const describe = el => {
        const parts = [];
        for (let n = el; n; n = n.parentElement) {
          if (n.id) { parts.unshift('#' + CSS.escape(n.id)); break; }
          const index = n.parentElement ? Array.prototype.indexOf.call(n.parentElement.children, n) + 1 : 1;
          parts.unshift(n.localName + ':nth-child(' + index + ')');
        }
        return parts.join(' > ');
      };
      const other = cs => [cs.backgroundColor, cs.color, cs.textDecorationLine,
        cs.borderTop, cs.borderRight, cs.borderBottom, cs.borderLeft].join('|');
      let found = 0;
      for (const el of document.querySelectorAll(focusable)) {
        if (el.tabIndex < 0 || el.matches(':disabled') || el.closest('[inert]')
            || !el.getClientRects().length || getComputedStyle(el).visibility !== 'visible') continue;
        if (++found > state.limit) continue;
        if (!state.ids.has(el)) state.ids.set(el, ++state.count);
        const id = state.ids.get(el);
        try {
          if (el === document.activeElement) el.blur();
          const rest = getComputedStyle(el);
          const baseShadow = rest.boxShadow, baseOther = other(rest);
          el.focus({ preventScroll: true });
          if (el !== document.activeElement) continue;
          const cs = getComputedStyle(el);
          focusStyles.push({ id, selector: describe(el),
                             outline: cs.outlineStyle, outlineWidth: cs.outlineWidth,
                             shadow: cs.boxShadow, shadowChanged: cs.boxShadow !== baseShadow,
                             otherChanged: other(cs) !== baseOther });
          el.blur();
        } catch (e) { /* unmatched probes are recorded as incomplete */ }
      }
      return { coloredSvgs: invisible_els.slice(0, 8), icons, focusStyles, found };
    }'''
    from .a11yaudit import _t as _t_audit, CRIT, compute_score

    nav = _get_browser(preferred=browser)
    page, close_page = _pooled_page(nav, auth_state)
    try:
        try:
            _load_page(page, url, timeout * 1000)
            page.wait_for_timeout(400)
            limit = 8
            state = page.evaluate_handle('limit => ({ids: new WeakMap(), count: 0, limit})', limit)
            normal = page.evaluate(_JS_FC, state)
            page.emulate_media(forced_colors='active')
            page.wait_for_timeout(400)
            forced = page.evaluate(_JS_FC, state)
        except Exception as e:  # noqa: BLE001
            return _load_error(e, lang, _t_audit(lang, 'fetch_error'))
    finally:
        close_page()

    findings = []
    # 2.4.7: indicador de foco que SOLO era box-shadow y la emulación lo tira
    shadow_only = []
    forced_styles = {f['id']: f for f in forced['focusStyles']}
    matched = 0
    for f in normal['focusStyles']:
        g = forced_styles.get(f['id'])
        if not g:
            continue
        matched += 1
        if (f['outline'] == 'none' and f['shadowChanged'] and f['shadow'] != 'none'
                and g['outline'] == 'none' and g['shadow'] == 'none' and not g['otherChanged']):
            shadow_only.append(f['selector'])
    if shadow_only:
        _add(findings, lang, 'medium', '2.4.7', 'forced_colors_focus_shadow',
             examples=shadow_only, n=len(shadow_only), det=', '.join(shadow_only[:3]))
    found = max(normal['found'], forced['found'])
    truncated = matched != found
    if forced['coloredSvgs']:
        findings.append({
            'severity': 'low', 'criterion': CRIT.get(lang, CRIT['en']).get('1.4.3', '1.4.3'),
            'signal': 'forced_colors_svg',
            'issue': _t_audit(lang, 'forced_colors_svg').format(n=len(forced['coloredSvgs'])),
            'remediation': _t_audit(lang, 'forced_colors_svg_rem'),
            # el JS entrega el fill; el texto del ejemplo, del catálogo
            'examples': [_t(lang, 'forced_colors_svg_ej_nota').format(fill=x)
                         if isinstance(x, str) else str(x)
                         for x in forced['coloredSvgs']]})
    order = {'high': 0, 'medium': 1, 'low': 2}
    findings.sort(key=lambda h: order[h['severity']])
    return {
        'mode': 'forced-colors', 'url': url,
        'normal': normal, 'forced': forced,
        'coverage': [{'selector': 'forced-colors focus', 'found': found, 'examined': matched,
                      'budget': limit, 'truncated': truncated,
                      'reason': 'count' if found > limit else ('unmatched' if truncated else '')}],
        **({'coverage_truncated': True} if truncated else {}),
        'score': compute_score(findings),
        'findings': findings,
        'summary': {s2: sum(1 for h in findings if h['severity'] == s2)
                    for s2 in ('high', 'medium', 'low')},
        'limits': _LIMITS_HCM.get(lang, _LIMITS_HCM['en']),
    }


_JS_RM = r'''() => {
      // (5a pasada) por ELEMENTO y con estado de reproduccion: una lista con
      // una animacion infinita y otra finita no contaba (iterationCount es
      // una LISTA 'infinite,1'), y pausar por CSS daba 'no respeta' aunque
      // el movimiento estuviera detenido
      /*__LOOP_STATE__*/
      const out = {};
      const occurrences = new Map();
      for (const el of document.querySelectorAll('*')) {
        const identity = el.tagName + ':' + el.id;
        const ordinal = (occurrences.get(identity) || 0) + 1;
        occurrences.set(identity, ordinal);
        const cs = getComputedStyle(el);
        const state = loopState(cs);
        if (!state) continue;
        const key = ordinal + ':' + identity;
        out[key] = { paused: state === 'paused',
          example: el.tagName.toLowerCase() + (el.id ? '#' + el.id : '')
          + ' (' + String(cs.animationName).slice(0, 30) + ')' };
      }
      const videos = document.querySelectorAll('video[autoplay]').length;
      return { anims: out, videos };
    }'''.replace('/*__LOOP_STATE__*/', _JS_LOOP_STATE)


def audit_reduced_motion(url, timeout=45, lang='en', auth_state=None, browser='auto'):
    """Compare running infinite CSS animations before and after reduced motion.

    A running loop over 150 ms is a review signal. The probe does not establish
    whether the animation is essential or whether a pause control is available.
    """
    from .a11yaudit import _t as _t_audit, CRIT, compute_score

    nav = _get_browser(preferred=browser)
    page, close_page = _pooled_page(nav, auth_state)
    try:
        try:
            _load_page(page, url, timeout * 1000)
            page.wait_for_timeout(600)
            normal = page.evaluate(_JS_RM)
            page.emulate_media(reduced_motion='reduce')
            page.wait_for_timeout(600)
            reduced = page.evaluate(_JS_RM)
        except Exception as e:  # noqa: BLE001
            return _load_error(e, lang, _t_audit(lang, 'fetch_error'))
    finally:
        close_page()

    # veredicto por ELEMENTO (5a pasada): solo cuentan las que CORREN (las
    # pausadas por CSS estan controladas); reduccion total, PARCIAL (unas
    # paran y otras siguen -- antes "respeta" con una viva) y sin datos
    _norm = {k: v for k, v in (normal.get('anims') or {}).items() if not v.get('paused')}
    _red = {k for k, v in (reduced.get('anims') or {}).items() if not v.get('paused')}
    _n, _r = len(_norm), len(_red)
    _stopped = [k for k in _norm if k not in _red]
    motion = {'normal': _n, 'reduced': _r, 'stopped': len(_stopped),
              'partial': bool(_stopped) and _r > 0,
              'paused_css': sum(1 for v in (normal.get('anims') or {}).values() if v.get('paused')),
              'still_running': [_norm[k]['example'] for k in _norm if k in _red][:6]}
    respects = (True if (_n > 0 and _r == 0) else (False if _n > 0 else None))
    findings = []
    if _n > 0 and not respects:
        findings.append({
            'severity': 'medium', 'criterion': CRIT.get(lang, CRIT['en']).get('2.2.2', '2.2.2'),
            'signal': 'reduced_motion_ignored',
            'issue': _t_audit(lang, 'reduced_motion_ignored').format(n=_n, nr=_r),
            'remediation': _t_audit(lang, 'reduced_motion_ignored_rem'),
            'examples': (motion['still_running']
                         or [v['example'] for v in _norm.values()])[:4]})
    order = {'high': 0, 'medium': 1, 'low': 2}
    findings.sort(key=lambda h: order[h['severity']])
    return {
        'mode': 'reduced-motion', 'url': url,
        'normal': {'anims': len(normal.get('anims') or {}),
                   'videos': normal.get('videos', 0)},
        'reduced': {'anims': len(reduced.get('anims') or {}),
                    'videos': reduced.get('videos', 0)},
        'motion': motion,
        'respects': respects,
        'score': compute_score(findings),
        'findings': findings,
        'summary': {s2: sum(1 for h in findings if h['severity'] == s2)
                    for s2 in ('high', 'medium', 'low')},
        'limits': _LIMITS_MOTION.get(lang, _LIMITS_MOTION['en']),
    }


_TEXT_OBSERVER = """() => {
  const snapshot = () => document.body?.innerText || '';
  const before = snapshot();
  return () => snapshot() !== before;
}"""


def _state_change_prompts(page, data):
    """Independent review probes. A gap concerns only the named unscored probe."""
    items = data.setdefault('reviewPrompts', [])
    data.setdefault('reviewPromptTotal', len(items))

    def observe(kind, probe):
        try:
            targets = probe()
        except Exception as exc:
            data.setdefault('stateProbeErrors', []).append(
                {'kind': kind, 'reason': type(exc).__name__})
            return
        if targets:
            data['reviewPromptTotal'] += 1
            if len(items) < 20:
                items.append({'kind': kind, 'targets': targets})

    def passive():
        # Only the comparison result leaves the page, never the body text.
        changed = page.evaluate_handle(_TEXT_OBSERVER)
        try:
            page.wait_for_timeout(350)
            return ['body'] if changed.evaluate('compare => compare()') else []
        finally:
            changed.dispose()

    def keyboard():
        count = "() => document.querySelectorAll('li').length"
        page.evaluate(
            "() => { const el = document.querySelector("
            "'button,[role=button],a[href],input:not([type=range]),"
            "select,textarea,[tabindex]'); if (el) el.focus(); }")
        before = page.evaluate(count)
        page.keyboard.press('+')
        page.wait_for_timeout(250)
        after = page.evaluate(count)
        return [f"{before} li → {after} li"] if before != after else []

    def motion():
        ranges = """() => Array.from(document.querySelectorAll('input[type=range]'),
                                     el => el.value).slice(0, 5)"""
        before = page.evaluate(ranges)
        page.evaluate(
            "() => { for (const [type, C] of [['devicemotion', window.DeviceMotionEvent],"
            " ['deviceorientation', window.DeviceOrientationEvent]])"
            " window.dispatchEvent(new (C || window.Event)(type, {bubbles: true})); }")
        page.wait_for_timeout(250)
        after = page.evaluate(ranges)
        return [f"input[type=range] {a} → {b}" for a, b in zip(before, after) if a != b]

    observe('state_text_change', passive)
    observe('state_list_key', keyboard)
    observe('state_range_motion', motion)


def audit_dom_url(url, timeout=45, lang='en', auth_state=None, browser='auto', color_scheme='light'):
    """Carga la URL en Chromium y devuelve el informe renderizado.

    Escanea hasta cuatro marcos legibles y contrasta los estados
    :hover reales de los primeros controles marcados. auth_state: ruta a un
    storage_state de Playwright (cookies/localStorage exportados con la sesión
    iniciada) para auditar detrás de login."""
    return _audit_dom_url(url, timeout, lang, auth_state, browser, color_scheme)


def _audit_dom_url(url, timeout=45, lang='en', auth_state=None, browser='auto',
                   color_scheme='light', before_scan=None):
    nav = _get_browser(preferred=browser)
    browser_kind = nav.kind if isinstance(nav, _NoPoolBrowser) else _POOL['type']
    # B-06: la versión del canal real viaja con el informe (como snapshots)
    browser_version = (nav.version if isinstance(nav, _NoPoolBrowser)
                   else _POOL.get('version'))
    page, close_page = _pooled_page(nav, auth_state)
    _resp = None
    page_url_final = None
    slow_load = None
    try:
        if color_scheme in ('dark', 'light'):
            # contraste por esquema: los temas oscuros fallan donde el claro
            # pasa — nadie audita ambos (axe tampoco)
            page.emulate_media(color_scheme=color_scheme)
        try:
            _resp = page.goto(url, wait_until='load', timeout=timeout * 1000)
            page.wait_for_timeout(400)
        except Exception as e:  # noqa: BLE001
            if not _rendered_despite_timeout(page, e):
                _err = _load_error(e, lang, _LOAD_ERR.get(lang, _LOAD_ERR['en']))
                _err['aaa'] = []   # misma clave que el informe completo: lista
                return _err
            # `load` timed out on a hanging subresource but the document is
            # parsed and rendered: audit it and leave the record below
            slow_load = page.evaluate('document.readyState')
        if before_scan is not None:
            before_scan(page, _resp)
        mask_sources = []
        _ftab_holder = {}

        def collect(frame):
            nodes = frame.evaluate_handle('() => []')
            # el documento principal llega como Page (collect(page)), los
            # subframes como Frame: solo el principal lleva el handle de
            # candidatos de campo
            is_main = frame is page or frame is page.main_frame
            ftnodes = frame.evaluate_handle('() => []') if is_main else None
            result = frame.evaluate('([max, nodes, ftnodes]) => (' + _JS + ')(max, nodes, ftnodes)',
                                    [MAX_EXAMPLES, nodes, ftnodes])
            if is_main and ftnodes is not None:
                _ftab_holder['main'] = ftnodes
            if result.get('maskTotal'):
                mask_sources.append((result, nodes))
            else:
                nodes.dispose()
            return result

        data = collect(page)
        if 'main' in _ftab_holder:
            data['_fieldTabNodes'] = _ftab_holder.pop('main')
        # Sondas de cambio de estado (ACT propuestas): ANTES de las
        # inyecciones de estilo (spacing/contraste) para muestrear la
        # página natural. Observaciones para revisión, sin puntuación.
        _state_change_prompts(page, data)
        # 1.4.12: inject the WCAG spacing overrides, count clipped texts
        if not data.get('standaloneSvg'):
            data['spacingClipped'] = page.evaluate(_JS_SPACING)
        # 1.4.3 real: captura + muestreo píxel a píxel de las zonas sobre
        # imagen/degradado que el contraste computado no puede calcular
        # (main frame; los iframes quedan como conteo de "revisar")
        measured = []
        for z in (data.get('contrastZones') or [])[:8]:
            try:
                c = parse_color(z['fg'])
                if not c:
                    continue
                m = _samples_background(
                    page.locator(f'[data-a11ytxt="{z["i"]}"]'),
                    {'x': z.get('x', 0), 'y': z.get('y', 0),
                     'width': z.get('w', 1400), 'height': z.get('h', 400)}, c)
                if m:
                    measured.append({'example': z['example'], 'fg': z['fg'],
                                    'large': bool(z.get('large')),
                                    'measured': m})
            except Exception:  # noqa: BLE001
                continue
        data['contrastMeasured'] = measured
        # Se registra también lo que queda fuera del presupuesto o no se lee.
        subframes = []
        frames = page.frames[1:]
        unavailable = 0
        for i, fr in enumerate(frames[:_FRAME_LIMIT], 1):
            try:
                child = collect(fr)
                child['frameIndex'] = i
                subframes.append(child)
            except Exception:  # noqa: BLE001
                unavailable += 1
        data['iframes_data'] = subframes
        data['frame_coverage'] = {
            'found': len(frames), 'scanned': len(subframes),
            'skipped': max(0, len(frames) - _FRAME_LIMIT), 'unavailable': unavailable,
            'budget': _FRAME_LIMIT,
        }
        # akn7bn: iframes fuera del orden de tab con controles visibles dentro
        try:
            _iframes_excluded_from_tab(page, data)
        except Exception:  # noqa: BLE001 — sin lista de marcos: nada que afirmar
            pass
        # hover real sobre los controles marcados
        hover = []
        for i in range(min(10, int(data.get('marks', 0)))):
            try:
                page.hover(f'[data-a11yidx="{i}"]', timeout=1000)
                r = page.evaluate(_JS_HOVER, i)
                if r and r['ratio'] < 3:
                    hover.append(dict(r, example=f'hover #{i}'))
            except Exception:  # noqa: BLE001
                continue
        data['hover'] = hover
        # oj04fd: los candidatos sin indicador propio se deciden con píxeles
        try:
            _probe_focus_pixels(nav, page, data)
        except Exception:  # noqa: BLE001 — sin sondeo manda el estilo computado
            pass
        for source, nodes in mask_sources:
            _probe_masks(page, source, nodes)
        # campos fuera del orden de Tab (2.1.1): paseo completo con cierre de
        # ciclo; sin ciclo → cobertura truncada, ninguna acusación
        _ftab_nodes = data.pop('_fieldTabNodes', None)
        try:
            if _ftab_nodes is not None:
                _probe_field_tab(page, data, _ftab_nodes)
        except Exception:  # noqa: BLE001 — sin paseo no se acusa nada
            pass
        finally:
            if _ftab_nodes is not None:
                try:
                    _ftab_nodes.dispose()
                except Exception:  # noqa: BLE001
                    pass
        page_url_final = page.url
        try:
            _probe_orientation(page, data)
        except Exception:  # noqa: BLE001 — no measurement, no rotation finding
            pass
        # 59br37 (1.4.4): texto cortado al 200 % — el ÚLTIMO (cambia el viewport)
        try:
            _text_clipped_at_zoom(page, data)
        except Exception:  # noqa: BLE001 — sin medición no se afirma nada
            pass
    finally:
        close_page()
    _merge_iframes(data)
    # (7ª pasada) el informe ES de la página final: url=/signin cuando
    # /account redirigió — antes conservaba /account y solo añadía la nota
    final_url = (page_url_final or url).split('#')[0]
    report_out = audit_dom(data, final_url, lang=lang, color_scheme=color_scheme,
                           browser=browser_kind, browser_version=browser_version)
    report_out['authenticated'] = bool(auth_state)
    report_out['browser'] = browser_kind
    if data.get('standaloneSvg'):
        report_out['coverage_truncated'] = True
        report_out.setdefault('page_errors', []).append({
            'url': final_url, 'error': _t(lang, 'svg_partial_scope')})
    _gap = report_out.get('frame_coverage') or {}
    _gap_n = int(_gap.get('skipped') or 0) + int(_gap.get('unavailable') or 0)
    if _gap_n:
        report_out.setdefault('page_errors', []).append({
            'url': final_url,
            'error': _FRAMES_NOTE.get(lang, _FRAMES_NOTE['en']).format(
                n=_gap_n, total=_gap.get('found'), budget=_gap.get('budget'))})
    if slow_load:
        # the record for the layers above: evidence and before/after
        # comparisons already treat a non-empty page_errors as «not a
        # complete measurement» — this page was audited, but not wholly loaded
        report_out.setdefault('page_errors', []).append({
            'url': final_url,
            'error': _SLOW_LOAD.get(lang, _SLOW_LOAD['en']).format(t=timeout, rs=slow_load)})
    try:
        _st = _resp.status if _resp is not None else None
    except Exception:  # noqa: BLE001 — respuesta ya consumida
        _st = None
    if final_url != url.split('#')[0]:
        report_out['requested_url'] = url
        report_out['redirect_note'] = (
            'la URL pedida redirigió: el informe es de la página FINAL'
            if lang == 'es' else
            'the requested URL redirected: this report is for the FINAL page')
    if _st:
        report_out['http_status'] = _st
        if _st >= 400:
            # (7ª pasada) el falso verde HTTP: la nota informaba pero budget,
            # evidencia y CI seguían aceptando el resultado. Error explícito
            # machine-readable — las capas de arriba lo rechazan por contrato
            report_out['error'] = (
                f'HTTP {_st}: this is an error response, not the requested '
                'page — the content was still audited and is in this report, '
                'but no gate should pass on it'
                if lang == 'en' else
                f'HTTP {_st}: respuesta de error, no la página pedida — el '
                'contenido se auditó igualmente y va en este informe, pero '
                'ningún gate debe pasar con esto')
            report_out['http_error_note'] = report_out['error']
    return report_out


def contrast_dom(url, selector, text_color=None, sample=4, lang='en', timeout=45,
                 auth_state=None, browser='auto'):
    """Contraste REAL de un elemento contra lo que sea que tenga detrás.

    La versión automatizada de a11y_contrast_image: carga la página, captura el
    elemento que coincide con `selector` con el text_ en transparente (queda el
    fondo puro, sin bordes de antialiasing), muestrea sus píxeles y los
    contrasta con el color del text_ — computado del elemento cuando no se da.
    Para text_ sobre imágenes, degradados, vídeo o cualquier fondo que el
    cálculo CSS no puede resolver. Requiere Playwright.
    """
    from .contrast import T as _TC
    t9 = _TC.get(lang, _TC['es'])
    nav = _get_browser(preferred=browser)
    page, close_page = _pooled_page(nav, auth_state)
    try:
        try:
            _load_page(page, url, timeout * 1000)
        except Exception as e:  # noqa: BLE001
            return _load_error(e, lang, _LOAD_ERR.get(lang, _LOAD_ERR['en']))
        page.wait_for_timeout(300)
        loc = page.locator(selector).first
        try:
            loc.wait_for(timeout=timeout * 1000)
        except Exception:  # noqa: BLE001
            return {'error': t9['selector_missing'].format(s=selector)}
        if text_color:
            c = parse_color(text_color)
            if not c:
                return {'error': t9['invalid_color']}
        else:
            comp = loc.evaluate('el => getComputedStyle(el).color')
            c = parse_color(comp)
            if not c:
                return {'error': f"{t9['invalid_color']} (computed: {comp})"}
        try:
            box = loc.bounding_box()
            if not box or box['width'] < 3 or box['height'] < 3:
                return {'error': t9['no_box'].format(s=selector)}
            m = _samples_background(loc, box, c)
        except Exception:  # noqa: BLE001
            return {'error': t9['no_box'].format(s=selector)}
        if not m:
            return {'error': t9['no_pixels']}
        out = {'url': url, 'selector': selector, 'text_color': hexs(c),
               # B-06: procedencia como el resto de informes
               'engine': 'achander', 'engine_version': _ENGINE_VERSION,
               'image': f'{selector} ({round(box["width"])}×{round(box["height"])})',
               'worst_ratio': m['worst_ratio'],
               'median_ratio': m['median_ratio'],
               'p95_ratio': m['p95_ratio'],
               'area_passes_aa_normal_text_4_5': m['area_passes_aa_normal_text_4_5'],
               'area_passes_aa_min_3_0': m['area_passes_aa_min_3_0'],
               'sampled_pixels': m['sampled_pixels'],
               'method': m.get('method', 'region'),
               'interpretation': t9['interp']}
        if c.get('a', 1) < 1:
            out['text_alpha'] = c['a']
        if 'worst_zone' in m:
            out['worst_zone'] = m['worst_zone']
        return out
    finally:
        close_page()


# --- contrast walk: perceptual pass over EVERY rendered text element --------

_JS_WALK = r'''(maxEls) => {
  const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const directText = el => [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
  const parseC = s => { const m3 = /color\(\s*srgb\s+([^)]+)\)/.exec(String(s));
    if (m3) { const ps = m3[1].split('/'); const rgb = ps[0].trim().split(/\s+/);
      const cv = v => v.endsWith('%') ? parseFloat(v) * 2.55 : parseFloat(v) * 255;
      const al = ps.length > 1 ? (ps[1].trim().endsWith('%') ? parseFloat(ps[1]) / 100 : parseFloat(ps[1])) : 1;
      if (rgb.length >= 3 && isFinite(cv(rgb[0])) && isFinite(cv(rgb[1])) && isFinite(cv(rgb[2])) && isFinite(al))
        return {r: Math.round(cv(rgb[0])), g: Math.round(cv(rgb[1])), b: Math.round(cv(rgb[2])), a: al}; }
  const m = String(s).match(/rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)/);
                        return m ? {r:+m[1], g:+m[2], b:+m[3], a: m[4] === undefined ? 1 : +m[4]} : null; };
  const effBg = el => {
    const layers = [];
    let image = null, n = el;
    while (n && n.nodeType === 1) {
      const cs = getComputedStyle(n);
      if (!image && cs.backgroundImage && cs.backgroundImage !== 'none') image = cs.backgroundImage;
      const c = parseC(cs.backgroundColor);
      if (c) { layers.push(c); if (c.a >= 1) break; }
      n = n.assignedSlot || n.parentElement || n.getRootNode().host;
    }
    let r = 255, g = 255, b = 255;
    for (let i = layers.length - 1; i >= 0; i--) {
      const L = layers[i];
      r = L.r * L.a + r * (1 - L.a); g = L.g * L.a + g * (1 - L.a); b = L.b * L.a + b * (1 - L.a);
    }
    return {r: Math.round(r), g: Math.round(g), b: Math.round(b), image};
  };
  const path = el => {
    const parts = [];
    let n = el, depth = 0;
    while (n && n.nodeType === 1 && depth < 5) {
      if (n.id) { parts.unshift('#' + (window.CSS && CSS.escape ? CSS.escape(n.id) : n.id)); break; }
      const parent = n.parentElement;
      if (!parent) { parts.unshift(n.tagName.toLowerCase()); break; }
      const same = [...parent.children].filter(c => c.tagName === n.tagName);
      let s = n.tagName.toLowerCase();
      if (same.length > 1) s += ':nth-of-type(' + (same.indexOf(n) + 1) + ')';
      parts.unshift(s);
      n = parent; depth++;
    }
    return parts.join(' > ') || 'body';
  };
  // grupo de opacidad (A1, auditoría 27-dic): mismo modelo que scanTexts —
  // opacity compone TODO el grupo con el exterior; effBg IGNORA la opacidad
  // y dejaba el fondo del grupo opaco (21:1 inventado sobre negro
  // desvanecido que en píxel real es 3.95)
  const groupOfW = el => {
    let root = null, o = 1;
    for (let n = el; n && n.nodeType === 1; n = n.assignedSlot || n.parentElement || n.getRootNode().host) {
      const cs = getComputedStyle(n);
      if (cs.display !== 'contents') {
        const v = Number(cs.opacity);
        o *= v;
        if (v < 1) root = n;
      }
    }
    return { o, root };
  };
  const out = [];
  for (const el of document.querySelectorAll('body *')) {
    if (out.length >= maxEls) break;
    if (!visible(el) || !directText(el)) continue;
    const cs = getComputedStyle(el);
    const color = parseC(cs.color);
    if (!color) { out.push({skip: 'unparsed-color', path: path(el)}); continue; }
    if (color.a < 1) { out.push({skip: 'translucent', path: path(el)}); continue; }
    const fs = parseFloat(cs.fontSize) || 16;
    const fw = parseInt(cs.fontWeight) || 400;
    const bg = effBg(el);
    let colorOut = color, bgOut = {r: bg.r, g: bg.g, b: bg.b, a: 1};
    const g = groupOfW(el);
    if (g.root && g.o < 1) {
      const layers = [];
      let n = g.root.assignedSlot || g.root.parentElement || g.root.getRootNode().host;
      let bImage = null;
      while (n && n.nodeType === 1) {
        const ccs = getComputedStyle(n);
        if (!bImage && ccs.backgroundImage && ccs.backgroundImage !== 'none') bImage = ccs.backgroundImage;
        const c = parseC(ccs.backgroundColor);
        if (c) { layers.push(c); if (c.a >= 1) break; }
        n = n.assignedSlot || n.parentElement || n.getRootNode().host;
      }
      if (!bImage) {
        let r2 = 255, g2 = 255, b2 = 255;
        for (let i = layers.length - 1; i >= 0; i--) {
          const L = layers[i];
          r2 = L.r * L.a + r2 * (1 - L.a); g2 = L.g * L.a + g2 * (1 - L.a); b2 = L.b * L.a + b2 * (1 - L.a);
        }
        const B = {r: Math.round(r2), g: Math.round(g2), b: Math.round(b2)};
        const mix = px => ({r: Math.round(px.r * g.o + B.r * (1 - g.o)),
                            g: Math.round(px.g * g.o + B.g * (1 - g.o)),
                            b: Math.round(px.b * g.o + B.b * (1 - g.o))});
        colorOut = mix(color);
        bgOut = mix(bgOut);
      }
    }
    out.push({path: path(el), tag: el.tagName.toLowerCase(),
              text: (el.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 60),
              color: colorOut, bg: bgOut,
              bg_image: bg.image ? bg.image.slice(0, 100) : null,
              font_px: Math.round(fs * 10) / 10, bold: fw >= 700});
  }
  return out;
}'''


def contrast_walk(url, max_walk=400, max_sample=24, dark=False,
                  lang='en', timeout=45, auth_state=None, browser='auto'):
    """Contraste PERCIBIDO de cada text_ renderizado de la página (1.4.3).

    La capa informe de la familia de contraste: donde audit_dom audita y
    contrast-dom mide UN elemento contra lo que sea que tenga detrás, el walk
    recorre TODOS los text_ visibles y emite la tabla por elemento que consume
    un equipo de design system: ratio real, umbral (4.5 normal / 3.0 large por
    font-size/weight computados), verdict_ y sugerencia de color. Los fondos
    con imagen/gradiente se miden por PIXELES (peor caso, misma mecánica que
    contrast-dom) hasta max_sample; el resto queda honestamente sin medir.
    Con dark=True repite el pase bajo prefers-color-scheme: dark y añade el
    delta (nuevos fallos / resueltos) — la condición de display que el CSS
    declarado no ve.

    Filtro honesto, no veredicto: text_ en shadow DOM, canvas, vídeo y
    pseudo-elementos no se captura; lo no medido se declara, jamás inventado.
    """
    from .contrast import ratio as _ratio, suggest as _suggest, parse_color

    def _verdicts(entries):
        for e in entries:
            if e['ratio'] is not None:
                exact = e.pop('_exact', None)
                value = exact if exact is not None else e['ratio']
                e['verdict'] = 'pass' if value >= e['threshold'] else 'fail'
                if exact is not None and (value >= e['threshold']) != \
                        (e['ratio'] >= e['threshold']):
                    e['ratio_exact'] = round(exact, 6)   # el redondeo maquilla: declararlo

    def _pass(page):
        raw = page.evaluate(_JS_WALK, max_walk)
        entries, shot_jobs, skipped, unparsed = [], [], 0, 0
        for row in raw:
            if row.get('skip') == 'translucent':
                skipped += 1
                continue
            if row.get('skip') == 'unparsed-color':
                unparsed += 1
                continue
            fg = {k: row['color'][k] for k in ('r', 'g', 'b')}
            bg = {k: row['bg'][k] for k in ('r', 'g', 'b')}
            large = row['font_px'] >= 24 or (row['font_px'] >= 18.66 and row['bold'])
            thr = 3.0 if large else 4.5
            entry = {'path': row['path'], 'tag': row['tag'], 'text': row['text'],
                     'font_px': row['font_px'], 'bold': row['bold'],
                     'large_text': large, 'threshold': thr,
                     'color': hexs(fg), 'bg': hexs(bg),
                     'bg_image': row['bg_image'], 'pixel_sampled': False,
                     'ratio': None, 'verdict': 'unmeasured'}
            if row['bg_image']:
                shot_jobs.append((entry, fg))
            else:
                # umbral sobre el valor EXACTO (revisión externa, 3ª pasada:
                # 4,4999346 redondeado a 4,50 pasaba por válido); el redondeo
                # es presentación — _exact viaja interno hasta el veredicto
                r_exact = _ratio(fg, bg)
                entry['ratio'] = round(r_exact, 2)
                entry['_exact'] = r_exact
            entries.append(entry)
        sampled = 0
        for entry, fg in shot_jobs:
            if sampled >= max_sample:
                continue  # stays unmeasured — honest cap, never invented
            try:
                loc = page.locator(entry['path']).first
                box = loc.bounding_box()
                if not box or box['width'] < 3 or box['height'] < 3:
                    continue
                m = _samples_background(loc, box, fg)
                if m:
                    entry['ratio'] = m['worst_ratio']
                    entry['median_ratio'] = m['median_ratio']
                    entry['pixel_sampled'] = True
                    sampled += 1
            except Exception:  # noqa: BLE001 — one dead locator must not kill the walk
                continue
        _verdicts(entries)
        return entries, skipped, unparsed

    def _summarize(entries, skipped, unparsed_n=0):
        fails = [e for e in entries if e['verdict'] == 'fail']
        worst = min((e for e in entries if e['ratio'] is not None),
                    key=lambda e: e['ratio'], default=None)
        return {'pass': sum(1 for e in entries if e['verdict'] == 'pass'),
                'fail': len(fails),
                'unmeasured': sum(1 for e in entries if e['verdict'] == 'unmeasured'),
                'fails_4_5_normal_text': sum(1 for e in fails if e['threshold'] >= 4.5),
                'fails_3_0_large_text': sum(1 for e in fails if e['threshold'] < 4.5),
                'translucent_text_skipped': skipped,
                'unparsed_colors': unparsed_n,
                'pixel_sampled': sum(1 for e in entries if e['pixel_sampled']),
                'worst_ratio': worst['ratio'] if worst else None,
                'worst_element': worst['path'] if worst else None}

    def _run(scheme):
        nav = _get_browser(preferred=browser)
        page, release = _pooled_page(nav, auth_state, color_scheme=scheme)
        try:
            try:
                _load_page(page, url, timeout * 1000)
            except _NavigationHTTPError:
                raise
            except Exception as error:  # noqa: BLE001 — timeout/network
                raise _NavigationLoadError(url, _first_line(error)) from error
            page.wait_for_timeout(300)
            return _pass(page)
        finally:
            release()

    try:
        entries, skipped, unparsed = _run('light')
    except (_NavigationHTTPError, _NavigationLoadError) as error:
        return error.report(lang)
    report = {'mode': 'contrast-walk', 'url': url, 'scheme': 'light',
              'checked': len(entries),
              'elements': entries,
              'summary': _summarize(entries, skipped, unparsed)}

    # suggestions for the worst flat-background fails (pixel zones have no
    # single background to suggest against — honest skip)
    fails = sorted((e for e in entries if e['verdict'] == 'fail' and not e['bg_image']),
                   key=lambda e: e['ratio'])
    for e in fails[:8]:
        s = _suggest(parse_color(e['color']), parse_color(e['bg']),
                     target=e['threshold'], lang=lang)
        if s:
            e['suggestion'] = s

    if dark:
        try:
            entries_d, skipped_d, _unp_d = _run('dark')
        except (_NavigationHTTPError, _NavigationLoadError) as error:
            return error.report(lang)
        report['dark'] = {'scheme': 'dark', 'checked': len(entries_d),
                          'elements': entries_d,
                          'summary': _summarize(entries_d, skipped_d, _unp_d)}
        light_fails = {e['path'] for e in entries if e['verdict'] == 'fail'}
        dark_fails = {e['path'] for e in entries_d if e['verdict'] == 'fail'}
        report['dark_delta'] = {
            'new_fails': sorted(dark_fails - light_fails)[:20],
            'resolved': sorted(light_fails - dark_fails)[:20],
            'note': ('a site that ignores prefers-color-scheme shows a zero '
                     'delta: same colors in both passes')}

    report['limits'] = (
        'Computed ratios cover effective background-color with alpha '
        'compositing; text over images/gradients is pixel-sampled '
        '(worst-case) up to the cap, the rest is declared unmeasured. Text '
        'in shadow DOM, canvas, video and pseudo-elements is not captured. '
        'A fail is a filter finding (1.4.3), not a verdict — judge the '
        'zone with contrast-dom.'
        if lang == 'en' else
        'Los ratios computados cubren background-color efectivo con '
        'composición alfa; el text_ sobre imágenes/gradientes se muestrea '
        'por píxeles (peor caso) hasta el tope y el resto se declara sin '
        'medir. El text_ en shadow DOM, canvas, vídeo y pseudo-elementos '
        'no se captura. Un fallo es un hallazgo de filtro (1.4.3), no un '
        'veredicto — juzga la zona con contrast-dom.')
    return report


def contrast_dom_main(argv):
    ap = argparse.ArgumentParser(description='Real text-over-anything contrast: screenshot + pixel sampling (auto-region); --walk = perceptual pass over every text element')
    ap.add_argument('url')
    ap.add_argument('--selector', help='CSS selector of the text element (required without --walk)')
    ap.add_argument('--walk', action='store_true',
                    help='perceptual pass over every rendered text element (per-element table + suggestions)')
    ap.add_argument('--max-walk', type=int, default=400, help='max elements collected per pass (default 400)')
    ap.add_argument('--max-sample', type=int, default=24, help='max image/gradient backgrounds pixel-sampled (default 24)')
    ap.add_argument('--dark', action='store_true', help='add a second pass under prefers-color-scheme: dark + delta')
    ap.add_argument('--text', help='text color (default: computed from the element)')
    ap.add_argument('--sample', type=int, default=4)
    ap.add_argument('--lang', default='en', choices=['en', 'es', 'pt-BR'])
    ap.add_argument('--timeout', type=int, default=45)
    a = ap.parse_args(argv)
    try:
        if a.walk:
            if not a.selector:
                res = contrast_walk(a.url, max_walk=a.max_walk, max_sample=a.max_sample,
                                    dark=a.dark, lang=a.lang, timeout=a.timeout)
            else:
                res = {'error': '--walk covers the whole page: drop --selector'}
        else:
            if not a.selector:
                res = {'error': 'need --selector ".hero h1" (or --walk for the whole page)'}
            else:
                res = contrast_dom(a.url, a.selector, text_color=a.text, sample=a.sample,
                                   lang=a.lang, timeout=a.timeout)
    except BrowserLaunchBlocked as exc:
        print(json.dumps(exc.report(), ensure_ascii=False))
        return 1
    except ImportError:
        print(json.dumps({'error': 'Playwright not installed'}))
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if isinstance(res, dict) and 'error' in res else 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('url')
    ap.add_argument('--lang', default='en', choices=['en', 'es', 'pt-BR'])
    ap.add_argument('--timeout', type=int, default=45)
    ap.add_argument('--browser', default='auto',
                    choices=['auto', 'chromium', 'firefox', 'webkit', 'chrome', 'msedge', 'chrome-beta', 'chrome-dev', 'chrome-canary', 'msedge-beta', 'msedge-dev', 'chromium-tip-of-tree'],
                    help='browser engine (auto = detect; the report stamps the one that actually ran)')
    a = ap.parse_args(argv)
    try:
        res = audit_dom_url(a.url, timeout=a.timeout, lang=a.lang, browser=a.browser)
    except BrowserLaunchBlocked as exc:
        print(json.dumps(exc.report(), ensure_ascii=False))
        return 1
    except ImportError:
        print(json.dumps({'error': 'Playwright not installed: pip install playwright && playwright install chromium'}))
        return 1
    except Exception as e:  # noqa: BLE001
        print(json.dumps({'error': str(e)}))
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if isinstance(res, dict) and 'error' in res else 0


def reflow_main(argv):
    ap = argparse.ArgumentParser(description='Layout perturbation probes: reflow 320px (1.4.10) or the WCAG text-spacing overrides (1.4.12)')
    ap.add_argument('url')
    ap.add_argument('--mode', default='reflow', choices=['reflow', 'text-spacing'],
                    help='reflow (default): 320px horizontal scroll. text-spacing: inject the WCAG 1.4.12 overrides and report only NEW clipping and NEW text overlap')
    ap.add_argument('--lang', default='en', choices=['en', 'es', 'pt-BR'])
    ap.add_argument('--timeout', type=int, default=45)
    ap.add_argument('--browser', default='auto',
                    choices=['auto', 'chromium', 'firefox', 'webkit', 'chrome', 'msedge', 'chrome-beta', 'chrome-dev', 'chrome-canary', 'msedge-beta', 'msedge-dev', 'chromium-tip-of-tree'])
    ap.add_argument('--auth-state', dest='auth_state',
                    help='Path to a Playwright storage_state JSON to audit behind login')
    a = ap.parse_args(argv)
    try:
        res = audit_reflow(a.url, timeout=a.timeout, lang=a.lang, browser=a.browser,
                           auth_state=a.auth_state, mode=a.mode)
    except BrowserLaunchBlocked as exc:
        print(json.dumps(exc.report(), ensure_ascii=False))
        return 1
    except ImportError:
        print(json.dumps({'error': 'Playwright not installed'}))
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if isinstance(res, dict) and 'error' in res else 0


def forms_main(argv):
    ap = argparse.ArgumentParser(description='Form errors: fill invalid + submit + judge (3.3.1/3.3.3)')
    ap.add_argument('url')
    ap.add_argument('--lang', default='en', choices=['en', 'es', 'pt-BR'])
    ap.add_argument('--timeout', type=int, default=45)
    ap.add_argument('--browser', default='auto',
                    choices=['auto', 'chromium', 'firefox', 'webkit', 'chrome', 'msedge', 'chrome-beta', 'chrome-dev', 'chrome-canary', 'msedge-beta', 'msedge-dev', 'chromium-tip-of-tree'])
    a = ap.parse_args(argv)
    try:
        res = audit_forms(a.url, timeout=a.timeout, lang=a.lang, browser=a.browser)
    except BrowserLaunchBlocked as exc:
        print(json.dumps(exc.report(), ensure_ascii=False))
        return 1
    except ImportError:
        print(json.dumps({'error': 'Playwright not installed'}))
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if isinstance(res, dict) and 'error' in res else 0


def kbd_main(argv):
    ap = argparse.ArgumentParser(description='Trampas de teclado (2.1.2) con Tab real')
    ap.add_argument('url')
    ap.add_argument('--lang', default='en', choices=['en', 'es', 'pt-BR'])
    ap.add_argument('--max-steps', type=int, default=60)
    ap.add_argument('--browser', default='auto',
                    choices=['auto', 'chromium', 'firefox', 'webkit', 'chrome', 'msedge', 'chrome-beta', 'chrome-dev', 'chrome-canary', 'msedge-beta', 'msedge-dev', 'chromium-tip-of-tree'])
    a = ap.parse_args(argv)
    try:
        res = audit_keyboard(a.url, max_steps=a.max_steps, lang=a.lang, browser=a.browser)
    except BrowserLaunchBlocked as exc:
        print(json.dumps(exc.report(), ensure_ascii=False))
        return 1
    except ImportError:
        print(json.dumps({'error': 'Playwright not installed'}))
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if isinstance(res, dict) and 'error' in res else 0


def hover_main(argv):
    # the same audit the MCP tool a11y_hover runs (audit_hover, verbatim) —
    # 1.4.13 Content on Hover or Focus: do tooltips dismiss on Escape?
    ap = argparse.ArgumentParser(description='Tooltip dismissibility (1.4.13): hover + Escape, real browser')
    ap.add_argument('url')
    ap.add_argument('--lang', default='en', choices=['en', 'es', 'pt-BR'])
    ap.add_argument('--timeout', type=int, default=45)
    ap.add_argument('--browser', default='auto',
                    choices=['auto', 'chromium', 'firefox', 'webkit', 'chrome', 'msedge', 'chrome-beta', 'chrome-dev', 'chrome-canary', 'msedge-beta', 'msedge-dev', 'chromium-tip-of-tree'])
    ap.add_argument('--auth-state', dest='auth_state',
                    help='Path to a Playwright storage_state JSON to audit behind login')
    a = ap.parse_args(argv)
    try:
        res = audit_hover(a.url, timeout=a.timeout, lang=a.lang, auth_state=a.auth_state,
                           browser=a.browser)
    except BrowserLaunchBlocked as exc:
        print(json.dumps(exc.report(), ensure_ascii=False))
        return 1
    except ImportError:
        print(json.dumps({'error': 'Playwright not installed'}))
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if isinstance(res, dict) and 'error' in res else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
