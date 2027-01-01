"""a11y-toolkit — WCAG 2.2 audit layer for AI coding agents.

Modules are imported relatively; the supported surfaces are the console
scripts (a11ytoolkit, a11y-toolkit-mcp) and `python3 -m a11y_toolkit.<module>`.
"""

# Fuente ÚNICA de la versión: scripts/versionar.py la bumpa aquí y server.py
# la lee (los módulos del motor no pueden importar server: sería circular).
# Todo informe la estampa como engine_version: una medición sin versión
# identificada no es reproducible (doctrina de la rectificación).
__version__ = '5.93.23'
