#!/usr/bin/env python3
"""Idea 2 (causa común): hallazgos agrupados por firma de componente.

La evidencia de rutas agrupa por señal; el cluster la agrupa por FIRMA
estructural (el tallo del camino sin nth-of-type) para responder «una
corrección en esta firma, cuántas barreras elimina». La firma es
estructural, no semántica: los caminos estáticos no llevan clases ni
plantillas, y el resultado lo declara en signature_basis.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ycluster                      # noqa: E402
from a11y_toolkit.a11yaudit import audit_html             # noqa: E402

DOC = ('<!doctype html><html lang="en"><head><title>S</title></head>'
       '<body><main><h1>S</h1>{}</main></body></html>')


def report(body):
    return audit_html(DOC.format(body), url='https://x.test/', lang='en')


# 1. Dos firmas distintas con recuento e impacto correctos
r = report(''.join(f'<div class="menu"><a href="/x{i}">Read more</a></div>'
                   for i in range(3))
           + ''.join('<div class="card"><button></button></div>' for _ in range(2)))
c = a11ycluster.clusters(r)
assert c['signature_basis'] and 'nth-of-type' in c['signature_basis']
top = c['clusters'][0]
# same_name_links apunta a la MISMA firma: una corrección aquí elimina ambas
assert top['signature'] == 'main>div>a' and top['instances'] == 4, top
assert top['signals'].get('generic_link') == 3 and \
       top['signals'].get('same_name_links') == 1, top['signals']
segundo = c['clusters'][1]
assert segundo['signature'] == 'main>div>button' and segundo['instances'] == 2
assert segundo['signals'].get('ctrl_name') == 2

# 2. El impacto declara el denominador y la parte (N de M)
total = c['total_instances']
assert total == 6 and top['share'] == round(4 / total, 4)

# 3. La normalización une hermanos distintos (nth-of-type fuera)
r = report('<section><div><a href="/a">Read more</a></div></section>'
           '<section><div><a href="/b">Read more</a></div></section>')
c = a11ycluster.clusters(r)
firmas = [x['signature'] for x in c['clusters']]
# dos secciones distintas, una sola firma (2 genéricos + 1 same_name)
assert firmas.count('main>section>div>a') == 1 and \
       next(x for x in c['clusters']
            if x['signature'] == 'main>section>div>a')['instances'] == 3

# 4. Hallazgos sin rutas (solo examples) quedan declarados, sin romper nada
r = report('<h1>T</h1>')
c = a11ycluster.clusters(r)
assert c['unclustered_findings'] >= 1

# 5. Determinismo: misma entrada, mismo orden
a1 = a11ycluster.clusters(report('<div><a href="/x">Read more</a></div>'
                                 '<span><button></button></span>'))
a2 = a11ycluster.clusters(report('<div><a href="/x">Read more</a></div>'
                                 '<span><button></button></span>'))
assert a1 == a2

# 6. Tope de clústeres devueltos (ruido acotado, total íntegro). Botones:
# la evidencia de NOMBRES sí viaja entera (4096 rutas), a diferencia de
# generic_link que conserva su muestra de 5 (límite declarado del motor)
muchos = ''.join(f'<wrap{i}><div><button></button></div></wrap{i}>'
                 for i in range(60))
c = a11ycluster.clusters(report(muchos))
assert len(c['clusters']) == 50 and c['total_instances'] == 60, \
       (len(c['clusters']), c['total_instances'])

print('cluster OK (firmas, impacto, normalización, determinismo)')
