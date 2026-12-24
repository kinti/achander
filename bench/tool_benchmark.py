#!/usr/bin/env python3
"""Regression check against the accessibility.build tool benchmark.

An external, public, single-page fixture with 30 seeded WCAG defects
(fetched, never vendored: the study declares no license for its files, so
this repo pins their sha256 digests and reads them from a local mirror;
two unique GETs reproduce the mirror, see --download). Their rubric:
"found" is a report on the right element for the right reason; review is
separate. Their best tool found 19/30 (IBM Equal Access 4.0.34); their
"blind spot" is 5 defects no tool found (F03, F06, F22, F25, F30).

The Achander profile is the union of the static audit and the rendered
audit (their run was a static pass in their Chrome). Expected result for
the pinned fixture: all 30 elements flagged, 29 found under their rubric
(F23, the duplicate id, is deliberately a low-severity note because WCAG
2.2 removed criterion 4.1.1 — their own grid cites "4.1.1 (removed in
2.2)"), and the 5-defect blind spot automated 5/5.

Exit codes: 0 measured and expectations hold; 1 measured and something
regressed; 2 mirror missing or digest mismatch (a declared skip, not a
failure). The mirror lives in /tmp/accessibility-build by default or
A11Y_ABUILD_DIR. This is regression evidence on one small seeded page,
not an independent evaluation: the fixture has no clean controls, so it
cannot measure false positives, and the other tools' versions in their
results.json are one step older than this repo's bank.
"""
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FIXTURE_URL = 'https://accessibility.build/benchmarks/tool-benchmark-fixture-2026-09.html'
RESULTS_URL = 'https://accessibility.build/benchmarks/tool-benchmark-results-2026-10.json'
STUDY_URL = 'https://accessibility.build/research/accessibility-testing-tools-benchmark'
# Sello del espejo descargado el 24-dic-2026 (runDate 2026-10-14, Chrome 155)
PIN = {
    'fixture.html': '9d9f47aad131611708f45ca0d875535c3f31820128abd86003b8fe82ff53fb86',
    'results.json': '4e2eb6a83f75a90b9ad807998f2c44b5d2864acf50a2daa89a0853c954e5f662',
}

# Los 30 defectos sembrados y la señal del motor que los cubre en la unión
# estático+renderizado. 'n' exige instancias mínimas cuando un mismo hallazgo
# cubre dos defectos (contrast_fail 2 = F04+F05; table_no_th 2 = F15+F16;
# ctrl_name 3 = link-img F07, button F08, submit F14). F23 va aparte: la
# doctrina de la casa es nota baja, jamás violación 2.2.
MAPA = {
    'F01': ('lang_missing', 1), 'F02': ('img_no_alt', 1),
    'F03': ('h1_not_first', 1), 'F04': ('contrast_fail', 2),
    'F05': ('contrast_fail', 2), 'F06': ('generic_link', 1),
    'F07': ('ctrl_name', 3), 'F08': ('ctrl_name', 3),
    'F09': ('click_nonfocusable', 1), 'F10': ('field_label', 1),
    'F11': ('field_label', 1), 'F12': ('label_orphan', 1),
    'F13': ('field_label', 1), 'F14': ('ctrl_name', 3),
    'F15': ('table_no_th', 2), 'F16': ('table_no_th', 2),
    'F17': ('role_no_tabindex', 1), 'F18': ('role_required_attr', 1),
    'F19': ('aria_ref_missing', 1), 'F20': ('role_unknown', 1),
    'F21': ('iframe_title', 1), 'F22': ('focus_invisible', 1),
    'F24': ('motion_moving', 1), 'F25': ('same_name_links', 1),
    'F26': ('alt_quality', 1), 'F27': ('input_img_alt', 1),
    'F28': ('tabindex_pos', 1), 'F29': ('video_captions', 1),
    'F30': ('h1_not_first', 1),
}
BLIND_SPOT = ('F03', 'F06', 'F22', 'F25', 'F30')
ENCONTRADOS_ESPERADOS = 29  # 30 marcados; F23 queda como nota baja doctrinal


def _digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def verificar_espejo(carpeta):
    """(estado, detalle): 'ok' | 'missing' | 'digest'."""
    for nombre, sello in PIN.items():
        ruta = os.path.join(carpeta, nombre)
        if not os.path.exists(ruta):
            return 'missing', f'{nombre} no existe en {carpeta}'
        real = _digest(ruta)
        if real != sello:
            return 'digest', f'{nombre}: sha256 {real} != pineado {sello}'
    return 'ok', 'espejo sellado'


def descargar(carpeta):
    """Las 2 peticiones únicas que reconstruyen el espejo (jamás más)."""
    import urllib.request
    os.makedirs(carpeta, exist_ok=True)
    for nombre, url in (('fixture.html', FIXTURE_URL), ('results.json', RESULTS_URL)):
        with urllib.request.urlopen(url, timeout=60) as r, \
                open(os.path.join(carpeta, nombre), 'wb') as f:
            f.write(r.read())
    return verificar_espejo(carpeta)


def medir(carpeta, lang='en'):
    """Unión estático+renderizado sobre el fixture sellado."""
    from a11y_toolkit import server
    from a11y_toolkit.a11yaudit import audit_html
    html = open(os.path.join(carpeta, 'fixture.html'), encoding='utf-8').read()
    estatico = audit_html(html, lang=lang)
    from a11y_toolkit.a11ydom import audit_dom_url
    renderizado = audit_dom_url('file://' + os.path.join(carpeta, 'fixture.html'),
                                timeout=45, lang=lang)
    return {
        'engine': 'achander', 'engine_version': server.VERSION,
        'browser': renderizado.get('browser'),
        'browser_version': renderizado.get('browser_version'),
        'findings': (estatico['findings'] + renderizado.get('findings', [])),
    }


def evaluar(med):
    """(hallados_rubrica, marcados, por_defecto, notas)."""
    # instancias por señal: los hallazgos agrupan instancias (count)
    instancias, severidades = {}, {}
    for h in med['findings']:
        senal = h['signal']
        instancias[senal] = instancias.get(senal, 0) + (h.get('count') or 1)
        severidades.setdefault(senal, set()).add(h['severity'])
    por_defecto, hallados, marcados = {}, 0, 0
    for defecto, (senal, n_min) in sorted(MAPA.items()):
        ok = instancias.get(senal, 0) >= n_min
        por_defecto[defecto] = 'found' if ok else 'missed'
        marcados += ok
        hallados += ok
    notas = {}
    dup = 'found' if instancias.get('dup_ids') else 'missed'
    por_defecto['F23'] = 'flagged-low' if dup == 'found' else 'missed'
    marcados += dup == 'found'
    if dup == 'found':
        notas['F23'] = {
            'severities': sorted(severidades.get('dup_ids', set())),
            'note': 'doctrina 2.2: 4.1.1 no existe; nota baja, jamás violación'}
    return hallados, marcados, por_defecto, notas


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    carpeta = os.environ.get('A11Y_ABUILD_DIR', '/tmp/accessibility-build')
    if '--download' in argv:
        estado, detalle = descargar(carpeta)
        print(f'espejo: {estado} — {detalle}')
        if estado != 'ok':
            return 2
    estado, detalle = verificar_espejo(carpeta)
    if estado != 'ok':
        print(f'espejo {estado}: {detalle}')
        if estado == 'digest':
            print('el fixture del estudio cambió arriba (o el espejo local): '
                  'verifica su página, re-sella PIN con calma y re-deriva '
                  'el mapeo; jamás un verde silencioso')
        else:
            print('declared skip (reproduce con: '
                  f'python3 bench/tool_benchmark.py --download)')
        return 2
    med = medir(carpeta)
    hallados, marcados, por_defecto, notas = evaluar(med)
    ciego = [d for d in BLIND_SPOT if por_defecto[d] != 'found']
    informe = {
        'engine_version': med['engine_version'],
        'browser': med['browser'], 'browser_version': med['browser_version'],
        'found_rubric': hallados, 'flagged': marcados,
        'blind_spot_automated': len(BLIND_SPOT) - len(ciego),
        'per_defect': por_defecto, 'doctrinal_notes': notas,
        'fixture': os.path.basename(FIXTURE_URL), 'study': STUDY_URL,
        'limits': 'fixture único sin controles limpios; no mide falsos '
                  'positivos; versiones ajenas un escalón viejas',
    }
    print(json.dumps(informe, ensure_ascii=False, indent=1))
    ok = (hallados == ENCONTRADOS_ESPERADOS and marcados == len(MAPA) + 1
          and not ciego and notas.get('F23', {}).get('severities') == ['low'])
    print(f"\n{'OK' if ok else 'REGRESIÓN'}: {hallados}/30 con la rúbrica del "
          f"estudio (F23 marcada como nota baja por doctrina 2.2), "
          f"{marcados}/30 elementos marcados, punto ciego "
          f"{len(BLIND_SPOT) - len(ciego)}/{len(BLIND_SPOT)}")
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
