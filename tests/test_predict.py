#!/usr/bin/env python3
"""Ideas 3 y 6 — intérprete diferencial: antes/después de un cambio.

Responde lo que pide la revisión de producto: qué barreras se introducen,
cuáles se resuelven, qué empeora, qué queda incierto y qué pruebas conviene
correr (de las herramientas que YA existen). El emparejamiento es señal +
tallo estructural (sin nth-of-type): un desplazamiento de hermanos no
esconde un cambio real, y dos componentes hermanos se fusionan (declarado
en match_basis). Revisión, sin nota ni veredicto.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ypredict                    # noqa: E402
from a11y_toolkit.a11yaudit import audit_html           # noqa: E402

DOC = ('<!doctype html><html lang="en"><head><title>S</title></head>'
       '<body><main><h1>S</h1>{}</main></body></html>')


def report(body):
    return audit_html(DOC.format(body), url='https://x.test/', lang='en')


# 1. Resolver sin introducir nada
c = a11ypredict.compare(report('<div><button></button></div><span><button></button></span>'),
                         report('<div><button>Save</button></div><span><button></button></span>'))
assert len(c['solved']) == 1 and c['solved'][0]['signature'] == 'main>div>button'
assert not c['introduced'] and not c['worsened']
assert c['persistent'] == 1

# 2. Barrera nueva tras el cambio + cheque recomendado
c = a11ypredict.compare(report('<div><button>Save</button></div>'),
                         report('<div><button>Save</button></div><nav><a href="/x">Read more</a></nav>'))
assert [x['signal'] for x in c['introduced']] and \
       c['introduced'][0]['signature'] == 'main>nav>a'
assert 'a11y_audit_dom' in c['recommended_checks']

# 3. Empeorar sin cambiar la clave: misma firma, severidad sube
c = a11ypredict.compare(report('<div><button></button></div>'),
                        report('<div><button></button></div>'))
# (par igual: nada que empeorar) — el empeoramiento real se prueba con la API directa
c = a11ypredict.compare(
    {'findings': [{'signal': 'x', 'severity': 'low', 'paths': ['html>body>main>div>button:nth-of-type(1)']}]},
    {'findings': [{'signal': 'x', 'severity': 'high', 'paths': ['html>body>main>div>button:nth-of-type(1)']}]})
assert len(c['worsened']) == 1 and c['worsened'][0]['to'] == 'high' and c['persistent'] == 1

# 4. Desplazamiento de hermanos (nth cambia, tallo igual): persistente, no nueva
c = a11ypredict.compare(
    {'findings': [{'signal': 'ctrl_name', 'severity': 'high',
                   'paths': ['html>body>main>div:nth-of-type(4)>button:nth-of-type(1)']}]},
    {'findings': [{'signal': 'ctrl_name', 'severity': 'high',
                   'paths': ['html>body>main>div:nth-of-type(5)>button:nth-of-type(1)']}]})
assert not c['introduced'] and not c['solved'] and c['persistent'] == 1

# 5. Incierto: preguntas nuevas tras el cambio
antes = report('<p>Card: <a href="/a">Read more</a></p>')
despues = report('<div><a href="/a">Read more</a></div>')
c = a11ypredict.compare(antes, despues)
assert c['uncertain']['total_after'] >= 1

# 6. Bordes: informes vacíos y determinismo
vacio = a11ypredict.compare({'findings': []}, {'findings': [], 'questions': []})
assert not vacio['introduced'] and not vacio['solved'] and vacio['match_basis']
a1 = a11ypredict.compare(report('<i><button></button></i>'), report('<i><button>Go</button></i>'))
a2 = a11ypredict.compare(report('<i><button></button></i>'), report('<i><button>Go</button></i>'))
assert a1 == a2

print('predict OK (nuevas, resueltas, empeoradas, desplazamiento, incierto)')
