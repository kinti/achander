#!/usr/bin/env python3
"""Inspector causal (a11ywhy): WHY does the element end up with these name
and role. One resolver, not two (reuses the audit parser), agreement gate
against a11ylocate, review-only. F01 doctrine: a counterexample per shape."""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from a11y_toolkit import a11ylocate, a11ywhy  # noqa: E402

FAILS = []


def check(name, cond, detail=''):
    print(('  OK ' if cond else '  FAIL ') + name + (f' — {detail}' if detail and not cond else ''))
    if not cond:
        FAILS.append(name)


# The founder's exact example: visible text says one thing, a wrong
# aria-labelledby renames the button.
BOTON_RENOMBRADO = """<!doctype html><html lang="es"><body>
<span id="info-23">Más información</span>
<button aria-labelledby="info-23">Comprar ahora</button>
</body></html>"""


def test_caso_del_fundador():
    out = a11ywhy.explain(BOTON_RENOMBRADO, ident='Más información')
    check('encontrado y único', out.get('found') is True, json.dumps(out)[:200])
    nombre = out['name']
    check('el nombre miente como en la página: Más información',
          nombre['value'] == 'Más información', nombre['value'])
    check('el origen es aria-labelledby', nombre['source'] == 'aria-labelledby', nombre['source'])
    paso = next(s for s in nombre['steps'] if s['branch'] == 'aria-labelledby')
    check('la cadena cita la referencia responsable',
          paso['refs'] and paso['refs'][0]['id'] == 'info-23'
          and paso['refs'][0]['text'] == 'Más información', json.dumps(paso)[:160])
    ign = next((i for i in nombre['ignored'] if i['branch'] == 'content'), None)
    check('el texto visible ignorado queda en la mesa',
          ign and ign['value'] == 'Comprar ahora', str(nombre['ignored'])[:160])
    sim = nombre['simulated_without_winner']
    check('la simulación muestra qué lo nombraría sin la referencia errónea',
          sim['value'] == 'Comprar ahora', str(sim)[:160])
    check('rol implícito button', out['role'] == {'value': 'button', 'source': 'implicit'},
          str(out['role']))
    check('la puerta de acuerdo entre resolutores pasa',
          out['agreement']['locate_match'] is True, str(out['agreement']))


def test_aria_label_y_value_y_alt():
    out = a11ywhy.explain('<button aria-label="Buscar en la tienda">IR</button>',
                          ident='Buscar en la tienda')
    check('aria-label gana y el contenido queda ignorado',
          out['name']['value'] == 'Buscar en la tienda'
          and out['name']['source'] == 'aria-label'
          and any(i['branch'] == 'content' and i['value'] == 'IR'
                  for i in out['name']['ignored']), json.dumps(out['name'])[:200])
    out2 = a11ywhy.explain('<input type="button" value="Enviar el formulario">',
                           ident='Enviar el formulario')
    check('input de botón: su value es el nombre',
          out2['name']['value'] == 'Enviar el formulario'
          and out2['name']['source'] == 'value', json.dumps(out2['name'])[:200])
    out3 = a11ywhy.explain('<img alt="Gráfico de ventas 2026">', ident='Gráfico de ventas')
    check('img: el alt es el nombre', out3['name']['source'] == 'alt'
          and out3['name']['value'] == 'Gráfico de ventas 2026', json.dumps(out3['name'])[:160])


def test_campo_con_label_y_sin_nombre():
    out = a11ywhy.explain(
        '<label for="mail">Correo electrónico</label><input id="mail" type="text">',
        ident='Correo electrónico')
    check('el campo se nombra por label for',
          out['name']['value'] == 'Correo electrónico'
          and out['name']['source'] == 'native-label', json.dumps(out['name'])[:200])
    out2 = a11ywhy.explain('<input type="text">', ident='buscar')
    check('sin nombre: el inspector lo dice y no inventa',
          out2.get('found') is False or out2['name']['source'] == 'none',
          json.dumps(out2)[:160])


def test_sin_nombre_y_puerta_de_acuerdo():
    out = a11ywhy.explain('<button></button>', ident='buscar')
    check('botón sin nombre declarado como none',
          out['found'] is False or out['name']['source'] == 'none',
          json.dumps(out)[:200])


def test_ambiguo_no_adivina():
    html = '<button>Comprar</button><button>Comprar</button>'
    out = a11ywhy.explain(html, ident='Comprar')
    check('dos iguales: ambiguo, con candidatas y sin pasos',
          out.get('ambiguous') is True and len(out.get('candidates', [])) == 2,
          json.dumps(out)[:200])


def test_determinismo_y_ocultos():
    html = '<button aria-label="Ir">X</button><button aria-label="Ir" hidden>Y</button>'
    a = a11ywhy.explain(html, ident='Ir')
    b = a11ywhy.explain(html, ident='Ir')
    check('determinista: mismo informe', a == b)
    check('el botón oculto no entra en la lista',
          a.get('found') is True and a.get('ambiguous') is None, json.dumps(a)[:160])


def test_por_ruta_del_hallazgo():
    from a11y_toolkit import a11ywhy as w
    # la ruta que emite la auditoría para el botón renombrado identifica al
    # elemento sin texto que buscar: la ficha del escritorio la usará
    out = w.explain(BOTON_RENOMBRADO, ident='Más información')
    ruta = out['element']['path']
    assert ruta
    por_ruta = w.explain(BOTON_RENOMBRADO, path=ruta)
    assert por_ruta['found'] is True
    assert por_ruta['name']['source'] == 'aria-labelledby'
    assert por_ruta['name']['value'] == 'Más información'
    assert por_ruta['element']['path'] == ruta
    # una ruta que no existe en el documento: honesto, sin inventar
    fantasma = w.explain(BOTON_RENOMBRADO, path='html > body > ul > li:nth-of-type(9) > button')
    assert fantasma['found'] is False
    # la ruta de MUESTRA del informe (sufijo de la completa) también casa
    informe = a11ywhy.explain(BOTON_RENOMBRADO, ident='Más información')
    sufijo = informe['element']['path'].split('>')[-1]
    por_sufijo = w.explain(BOTON_RENOMBRADO, path=sufijo)
    assert por_sufijo['found'] is True and por_sufijo['name']['source'] == 'aria-labelledby'
    # un sufijo que casa con DOS botones: ambiguo, sin adivinar
    dos = w.explain('<div><button aria-label="A">x</button></div><section><button aria-label="B">y</button></section>',
                    path='button:nth-of-type(1)')
    assert dos.get('ambiguous') is True


def test_cli():
    import tempfile
    with tempfile.NamedTemporaryFile('w', suffix='.html', delete=False,
                                     encoding='utf-8') as f:
        f.write(BOTON_RENOMBRADO)
        ruta = f.name
    try:
        r = subprocess.run([sys.executable, '-m', 'a11y_toolkit.a11ywhy',
                            '--file', ruta, '--query', 'Más información'],
                           capture_output=True, text=True,
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        check('CLI sale 0', r.returncode == 0, r.stderr[:160])
        out = json.loads(r.stdout)
        check('el CLI entrega la cadena completa',
              out['name']['source'] == 'aria-labelledby' and out['review_only'] is True)
        check('las claves son del contrato a11y-why/1',
              out['format'] == 'a11y-why/1' and 'basis' in out)
    finally:
        os.unlink(ruta)


if __name__ == '__main__':
    print('a11ywhy (inspector causal): un resolutor, puerta de acuerdo, review-only')
    test_caso_del_fundador()
    test_aria_label_y_value_y_alt()
    test_campo_con_label_y_sin_nombre()
    test_sin_nombre_y_puerta_de_acuerdo()
    test_ambiguo_no_adivina()
    test_determinismo_y_ocultos()
    test_cli()
    print()
    if FAILS:
        print('FAIL: ' + ', '.join(FAILS))
        sys.exit(1)
    print('why: TODOS OK')
