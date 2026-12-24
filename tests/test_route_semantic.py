#!/usr/bin/env python3
"""A-01 de la auditoría 24-dic: el router devuelve `why` desfasados.

El contrato semántico: en es el `why` es el texto español (nunca el nombre
de la herramienta), en en es el texto inglés, y pt-BR declara su idioma
real con fallback inglés explícito. Red primero: reproducir los tres
síntomas contra el árbol vivo.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit.a11yroute import route  # noqa: E402

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


en = route('fix contrast', 'en')
es = route('fix contrast', 'es')
pt = route('fix contrast', 'pt-BR')

first_en = en['steps'][0]
first_es = es['steps'][0]

# el texto es una EXPLICACIÓN, no el nombre de la herramienta: en inglés
# contiene el término del par; en español el "par exacto"
check('en: why es una explicación en inglés',
      first_en['why'] != first_en['tool'] and 'pair' in first_en['why'].lower(),
      'why=%r tool=%r' % (first_en['why'], first_en['tool']))
check('es: why es una explicación en español (no el nombre de la tool)',
      first_es['why'] != first_es['tool'] and 'par' in first_es['why'].lower(),
      'why=%r tool=%r' % (first_es['why'], first_es['tool']))

# pt-BR: el idioma declarado es coherente con lo pedido y el texto no es español
check('pt-BR: lang declarado = pt-BR (o fallback declarado, nunca en silencio)',
      pt['lang'] in ('pt-BR', 'en') and (pt['lang'] != 'en' or pt.get('locale') == 'pt-BR'),
      'lang=%r' % pt['lang'])
check('pt-BR: why sin texto español',
      'par exacto' not in str(pt['steps'][0]['why']).lower(),
      'why=%r' % pt['steps'][0]['why'])

# el modo diagnóstico usa tuplas distintas: no debe romperse con el arreglo
diag = route('diagnose', 'en')
check('diagnóstico en sigue funcionando', bool(diag['steps']),
      str(diag)[:200])

print('\nOK test_route_semantic' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
