"""Static regression checks for inherited editing and autofill scope."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import audit_html


def signals(body):
    return {f['signal'] for f in audit_html(body)['findings']}


for tag in ('input', 'textarea', 'select'):
    field = f'<{tag} autocomplete="work photo">' + ('' if tag == 'input' else f'</{tag}>')
    assert {'field_label','autocomplete_invalid'} <= signals(field)
    assert 'autocomplete_invalid' not in signals(f'<fieldset disabled>{field}</fieldset>')
    assert 'autocomplete_invalid' in signals(f'<fieldset disabled><legend>{field}</legend></fieldset>')
    assert 'autocomplete_invalid' not in signals(field.replace('work photo', 'home email'))
for kind in 'reset submit radio file button image hidden checkbox'.split():
    assert 'autocomplete_invalid' not in signals(f'<input type="{kind}" autocomplete="bad">')
for attr in ('contenteditable','contenteditable="plaintext-only"','contenteditable="TRUE"'):
    editor = f'<div aria-hidden="true" {attr}>Edit</div>'
    assert 'aria_hidden_focusable' in signals(editor)
    assert 'aria_hidden_focusable' not in signals('<section contenteditable>'+editor+'</section>')
    assert 'aria_hidden_focusable' in signals('<section contenteditable><div contenteditable="false">'+editor+'</div></section>')
    assert 'aria_hidden_focusable' not in signals(editor.replace('<div ', '<div tabindex="-1" '))
print('Editing and autofill checks passed')
