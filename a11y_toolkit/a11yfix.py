#!/usr/bin/env python3
"""Deterministic autofix — ONLY provably safe corrections.

The industry lesson (overlay vendors, the accessiBe FTC fine): fixing
accessibility by injecting guesses ends in fines. This module does the
opposite: a short closed list of transformations where the correct fix is
UNIQUE and verifiable, and for everything else an honest "not touched —
here is what it would take".

Transformations (closed, auditable list):
  1. viewport        — removes user-scalable=no/0 and maximum-scale<2 (1.4.4).
  2. autocomplete    — adds the deterministic token to inputs that require it
                       (1.3.5): type=email→email, tel→tel, url→url, and name/id
                       matching the personal-data pattern (name, postal-code…).
  3. <html> lang     — ONLY if missing and the caller provides --lang.
  4. empty <title>   — ONLY if the caller provides --title.

Everything else (alt, contrast, accessible names…) requires human or agent
judgment: listed under "no_aplicados" with the remediation.

CLI:
  a11yfix.py --file page.html [--lang es] [--title "T"] [-o fixed.html]
"""

import argparse
import html as _html
from html.parser import HTMLParser
import json
import re
import sys

from .a11yaudit import audit_html

from . import a11yi18n
# token autocomplete por type de input (determinista por especificación)
_TOKEN_BY_TYPE = {'email': 'email', 'tel': 'tel', 'url': 'url'}
# token por pista de name/id (mismas pistas que usa el auditor 1.3.5)
_TOKEN_BY_HINT = [
    (re.compile(r'postal|zip|cp\b', re.I), 'postal-code'),
    (re.compile(r'street|direccion|address|calle', re.I), 'street-address'),
    (re.compile(r'ciudad|city', re.I), 'address-level2'),
    (re.compile(r'country|pais', re.I), 'country-name'),
    (re.compile(r'organi[sz]ation|company|empresa', re.I), 'organization'),
    (re.compile(r'phone|telefono|\btel\b', re.I), 'tel'),
    (re.compile(r'email|correo', re.I), 'email'),
    (re.compile(r'(?:^|\s)(?:full[-_]?name|nombre[-_]?completo)(?=\s|$)', re.I), 'name'),
]

_RE_TAG_Q = r'(?:[^>\"\']|\"[^\"]*\"|\'[^\']*\')*'
_RE_FIELD = re.compile(r'<input(?=[\s/>])' + _RE_TAG_Q + r'>|<(select|textarea)(?=[\s/>])' + _RE_TAG_Q + r'>.*?</\1\s*>', re.I | re.S)
_RE_FORM_BLOCK = re.compile(r'<form(?=[\s/>]).*?</form>', re.S | re.I)

_PHRASES = a11yi18n.pair('fix')  # locales/<lang>.json — community-editable
# etiquetas de `applied[].fix` en el idioma del informe. No caben en `fix`: sus
# claves son las frases que consume el JS (test_naming §7 las pinea contra
# _JS_PHRASES). `lang` aquí también es el idioma que se escribe en <html>: un
# código sin etiquetas propias (None, "gl"…) cae a inglés, igual que hoy.
_LABELS = a11yi18n.pair('fix_labels')


def _label(lang, key, **fmt):
    return _LABELS.get(lang, _LABELS['en'])[key].format(**fmt)

_JS_PHRASES = """<script>
(function(){
  var F = {req:%(req)s,email:%(email)s,url:%(url)s,num:%(num)s,between:%(between)s,short:%(short)s,pattern:%(pattern)s};
  function sug(el){var v=el.validity;if(!v)return '';
    if(v.valueMissing)return F.req;
    if(v.typeMismatch){if(el.type==='email')return F.email;if(el.type==='url')return F.url;if(el.type==='number')return F.num;}
    if(v.rangeUnderflow||v.rangeOverflow)return F.between.replace('%%a',el.min).replace('%%b',el.max);
    if(v.tooShort)return F.short.replace('%%n',el.minLength);
    if(v.patternMismatch)return el.pattern?F.pattern.replace('%%p',el.pattern):F.req;
    return '';}
  document.querySelectorAll('form[data-a11yfx]').forEach(function(f){
    // la BURBUJA nativa no se anuncia a lectores: la capa la sustituye
    // replicando su SEMÁNTICA exacta (revisión externa, 3ª pasada: la capa
    // anterior cambiaba QUÉ envíos eran posibles). OJO: noValidate=true se
    // REFLEJA al atributo novalidate — el estado nativo se captura ANTES
    var nativo=f.hasAttribute('novalidate');
    f.noValidate=true;
    f.addEventListener('submit',function(ev){
      // 1) novalidate ORIGINAL en el form: el envío pasa sin validar (nativo)
      if(nativo)return;
      // 2) formnovalidate en el SUBMITTER (el botón «Guardar borrador»):
      // ese envío NO valida (como nativo) — la capa lo bloqueaba
      var sub=ev.submitter;
      if(sub&&sub.formNoValidate)return;
      var first=null;
      // 3) f.elements: TODOS los controles del form, incluidos los
      // asociados con form= FUERA del árbol (querySelectorAll descendiente
      // los saltaba y validaba envíos con campos vacíos)
      Array.prototype.forEach.call(f.elements,function(el){
        var id=el.getAttribute('data-a11yfx-err'),msg=id?document.getElementById(id):null;
        if(!el.checkValidity()){var t=sug(el)||el.validationMessage||'';
          el.setAttribute('aria-invalid','true');
          if(msg){msg.hidden=false;msg.textContent=t;}
          if(!first)first=el;
        }else{el.removeAttribute('aria-invalid');if(msg){msg.hidden=true;msg.textContent='';}}
      });
      if(first){ev.preventDefault();first.focus();}
    });
  });
  document.addEventListener('input',function(ev){var el=ev.target;
      if(!el.getAttribute||!el.form||!el.form.hasAttribute('data-a11yfx'))return;
      var id=el.getAttribute('data-a11yfx-err');if(!id)return;
      if(el.checkValidity()){el.removeAttribute('aria-invalid');var m=document.getElementById(id);
        if(m){m.hidden=true;m.textContent='';}}
  });
})();
</script>"""

_RE_INPUT = re.compile(r'<input(?=[\s/>])' + _RE_TAG_Q + r'>', re.I)
_RE_HTML_TAG = re.compile(r'<html\b(' + _RE_TAG_Q + r')>', re.I)
# etiqueta de idioma de página tipo BCP-47 (F14): el valor se valida ANTES de
# tocar el HTML — el rechazo silencioso dejaba al usuario sin saber que su
# etiqueta nunca se aplicó
_PAGE_LANG_RE = re.compile(r'[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*')
_RE_TITLE = re.compile(r'<title>\s*</title>', re.I)


# Locate quoted values within one parser-confirmed start tag. Consume each
# attribute as a unit so a quoted example cannot masquerade as content.
_TAG_ATTR = re.compile(
    r"""\s+([^\s=/>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?""")


def _viewport_edit(raw, attrs):
    """Return a replacement only for an unambiguous quoted content value."""
    parsed = dict(attrs)
    if len(parsed) != len(attrs):
        return None
    pos = len('<meta')
    while match := _TAG_ATTR.match(raw, pos):
        pos = match.end()
        if match[1].lower() != 'content':
            continue
        group = 2 if match[2] is not None else 3
        value = match[group]
        if not value or value != parsed.get('content'):
            return None
        clean, removed = _clean_viewport(value)
        if not removed:
            return None
        start, stop = match.span(group)
        return (raw[:start] + clean + raw[stop:] if clean else ''), removed
    return None


def _clean_viewport(content):
    parts = [p.strip() for p in content.split(',') if p.strip()]
    removed = []
    clean = []
    for p in parts:
        if re.fullmatch(r'user-scalable\s*=\s*(no|0)', p, re.I):
            removed.append(p)
            continue
        m = re.fullmatch(r'maximum-scale\s*=\s*([0-9]+(?:\.[0-9]*)?|\.[0-9]+)', p, re.I)
        if m and float(m.group(1)) < 2:
            removed.append(p)
            continue
        clean.append(p)
    return ', '.join(clean), removed


def _drop_selfclose(base):
    """A slash attached to a bare value belongs to the value."""
    if not base.endswith('/'):
        return base
    tag = re.match(r'<[a-zA-Z]+', base)
    if not tag:
        return base
    pos = tag.end()
    while attr := _TAG_ATTR.match(base, pos):
        pos = attr.end()
    if base[pos:].strip() == '/':
        return base[:-1].rstrip()
    return base


class _ProtectedHTML(HTMLParser):
    """Locate opaque source ranges. Never serialize or normalize user data."""

    CDATA_CONTENT_ELEMENTS = ('script', 'style', 'xmp', 'iframe', 'noembed',
                              'noframes', 'textarea', 'title')
    RCDATA_CONTENT_ELEMENTS = ()

    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.lines = [0] + [m.end() for m in re.finditer('\n', source)]
        self.ranges = []
        self.scripts = []
        self.inputs = {}
        self.template_depth = 0
        self.id_counts = {}
        self.viewport = None
        self.pending = None
        self.feed(source)
        self.close()
        if self.template_depth:
            self.ranges.append((self.template_start, len(source)))
        elif self.pending:
            self.ranges.append((self.pending[1], len(source)))

    def source_position(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag, attrs):
        start = self.source_position()
        raw = self.get_starttag_text()
        if tag == 'template':
            if not self.template_depth:
                self.template_start = start
            self.template_depth += 1
        if self.template_depth:
            return
        parsed = dict(reversed(attrs))
        identifier = parsed.get('id')
        if identifier:
            self.id_counts[identifier] = self.id_counts.get(identifier, 0) + 1
        if tag == 'meta':
            if (parsed.get('name') or '').lower() == 'viewport':
                self.viewport = (start, raw, attrs)
                self.ranges.append((start, start + len(raw)))
                return
        if tag in self.CDATA_CONTENT_ELEMENTS:
            self.pending = (tag, start, start + len(raw))
        elif tag == 'plaintext':
            raise ValueError('ambiguous plaintext boundary')
        elif '<' in raw[1:]:
            self.ranges.append((start, start + len(raw)))
        elif tag == 'input':
            # HTML keeps the first occurrence of duplicate attributes.
            self.inputs[raw] = parsed

    def handle_startendtag(self, tag, attrs):
        if tag in self.CDATA_CONTENT_ELEMENTS:
            raise ValueError('ambiguous self-closing raw text')
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if self.template_depth:
            if tag == 'template':
                self.template_depth -= 1
                if not self.template_depth:
                    self.ranges.append((self.template_start, self.source.index('>', self.source_position()) + 1))
            return
        if not self.pending or self.pending[0] != tag:
            return
        _, start, body = self.pending
        self.pending = None
        end = self.source_position()
        if tag == 'textarea' and '<' not in self.source[start + 1:body]:
            if body < end:
                self.ranges.append((body, end))
        elif tag != 'title' or self.source[body:end].strip():
            stop = self.source.index('>', end) + 1
            self.ranges.append((start, stop))
            if tag == 'script':
                self.scripts.append(self.source[start:stop])

    def handle_comment(self, data):
        if self.template_depth:
            return
        start = self.source_position()
        stop = start + 4 + len(data)
        if self.source[stop:stop + 3] != '-->':
            raise ValueError('ambiguous comment boundary')
        self.ranges.append((start, stop + 3))


def _attrs(tag_html):
    """Parse a single input using the same attribute rules as autofix."""
    return _ProtectedHTML(tag_html).inputs.get(tag_html, {})


def autofix(html_text, lang=None, title=None, url='(html)', form_errors=True, page_lang=None):
    """Aplica los arreglos seguros. Devuelve fixed_html + aplicados + no-aplicados."""
    applied = []
    if page_lang:
        page_lang = page_lang.strip()
        if not _PAGE_LANG_RE.fullmatch(page_lang):
            # F14: una etiqueta inválida es un ERROR visible, no un silencio —
            # el usuario tiene que saber que su idioma de página no se aplicó
            return {'fixed_html': html_text, 'applied': [], 'not_applied': [],
                    'error': _label(lang, 'page_lang_invalid', value=page_lang[:32])}
    report = audit_html(html_text, url, lang=lang)
    if report.get('error'):
        return {'fixed_html': html_text, 'applied': [], 'not_applied': [], 'error': report['error']}

    # Keep textarea boundaries available for the form error layer.
    try:
        protected = _ProtectedHTML(html_text)
    except (ValueError, AssertionError, IndexError):
        protected = None
    prefix = '\x00A11YFXMASK'
    if protected is None or prefix in html_text:
        return {'fixed_html': html_text, 'applied': [], 'not_applied': [],
                'error': _label(lang, 'unsafe_source')}
    _scripts_raw = protected.scripts
    originals, parts, cursor = [], [], 0
    for start, end in protected.ranges:
        parts.extend((html_text[cursor:start], f'{prefix}{len(originals)}\x00'))
        original = html_text[start:end]
        if protected.viewport and protected.viewport[0] == start:
            edit = _viewport_edit(*protected.viewport[1:])
            if edit:
                replacement, removed = edit
                # Deleting the last meta may expose an earlier restriction.
                candidate = html_text[:start] + replacement + html_text[end:]
                checked = audit_html(candidate, url, lang=lang)
                if not checked.get('error') and not any(
                        f['signal'] in ('zoom_no', 'zoom_max') for f in checked['findings']):
                    original = replacement
                    applied.append({'signal': 'zoom_no',
                                    'fix': _label(lang, 'viewport', removed=', '.join(removed))})
        originals.append(original)
        cursor = end
    fixed = ''.join(parts) + html_text[cursor:]

    # 2. autocomplete determinista (1.3.5)
    n_ac = 0

    def _input_fix(mtag):
        nonlocal n_ac
        tag = mtag.group(0)
        a = protected.inputs.get(tag)
        if a is None or 'autocomplete' in a:
            return tag
        kind = (a.get('type') or 'text').lower()
        token = _TOKEN_BY_TYPE.get(kind)
        if not token:
            hint = (a.get('name') or '') + ' ' + (a.get('id') or '')
            if kind != 'text':
                return tag
            for rx, tok in _TOKEN_BY_HINT:
                if rx.search(hint):
                    token = tok
                    break
        if not token:
            return tag
        n_ac += 1
        # la barra de autocierre no es un atributo: quitarla ANTES de inyectar
        # (`<input .../  autocomplete>` sería markup inválido)
        return _drop_selfclose(tag[:-1].rstrip()) + f' autocomplete="{token}">'
    fixed = _RE_INPUT.sub(_input_fix, fixed)
    if n_ac:
        applied.append({'signal': 'autocomplete',
                          'fix': _label(lang, 'autocomplete', n=n_ac)})

    # 3. lang de <html> (solo si falta y lo dan); BCP-47 validado ARRIBA y
    #    escapado: este toolkit ESCRIBE HTML, no puede ser vector de inyección
    if page_lang:
        m = _RE_HTML_TAG.search(fixed)
        if m:
            # atributo lang REAL (límite de atributo vía lookbehind: xml:lang=,
            # data-lang= no cuentan) y con valor NO vacío (lang="" no cumple
            # 3.1.1) — antes un simple 'lang=' in attr casaba con cualquiera
            lm = re.search(r'(?<![\w:.\-])lang\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))',
                           m.group(1), re.I)
            lval = next((g for g in (lm.groups() if lm else ()) if g is not None), '')
            if not lval.strip():
                new_lang = _html.escape(page_lang)
                if lm is None:   # no hay lang: se antepone
                    fixed = (fixed[:m.start()] + f'<html lang="{new_lang}"' + m.group(1) + '>'
                             + fixed[m.end():])
                else:            # lang="": se RELLENA el existente, nunca duplicar
                    attrs = m.group(1)[:lm.start()] + f'lang="{new_lang}"' + m.group(1)[lm.end():]
                    fixed = fixed[:m.start()] + '<html' + attrs + '>' + fixed[m.end():]
                applied.append({'signal': 'lang_missing',
                                  'fix': _label(lang, 'lang', code=page_lang)})

    # 4. title (solo si vacío y lo dan); escapado por la misma razón
    if title and _RE_TITLE.search(fixed):
        fixed = _RE_TITLE.sub(lambda _m: f'<title>{_html.escape(title)}</title>', fixed, count=1)
        applied.append({'signal': 'title_missing', 'fix': _label(lang, 'title')})

    # 4b. form errors: accessible error layer (3.3.1 + 3.3.3 from attributes)
    # B-02 (auditoría 24-dic): el guard viejo buscaba la subcadena 'a11yfx'
    # en TODO el documento — un <p>a11yfx</p> en el contenido apagaba la
    # capa. El marcador real es el ATRIBUTO en el <form> que esta capa
    # inyecta; el texto de página jamás cuenta.
    if form_errors and '<form' in fixed.lower() \
            and not re.search(r'<form\b[^>]*\ba11yfx\b', fixed, re.I):
        # el guard mira los <script> ORIGINALES (_scripts_raw): en `fixed` ya
        # están enmascarados y findall no vería nada — la capa se inyectaba
        # aunque la página ya hiciera setCustomValidity/aria-invalid
        if not any(('aria-invalid' in s or 'setCustomValidity' in s) for s in _scripts_raw):
            import json as _json
            state = {'fields': 0}

            def _attributes(opening, tag):
                pos = len(tag) + 1
                attrs = {}
                while match := _TAG_ATTR.match(opening, pos):
                    key = match[1].lower()
                    if key in attrs:
                        return None
                    attrs[key] = match
                    pos = match.end()
                return attrs if opening[pos:].strip() in ('>', '/>') else None

            def _value(match):
                return _html.unescape(next((v for v in match.groups()[1:] if v is not None), ''))

            def _process_field(elem, parent):
                start = re.match(r'<(input|textarea|select)(?=[\s/>])' + _RE_TAG_Q + '>', elem, re.I)
                if not start:
                    return elem
                tag, opening = start[1].lower(), start[0]
                attrs = _attributes(opening, tag)
                if attrs is None or {'disabled', 'data-a11yfx-err'} & attrs.keys():
                    return elem
                kind = _value(attrs['type']).lower() if tag == 'input' and 'type' in attrs else ''
                if kind in ('hidden', 'reset', 'submit', 'button', 'image'):
                    return elem
                if 'readonly' in attrs and tag != 'select' and kind not in ('checkbox', 'radio', 'file'):
                    return elem
                constraints = {'required', 'pattern', 'minlength', 'maxlength', 'min', 'max', 'step'}
                if not constraints.intersection(attrs) and kind not in (
                        'email', 'url', 'number', 'tel', 'date', 'time', 'datetime-local', 'month', 'week'):
                    return elem
                owner = owners.get(_value(attrs['form'])) if 'form' in attrs else parent
                if owner is None:
                    return elem
                active.add(owner)
                state['fields'] += 1
                fid = "a11yfx-e-%d-%d" % (owner + 1, state['fields'])
                desc = attrs.get('aria-describedby')
                suffix = ' data-a11yfx-err="%s"' % fid
                if desc:
                    refs = _html.escape(_value(desc).strip(), quote=True)
                    merged = (refs + ' ' if refs else '') + fid
                    opening = (opening[:desc.start()] + ' aria-describedby="' + merged + '"'
                               + opening[desc.end():])
                else:
                    suffix += ' aria-describedby="%s"' % fid
                opening = _drop_selfclose(opening[:-1].rstrip()) + suffix + '>'
                layer = '\n<p class="a11yfx-err" id="%s" hidden></p>' % fid
                return opening + elem[start.end():] + layer

            # Resolve explicit form owners before changing any source offsets.
            forms, owners = [], {}
            for block in _RE_FORM_BLOCK.finditer(fixed):
                start = re.match(r'<form(?=[\s/>])' + _RE_TAG_Q + r'>', block[0], re.I)
                if not start:
                    continue
                attrs = _attributes(start[0], 'form')
                if attrs is None or 'data-a11yfx' in attrs or 'novalidate' in attrs:
                    continue
                if 'onsubmit' in attrs and _value(attrs['onsubmit']).strip().lower() not in (
                        'return false', 'return!1', 'return !1'):
                    continue
                forms.append((block.start(), block.end(), start[0]))
                if 'id' in attrs:
                    key = _value(attrs['id'])
                    if key and protected.id_counts.get(key) == 1:
                        owners[key] = len(forms) - 1

            active = set()
            edits = []
            index = 0
            for field in _RE_FIELD.finditer(fixed):
                while index < len(forms) and field.start() >= forms[index][1]:
                    index += 1
                parent = index if index < len(forms) and field.start() > forms[index][0] else None
                replacement = _process_field(field[0], parent)
                if replacement != field[0]:
                    edits.append((field.start(), field.end(), replacement))
            for owner in active:
                pos, _, opening = forms[owner]
                edits.append((pos, pos + len(opening), opening[:-1] + ' data-a11yfx>'))
            if edits:
                chunks, cursor = [], 0
                for begin, end, replacement in sorted(edits):
                    if begin < cursor:
                        return {'fixed_html': html_text, 'applied': [], 'not_applied': [],
                                'error': _label(lang, 'unsafe_source')}
                    chunks.extend((fixed[cursor:begin], replacement))
                    cursor = end
                fixed = ''.join(chunks) + fixed[cursor:]
            if state['fields']:
                fr = _PHRASES.get(lang, _PHRASES['en'])
                js = _JS_PHRASES % {k: _json.dumps(v) for k, v in fr.items()}
                # case-insensitive: </BODY> perdía el JS y `applied` seguía
                # declarando la capa (aria-describedby colgantes). Y sin
                # </body> EN ABSOLUTO (fragmento): el script va al FINAL —
                # declarar la capa sin insertarla dejaba referencias rotas
                _antes = fixed
                fixed = re.sub(r'</body\s*>', lambda _mb: js + '\n' + _mb.group(0),
                               fixed, count=1, flags=re.I)
                if fixed == _antes:
                    fixed = fixed.rstrip('\n') + '\n' + js + '\n'
                applied.append({'signal': 'form_error_missing',
                                'fix': _label(lang, 'form_errors', forms=len(active),
                                              fields=state['fields'])})

    # 5. lo que NO se toca — honestidad operativa (bilingüe: el report y los
    # remediation ya llegan en `lang`; el why_not también debe)
    do_not_touch = _DO_NOT_TOUCH.get(lang, _DO_NOT_TOUCH['en'])
    if title:
        reason = {
            'en': 'Only an existing empty title element can be filled safely.',
            'es': 'Solo se puede rellenar un elemento title vacío ya existente.',
            'pt-BR': 'Só é possível preencher um elemento title vazio já existente.',
        }
        do_not_touch = dict(do_not_touch, title_missing=reason.get(lang, reason['en']))
    already = {a['signal'] for a in applied}
    not_applied = []
    seen = set()
    for h in report.get('findings', []):
        signal = h['signal']
        if signal in do_not_touch and signal not in seen and signal not in already:
            seen.add(signal)
            not_applied.append({'signal': signal, 'criterion': h['criterion'],
                                 'why_not': do_not_touch[signal],
                                 'remediation': h['remediation']})

    tokens = re.compile(prefix + r'([0-9]+)\x00')
    if tokens.findall(fixed) != [str(i) for i in range(len(originals))]:
        return {'fixed_html': html_text, 'applied': [], 'not_applied': [],
                'error': _label(lang, 'unsafe_source')}
    fixed = tokens.sub(lambda m: originals[int(m[1])], fixed)
    result = {'fixed_html': fixed, 'applied': applied, 'not_applied': not_applied}
    return result


_DO_NOT_TOUCH = {
    'en': {
        'img_no_alt': 'we cannot know if the image is decorative: alt="" vs descriptive is a human call',
        'ctrl_name': 'the accessible name requires knowing what the control does',
        'field_label': 'the label text is dictated by the content',
        'contrast_fail': 'picking the new color is a design decision (use a11y_suggest_color)',
        'target_small': 'needs a layout redesign',
        'list_structure': 'rebuilding the markup requires understanding the structure',
    },
    'es': {
        'img_no_alt': 'no podemos saber si la imagen es decorativa: alt="" vs descriptivo es decisión humana',
        'ctrl_name': 'el nombre accesible exige saber qué hace el control',
        'field_label': 'el texto de la etiqueta lo dicta el contenido',
        'contrast_fail': 'elegir el nuevo color es decisión de diseño (usa a11y_suggest_color)',
        'target_small': 'exige rediseñar el layout',
        'list_structure': 'reconstruir el marcado exige entender la estructura',
    },
}


def _star_nudge_once():
    """Thank the operator once per machine after a real fix lands — never in
    CI, never blocking, silence with A11Y_NO_STAR_NUDGE=1. The marker lives in
    the system temp dir (never the user's home: the filesystem-boundary pin in
    test_solido applies), so a cleaned tmp dir may show it again — that is the
    honest maximum without telemetry."""
    import os
    if os.environ.get('A11Y_NO_STAR_NUDGE'):
        return
    if any(os.environ.get(k) for k in ('CI', 'GITHUB_ACTIONS', 'GITLAB_CI',
                                       'CONTINUOUS_INTEGRATION', 'TF_BUILD')):
        return
    import tempfile
    marker = os.path.join(tempfile.gettempdir(), 'a11y-toolkit-star-nudge')
    try:
        if os.path.exists(marker):
            return
        with open(marker, 'w', encoding='utf-8') as fh:
            fh.write('thanked\n')
    except OSError:
        return
    print('If a11y-toolkit saved you time, a star helps other auditors find '
          'it: github.com/kinti/achander  (shown once; '
          'A11Y_NO_STAR_NUDGE=1 silences)', file=sys.stderr)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--file', required=True)
    ap.add_argument('--lang', default='en', choices=['en', 'es', 'pt-BR'],
                    help='language for applied/not_applied messages (en default)')
    ap.add_argument('--page-lang', dest='page_lang',
                    help='document language to set on <html> when the page lacks one (3.1.1); only if provided')
    ap.add_argument('--title')
    ap.add_argument('-o', '--out')
    a = ap.parse_args(argv)
    if a.page_lang and not _PAGE_LANG_RE.fullmatch(a.page_lang.strip()):
        ap.error(f"--page-lang must be a BCP-47 style tag (es, pt-BR, gl-ES): {a.page_lang[:32]!r}")
    try:
        with open(a.file, encoding='utf-8', newline='') as f:
            html_text = f.read()
    except (OSError, UnicodeError) as e:
        print(json.dumps({'error': f'could not read {a.file}: {e}'}))
        return 1
    res = autofix(html_text, lang=a.lang, title=a.title, url=a.file, page_lang=a.page_lang)
    if a.out:
        with open(a.out, 'w', encoding='utf-8', newline='') as f:
            f.write(res['fixed_html'])
        print(json.dumps({'file': a.out, 'applied': res['applied'],
                          'not_applied': res['not_applied'],
                          **({'error': res['error']} if res.get('error') else {})},
                         ensure_ascii=False, indent=1))
        # human-facing thank-you goes to stderr AFTER the JSON: piped stdout
        # stays machine-parseable, and only a real fix (a file written) asks
        # B-07: jamás sobre un resultado con error
        if not res.get('error'):
            _star_nudge_once()
    else:
        print(res['fixed_html'])
        if res.get('error'):
            print(json.dumps({'error': res['error']}, ensure_ascii=False), file=sys.stderr)
    # los arreglos deterministas se aplicaron; el error dice que `not_applied`
    # no pudo calcularse — estado de error visible, no un verde incompleto
    return 1 if res.get('error') else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
