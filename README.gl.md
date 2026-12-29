# Achander

<img src="brand/achander-logo-principal.svg" alt="" width="260">

[English](README.md) · [Español](README.es.md) · [Galego](README.gl.md)

**Detecta barreiras de accesibilidade no teu HTML, localízaas na páxina e comproba a corrección en local.**

Achander é un motor de código aberto para avaliar a accesibilidade segundo as WCAG 2.2 desde a terminal, un axente de programación ou a integración continua. Podes comezar cun ficheiro ou probar un percorrido completo co teclado no navegador.

Python 3.9+ · MIT · Núcleo sen dependencias externas · Sen telemetría

[![CI](https://github.com/kinti/achander/actions/workflows/ci.yml/badge.svg)](https://github.com/kinti/achander/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/a11y-toolkit)](https://pypi.org/project/a11y-toolkit/)
[![npm](https://img.shields.io/npm/v/%40kinti%2Fa11y-toolkit)](https://www.npmjs.com/package/@kinti/a11y-toolkit)

[Guía práctica](docs/GUIDE.gl.md) · [Configurar MCP](docs/clients.md) · [Validación](docs/VALIDATION.md) · [Novidades](CHANGELOG.md)

## Próbao con uv

```sh
uvx --from a11y-toolkit achander pair "#999999" "#ffffff"
uvx --from a11y-toolkit achander pair "#767676" "#ffffff"
```

Sobre branco, o primeiro gris ofrece **2,85:1**. O segundo acada **4,54:1** e supera por pouco o mínimo AA de 4,5:1 para texto normal. Esta proba só avalía as dúas cores indicadas.

## Para que serve este botón?

Garda este exemplo como `cart.html`. O × vese na pantalla, pero queda oculto para as tecnoloxías de apoio. O botón queda sen nome accesible.

```html
<!doctype html>
<html lang="en">
<title>Cart</title>
<main>
  <h1>Cart</h1>
  <button><span aria-hidden="true">×</span></button>
</main>
</html>
```

Executa estes comandos nun contorno virtual de Python. Busca `data-a11y-id="m1"` no código do botón en `annotated.html`. En `marks.json`, o mesmo identificador apunta a `ctrl_name` (WCAG 4.1.2).

```sh
python -m pip install a11y-toolkit
achander audit --file cart.html > report.json
achander annotate cart.html --report report.json -o annotated.html --marks marks.json
```

Se a acción elimina o artigo, indica esa acción no idioma da páxina. Substitúe o botón no ficheiro orixinal.

```html
<button aria-label="Remove item"><span aria-hidden="true">×</span></button>
```

Repite a auditoría. Comproba que desapareceu o aviso `ctrl_name` antes de gardar a nova referencia. Unha persoa debe confirmar que o nome describe o que fai o botón.

```sh
achander audit --file cart.html > fixed.json
achander budget --init --audit fixed.json > budget.json
```

Nos cambios posteriores, compara o resultado con ese límite. O código de saída 0 indica que se respecta, 1 que a comprobación quedou incompleta e 2 que se superou.

```sh
achander audit --file cart.html > next.json
achander budget --budget budget.json --audit next.json
```

**Simula unha regresión.** Cambia `next.json` por `report.json` no último comando. O aviso orixinal reaparece como bloqueo e o comando devolve 2.
## Proba nun navegador

```sh
python -m pip install playwright pillow
python -m playwright install chromium
achander dom https://example.com
achander kbd https://example.com
```

Usa `dom` para a páxina renderizada e `kbd` para a navegación co teclado. Se se perde o foco ao pechar un diálogo, rexistra a [secuencia de accións](docs/TRANSITIONS.md). Usa un contorno de probas para accións que poidan enviar datos.

## MCP

34 ferramentas MCP, 4 prompts e unha habilidade para axentes. Con uv instalado, engade esta configuración a un [cliente compatible](docs/clients.md).

```json
{
  "mcpServers": {
    "achander": {
      "command": "uvx",
      "args": ["--from", "a11y-toolkit", "a11y-toolkit-mcp"]
    }
  }
}
```

> Audita cart.html. Amósame o elemento que causa cada aviso, propón o cambio mínimo e repite a mesma proba cando o aprobe.

[MCP](docs/tools.md)

## pre-commit

`.pre-commit-config.yaml`

```yaml
repos:
  - repo: https://github.com/kinti/achander
    rev: v5.93.15
    hooks:
      - id: achander-audit
```

## Que demostran as cifras

50 dos 55 criterios A/AA das WCAG 2.2 teñen polo menos un sinal automático. É unha medida de cobertura. Para determinar a conformidade cómpre avaliación humana.

O [informe ACT](docs/act-report-summary.md) de **5.81.2** rexistrou 34 implementacións completas e 3 parciais de regras aprobadas. Nas 49 regras mapeadas, 746 de 781 casos coincidiron exactamente, 35 quedaron para revisión e detectáronse 238 dos 253 fallos esperados.

[Corpus e exclusións](docs/ACT-COVERAGE.md) · [Revisión asistida por separado](docs/act-oracle-review.md)

## Privacidade e comunidade

A análise de ficheiros execútase en local. As probas de URL contactan co sitio. Os validadores externos e os axentes conectados poden recibir contido da páxina. Revisa a súa configuración antes de usar datos privados.

Lince · [Chrome](https://chromewebstore.google.com/detail/lince-%C2%B7-accessibility-aud/jeondfjhnmbjhpknofdioibhbhpophno) · [Firefox](https://addons.mozilla.org/firefox/addon/lince-accessibility-audit/) · [Achander](https://achander.com/)

[Colaborar](.github/CONTRIBUTING.md) · [Seguridade](SECURITY.md) · [MIT](LICENSE)

Galicia · [Jesús Quintana Fernández](https://jquin.net/)