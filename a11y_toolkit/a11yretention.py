"""Experimental, opt-in measurement of cleared fields after a scripted action."""

# The closure lives only in the current document. No text, hash, length or
# selector is returned. Only explicitly nominated, non-sensitive test fields.
PROBE = r"""ids => {
  const read = id => {
    const matches = document.querySelectorAll('#' + id);
    if (matches.length !== 1) return {reason: matches.length ? 'ambiguous' : 'missing'};
    const el = matches[0];
    if (!(el instanceof HTMLTextAreaElement || (el instanceof HTMLInputElement &&
          ['text','search','email','tel','url'].includes(el.type)))) return {reason:'unsupported'};
    if (el.matches(':disabled') || el.readOnly || el.closest('[hidden],[inert]'))
      return {reason:'unavailable'};
    if (/password|one-time-code|cc-|webauthn/i.test(el.autocomplete || ''))
      return {reason:'sensitive'};
    return {el, form:el.form, type:el.type, name:el.name, filled:el.value.length > 0};
  };
  const initial = ids.map(read);
  return () => initial.map((a,i) => {
    const b = read(ids[i]);
    if (a.reason || b.reason) return {status:'unknown',reason:a.reason || b.reason};
    if (a.form !== b.form || a.type !== b.type || a.name !== b.name)
      return {status:'unknown',reason:'identity_changed'};
    if (!a.filled) return {status:'not_applicable',reason:'initially_empty'};
    return {status:b.filled ? 'still_populated' : 'cleared', replaced:a.el !== b.el};
  });
}"""


def begin(page, action):
    import re
    if not isinstance(action, dict) or 'watch_fields' not in action:
        return None
    ids = action['watch_fields']
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 64
            or not all(isinstance(x, str) and re.fullmatch('[a-zA-Z_][a-zA-Z0-9_-]{0,95}', x)
                       for x in ids) or len(set(ids)) != len(ids)):
        return [], None
    try:
        return ids, page.evaluate_handle(PROBE, ids)
    except Exception:
        return ids, None


def finish(session, succeeded):
    ids, handle = session
    try:
        if not ids:
            return [{'status': 'unknown', 'reason': 'invalid_watch_fields'}]
        if succeeded and handle is not None:
            rows = handle.evaluate('probe => probe()')
            if isinstance(rows, list) and len(rows) == len(ids):
                return [dict(row, field_index=i) for i, row in enumerate(rows)]
    except Exception:
        pass  # The document may have been destroyed by navigation.
    finally:
        if handle is not None:
            try:
                handle.dispose()
            except Exception:
                pass
    return [{'field_index': i, 'status': 'unknown',
             'reason': 'capture_lost' if succeeded else 'action_failed'} for i in range(len(ids))]


def summarize(rows):
    """Report observable field loss, never infer time or user effort."""
    cleared = sum(r['status'] == 'cleared' for r in rows)
    eligible = cleared + sum(r['status'] == 'still_populated' for r in rows)
    empty = sum(r['status'] == 'not_applicable' for r in rows)
    return {'cleared': cleared, 'measurable_populated': eligible,
            'initially_empty': empty, 'unknown': len(rows) - eligible - empty,
            'cleared_percent': round(100 * cleared / eligible, 1) if eligible else None}


FOCUS_PROBE = r"""() => {
  const active = () => {
    let el = document.activeElement;
    while (el && el.shadowRoot && el.shadowRoot.activeElement)
      el = el.shadowRoot.activeElement;
    return el === document.body || el === document.documentElement ? null : el;
  };
  const start = active();
  return () => {
    if (!start) return 'no_initial_focus';
    const end = active();
    if (!end) return start.isConnected ? 'lost' : 'removed_without_target';
    if (end === start) return 'unchanged';
    return start.isConnected ? 'moved' : 'removed_with_target';
  };
}"""


def focus_begin(page):
    try:
        return page.evaluate_handle(FOCUS_PROBE)
    except Exception:
        return None


def focus_finish(handle, succeeded):
    try:
        if handle is not None and succeeded:
            status = handle.evaluate('probe => probe()')
            if status in ('lost', 'removed_without_target', 'no_initial_focus',
                          'moved', 'removed_with_target', 'unchanged'):
                return status
    except Exception:
        pass
    finally:
        if handle is not None:
            try:
                handle.dispose()
            except Exception:
                pass
    return 'unknown'
