"""Static name evidence, including controls outside the external fixtures."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import audit_html


def hits(html, key, lang='en'):
    report = audit_html(html, lang=lang)
    return [h for h in report['findings'] if h['signal'] == key]


for lang in ('es', 'en', 'pt-BR'):
    for fragment, key in [('<input type=image>', 'input_img_alt'),
                          ('<button></button>', 'ctrl_name'), ('<img>', 'img_no_alt')]:
        h, = hits((fragment + '\n') * 27, key, lang)
        assert h['count'] == len(set(h['paths'])) == 27
        assert h['locations'] == [dict(line=i, column=0) for i in range(1, 28)]
        assert 'omitted_paths' not in h

for markup in ['<input id=x type=image><label for=x>Find</label>',
               '<label>Find<input type=image></label>',
               '<input type=image aria-labelledby=x><span id=x>Find</span>',
               '<input hidden type=image>', '<input type=image disabled role=gridcell>']:
    assert not hits(markup, 'input_img_alt'), markup
for markup in ['<label>  <input type=image></label>', '<input type=image aria-labelledby=missing>',
               '<input type=image role=gridcell>', '<input type=image disabled role=img>']:
    assert hits(markup, 'input_img_alt'), markup
for role in ('none', 'presentation', 'unknown presentation'):
    assert hits(f'<img role="{role}" aria-live=polite>', 'img_no_alt')
    for attrs in ('', 'aria-live=polite aria-label=Stock', 'hidden aria-live=polite'):
        assert not hits(f'<img role="{role}" {attrs}>', 'img_no_alt')
assert not hits('<img role=separator>', 'img_no_alt')
assert hits('<img role=separator tabindex=0>', 'img_no_alt')
assert hits('<button role=img disabled></button>', 'ctrl_name')
assert not hits('<button role=img aria-label=Edit disabled></button>', 'ctrl_name')
assert not hits('<button role=presentation disabled></button>', 'ctrl_name')
h, = hits('<input type=image>\n' * 5000, 'input_img_alt')
assert len(h['paths']) == 5 and h['omitted_paths'] == 4995
assert h['remaining_locations'] == [(i, 0) for i in range(6, 5001)]
print('Static name evidence OK')

# A referenced control can have a native label or a tooltip, even without text.
for source in (
    '<button id=x title="Search"></button>',
    '<label for=x>Search</label><button id=x></button>',
    '<button id=x></button><label for=x>Search</label>',
    '<a id=x href="/" title="Search"></a>',
    '<button hidden id=x title="Search"></button>',
):
    target = '<button aria-labelledby="missing x"></button>'
    for markup in (target + source, source + target):
        assert not hits(markup, 'ctrl_name'), markup
assert hits('<button aria-labelledby=x></button><button id=x title=" "></button>', 'ctrl_name')
assert hits('<button aria-labelledby=x></button><button id=x aria-labelledby=y></button>'
            '<span id=y>Search</span>', 'ctrl_name')

for source in (
    '<button id=x title="Delete">Search</button>',
    '<button id=x title="Delete"></button><label for=x>Search</label>',
    '<button id=x aria-label="Search"></button><label for=x>Delete</label>',
):
    assert not hits('<button aria-labelledby=x>Search</button>' + source, 'label_in_name')
    assert hits('<button aria-labelledby=x>Delete</button>' + source, 'label_in_name')
print('Referenced native labels and title precedence OK')

for source in ('<button role=button id=x title=Search></button>',
               '<a role=link href="/" id=x title=Search></a>',
               '<button role=button id=x></button><label for=x>Search</label>'):
    assert not hits('<button aria-labelledby=x></button>' + source, 'ctrl_name')
cycle = '<button id=x aria-labelledby=y></button><button id=y aria-labelledby=x></button>'
assert hits(cycle, 'ctrl_name')[0]['count'] == 2
assert not hits('<button aria-labelledby="x y">Search site</button>'
                '<button id=x title=Search></button><span hidden id=y>site</span>', 'label_in_name')
