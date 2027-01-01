#!/usr/bin/env python3
"""Joya 6 (oro-extra 3): precedencia del nombre accesible por ruleset.

Método markuprules (público, de los tests de nombre de Firefox) sin copiar
ni un byte suyo: cada tipo de elemento declara su cadena ORDENADA de fuentes
con todas presentes a la vez; se comprueba la ganadora, se QUITA esa fuente
del HTML, se vuelve a analizar y debe ganar la siguiente, hasta agotar la
cadena. Además, la simulación que declara la API why (qué nombraría al
elemento sin la rama ganadora) tiene que coincidir con el ganador REAL tras
el recorte: la promesa simulada y el reparséo no pueden discrepar.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from a11y_toolkit import a11ywhy  # noqa: E402

with open(os.path.join(HERE, 'fixtures', 'name_precedence.json'),
          encoding='utf-8') as _f:
    CASES = json.load(_f)['cases']

_passed = 0
for case in CASES:
    kind, html = case['kind'], case['html']
    expect, strips = case['expect'], case['strip']
    assert len(strips) == len(expect) - 1, (kind, 'se esperaba un strip por salto')
    for i, (src, val) in enumerate(expect):
        res = a11ywhy.explain(html, 't', by_id=True)
        assert res.get('found') is True, (kind, i, 'no encontrado', res.get('note'))
        name = res['name']
        assert name['source'] == src and name['value'] == val, (
            kind, i, 'esperaba', (src, val), 'salio', (name['source'], name['value']))
        # la simulación de la API (siguiente en la fila) == ganador real
        # del análisis siguiente; en la última ronda nada más nombra.
        # sim_skip declara los saltos que la simulación NO puede ver porque
        # la rama siguiente solo existe tras quitar el atributo (default de
        # un input:submit sin value)
        sim = name['simulated_without_winner']
        if i + 1 < len(expect):
            if i not in case.get('sim_skip', []):
                nxt_src, nxt_val = expect[i + 1]
                assert sim['source'] == nxt_src and sim['value'] == nxt_val, (
                    kind, i, 'simulacion', (sim['source'], sim['value']),
                    'real esperado', (nxt_src, nxt_val))
            html = html.replace(strips[i], '', 1)
        else:
            if case.get('exhausts', True):
                assert not sim['value'], (kind, 'la cadena agotada aun simula nombre', sim)
        _passed += 1
    print(f'{kind}: {" → ".join(s for s, _ in expect)} ✓')

print(f'name_precedence: OK ({_passed} rondas ganador+simulación, {len(CASES)} rulesets)')
