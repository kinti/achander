# Achander

<div align="center">

<img src="brand/achander-logo-principal.svg" alt="" width="360">

[English](README.md) · [Español](README.es.md) · [Galego](README.gl.md)

**Probas de accesibilidade web para desenvolvedores, axentes de programación e equipos de integración continua**

Achander é un motor de accesibilidade WCAG 2.2 de código aberto e un servidor MCP. Localiza o elemento que causa unha barreira, reproduce o problema no navegador e detecta se volve aparecer.
Python 3.9+ · MIT · Núcleo sen dependencias externas · Sen telemetría

[![CI](https://github.com/kinti/achander/actions/workflows/ci.yml/badge.svg)](https://github.com/kinti/achander/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/a11y-toolkit)](https://pypi.org/project/a11y-toolkit/)
[![npm](https://img.shields.io/npm/v/%40kinti%2Fa11y-toolkit)](https://www.npmjs.com/package/@kinti/a11y-toolkit)
[![Downloads](https://img.shields.io/pypi/dm/a11y-toolkit)](https://pypistats.org/packages/a11y-toolkit)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![ACT automatic: 34 of 37 approved rules complete](https://img.shields.io/badge/ACT%20automatico-34%2F37%20regras%20aprobadas%20completas-brightgreen)](https://github.com/kinti/achander/blob/main/docs/act-report-summary.md)
[![Dependencies](https://img.shields.io/badge/core%20dependencies-zero-blue)](pyproject.toml)

</div>

[Guía práctica](docs/GUIDE.gl.md) · [Configurar MCP](docs/clients.md) · [Validación](docs/VALIDATION.md) · [Novidades](CHANGELOG.md)

## Pode unha persoa completar a tarefa?

Un botón de compra pode ter un nome accesible e quedar fóra do percorrido do teclado. Un diálogo pode abrirse ben e perder o foco ao pecharse. **Con Achander podes comprobar tanto o código como o percorrido da persoa que o usa.**

| Por onde comezar | Que podes descubrir |
| --- | --- |
| **Web ou HTML** | Localiza no código un campo sen etiqueta e comproba a corrección proposta. |
| **Navegador e teclado** | Examina a orde do foco, as trampas de teclado e os [cambios entre pasos](docs/TRANSITIONS.md). |
| **Documentos e subtítulos** | Fai unha primeira revisión de ficheiros PDF, documentos de Word e subtítulos WebVTT. |
| **[MCP](#mcp)** | O teu axente dispón de 34 ferramentas e 4 prompts para investigar avisos e verificar correccións. |
| **CI e [pre-commit](#pre-commit)** | Compara informes e bloquea os cambios que superen o límite de incidencias que definas. |

**WCAG 2.2** · Sinais automáticos en **50 de 55** criterios A/AA. O [informe ACT da versión 5.81.2](docs/act-report-summary.md) rexistrou **34 implementacións completas e 3 parciais** de regras aprobadas. Determinar a conformidade require avaliación humana. Un dataset compañeiro público, [achander-corpus-dataset](https://github.com/kinti/achander-corpus-dataset) (MIT), pinea 101 casos de nome accesible medidos contra os motores nativos de Chromium, Firefox, WebKit e o Kitesurf de Cloudflare, xamais escritos á man.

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

## Audita unha páxina cun comando

Con [uv](https://docs.astral.sh/uv/) instalado, substitúe o URL de exemplo polo teu. A primeira execución descarga Achander.

```sh
uvx --from a11y-toolkit achander audit --url https://example.com
```

A validación de autocomplete acepta a lista completa de campos autofill de HTML, incluídas todas as pezas do teléfono (`tel-local-prefix`, `tel-local-suffix`) e os tratamentos de cortesía ou organización. Os achados renderizados sinalan un único nodo: o selector curto consérvase só se resolve a ese elemento, e se non úsase e verifícase a cadea `:nth-child` completa. `requires_review` marca toda observación que pide ollos humanos (multimedia, propósito do SVG, grupos de ligazóns co mesmo nome, rexións con scroll) por igual en informes estáticos e renderizados. Un optgroup de select leva o seu atributo `label` como nome accesible do grupo, igual ca as árbores nativas de Chromium e Ladybird. Un corpus diferencial selado cos fixtures do parser de Ladybird (BSD-2) vive en `tests/fixtures/ladybird`, reproducible con `scripts/ladybird_diff.py`. Cada achado leva ademais un `outcome` explícito: `fail` para unha violación observada, `cantTell` cunha frase `missing_facts` que nomea o dato que falta por comprobar a man (se o vídeo ten pista de audio, se o propio navegador mide o control por debaixo de 24 px). Os controis nativos conservan o tamaño que lles dá o navegador: un botón con tamaño por defecto nunca falla o mínimo de 24 px, e cando o propio axente o pinta máis pequeno o informe só engade unha nota baixa `target_size_ua_review`. O export EARL segue ese outcome e non a severidade. En `a11y_diff`, a comparación da árbore de accesibilidade é semántica: os nodos destilados do aria_snapshot emparéllanse e os cambios clasifícanse en engadidos, eliminados, renomeados e cambios de estado, así un desprazamento entre irmáns non fabrica ruído e  un texto visible que cambia aparece como renomeado. O transcript de lector (`a11y_sr_transcript`) fala ademais en pasos estruturados (Text, Element, Start e End con profundidade, máis as listas de navegación estrutural por títulos, landmarks, ligazóns, campos e táboas), e `transcript_diff` di se un cambio de DOM alterou o que se oe. As páxinas Flutter web que serven marcadores `flt-*` sen nodo `flt-semantics` reciben un achado de revisión que nomea o dato que falta (a árbore só existe tras a activación invisible de accesibilidade), e as declaracións dentro dunha consulta `forced-colors` que conservan cores propias en vez de cores do sistema márcanse a revisión, cun advisory sen puntuación para as consultas escritas con valor e os efectos que dependen de mestura.

Nos informes HTML estáticos, role_authoring_review identifica roles abstractos mesturados cun rol concreto. Elimina os abstractos e conserva a orde dos roles concretos. Conta elementos e amosa ata cinco exemplos. O aviso non cambia a puntuación nin ACT.

Este comando analiza o HTML que devolve o servidor. Se a interface se xera con JavaScript, usa as [probas no navegador](#browser). Para probalo en local, [corrixe un botón e simula unha regresión](#cart).
<details>
<summary>Ver a auditoría e a nova comprobación (GIF)</summary>

![Achander detecta unha imaxe sen alternativa e un campo sen etiqueta, propón unha cor máis escura para o texto e volve auditar a páxina corrixida.](docs/demo.gif)

</details>

<details>
<summary>Ver o control de regresións (GIF)</summary>

![Dous problemas novos bloquean a gravación. Tras corrixilos, o ficheiro gárdase.](docs/gate-demo.gif)

</details>

<a id="cart"></a>

<a id="browser"></a>

## Proba nun navegador

```sh
python -m pip install playwright pillow
python -m playwright install chromium
achander dom https://example.com
achander kbd https://example.com
```

A auditoría renderizada tamén comproba o nome accesible dos gráficos div, span e SVG co rol efectivo img.

Usa `dom` para a páxina renderizada e `kbd` para a navegación co teclado. Se se perde o foco ao pechar un diálogo, rexistra a [secuencia de accións](docs/TRANSITIONS.md). Usa un contorno de probas para accións que poidan enviar datos.

<details>
<summary>Máis exemplos de informes reais</summary>

![O campo de correo da demo aparece enmarcado coa marca m1.](docs/annotated-page.png)

![Un titular branco cruza un acantilado escuro e un ceo luminoso.](docs/photo-contrast.png)

![Antes de corrixir, 64 de 100, cribado automatizado](docs/badges/demo-before.es.svg) ![Tras engadir o texto alternativo, 76 de 100, cribado automatizado](docs/badges/demo-partial.es.svg) ![Tras as correccións da demo, 94 de 100, cribado automatizado](docs/badges/demo-after.es.svg)

![O formulario do boletín Acme Weekly xunto á súa árbore de accesibilidade en Chromium.](docs/blindfold-snapshot.png)

[Vexa o intento de subscrición e o veredicto bloqueado (GIF animado)](docs/blindfold.gif)

</details>

## Comproba o contraste en local

```sh
uvx --from a11y-toolkit achander pair "#999999" "#ffffff"
uvx --from a11y-toolkit achander pair "#767676" "#ffffff"
```

Sobre branco, o primeiro gris ofrece **2,85:1**. O segundo acada **4,54:1** e supera por pouco o mínimo AA de 4,5:1 para texto normal. Esta proba só avalía as dúas cores indicadas.

<img src="docs/contrast-example.svg" width="600" alt="">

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

Pregúntasche por que un control acabou cun nome que non esperabas?
O inspector reconstrúe a cadea de decisións: que rama gañou, que texto
visible se ignorou e que o nomearía sen a rama equivocada.

```sh
achander why --file cart.html --query "Remove item"
achander why --file cart.html --id cart-btn
```
## pre-commit

`.pre-commit-config.yaml`

```yaml
repos:
  - repo: https://github.com/kinti/achander
    rev: v5.93.28
    hooks:
      - id: achander-audit
```

## Que demostran as cifras

50 dos 55 criterios A/AA das WCAG 2.2 teñen polo menos un sinal automático. É unha medida de cobertura. Para determinar a conformidade cómpre avaliación humana.

O [informe ACT](docs/act-report-summary.md) de **5.81.2** rexistrou 34 implementacións completas e 3 parciais de regras aprobadas. Nas 49 regras mapeadas, 746 de 781 casos coincidiron exactamente, 35 quedaron para revisión e detectáronse 238 dos 253 fallos esperados.

[Corpus e exclusións](docs/ACT-COVERAGE.md) · [Revisión asistida por separado](docs/act-oracle-review.md)

## Privacidade e comunidade

A análise de ficheiros execútase en local. As probas de URL contactan co sitio. Os validadores externos e os axentes conectados poden recibir contido da páxina. Revisa a súa configuración antes de usar datos privados.

## 🖥️ Prefires unha extensión de navegador?

A extensión gratuíta Lince executa o mesmo motor de auditoría en Chrome e Firefox:

[![Install Lince from the Chrome Web Store](https://img.shields.io/badge/Lince-Chrome_Web_Store-4285F4?logo=googlechrome&logoColor=white)](https://chromewebstore.google.com/detail/lince-%C2%B7-accessibility-aud/jeondfjhnmbjhpknofdioibhbhpophno) · [![Install Lince from Firefox Add-ons](https://img.shields.io/badge/Lince-Firefox_Add--ons-FF7139?logo=firefoxbrowser&logoColor=white)](https://addons.mozilla.org/firefox/addon/lince-accessibility-audit/)

## 🛡️ Confianza, seguridade e distribución

[![MCP](https://img.shields.io/badge/Model%20Context%20Protocol-server-purple)](https://modelcontextprotocol.io)
[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-pink)](https://github.com/sponsors/kinti)
[![Socket score](https://socket.dev/api/badge/pypi/package/a11y-toolkit)](https://socket.dev/pypi/package/a11y-toolkit/overview)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/kinti/achander/badge)](https://scorecard.dev/viewer/?uri=github.com/kinti/achander)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/16107/badge)](https://www.bestpractices.dev/en/projects/16107)
[![Releases](https://img.shields.io/badge/releases-OIDC%20provenance%20signed-blue)](.github/workflows/publish.yml)
[![Python Versions](https://img.shields.io/pypi/pyversions/a11y-toolkit)](https://pypi.org/project/a11y-toolkit/)
[![GitHub Release](https://img.shields.io/github/v/release/kinti/achander)](https://github.com/kinti/achander/releases)

<p align="center">
  <a href="https://madebyhuman.iamjarl.com"><img src="https://madebyhuman.iamjarl.com/badges/loop-white.svg" alt="Human in the Loop" height="34"></a>
</p>

As releases de npm usan procedencia OIDC de GitHub. A ficha do rexistro
oficial de MCP publícase cando PyPI e npm serven a versión, e un workflow
dedicado proba o wheel construído fóra do checkout do repositorio antes
de cada release.

[Achander](https://achander.com/)

[Colaborar](.github/CONTRIBUTING.md) · [Seguridade](SECURITY.md) · [MIT](LICENSE)

Galicia · [Jesús Quintana Fernández](https://jquin.net/)
