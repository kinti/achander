#!/usr/bin/env python3
"""E3/P2 del análisis integral v5.88.1: el grafo de imports no vuelve a
enredar a server. La versión vive en a11y_toolkit.__init__; los módulos que
server importa ya no importan server de vuelta."""
import ast
import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MODULES = {p.stem: p for p in (ROOT / 'a11y_toolkit').glob('*.py')
           if p.stem != '__init__'}
GRAPH = collections.defaultdict(set)
for name, path in MODULES.items():
    tree = ast.parse(path.read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level > 0 and node.module:
            target = node.module.split('.')[0]
            if target in MODULES:
                GRAPH[name].add(target)
        elif (isinstance(node, ast.ImportFrom) and node.level == 0
              and node.module and node.module.startswith('a11y_toolkit.')):
            target = node.module.split('.')[1]
            if target in MODULES:
                GRAPH[name].add(target)

COLOR = {}
CYCLES = []


def visit(node, stack):
    COLOR[node] = 1
    stack.append(node)
    for nxt in sorted(GRAPH[node]):
        if COLOR.get(nxt) == 0:
            visit(nxt, stack)
        elif COLOR.get(nxt) == 1 and nxt in stack:
            cycle = tuple(stack[stack.index(nxt):] + [nxt])
            if cycle not in CYCLES:
                CYCLES.append(cycle)
    stack.pop()
    COLOR[node] = 2


for module in MODULES:
    COLOR[module] = 0
for module in MODULES:
    if COLOR[module] == 0:
        visit(module, [])

assert not any('server' in cycle for cycle in CYCLES), CYCLES
for name in ('a11yoracle', 'a11yjourney', 'a11ypatches', 'a11ysarif',
             'a11yvalidate'):
    source = (ROOT / 'a11y_toolkit' / f'{name}.py').read_text(encoding='utf-8')
    assert 'from .server import' not in source, name
print('OK test_module_graph: server libre de ciclos; la versión se importa del paquete ✓')
