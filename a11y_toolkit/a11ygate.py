#!/usr/bin/env python3
"""a11y gate — the write-time guard: stop accessibility failures at birth.

The audit-after-the-fact model has a fixed flaw: it arrives after the code
was saved. This gate lives where failures are BORN — in the AI client's
write path. `a11ytoolkit init` installs a client hook (Claude Code
PreToolUse) so every save of a user-facing file runs the audit against the
git HEAD version: only NEW high/medium findings refuse the write; low
severity and known issues are warnings. The AI holding the pen has the
remediation and the element right there — the fix happens in the same
second the failure would have been born.

Honesty, as everywhere: the gate audits what the engine sees (part of
WCAG) — a filter, not a conformance verdict, and it says so in every
refusal. A11Y_GATE=off disables it. Two failures, two answers: an
unreadable hook PAYLOAD fails open (there is nothing to judge), but an
engine ERROR on a real save fails CLOSED — decision `error`, never
`allow` (a page over 3 MB used to pass as verified with an image
without alt). A11Y_LANG=es answers in Spanish.

Output:
  verdict(old, new, path) -> {decision, blocked[], warnings[], counts...}
                            or {decision: 'error', failed, error, note}
  guard_hook(payload)     -> (exit_code, stderr)   # Claude Code protocol

CLI:
  a11ytoolkit guard --file index.html          # 0 allow / 2 block / 1 error
  a11ytoolkit guard --hook                     # stdin JSON -> exit protocol
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from .a11yaudit import (audit_html, normalize_signal, incomplete_measurement,
                         compute_score, FRAGMENT_DOC_SIGNALS, FRAGMENT_EXTENSIONS)
from .a11ybudget import _instance_delta, _page_index

# A-02/M-18: una sola fuente de verdad — las extensiones y las señales de
# documento del modo fragmento viven en a11yaudit (el CLI --file las usa ya).
# ('.html', '.htm', '.css') van aparte: documento y silencio honesto.
USER_SUFFIXES = ('.html', '.htm', '.css') + FRAGMENT_EXTENSIONS
BLOCKING = {'high', 'medium'}
_SEV_ORDER = {'high': 0, 'medium': 1, 'low': 2}
_LIST_CAP = 6
_FOOT = ('the gate audits what the engine sees — a filter, not a '
         'conformance verdict · disable: A11Y_GATE=off')
_FOOT_ES = ('el gate audita lo que el motor ve — un filtro, no un veredicto '
            'de conformidad · desactivar: A11Y_GATE=off')
# el gate NO PUDO auditar: falla cerrado (jamás `allow`) y dice por qué
_ERROR_MSG = {
    'en': {'note': ('the gate could not audit this save: nothing is verified. '
                    'Fix the cause below or bypass the gate for this save with '
                    'A11Y_GATE=off'),
           'side': {'new': 'saved content', 'old': 'git HEAD version'}},
    'es': {'note': ('el gate no pudo auditar este guardado: nada está verificado. '
                    'Corrige la causa de abajo o salta el gate para este guardado '
                    'con A11Y_GATE=off'),
           'side': {'new': 'contenido guardado', 'old': 'versión de git HEAD'}},
}


def _lang(lang):
    return lang if lang in _ERROR_MSG else 'en'


def is_user_facing(path):
    return bool(path) and path.lower().endswith(USER_SUFFIXES)


def _counts(findings):
    """(normalized signal, criterion code) → occurrences."""
    out = {}
    for h in findings:
        key = (normalize_signal(h.get('signal', '')),
               (h.get('criterion') or '').split(' ')[0])
        out[key] = out.get(key, 0) + 1
    return out


def old_version(path, project='.'):
    """Read the repository-relative HEAD blob. An untracked file starts empty."""
    def git(*args):
        return subprocess.run(['git', '--literal-pathspecs', *args], cwd=project,
                              capture_output=True, timeout=10)
    try:
        top = git('rev-parse', '--show-toplevel')
        if top.returncode:
            return '' if not any((d / '.git').exists() for d in
                                 (Path(project).resolve(), *Path(project).resolve().parents)) else None
        root = Path(os.fsdecode(top.stdout.rstrip(b'\n')))
        target = Path(os.path.abspath(os.path.join(os.path.realpath(project), path)))
        if not target.is_relative_to(root):
            # External editor buffers are not tracked by this repository.
            return ''
        relative = target.relative_to(root).as_posix()
        found = git('ls-tree', '-z', '--full-tree', 'HEAD', '--', relative)
        if found.returncode:
            # Empty repositories do not yet have a baseline.
            return '' if git('rev-parse', '--verify', 'HEAD').returncode and not git('show-ref').stdout else None
        if not found.stdout:
            return ''
        shown = git('show', 'HEAD:' + relative)
        return shown.stdout.decode('utf-8', 'replace') if shown.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _against_head(path, content, lang):
    old = old_version(path)
    if old is None:
        return {'decision': 'error', 'path': path, 'failed': 'old', 'lang': lang,
                'error': 'No se pudo leer HEAD' if lang == 'es' else 'Could not read HEAD',
                'note': _ERROR_MSG[lang]['note'], 'blocked': [], 'warnings': []}
    return verdict(old, content, path, lang=lang)


def verdict(old_content, new_content, path='(file)', lang='en'):
    """Compare findings in OLD (git HEAD) vs NEW (the save in flight).

    Compare instances using the budget matcher, including growth within
    a known kind. New high/medium instances refuse the save. Returns {decision, blocked[],
    warnings[], known, before, after, score}; if the engine cannot audit
    either side: {decision: 'error', failed: 'new'|'old', error, note}."""
    lang = _lang(lang)
    # An empty side means "no file at HEAD" (new/untracked) or an empty save:
    # it contributes NO findings. Auditing '' would report phantom findings
    # (lang_missing, title_missing, no_bypass, no_headings) and a brand-new
    # file missing only <html lang>/<title> would be allowed as "known".
    # A-02 (auditoría 24-dic): un fragmento NO es un documento. El gate de
    # CI (audit_changed) nunca auditó css/jsx/vue como HTML; el gate de
    # escritura sí y bloqueaba guardar un styles.css por lang/title de
    # página. CSS aún no tiene reglas propias: silencio honesto. Plantillas
    # y componentes (.tsx/.jsx/.vue/.svelte/...): modo FRAGMENTO — señales
    # de elemento sí, señales de documento (idioma, título, bypass,
    # encabezados de página, meta refresh) fuera.
    _lname = (path or '').lower()
    _is_css = _lname.endswith('.css')
    _is_doc = _lname.endswith(('.html', '.htm'))
    # la lista vive en a11yaudit desde M-18 (el CLI --file la comparte)
    _FRAG_DOC_SIGNALS = FRAGMENT_DOC_SIGNALS

    def _audit_side(content, side):
        if content is None or not content.strip():
            return {'findings': []}
        if _is_css:
            return {'findings': []}
        report = audit_html(content, url=f'({side}) {path}', lang=lang)
        if not _is_doc:
            kept = [f for f in (report.get('findings') or [])
                    if f.get('signal') not in _FRAG_DOC_SIGNALS]
            report['findings'] = kept
            report['score'] = compute_score(kept)
        if incomplete_measurement(report) and 'error' not in report:
            detail = report.get('omitted_candidates', {})
            reason = 'Cobertura incompleta' if lang == 'es' else 'Incomplete coverage'
            return {'error': f'{reason} {detail}'}
        return report

    old = _audit_side(old_content, 'old')
    new = _audit_side(new_content, 'new')
    if 'error' in old or 'error' in new:
        # FALLA CERRADO: `allow` se lee como "verificado" y aquí no se miró
        # nada (una página de más de 3 MB pasaba con una imagen sin alt)
        side = 'new' if 'error' in new else 'old'
        failed = new if side == 'new' else old
        return {'decision': 'error', 'path': path, 'blocked': [], 'warnings': [],
                'failed': side, 'error': failed['error'],
                'note': _ERROR_MSG[lang]['note'], 'lang': lang}

    by_side = {}
    for side, report in (('old', old), ('new', new)):
        try:
            name = path or '(file)'
            by_side[side] = _page_index([dict(report, url=name)])[name]['findings']
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            return {'decision': 'error', 'path': path, 'blocked': [], 'warnings': [],
                    'failed': side, 'error': str(exc), 'note': _ERROR_MSG[lang]['note'], 'lang': lang}

    before = _counts(old.get('findings', []))
    after = _counts(new.get('findings', []))
    prior, current = by_side['old'], by_side['new']
    blocked, warnings = [], []
    for h in new.get('findings', []):
        key = (normalize_signal(h.get('signal', '')),
               (h.get('criterion') or '').split(' ')[0])
        previous = prior.get(key[0])
        if key in before and previous and (previous['severity'] in BLOCKING) == (h.get('severity') in BLOCKING):
            added, _, basis = _instance_delta(previous, current[key[0]])
            if basis in ('count', 'partial-paths') and old_content != new_content:
                warning = ('Identidad parcial, comparación por cantidad' if lang == 'es'
                           else 'Partial identity, comparing counts')
                warnings.append(f'{warning} ({key[0]})')
            if not added:
                continue
        sev = h.get('severity', 'low')
        if sev in BLOCKING:
            blocked.append(h)
        else:
            warnings.append(f"new low-severity finding: "
                            f"{h.get('criterion', '?').split(' ')[0]} "
                            f"{h.get('signal', '?')}")
    known = len(before)
    if known:
        warnings.append(f'{known} tipos de hallazgo en la versión anterior' if lang == 'es'
                        else f'{known} known finding kind(s) in the previous version')
    blocked.sort(key=lambda h: (_SEV_ORDER.get(h.get('severity'), 3),
                                h.get('signal', '')))
    decision = 'block' if blocked else 'allow'
    return {'decision': decision, 'path': path, 'blocked': blocked,
            'warnings': warnings, 'known': known,
            'before': sum(before.values()), 'after': sum(after.values()),
            'score': new.get('score')}


def _fmt_blocked(blocked):
    out = []
    for h in blocked[:_LIST_CAP]:
        out.append(f"  - [{h.get('severity')}] {h.get('criterion', '?')} "
                   f"{h.get('signal', '?')}: "
                   f"{(h.get('issue') or '')[:110]}")
        rem = (h.get('remediation') or '')[:150]
        if rem:
            out.append(f"      how to fix: {rem}")
    more = len(blocked) - _LIST_CAP
    if more > 0:
        out.append(f'  … and {more} more')
    return '\n'.join(out)


def _fmt_verdict(v):
    lines = [f"[a11y gate] {len(v['blocked'])} NEW accessibility finding(s) "
             f"in {v['path']} — save refused"]
    lines.append(_fmt_blocked(v['blocked']))
    for w in v.get('warnings', []):
        lines.append(f'  note: {w}')
    lines.append(_FOOT)
    return '\n'.join(lines)


def payload_to_write(payload):
    """Claude Code PreToolUse payload → (path, new_content or None).

    Write carries the full content; Edit/MultiEdit carry fragments — apply
    them to the on-disk version (which PreToolUse sees before the write)."""
    if not isinstance(payload, dict):
        return None, None
    tool = payload.get('tool_name', '')
    tin = payload.get('tool_input') or {}
    path = tin.get('file_path') or ''
    if tool == 'Write':
        return path, tin.get('content')
    if tool in ('Edit', 'MultiEdit'):
        try:
            content = open(path, encoding='utf-8', errors='replace').read()
        except Exception:  # noqa: BLE001
            return path, None
        edits = tin.get('edits') if tool == 'MultiEdit' else [tin]
        for e in edits or []:
            if not isinstance(e, dict):
                continue
            old, new = e.get('old_string'), e.get('new_string')
            if old is None:
                continue
            content = content.replace(old, new) if new is not None \
                else content.replace(old, '')
        return path, content
    return path, None


def _fmt_error(v):
    lang = _lang(v.get('lang'))
    side = _ERROR_MSG[lang]['side'].get(v.get('failed'), _ERROR_MSG[lang]['side']['new'])
    return '\n'.join([f"[a11y gate] {v['note']}",
                      f"  cause ({side}): {v.get('error', '')}",
                      _FOOT_ES if lang == 'es' else _FOOT])


def guard_hook(payload_text, lang=None):
    """stdin JSON → (exit_code, stderr) under the Claude Code protocol:
    exit 2 blocks the write and feeds stderr back to the model; exit 0
    allows (stderr is a transcript note). An unreadable payload fails OPEN
    (nothing to judge); a save the engine could not audit fails CLOSED."""
    if (os.environ.get('A11Y_GATE') or '').strip().lower() == 'off':
        return 0, ''
    lang = _lang(lang or os.environ.get('A11Y_LANG'))
    try:
        payload = json.loads(payload_text or '')
    except Exception:  # noqa: BLE001
        return 0, '[a11y gate] unreadable hook payload — allowing (fail-open)'
    path, content = payload_to_write(payload)
    if not path or content is None:
        return 0, ''
    if not is_user_facing(path):
        return 0, ''
    v = _against_head(path, content, lang)
    if v['decision'] == 'error':
        return 2, _fmt_error(v)
    if v['decision'] == 'block':
        return 2, _fmt_verdict(v)
    if v.get('warnings'):
        return 0, '\n'.join(f'[a11y gate] {w}' for w in v['warnings'])
    return 0, ''


def main(argv):
    ap = argparse.ArgumentParser(
        description='Write-time gate: refuse saves that introduce NEW '
                    'high/medium accessibility findings')
    ap.add_argument('--hook', action='store_true',
                    help='read the client hook JSON payload from stdin')
    ap.add_argument('--file', help='audit this file directly')
    ap.add_argument('--lang', default=os.environ.get('A11Y_LANG') or 'en',
                    help='message language: en (default) or es')
    a = ap.parse_args(argv)
    lang = _lang(a.lang.strip().lower() if isinstance(a.lang, str) else 'en')
    if a.hook:
        text = sys.stdin.read()
        code, err = guard_hook(text, lang=lang)
        if err:
            print(err, file=sys.stderr)
        return code
    if a.file:
        content = open(a.file, encoding='utf-8', errors='replace').read()
        v = _against_head(a.file, content, lang)
        if v['decision'] == 'error':
            print(json.dumps({k: v[k] for k in ('decision', 'path', 'failed', 'error', 'note')},
                             ensure_ascii=False, indent=1))
            print(_fmt_error(v), file=sys.stderr)
            return 1
        print(json.dumps({k: v[k] for k in ('decision', 'path', 'known',
                                            'before', 'after', 'score')},
                         ensure_ascii=False, indent=1))
        for w in v.get('warnings', []):
            print('note:', w)
        if v['decision'] == 'block':
            print(_fmt_verdict(v), file=sys.stderr)
            return 2
        return 0
    ap.print_usage()
    return 2


def hook_main(argv):
    """`a11ytoolkit guard-hook`: the exact command `a11yinit.GATE_CMD` writes
    into the client hook settings. Same protocol as `guard --hook`."""
    return main(['--hook'] + list(argv))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
