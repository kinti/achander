#!/usr/bin/env python3
"""M-03 de la auditoría 24-dic: el lector PPM no miente ni revienta.

Antes: maxval se ignoraba (blanco de maxval=15 medido como #0f0f0f), un
PPM truncado reventaba con IndexError y una cabecera maliciosa de
50000×50000 forzaba ~7,5 GB de asignación antes de fallar.
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit.contrast import load_image, image_contrast  # noqa: E402

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


def ppm(maxval, w, h, body, dims=True):
    head = f'P6\n{w} {h}\n{maxval}\n'.encode() if dims else f'P6\n{w} {h}\n'.encode()
    return head + body


with tempfile.TemporaryDirectory(prefix='a11y-ppm-') as work:
    def write(name, blob):
        p = os.path.join(work, name)
        with open(p, 'wb') as f:
            f.write(blob)
        return p

    # 1. maxval=15, todo a 15 = blanco puro: debe medir 255,255,255
    p = write('white15.ppm', ppm(15, 4, 4, b'\x0f' * (4 * 4 * 3)))
    w, h, rgb = load_image(p)
    check('maxval=15 escala a 8 bits: blanco real',
          (w, h) == (4, 4) and rgb == b'\xff' * 48,
          f'primer pixel {rgb[:3]!r}')
    res = image_contrast(p, '#000000', lang='en')
    check('blanco maxval=15 contra negro: ratio ~21:1, no 1.1:1',
          abs(res.get('worst_ratio', 0) - 21.0) < 0.1, str(res.get('worst_ratio')))

    # 2. truncado: error de dominio, no IndexError
    p = write('trunc.ppm', ppm(255, 10, 10, b'\x00\x00\x00'))
    try:
        load_image(p)
        check('PPM truncado: ValueError limpio', False, 'no lanzó nada')
    except ValueError as exc:
        check('PPM truncado: ValueError limpio', 'truncado' in str(exc), str(exc))
    except Exception as exc:  # noqa: BLE001
        check('PPM truncado: ValueError limpio', False, repr(exc))

    # 3. cabecera maliciosa 50000×50000: rechazo por dimensiones
    p = write('huge.ppm', ppm(255, 50000, 50000, b''))
    try:
        load_image(p)
        check('50000×50000: rechazado sin asignar', False, 'no lanzó nada')
    except ValueError as exc:
        check('50000×50000: rechazado sin asignar', 'grande' in str(exc), str(exc))
    except Exception as exc:  # noqa: BLE001
        check('50000×50000: rechazado sin asignar', False, repr(exc))

    # 4. maxval fuera de rango (0 y 70000)
    for bad in (0, 70000):
        p = write(f'max{bad}.ppm', ppm(bad, 1, 1, b'\x00' * 3))
        try:
            load_image(p)
            check(f'maxval={bad}: rechazado', False, 'no lanzó nada')
        except ValueError as exc:
            check(f'maxval={bad}: rechazado', 'maxval' in str(exc), str(exc))
        except Exception as exc:  # noqa: BLE001
            check(f'maxval={bad}: rechazado', False, repr(exc))

    # 5. PPM 16 bits (maxval=65535): muestra 0xFFFF → 255
    p = write('wide16.ppm', ppm(65535, 2, 1, b'\xff\xff' * 6))
    w, h, rgb = load_image(p)
    check('PPM 16 bits big-endian: escala a 255',
          rgb == b'\xff' * 6, f'{rgb!r}')

    # 6. comportamiento intacto: PPM 8 bits normal no se toca
    p = write('ok8.ppm', ppm(255, 1, 1, b'\xff\x00\x00'))
    w, h, rgb = load_image(p)
    check('maxval=255: bytes sin cambiar', (w, h, rgb) == (1, 1, b'\xff\x00\x00'),
          f'{rgb!r}')

    # 7. cabecera malformada (texto en vez de números)
    p = write('junk.ppm', b'P6\nabc def\n255\n\x00\x00\x00')
    try:
        load_image(p)
        check('cabecera malformada: ValueError de dominio', False, 'no lanzó nada')
    except ValueError as exc:
        check('cabecera malformada: ValueError de dominio', 'malformada' in str(exc), str(exc))
    except Exception as exc:  # noqa: BLE001
        check('cabecera malformada: ValueError de dominio', False, repr(exc))

print('\nOK test_ppm_hardening' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
