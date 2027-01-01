import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import audit_html

def run(role):
    return audit_html(f'<div role="{role}">Example</div>')

key = 'role_authoring_review'
for token in 'command composite input landmark range roletype section sectionhead select structure widget window'.split():
    for value in (f'{token} note', f'note {token.upper()} {token}'):
        r = run(value)
        item = r.pop(key)
        sample = item['samples'][0]
        assert item['count'] == 1 and sample['abstract_roles'] == [token]
        assert sample['effective_role'] == 'note' and sample['path']
        assert r['findings'] == run('note')['findings']
        assert r['score'] == run('note')['score']
    assert any(h['signal']=='role_unknown' for h in run(token)['findings'])
for role in ('', ' ', 'Button', 'range', 'range widget', 'future button', 'tabpanel row foobar'):
    assert key not in run(role)
assert key not in audit_html('<template><div role="range note"></div></template>')
r = audit_html('<div role="range tabpanel row input"></div>'*8)[key]
assert r['count']==8 and len(r['samples'])==5
assert r['samples'][0]['effective_role']=='tabpanel'
assert r['samples'][0]['abstract_roles']==['range','input']
print('OK mixed roles')
