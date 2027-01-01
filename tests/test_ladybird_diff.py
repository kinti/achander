#!/usr/bin/env python3
"""Corpus Ladybird: volcados esperados vendoreados y medición diferencial.

Los fixtures (BSD 2-Clause, sellados por MANIFEST.sha256) vienen del corpus
de accesibilidad de Ladybird: 67 entradas input/expected. La parte sin
navegador fija el parser de volcados (nombres multilínea, bandas sueltas),
la alineación por subsecuencia y la clasificación emparejada (nunca un
acierto sobre nodos sin par). La parte renderizada clava el acuerdo con
Ladybird y Chromium en el caso que una vez falló: el optgroup con label.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.ladybird_diff import FIXTURES, _align, _classify, parse_dump


def test_parse_dump_multilinea_y_bandas():
    # nombre con salto de línea dentro de las comillas + banda suelta tras el token
    recs = parse_dump('button checked name="Hola\n  mundo"\n  generic name="x"')
    assert recs[0] == {'token': 'button', 'depth': 0, 'name': 'Hola\n  mundo'}
    assert recs[1] == {'token': 'generic', 'depth': 1, 'name': 'x'}
    # comilla sin cerrar: registro roto entregado, no silencio
    assert parse_dump('link name="abierto')[0]['name'] == 'abierto'


def test_alineacion_y_clasificacion_emparejada():
    esperado = parse_dump('document\n  button name="A"\n  link name="B"')
    nuestro = parse_dump('document\n  button name="A"\n  generic name="B"')
    pares, usados = _align(esperado, nuestro)
    det = _classify(esperado, nuestro, pares, usados)
    buckets = sorted(d['bucket'] for d in det)
    # document sin nombre en ambos = acuerdo de ausencia; el link sin par
    # NUNCA es acierto: cuenta como divergencia estructural
    assert buckets == ['ok', 'sin_nombre_ambos', 'sin_par_esperado', 'sin_par_motor']
    fila = [d for d in det if d['bucket'] == 'sin_par_esperado'][0]
    assert fila['esperado'] == 'B' and fila['motor'] is None


def _rendered():
    from browser_preflight import require_or_skip
    require_or_skip(os.path.abspath(__file__))
    from scripts.ladybird_diff import measure
    return measure('select-optgroup')


def test_optgroup_con_label_como_ladybird_y_chromium():
    res = _rendered()
    assert len(res) == 1, 'el filtro select-optgroup debe medir un fixture'
    r = res[0]
    assert 'vacio_fallo' not in r['buckets'], (
        f"optgroup sin nombre: {r['buckets']}")
    fila = [d for d in r['detalle'] if d['token'] == 'group']
    assert {d['motor'] for d in fila} >= {'Fruits', 'Vegetables'}


if __name__ == '__main__':
    test_parse_dump_multilinea_y_bandas()
    test_alineacion_y_clasificacion_emparejada()
    test_optgroup_con_label_como_ladybird_y_chromium()
    print('ladybird_diff: OK (parser, emparejamiento, optgroup renderizado)')
