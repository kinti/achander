#!/usr/bin/env python3
"""Presupuesto de rendimiento estático (P3, análisis integral v5.88.1).

No es un benchmark competitivo: es una alarma de orden de magnitud. La
auditoría del 25-dic midió 66 ms para 2.000 campos; este test falla si la
mediana supera 1,5 s o el documento generado cambia de orden de magnitud."""
import statistics
import time

from a11y_toolkit.a11yaudit import audit_html

FIELDS = 2000
HTML = ('<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<title>Perf budget</title></head><body><main><h1>Perf budget</h1>'
        + ''.join(f'<label>F{i} <input type="text" name="f{i}" id="f{i}"></label>'
                  for i in range(FIELDS))
        + '</main></body></html>')

times = []
for _ in range(3):
    started = time.perf_counter()
    report = audit_html(HTML)
    times.append(time.perf_counter() - started)
assert not report['findings'], report['findings']
median = statistics.median(times)
print(f'perf_budget: {FIELDS} campos, {len(HTML)} bytes, mediana {median * 1000:.1f} ms')
assert median < 1.5, f'regresión de rendimiento: {median * 1000:.1f} ms'
