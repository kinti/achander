#!/usr/bin/env python3
"""5effbb (propuesto, 2.4.4): Link in context is descriptive — semiautomático.

El automático ya existe (generic_link, low 2.4.4: texto genérico). La regla
propuesta del W3C pide contexto PROGRAMÁTICO: ancestro listitem, contenedor
de bloque, celda con sus cabeceras asignadas y aria-describedby. El motor no
puede juzgar «descriptivo»: los genéricos CON contexto cualificado se van a
una PREGUNTA de revisión (link_purpose_context, mapeada a 5effbb en
QUESTION_RULES, sin nota ni veredicto) y solo los SIN contexto siguen en el
hallazgo generic_link. Así no se acusa «Más información» que sí tiene
contexto (falsos positivos fuera) ni se inflan detecciones automáticas.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit.a11yaudit import audit_html  # noqa: E402

DOC = ('<!doctype html><html lang="en"><head><title>Shop</title></head>'
       '<body><main><h1>Shop</h1>{}</main></body></html>')


def report(body):
    return audit_html(DOC.format(body), lang='en')


def signals(body):
    return sorted(f['signal'] for f in report(body)['findings'])


def questions(body):
    return report(body).get('questions', [])


# 1. Genérico CON contexto de lista: sin hallazgo, CON pregunta
r = report('<ul><li>Ulysses by James Joyce: '
           '<a href="/es">Read more</a></li></ul>')
assert 'generic_link' not in [f['signal'] for f in r['findings']]
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 1 and q[0]['rule'] == '5effbb' and q[0]['criterion'] == '2.4.4'

# 2. Genérico CON contexto de bloque (p): ídem
r = report('<p>Ulysses by James Joyce: <a href="/es">Read more</a></p>')
assert 'generic_link' not in [f['signal'] for f in r['findings']]
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 1

# 3. Genéricos SIN contexto: el hallazgo se queda (candidatos failed de la
# regla) y NO generan preguntas
r = report('<div><a href="/a">Read more</a> '
           '<a href="/b">Learn more</a> <a href="/c">Click here</a></div>')
assert 'generic_link' in [f['signal'] for f in r['findings']]
f = [x for x in r['findings'] if x['signal'] == 'generic_link'][0]
assert f['count'] == 3
assert not [x for x in r.get('questions', [])
            if x['signal'] == 'link_purpose_context']

# 4. aria-describedby resoluble cuenta como contexto
r = report('<p id="ctx">Ulysses by James Joyce, the 1922 first edition</p>'
           '<a href="/es" aria-describedby="ctx">Read more</a>')
assert 'generic_link' not in [f['signal'] for f in r['findings']]
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 1

# 5. Celda de tabla con cabecera asignada: contexto
r = report('<table><tr><th id="h1">Book</th></tr>'
           '<tr><td><a href="/es">Read more</a></td></tr></table>')
assert 'generic_link' not in [f['signal'] for f in r['findings']]
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 1

# 6. Mezcla: el sin contexto entra en el hallazgo, el con contexto solo pregunta
r = report('<div><a href="/a">Click here</a></div>'
           '<p>Ulysses by James Joyce: <a href="/es">Read more</a></p>')
f = [x for x in r['findings'] if x['signal'] == 'generic_link']
assert len(f) == 1 and f[0]['count'] == 1
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 1

# 7. Precisión: los genéricos contextualizados NO producen generic_link
# (same_name_links puede seguir: mismo nombre a destinos distintos es
# una señal distinta y legítima de 2.4.4)
r = report('<ul><li>Ulysses by James Joyce: <a href="/es">Read more</a></li>'
           '<li>The Odyssey by Homer: <a href="/od">Read more</a></li>'
           '<li>Don Quixote by Cervantes: <a href="/dq">Read more</a></li>'
           '<li>Beowulf (anonymous): <a href="/bw">Read more</a></li>'
           '<li>Divine Comedy by Dante: <a href="/dc">Read more</a></li></ul>')
assert not [f for f in r['findings'] if f['signal'] == 'generic_link']
assert len([x for x in r.get('questions', [])
            if x['signal'] == 'link_purpose_context']) == 5

# 8. Enlaces con nombre descriptivo: jamás preguntas
r = report('<ul><li>Ulysses by James Joyce: '
           '<a href="/es">the EPUB edition</a></li></ul>')
assert not [x for x in r.get('questions', [])
            if x['signal'] == 'link_purpose_context']

# 9. Tope de preguntas: 20 como máximo
many = ''.join(f'<p>Book {i} by Author {i}: '
               f'<a href="/b{i}">Read more</a></p>' for i in range(30))
r = report(many)
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 20, len(q)

print('5effbb semiautomatic review OK')

# 10. La cabecera implícita respeta la COLUMNA: el enlace de la primera
# columna recibe SU cabecera, nunca la última columna vista
r = report('<table><tr><th>Name</th><th>Size</th></tr>'
           '<tr><td><a href="/f">Read more</a></td><td>2 MB</td></tr></table>')
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 1 and q[0]['context_text'] == 'Name', q[0].get('context_text') if q else 'sin pregunta'

# 11. JAMÁS se pide prestada la cabecera de OTRA tabla: celda sin cabecera
# en su propia tabla no tiene contexto → hallazgo (candidato failed)
r = report('<table><tr><th>Price</th></tr><tr><td>10 EUR</td></tr></table>'
           '<table><tr><td><a href="/x">Read more</a></td></tr></table>')
assert 'generic_link' in [f['signal'] for f in r['findings']]
assert not [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']

# 12. colspan: la cabecera que abarca la columna del enlace sí cuenta
r = report('<table><tr><th colspan="2">Books</th></tr>'
           '<tr><td>Ulysses</td><td><a href="/d">Read more</a></td></tr></table>')
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 1 and q[0]['context_text'] == 'Books', q[0].get('context_text') if q else 'sin pregunta'

# 13. scope=row: la cabecera de fila entra como contexto de su celda
r = report('<table><tr><th scope="row">Ulysses</th>'
           '<td><a href="/d">Read more</a></td></tr></table>')
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 1 and q[0]['context_text'] == 'Ulysses', q[0].get('context_text') if q else 'sin pregunta'

# 14. headers= explícito: la asociación declarada manda
r = report('<table><tr><th id="h">Book</th></tr>'
           '<tr><td headers="h"><a href="/d">Read more</a></td></tr></table>')
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 1 and q[0]['context_text'] == 'Book', q[0].get('context_text') if q else 'sin pregunta'

# 15. tabla con rowspan (no simple): sin contexto inventado → hallazgo
r = report('<table><tr><th rowspan="2">Book</th><th>Format</th></tr>'
           '<tr><td>EPUB</td></tr>'
           '<tr><td><a href="/x">Read more</a></td><td>2</td></tr></table>')
assert 'generic_link' in [f['signal'] for f in r['findings']]
assert not [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']

# 16. celda con texto propio además del enlace: ese texto es el contexto
r = report('<table><tr><td>Download Ulysses in '
           '<a href="/h">Read more</a></td></tr></table>')
q = [x for x in r.get('questions', []) if x['signal'] == 'link_purpose_context']
assert len(q) == 1 and 'Download Ulysses' in q[0]['context_text']

print('contexto de tablas OK')
