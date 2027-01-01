# Achander

<div align="center">

<img src="brand/achander-logo-principal.svg" alt="" width="360">

[English](README.md) · [Español](README.es.md) · [Galego](README.gl.md)

**Pruebas de accesibilidad web para desarrolladores, agentes de programación y equipos de integración continua**

Achander es un motor de accesibilidad WCAG 2.2 de código abierto y un servidor MCP. Localiza el elemento que causa una barrera, reproduce el problema en el navegador y detecta si vuelve a aparecer.
Python 3.9+ · MIT · Núcleo sin dependencias externas · Sin telemetría

[![CI](https://github.com/kinti/achander/actions/workflows/ci.yml/badge.svg)](https://github.com/kinti/achander/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/a11y-toolkit)](https://pypi.org/project/a11y-toolkit/)
[![npm](https://img.shields.io/npm/v/%40kinti%2Fa11y-toolkit)](https://www.npmjs.com/package/@kinti/a11y-toolkit)
[![Downloads](https://img.shields.io/pypi/dm/a11y-toolkit)](https://pypistats.org/packages/a11y-toolkit)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![ACT automatic: 34 of 37 approved rules complete](https://img.shields.io/badge/ACT%20automatico-34%2F37%20reglas%20aprobadas%20completas-brightgreen)](https://github.com/kinti/achander/blob/main/docs/act-report-summary.md)
[![Dependencies](https://img.shields.io/badge/core%20dependencies-zero-blue)](pyproject.toml)

</div>

[Guía práctica](docs/GUIDE.es.md) · [Configurar MCP](docs/clients.md) · [Validación](docs/VALIDATION.md) · [Novedades](CHANGELOG.md)

## ¿Puede una persona completar la tarea?

Un botón de compra puede tener un nombre accesible y quedar fuera del recorrido del teclado. Un diálogo puede abrirse bien y perder el foco al cerrarse. **Con Achander puedes comprobar tanto el código como el recorrido de la persona que lo usa.**

| Por dónde empezar | Qué puedes averiguar |
| --- | --- |
| **Web o HTML** | Localiza en el código un campo sin etiqueta y comprueba la corrección propuesta. |
| **Navegador y teclado** | Examina el orden del foco, las trampas de teclado y los [cambios entre pasos](docs/TRANSITIONS.md). |
| **Documentos y subtítulos** | Haz una primera revisión de archivos PDF, documentos de Word y subtítulos WebVTT. |
| **[MCP](#mcp)** | Tu agente dispone de 34 herramientas y 4 prompts para investigar avisos y verificar correcciones. |
| **CI y [pre-commit](#pre-commit)** | Compara informes y bloquea los cambios que superen el límite de incidencias que definas. |

**WCAG 2.2** · Señales automáticas en **50 de 55** criterios A/AA. El [informe ACT de la versión 5.81.2](docs/act-report-summary.md) registró **34 implementaciones completas y 3 parciales** de reglas aprobadas. Determinar la conformidad requiere evaluación humana. Un dataset compañero público, [achander-corpus-dataset](https://github.com/kinti/achander-corpus-dataset) (MIT), pinea 101 casos de nombre accesible medidos contra los motores nativos de Chromium, Firefox, WebKit y el Kitesurf de Cloudflare, jamás escritos a mano.

## MCP

34 herramientas MCP, 4 prompts y una habilidad para agentes. Con uv instalado, añade esta configuración a un [cliente compatible](docs/clients.md).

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

> Audita cart.html. Enséñame el elemento que causa cada aviso, propón el cambio mínimo y repite la misma prueba cuando lo apruebe.

<details>
<summary>Las 34 herramientas y los 4 prompts</summary>

<!-- TOOLS:BEGIN -->
## Las herramientas (34)

La referencia completa incluye las descripciones, los argumentos y el
formato de respuesta. Salvo que se indique lo contrario, las herramientas
aceptan `lang` (`en`, `es` o `pt-BR`; algún texto auxiliar sin traducir cae
al inglés) y devuelven JSON. [Referencia MCP](docs/tools.md)

| Herramienta | Categoría | Qué hace |
|---|---|---|
| [`a11y_audit_url`](docs/tools.md#a11y_audit_url) | Auditoría | Auditoría WCAG exprés |
| [`a11y_audit_dom`](docs/tools.md#a11y_audit_dom) | Auditoría | Auditoría WCAG renderizada |
| [`a11y_audit_pdf`](docs/tools.md#a11y_audit_pdf) | Auditoría | Revisión estructural de PDF |
| [`a11y_docx_screen`](docs/tools.md#a11y_docx_screen) | Auditoría | Revisión estructural de DOCX |
| [`a11y_locate`](docs/tools.md#a11y_locate) | Localizar | Localiza un elemento por su nombre accesible |
| [`a11y_journey_verdict`](docs/tools.md#a11y_journey_verdict) | Pruebas a ciegas | Evalúa las dificultades de un recorrido sin visión |
| [`a11y_autofix`](docs/tools.md#a11y_autofix) | Corrección y contraste | Autocorrecciones seguras y deterministas |
| [`a11y_patches`](docs/tools.md#a11y_patches) | Corrección y contraste | Registro de correcciones sellado con SHA-256 |
| [`a11y_contrast_pair`](docs/tools.md#a11y_contrast_pair) | Corrección y contraste | Relación de contraste y resultado por criterio |
| [`a11y_contrast_image`](docs/tools.md#a11y_contrast_image) | Corrección y contraste | Contraste de texto sobre imagen |
| [`a11y_contrast_dom`](docs/tools.md#a11y_contrast_dom) | Corrección y contraste | Mide el contraste del elemento renderizado |
| [`a11y_suggest_color`](docs/tools.md#a11y_suggest_color) | Corrección y contraste | Color que cumple el contraste por dos rectas (blanco/negro) |
| [`a11y_badge`](docs/tools.md#a11y_badge) | Documentar | Insignia SVG con la puntuación y su alcance |
| [`a11y_snapshot`](docs/tools.md#a11y_snapshot) | Regresiones | Captura de accesibilidad y orden de tabulación |
| [`a11y_diff`](docs/tools.md#a11y_diff) | Regresiones | Compara dos capturas de accesibilidad |
| [`a11y_diff_urls`](docs/tools.md#a11y_diff_urls) | Regresiones | Compara la accesibilidad de dos URL |
| [`a11y_aria_live_snippet`](docs/tools.md#a11y_aria_live_snippet) | Regresiones | Script de seguimiento de mensajes `aria-live` |
| [`a11y_criterion`](docs/tools.md#a11y_criterion) | Referencia y validación | Criterio WCAG explicado |
| [`a11y_html_validate`](docs/tools.md#a11y_html_validate) | Referencia y validación | Validación W3C Nu |
| [`a11y_keyboard`](docs/tools.md#a11y_keyboard) | Interacciones | Trampas de teclado y destino de los enlaces de salto |
| [`a11y_forms`](docs/tools.md#a11y_forms) | Interacciones | Prueba de errores de formulario |
| [`a11y_hover`](docs/tools.md#a11y_hover) | Interacciones | Comprueba si los mensajes emergentes se pueden cerrar (1.4.13) |
| [`a11y_reflow`](docs/tools.md#a11y_reflow) | Interacciones | Sondas de perturbación de layout: reflujo 320px y overrides de 1.4.12 |
| [`a11y_scroll`](docs/tools.md#a11y_scroll) | Interacciones | Auditoría de desplazamiento infinito (pasiva por defecto; con interactive=true pulsa solo el control que indiques) |
| [`a11y_sr_transcript`](docs/tools.md#a11y_sr_transcript) | Interacciones | Transcripción del árbol de accesibilidad del navegador |
| [`a11y_reduced_motion`](docs/tools.md#a11y_reduced_motion) | Interacciones | Comprueba la preferencia `prefers-reduced-motion` |
| [`a11y_forced_colors`](docs/tools.md#a11y_forced_colors) | Interacciones | Supervivencia en forced-colors e indicadores de foco que solo viven en una sombra |
| [`a11y_vtt_check`](docs/tools.md#a11y_vtt_check) | Interacciones | Calidad de subtítulos WebVTT |
| [`a11y_disprove`](docs/tools.md#a11y_disprove) | Cobertura y evidencia | Vuelve a comprobar los hallazgos de una auditoría |
| [`a11y_ledger`](docs/tools.md#a11y_ledger) | Cobertura y evidencia | Mantiene un registro de cobertura entre auditorías |
| [`a11y_wcag3_preview`](docs/tools.md#a11y_wcag3_preview) | Cobertura y evidencia | Vista previa del borrador WCAG 3 (sin puntuación) |
| [`a11y_scope`](docs/tools.md#a11y_scope) | Cobertura y evidencia | Propone el alcance y la aplicabilidad para revisión |
| [`a11y_oracle`](docs/tools.md#a11y_oracle) | Cobertura y evidencia | Registra las respuestas a las preguntas del motor con su evidencia |
| [`a11y_route`](docs/tools.md#a11y_route) | Diagnóstico | Propone comprobaciones según el objetivo o la página |
<!-- TOOLS:END -->

### Los 4 prompts

| Prompt | Para qué sirve |
| --- | --- |
| `audit-page` | Audita una página y planifica las pruebas con teclado, lector de pantalla y zoom. |
| `fix-contrast` | Encuentra y aplica un color de texto que cumple el contraste sobre el fondo medido. |
| `pre-deploy-check` | Audita una URL y la compara con una captura de accesibilidad guardada. |
| `blindfold-task` | Intenta completar una tarea con nombres accesibles y acciones de teclado, y registra las dificultades de cada paso. |

</details>

## Audita una página con un comando

Con [uv](https://docs.astral.sh/uv/) instalado, sustituye la URL de ejemplo por la tuya. La primera ejecución descarga Achander.

```sh
uvx --from a11y-toolkit achander audit --url https://example.com
```

La validación de autocomplete acepta la lista completa de campos autofill de HTML, incluidas todas las piezas del teléfono (`tel-local-prefix`, `tel-local-suffix`) y los tratamientos de cortesía u organización. Los hallazgos renderizados señalan a un único nodo: el selector corto se conserva solo si resuelve a ese elemento, y si no se emite y verifica la cadena `:nth-child` completa. `requires_review` marca toda observación que pide ojos humanos (multimedia, propósito del SVG, grupos de enlaces con el mismo nombre, regiones con scroll) por igual en informes estáticos y renderizados. Un optgroup de select lleva su atributo `label` como nombre accesible del grupo, igual que los árboles nativos de Chromium y Ladybird. Un corpus diferencial sellado con los fixtures del parser de Ladybird (BSD-2) vive en `tests/fixtures/ladybird`, reproducible con `scripts/ladybird_diff.py`. Cada hallazgo lleva además un `outcome` explícito: `fail` para una violación observada, `cantTell` con una frase `missing_facts` que nombra el dato que falta por comprobar a mano (si el vídeo tiene pista de audio, si el propio navegador mide el control por debajo de 24 px). Los controles nativos conservan el tamaño que les da el navegador: un botón con tamaño por defecto nunca falla el mínimo de 24 px, y cuando el propio agente lo pinta más pequeño el informe solo añade una nota baja `target_size_ua_review`. El export EARL sigue ese outcome y no la severidad. En `a11y_diff`, la comparación del árbol de accesibilidad es semántica: los nodos destilados del aria_snapshot se emparejan y los cambios se clasifican en añadidos, eliminados, renombrados y cambios de estado, así un desplazamiento entre hermanos no fabrica ruido y  un texto visible que cambia aparece como renombrado. El transcript de lector (`a11y_sr_transcript`) habla además en pasos estructurados (Text, Element, Start y End con profundidad, más las listas de navegación estructural por encabezados, landmarks, enlaces, campos y tablas), y `transcript_diff` dice si un cambio de DOM alteró lo que se oye. Las páginas Flutter web que sirven marcadores `flt-*` sin nodo `flt-semantics` reciben un hallazgo de revisión que nombra el dato que falta (el árbol solo existe tras la activación invisible de accesibilidad), y las declaraciones dentro de una consulta `forced-colors` que conservan colores propios en vez de colores del sistema se marcan a revisión, con un advisory sin puntuación para las consultas escritas con valor y los efectos que dependen de mezcla.

En informes HTML estáticos, role_authoring_review identifica roles abstractos mezclados con un rol concreto. Elimina los abstractos y conserva el orden de los roles concretos. Cuenta elementos y muestra hasta cinco ejemplos. El aviso no cambia la puntuación ni ACT.

Este comando analiza el HTML que devuelve el servidor. Si la interfaz se genera con JavaScript, usa las [pruebas en navegador](#browser). Para probarlo en local, [corrige un botón y simula una regresión](#cart).
<details>
<summary>Ver la auditoría y la nueva comprobación (GIF)</summary>

![Achander detecta una imagen sin alternativa y un campo sin etiqueta, propone un texto más oscuro y vuelve a auditar la página corregida.](docs/demo.gif)

</details>

<details>
<summary>Ver el control de regresiones (GIF)</summary>

![Dos problemas nuevos bloquean el guardado. Tras corregirlos, el archivo se guarda.](docs/gate-demo.gif)

</details>

<a id="cart"></a>

<a id="browser"></a>

## Prueba en un navegador

```sh
python -m pip install playwright pillow
python -m playwright install chromium
achander dom https://example.com
achander kbd https://example.com
```

La auditoría renderizada también comprueba el nombre accesible de gráficos div, span y SVG cuyo rol efectivo es img.

Usa `dom` para la página renderizada y `kbd` para la navegación con teclado. Si se pierde el foco al cerrar un diálogo, registra la [secuencia de acciones](docs/TRANSITIONS.md). Usa un entorno de pruebas para acciones que puedan enviar datos.

<details>
<summary>Más ejemplos de informes reales</summary>

![El campo de correo de la demo aparece recuadrado con la marca m1. El panel marks.json muestra dos hallazgos con esa misma marca.](docs/annotated-page.png)

![Un titular blanco cruza un acantilado oscuro y un cielo luminoso. La celda superior derecha de la caja del titular aparece resaltada.](docs/photo-contrast.png)

![Antes de corregir, 64 de 100, cribado automatizado](docs/badges/demo-before.es.svg) ![Tras añadir el texto alternativo, 76 de 100, cribado automatizado](docs/badges/demo-partial.es.svg) ![Tras las correcciones de la demo, 94 de 100, cribado automatizado](docs/badges/demo-after.es.svg)

![El formulario del boletín Acme Weekly junto a su árbol de accesibilidad en Chromium, con el botón de flecha resaltado en ambos.](docs/blindfold-snapshot.png)

[Mira el intento de suscripción y el veredicto de tarea bloqueada que produjo (GIF animado)](docs/blindfold.gif)

![El orden de lectura de a11y_sr_transcript termina con el campo Your email y el botón de flecha.](docs/sr-transcript.png)

</details>

## Comprueba el contraste en local

```sh
uvx --from a11y-toolkit achander pair "#999999" "#ffffff"
uvx --from a11y-toolkit achander pair "#767676" "#ffffff"
```

Sobre blanco, el primer gris ofrece **2,85:1**. El segundo alcanza **4,54:1** y supera por poco el mínimo AA de 4,5:1 para texto normal. Esta prueba solo evalúa los dos colores indicados.

<img src="docs/contrast-example.svg" width="600" alt="">

## ¿Para qué sirve este botón?

Guarda este ejemplo como `cart.html`. La × se ve en pantalla, pero queda oculta para las tecnologías de apoyo. El botón se queda sin nombre accesible.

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

Ejecuta estos comandos en un entorno virtual de Python. Busca `data-a11y-id="m1"` en el código del botón en `annotated.html`. En `marks.json`, el mismo identificador apunta a `ctrl_name` (WCAG 4.1.2).

```sh
python -m pip install a11y-toolkit
achander audit --file cart.html > report.json
achander annotate cart.html --report report.json -o annotated.html --marks marks.json
```

Si la acción elimina el artículo, indica esa acción en el idioma de la página. Sustituye el botón en el archivo original.

```html
<button aria-label="Remove item"><span aria-hidden="true">×</span></button>
```

Repite la auditoría. Comprueba que ha desaparecido el aviso `ctrl_name` antes de guardar la nueva referencia. Una persona debe confirmar que el nombre describe lo que hace el botón.

```sh
achander audit --file cart.html > fixed.json
achander budget --init --audit fixed.json > budget.json
```

En cambios posteriores, compara el resultado con ese límite. El código de salida 0 indica que se respeta, 1 que la comprobación quedó incompleta y 2 que se superó.

```sh
achander audit --file cart.html > next.json
achander budget --budget budget.json --audit next.json
```

**Simula una regresión.** Cambia `next.json` por `report.json` en el último comando. El aviso original reaparece como bloqueo y el comando devuelve 2.

¿Te preguntas por qué un control acabó con un nombre que no esperabas? El inspector reconstruye la cadena de decisiones: qué rama ganó, qué texto visible se ignoró, qué lo nombraría sin la rama equivocada.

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

## Qué demuestran las cifras

50 de los 55 criterios A/AA de WCAG 2.2 tienen al menos una señal automática. Es una medida de cobertura. Para determinar la conformidad hace falta evaluación humana.

El [informe ACT](docs/act-report-summary.md) de **5.81.2** registró 34 implementaciones completas y 3 parciales de reglas aprobadas. En las 49 reglas mapeadas, 746 de 781 casos coincidieron exactamente, 35 quedaron para revisión y se detectaron 238 de los 253 fallos esperados.

[Corpus y exclusiones](docs/ACT-COVERAGE.md) · [Revisión asistida por separado](docs/act-oracle-review.md)

## Privacidad y comunidad

El análisis de archivos se ejecuta en local. Las pruebas de URL contactan con el sitio. Los validadores externos y los agentes conectados pueden recibir contenido de la página. Revisa su configuración antes de usar datos privados.

## 🖥️ ¿Prefieres una extensión de navegador?

La extensión gratuita Lince ejecuta el mismo motor de auditoría en Chrome y Firefox:

[![Install Lince from the Chrome Web Store](https://img.shields.io/badge/Lince-Chrome_Web_Store-4285F4?logo=googlechrome&logoColor=white)](https://chromewebstore.google.com/detail/lince-%C2%B7-accessibility-aud/jeondfjhnmbjhpknofdioibhbhpophno) · [![Install Lince from Firefox Add-ons](https://img.shields.io/badge/Lince-Firefox_Add--ons-FF7139?logo=firefoxbrowser&logoColor=white)](https://addons.mozilla.org/firefox/addon/lince-accessibility-audit/)

## 🛡️ Confianza, seguridad y distribución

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

Las releases de npm usan procedencia OIDC de GitHub. La ficha del registro
oficial de MCP se publica cuando PyPI y npm sirven la versión, y un workflow
dedicado prueba el wheel construido fuera del checkout del repositorio
antes de cada release.

[Achander](https://achander.com/)

[Contribuir](.github/CONTRIBUTING.md) · [Seguridad](SECURITY.md) · [MIT](LICENSE)

Galicia · [Jesús Quintana Fernández](https://jquin.net/)
