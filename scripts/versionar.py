#!/usr/bin/env python3
"""La ÚNICA forma de versionar el proyecto: una orden, tres ficheros, asserts.

  python3 scripts/versionar.py 3.9.5            # bump atómico + suites rápidas
  python3 scripts/versionar.py 3.9.5 --tag      # además: commit + tag + push

Sustituye los bumps manuales de pyproject/server/server.json que derivaron
durante 10 releases. Cada sustitución lleva assert en el ancla — la lección
de los parches silenciosos.
"""

import json
import os
import re
import subprocess
import sys

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# (histórico) la lista manual RAPIDAS se retiró: el gate descubre TODAS las suites


def bump_fichero(ruta, ancla, nuevo_valor, etiqueta):
    ruta_full = os.path.join(AQUI, ruta)
    s = open(ruta_full, encoding='utf-8').read()
    assert ancla in s, f'ANCLA NO ENCONTRADA en {ruta}: {ancla!r} — nada se tocó'
    s = s.replace(ancla, nuevo_valor, 1)
    open(ruta_full, 'w', encoding='utf-8').write(s)
    print(f'  ✓ {ruta}: {etiqueta}')


def rotar_pendiente(texto, nueva, hoy):
    """Cierra la sección "main — pendiente" como la versión que se publica y
    devuelve la pendiente nueva VACÍA a la CABEZA del fichero (M-17,
    auditoría 24-dic: antes la pendiente se quedaba donde estaba y cada
    release se insertaba DEBAJO de la anterior — 5.82.3 quedó bajo 5.82.2).
    Orden resultante: cabecera, pendiente, versiones descendentes.
    Devuelve el texto rotado, o None si no hay marcador. Función pura:
    testable sin tocar el fichero real."""
    marcador = '## main — pendiente'
    if marcador not in texto:
        return None
    texto = texto.replace(marcador, f'## {nueva} — {hoy}', 1)
    pos = texto.find(f'## {nueva} — {hoy}')
    fin = texto.find('\n## ', pos)
    cabeza = texto[:pos].rstrip('\n')
    if fin == -1:
        return f'{cabeza}\n\n## main — pendiente\n\n{texto[pos:].rstrip(chr(10))}\n'
    bloque = texto[pos:fin].rstrip('\n')
    resto = texto[fin:].lstrip('\n')
    return f'{cabeza}\n\n## main — pendiente\n\n{bloque}\n\n{resto}'


def pendiente_guard(texto):
    """Regla VITAL en formato máquina (AGENTS.md): una pendiente VACÍA no
    puede versionarse. Cubre los dos casos: no hay nada que publicar, o un
    cambio de capacidades públicas llegó sin su publicación — el caso real
    del 25-dic (commit de motor sin CHANGELOG) solo lo cazaba test_solido
    DESPUÉS del bump, con mensaje críptico y los ficheros ya versionados.
    Sin marcador también se niega: antes era un ⚠ y la release seguía sin
    rotar (el mismo fallo, pero llegando tarde). Función pura, como
    rotar_pendiente: None = seguir; str = negativa con la regla a la vista."""
    marcador = '## main — pendiente'
    if marcador not in texto:
        return ('CHANGELOG sin sección "## main — pendiente": no se puede '
                'cerrar lo que no existe; arréglalo antes de versionar.')
    cuerpo = texto.split(marcador, 1)[1].split('\n## ', 1)[0]
    if not any(linea.strip() for linea in cuerpo.splitlines()):
        return ('la sección "## main — pendiente" está VACÍA: o no hay nada '
                'que publicar, o un cambio llegó sin su publicación (regla '
                'VITAL en AGENTS.md: CHANGELOG y READMEs en el mismo commit). '
                'Escribe la entrada y repite la orden.')
    return None


def notas_changelog(texto, version):
    """La sección del CHANGELOG de UNA versión, sin la cabecera ni la
    sección siguiente. Prefijo exacto («## 5.88 » no casa «## 5.88.1 — »).
    None si no hay sección (versiones anteriores al formato actual).
    Función pura, testable sin tocar el fichero real."""
    for linea in texto.splitlines():
        if linea.startswith('## ' + version + ' ') or linea == '## ' + version:
            cuerpo = []
            for s in texto.split(linea, 1)[1].split('\n## ', 1)[0].splitlines():
                cuerpo.append(s)
            bloque = '\n'.join(cuerpo).strip('\n')
            return bloque or None
    return None


def asegura_release_github(version, changelog=None):
    """La release de GITHUB del tag — el push NO la crea solo: la página de
    Releases quedó parada en v5.81.2 durante 15 tags (la 5.82.0 a la
    5.89.0 se rellenaron a mano el 25-dic). Notas del CHANGELOG (con
    fallback honesto para versiones anteriores al formato). Idempotente:
    si ya existe se verifica y se sigue — repetir `make release V=X` tras
    un fallo de red CONVERGE (la reanudación temprana la crea). Devuelve
    0 (listo) o 1 (fallo: el mensaje lleva el comando manual)."""
    tag = 'v' + version
    if changelog is None:
        changelog = open(os.path.join(AQUI, 'CHANGELOG.md'), encoding='utf-8').read()
    notas = notas_changelog(changelog, version) or (
        f'Tag release {version}. See the commit history for the exact '
        'contents (this version predates the current CHANGELOG format).')
    existe = subprocess.run(['gh', 'release', 'view', tag], capture_output=True)
    if existe.returncode == 0:
        print(f'  ✓ GitHub Release {tag} ya existe')
        return 0
    creada = subprocess.run(['gh', 'release', 'create', tag, '--title', tag,
                             '--notes', notas, '--latest'], capture_output=True)
    if creada.returncode == 0:
        print(f'  ✓ GitHub Release {tag} creada (Latest) con las notas del CHANGELOG')
        return 0
    print(f'  ✗ GitHub Release {tag} no se pudo crear: '
          + creada.stderr.decode(errors="replace").strip()[:200])
    print(f'  manual: gh release create {tag} --title {tag} '
          f'--notes "<sección {version} del CHANGELOG>" --latest')
    return 1


def main():
    if len(sys.argv) < 2 or not re.fullmatch(r'\d+\.\d+\.\d+', sys.argv[1] or ''):
        print(__doc__)
        return 1
    nueva = sys.argv[1]
    con_tag = '--tag' in sys.argv

    actual = None
    for lin in open(os.path.join(AQUI, 'pyproject.toml'), encoding='utf-8'):
        m = re.match(r'version = "([\d.]+)"', lin.strip())
        if m:
            actual = m.group(1)
            break
    assert actual, 'no encontré la versión actual en pyproject'

    # REANUDAR, no fingir éxito (revisión externa 2026-11-22): un intento
    # fallido dejaba los ficheros versionados y salía 2; al repetir la orden,
    # «la versión ya es X: nada que hacer» devolvía 0 SIN correr las suites —
    # un falso éxito de release. Ahora: misma versión + tag ya existente =
    # publicada de verdad (nada que hacer); misma versión SIN tag = intento
    # previo fallido → se REANUDA el gate completo y, con --tag, la publicación.
    # (7ª pasada) «publicada» = tag EN EL REMOTO: un tag local (creado por un
    # intento que falló DESPUÉS de etiquetar, o sin remoto) NO cuenta — la
    # publicación real es el push que dispara PyPI
    ya_versionado = (nueva == actual)
    if ya_versionado:
        tag_remoto = subprocess.run(
            ['git', 'ls-remote', '--tags', 'origin', f'refs/tags/v{nueva}'],
            cwd=AQUI, capture_output=True).stdout.strip()
        if tag_remoto:
            print(f'v{nueva} ya está etiquetada EN EL REMOTO: verifico la '
                  'release de GitHub y cierro')
            # la página de Releases NO nace del push: si el paso falló tras
            # etiquetar, la reanudación converge (25-dic)
            return asegura_release_github(nueva)
        print(f'los ficheros YA están en {nueva} y el tag NO está en el remoto '
              '(intento previo fallido o push pendiente): REANUDANDO — gate '
              'completo y, con --tag, commit+tag+push')
    else:
        print(f'versionando {actual} → {nueva}')
    if not ya_versionado:
        # REGLA VITAL (AGENTS.md) en formato máquina, ANTES de tocar nada:
        # una pendiente vacía no puede versionarse (nada que publicar, o un
        # cambio sin su publicación — el commit de motor sin CHANGELOG del
        # 25-dic solo lo cazaba la suite tras el bump, tarde y a medias)
        import datetime as _dt
        _chg = os.path.join(AQUI, 'CHANGELOG.md')
        _aviso = pendiente_guard(open(_chg, encoding='utf-8').read())
        if _aviso:
            print(_aviso)
            return 2
        # CHANGELOG: la sección "main — pendiente" se cierra como la versión
        # que se publica (F08 de la revisión externa 2026-12-23) y se abre una
        # pendiente nueva vacía. El histórico queda fechado por release. El
        # guard ya garantizó el marcador: sin él la negativa fue antes.
        _texto = open(_chg, encoding='utf-8').read()
        _rotado = rotar_pendiente(_texto, nueva, _dt.date.today().isoformat())
        open(_chg, 'w', encoding='utf-8').write(_rotado)
        print(f'  ✓ CHANGELOG: sección {nueva} — {_dt.date.today().isoformat()} cerrada, pendiente nueva abierta')
        # la rev del ejemplo pre-commit viaja con el release (test_solido la
        # pinea a la versión empaquetada): READMEs x3 + .pre-commit-hooks.yaml
        for _rf in ('README.md', 'README.es.md', 'README.gl.md', '.pre-commit-hooks.yaml'):
            _p = os.path.join(AQUI, _rf)
            if os.path.exists(_p):
                _t2 = open(_p, encoding='utf-8').read()
                # CUALQUIER rev anterior cuenta (F07, proceso): anclar al
                # reemplazo de la versión actual hacía depender el arreglo de
                # que el README citara exactamente la versión previa
                _t3, _nrev = re.subn(r'rev: v\d+\.\d+\.\d+', f'rev: v{nueva}', _t2)
                if _nrev:
                    open(_p, 'w', encoding='utf-8').write(_t3)
                    print(f'  ✓ {_rf}: rev de pre-commit → v{nueva} ({_nrev})')
        package = 'name = "a11y-toolkit"\nversion = '
        bump_fichero('uv.lock', f'{package}"{actual}"', f'{package}"{nueva}"', 'uv.lock')
        bump_fichero('pyproject.toml', f'version = "{actual}"', f'version = "{nueva}"', 'versión')
        bump_fichero('a11y_toolkit/__init__.py', f"__version__ = '{actual}'", f"__version__ = '{nueva}'", '__version__')
        sj = os.path.join(AQUI, 'server.json')
        d = json.load(open(sj))
        assert d['version'] == actual, f'server.json estaba en {d["version"]}, no en {actual} — revisa a mano'
        d['version'] = nueva
        for p in d.get('packages', []):
            p['version'] = nueva
        json.dump(d, open(sj, 'w'), indent=2, ensure_ascii=False)
        open(sj, 'a').write('\n')
        print('  ✓ server.json: versión y TODOS los paquetes')
        npj = os.path.join(AQUI, 'npm', 'package.json')
        if os.path.exists(npj):
            d = json.load(open(npj))
            d['version'] = nueva
            json.dump(d, open(npj, 'w'), indent=2)
            open(npj, 'a').write('\n')
            print('  ✓ npm/package.json: versión (lanzador Node)')
        # plugin.json (estándar Agent Plugins) viaja versionado con el resto
        pj = os.path.join(AQUI, 'plugin.json')
        if os.path.exists(pj):
            d = json.load(open(pj))
            d['version'] = nueva
            json.dump(d, open(pj, 'w'), indent=2, ensure_ascii=False)
            open(pj, 'a').write('\n')
            print('  ✓ plugin.json: versión (Agent Plugins)')
        # vscode/package.json viaja con la versión del motor (era 0.1.0 huérfana)
        pv = os.path.join(AQUI, 'vscode', 'package.json')
        if os.path.exists(pv):
            d = json.load(open(pv, encoding='utf-8'))
            if d.get('version') != nueva:
                d['version'] = nueva
                json.dump(d, open(pv, 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
                open(pv, 'a', encoding='utf-8').write('\n')
                print('  ✓ vscode/package.json: versión')
        # manifiesto del plugin de Claude Code (.claude-plugin/plugin.json) viaja versionado
        ccp = os.path.join(AQUI, '.claude-plugin', 'plugin.json')
        if os.path.exists(ccp):
            d = json.load(open(ccp, encoding='utf-8'))
            if d.get('version') != nueva:
                d['version'] = nueva
                json.dump(d, open(ccp, 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
                open(ccp, 'a', encoding='utf-8').write('\n')
                print('  ✓ .claude-plugin/plugin.json: versión (Claude Code)')
        # manifiesto de la extensión de Gemini CLI viaja versionado
        gex = os.path.join(AQUI, 'gemini-extension.json')
        if os.path.exists(gex):
            d = json.load(open(gex, encoding='utf-8'))
            if d.get('version') != nueva:
                d['version'] = nueva
                json.dump(d, open(gex, 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
                open(gex, 'a', encoding='utf-8').write('\n')
                print('  ✓ gemini-extension.json: versión (Gemini CLI)')
    # test_mcp derives its version assertion from server.VERSION: nothing to bump there.

    if con_tag:
        from deploy import preview, git
        release_head = git('rev-parse', 'HEAD')
        release_tree = preview()

    print('— gate de release: TODAS las suites por descubrimiento (la lista')
    print('  manual omitía 8 suites — test_locate estuvo roto sin que se viera):')
    import glob as _glob
    _todas = sorted(_glob.glob(os.path.join(AQUI, 'tests', 'test_*.py')))
    for t in _todas:
        try:
            r = subprocess.run([sys.executable, t], capture_output=True,
                               timeout=600, cwd=AQUI)
        except subprocess.TimeoutExpired:
            print(f'  ✗ {os.path.basename(t)} — TIMEOUT (>600s)')
            print('SUITE ROJA — no se versiona nada más. Arregla y reintenta.')
            return 2
        estado = '✓' if r.returncode == 0 else '✗'
        print(f'  {estado} {os.path.basename(t)}')
        if r.returncode != 0:
            # el porqué, no solo el qué: cola del output capturado
            tail = (r.stdout + b'\n' + r.stderr)[-1200:].decode('utf-8', 'replace')
            print(f'  ── cola de {os.path.basename(t)}:\n{tail}')
            print('SUITE ROJA — no se versiona nada más. Arregla y reintenta.')
            return 2

    if con_tag and (preview() != release_tree or git('rev-parse', 'HEAD') != release_head
                    or git('branch', '--show-current') != 'main'):
        print('Checkout changed during release tests. Review and retry.')
        return 2

    # llms.txt incrusta la versión: regenerar tras el bump o el --check del
    # Makefile enrojece al día siguiente (lección v5.17.0: bump sin regen)
    r = subprocess.run([sys.executable, os.path.join(AQUI, 'scripts', 'gen_llms.py')],
                       capture_output=True, timeout=120)
    assert r.returncode == 0, f'llms.txt no regenerado: {r.stderr[-300:]}'
    print('  ✓ llms.txt regenerado con la nueva versión')

    if con_tag:
        r = subprocess.run(['git', 'add', '-A'], cwd=AQUI)
        assert r.returncode == 0
        r = subprocess.run([sys.executable, os.path.join(AQUI, 'scripts', 'check_public_tree.py'),
                            '--all'], cwd=AQUI)
        if r.returncode != 0:
            print('Public tree check failed. Review the staged content before releasing.')
            return 2
        # An empty diff can resume a version commit. Never retry a failing hook.
        if git('write-tree') != git('rev-parse', 'HEAD^{tree}'):
            subprocess.run(['git', 'commit', '-q', '-m', f'v{nueva}: versioned via scripts/versionar.py'],
                           cwd=AQUI, check=True)
        elif not git('log', '-1', '--format=%s').startswith(f'v{nueva}:'):
            print('No version commit to resume.')
            return 2
        r = subprocess.run(['git', 'tag', f'v{nueva}'], cwd=AQUI)
        assert r.returncode == 0
        r = subprocess.run(['git', 'push', '--atomic', '-q', 'origin', 'refs/heads/main', f'refs/tags/v{nueva}'], cwd=AQUI)
        assert r.returncode == 0, 'push falló'
        print(f'✓ v{nueva} commiteada, etiquetada y empujada (PyPI publica el tag; '
              f'registro: mcp-publisher publish)')
        # la release de GitHub no nace del push (lección 25-dic): asegurarla
        # aquí. Fallo → rc 2 y la reanudación la crea.
        if asegura_release_github(nueva) != 0:
            return 2
    else:
        print(f'✓ {nueva} lista en los 4 ficheros. Commitea, etiqueta v{nueva} y empuja.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
