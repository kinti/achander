# Achander

<div align="center">

<img src="brand/achander-logo-principal.svg" alt="Achander" width="360">

### Motor de auditoría de accesibilidad web WCAG 2.2 y servidor MCP de código abierto

**Encuentra problemas de accesibilidad. Entiende cómo corregirlos. Verifica la corrección.**

Audita sitios web, HTML, documentos y flujos interactivos desde tu terminal,
tu agente de programación o tu pipeline de CI.

Python 3.9+ · MIT · Cero dependencias en el núcleo · Cero telemetría · Resultados en español e inglés

[Inicio rápido](#-inicio-rápido) · [Configurar MCP](docs/clients.md) · [Elige una comprobación](#-elige-la-comprobación-adecuada) · [Validación](#-cobertura-y-validación) · [Documentation](README.md) · [Galego](README.gl.md)

[![CI](https://github.com/kinti/achander/actions/workflows/ci.yml/badge.svg)](https://github.com/kinti/achander/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/a11y-toolkit)](https://pypi.org/project/a11y-toolkit/)
[![npm](https://img.shields.io/npm/v/%40kinti%2Fa11y-toolkit)](https://www.npmjs.com/package/@kinti/a11y-toolkit)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![ACT automatic: 34 of 37 approved rules complete](https://img.shields.io/badge/ACT%20automatico-34%2F37%20reglas%20aprobadas%20completas-brightgreen)](https://github.com/kinti/achander/blob/main/docs/act-report-summary.md)
[![Dependencies](https://img.shields.io/badge/core%20dependencies-zero-blue)](pyproject.toml)

</div>

## 🚀 Achander en 10 segundos

```bash
uvx --from a11y-toolkit achander audit --url https://example.com
```

El mismo motor incorpora **38 herramientas MCP, 5 prompts y una skill** para
agentes de programación, y funciona donde MCP funcione: Claude Code,
Cursor, Codex CLI, GitHub Copilot, Windsurf, Cline, OpenCode y Zed.
[Guía de instalación por cliente](docs/clients.md) · [Opciones de instalación](llms-install.md)

## ¿Por qué Achander?

| | |
|---|---|
| **Cobertura WCAG 2.2** | Señales automatizadas en 50 de 55 criterios A/AA (91%), cada una con su corrección en español e inglés. |
| **El teclado como comprobación de primera** | Orden de foco, trampas, transcripciones de lector de pantalla y veredictos de tareas a ciegas: no solo escaneo estático de HTML. |
| **Evidencia verificable** | Paquetes de evidencia con sellos de integridad, borradores VPAT/OpenACR y propuestas de alcance: la máquina encuentra, la persona firma. |
| **Prevención de regresiones** | Presupuestos estructurales, matrices de motores y un guard de escritura frenan los hallazgos nuevos antes de la release. |
| **Procedencia en cada informe** | Motor, versión y el navegador que corrió de verdad, sellados en cada auditoría. |
| **Validación transparente** | Benchmarks públicos contra el corpus del W3C y axe-core, tests reproducibles, límites documentados, notas honestas. |

### Medido contra las reglas ACT del W3C

| Validación | Resultado |
|---|---|
| Ejecución automática | **34 de 37** reglas aprobadas completas |
| Con revisión asistida | **[37 de 37](docs/act-oracle-review.md)** |

La automatización no puede establecer el cumplimiento completo de WCAG:
cada nota de este motor lo dice junto al número.
[Resultados](docs/act-report-summary.md) · [Metodología y límites](docs/act-oracle-review.md) · [Benchmarks y exactitud](#-cobertura-y-validación)

## ⚡ Inicio rápido

### Prueba la CLI

Mide el contraste entre dos colores con `uvx`. La relación esperada es
**4,54:1**. [Guía de uv](https://docs.astral.sh/uv/guides/tools/)

```sh
uvx --from a11y-toolkit achander pair "#767676" "#ffffff"
```

Instala la CLI con `uv tool install a11y-toolkit` o ejecuta
`python -m pip install a11y-toolkit` en el entorno Python de tu proyecto.
Después, audita una página pública o añade `--file page.html` para auditar
un archivo HTML local. Usa `--lang es` para recibir el informe en español.

```sh
achander audit --url https://example.com
```

Si Python devuelve un error de verificación del certificado TLS, revisa la
cadena de certificados del sitio y el almacén que usa ese intérprete. Con
`uvx`, elige un Python instalado que confíe en la cadena de certificados del
sitio. Sustituye la ruta de ejemplo por la del ejecutable de Python.

```sh
uvx --python /ruta/a/python3 --from a11y-toolkit achander audit --url https://example.com --lang es
```

Si el informe requiere referencias europeas o francesas, añade el perfil
correspondiente. La guía recoge también el trabajo para la EAA y las evidencias
y borradores disponibles para Section 508. [Estándares y correspondencias](docs/standards-coverage.md)

```sh
achander audit --url https://example.com --standard en301549 --lang es
achander audit --url https://example.com --standard rgaa --lang es
```

Si ya usas a11y-toolkit, tus instalaciones, configuraciones MCP y scripts con
`a11ytoolkit` siguen funcionando. El comando `achander` se incluye al actualizar.
[Migración y compatibilidad](docs/migration-achander.md)

Cada hallazgo incluye el criterio WCAG, la gravedad y cómo corregirlo.
Consulta `not_measured` para ver qué criterios quedan pendientes en esta
auditoría. Ejecuta `achander route --url https://example.com` para ver
qué comprobaciones conviene hacer después. La CLI escribe en UTF-8 en todas
las plataformas, así que un informe enviado a un archivo o a otro comando
(`> informe.json`) sigue siendo válido en Windows.

<details open>
<summary>Auditoría, corrección de contraste y comprobación final (GIF animado)</summary>

![La auditoría detecta una imagen sin texto alternativo y un campo sin etiqueta. El chequeo de contraste propone un color más oscuro y la nueva auditoría, ya con las correcciones, muestra la mejora.](docs/demo.gif)

</details>

### Conecta tu agente de programación

> mcp-name: io.github.kinti/a11y-toolkit

Registra un servidor MCP por **stdio** con el comando y los argumentos
indicados. Usa el formato de configuración de tu cliente. [Guía de instalación por cliente](docs/clients.md)

```text
command: uvx
args: --from a11y-toolkit a11y-toolkit-mcp
```

Para usar el lanzador de npm, ejecuta
`npx -y -p @kinti/a11y-toolkit a11y-toolkit-mcp`. Incluye el motor y
utiliza un intérprete local de Python 3.9+. [Opciones de instalación](llms-install.md)

La publicación en npm usa OIDC de GitHub. La ficha oficial de MCP se
registra cuando PyPI y npm sirven esa versión. [Publicación de versiones](docs/ARCHITECTURE.md#release-workflow)


Una vez conectado, pide al agente que llame a `a11y_contrast_pair` con
`#767676` sobre `#ffffff`. La relación de contraste esperada es **4,54:1**.

### Activa las comprobaciones con navegador

Usa el mismo entorno Python para Playwright y para la CLI o el servidor
MCP. Instala Chromium para las pruebas con navegador y Pillow para
decodificar imágenes al medir el contraste por píxeles.

<details>
<summary>Todas las comprobaciones con navegador (ejemplos con la evidencia esperada)</summary>

```sh
python -m pip install a11y-toolkit playwright pillow
python -m playwright install chromium
# Comprueba los permisos sin abrir un navegador. La instalación y el renderizado se verifican aparte.
python -c "from a11y_toolkit.a11ydom import check_browser_launch; check_browser_launch()"
# A11Y_BROWSER_LAUNCH=0 bloquea nuevos arranques locales. Si macOS deniega el registro Mach, usa CI para las pruebas de navegador.
# Comprueba el desplazamiento con teclado y captura el foco con las animaciones de fondo en pausa.
achander kbd https://example.com > teclado.json  # revisa el ciclo, las salidas inversas y act_skipped (a1b64e)
# review_prompts lista los ciclos detectados que no son trampa confirmada (2.1.1: ¿está documentada la salida?)
# Chromium coincidió en 11/11 ejemplos. WebKit local dejó 5 sin resolver, incluidas las 3 trampas.
# Solo en un entorno de pruebas propio. Este comando envía datos de prueba.
achander forms https://staging.example.test/form --lang es > formularios.json
# Revisa measurement_status y measurement_gaps antes de interpretar el informe.
# form_evidence incluye hasta 20 muestras. Una ayuda sin cambios no demuestra que se identificó un error.
achander dom https://example.com > renderizado.json  # incluye el foco de teclado bajo máscaras CSS
achander dom https://example.com/catalogo > catalogo.json  # reglas ACT de ARIA y cabeceras de tabla
achander dom https://example.com/reserva > reserva.json  # nombres de campos y giro de página
achander dom https://example.com/medios > medios.json  # revisar indicios de idioma, marcos y medios
achander dom https://example.com --browser webkit > wk.json  # el motor de Safari, de primera clase: el informe sella motor, version y el navegador que corrio de verdad
achander dom https://example.com --browser chrome-beta > deriva.json  # vigilancia de deriva: el Blink de manana, hoy; auto jamas elige un canal, el sello dice que corrio
# Una comprobación de nombres incompleta detiene el guardado. Consulta strict_identity en docs/AUDIT-2026-12.md.
achander guard --file pagina.html
# Resuelve conflictos de alcance con motivo y revisor antes de exportar VPAT u OpenACR.
# Revisa role_changes por separado del árbol de accesibilidad calculado.
# Compara los canales exactos. Si falta uno, la ejecución queda incompleta (salida 1).
achander engines https://example.com --engines chromium,chrome-beta,webkit -o matriz.json
# Revisa complete, engines_failed y browser_version. Un bloqueo de inicio devuelve browser_launch_blocked.
# Matriz de motores: chromium (mas chrome/msedge y seis canales de deriva), firefox, webkit: los tres motores con usuarios reales.
# Dos candidatos declarados con su condicion de entrada: Ladybird (cuarto motor independiente, WebDriver en alfa desde nov-2026) entra cuando su arbol de accesibilidad y su cobertura de automatizacion maduren; safaridriver entra como adaptador del Safari real cuando un cliente exija Safari verificado fisicamente.
# Revisa requires_media_review y el reproductor. Una pista necesita un src no vacío.
# Consulta review_prompt_count y state_probe_errors por separado. Las preguntas no puntúan.
# El análisis estático también pregunta por imágenes con srcset o picture sin src.
# Desde el repositorio, revisa los casos históricos y sus registros de revisión.
python3 bench/panel.py > panel.json
achander dom https://example.com/grafico.svg > grafico.json  # cobertura parcial, revisa page_errors
achander dom https://example.com/noticias > noticias.json  # revisar review_prompts de marcos e imágenes ocultas
# En los informes renderizados, field_name_missing (4.1.2) sustituye a field_label (3.3.2).
# orientation_rotation (1.3.4) registra un cuarto de vuelta medido. Revisa si la orientación es esencial.
achander earl --from-audit catalogo.json -o hallazgos.json  # enlaces a las propuestas ACT
achander evidence renderizado.json -o pack.json      # comprueba report_status antes de usar la nota
achander snapshot https://example.com --out antes.json
# Repite tras el cambio con --out despues.json
achander diff antes.json despues.json               # código 1 si el recorrido de foco quedó incompleto
achander audit --url https://example.com/docs/ --pages 5 --no-sitemap
achander audit --url https://example.com/horario      # incluye revisión de cabeceras multinivel
```

La auditoría en navegador comprueba los roles ARIA requeridos para padres
e hijos, las propiedades globales prohibidas y las cabeceras de tabla sin
celda asociada. `act_targets` cuenta los candidatos de algunas reglas y
`act_skipped` indica las comprobaciones de estructura sin resolver.
[Alcance, ejemplos y límites](docs/PRECISION.md#16-act-target-selection-and-structural-rules)

La CLI no tiene opción de navegador: usa el primero que encuentre. Para
elegir uno, pasa `browser` a las herramientas MCP. Si tu cliente MCP usa un
entorno aislado de `uvx`, configúralo para que
ejecute `a11y-toolkit-mcp` desde el entorno donde instalaste Playwright.
Las comprobaciones con navegador también funcionan con Firefox, WebKit,
Chrome y Edge si están instalados.

Las [comprobaciones de medios y gráficos](docs/MEDIA-REVIEW.md) piden
revisar los SVG independientes sin nombre y los reproductores de audio
sin indicios de transcripción. No determinan si la transcripción es fiel.
Los capítulos y las referencias a descripciones vacías mantienen la revisión.
Las comprobaciones visuales tienen en cuenta la opacidad de los ancestros.
El análisis estático resuelve declaraciones repetidas de display y visibility
en el atributo style. Ambos pases comprueban los marcos de presentación sin
nombre con tabindex explícito no negativo o ARIA global con valor, salvo
las exclusiones habituales de visibilidad y orden de tabulación.
El pase renderizado comprueba si un ancestro oculta el control antes de
avisar de que carece de nombre y usa el rol efectivo para excluir tablas
de presentación.

El JSON renderizado puede incluir `review_prompts` con preguntas y selectores
sobre marcos de igual nombre y distinto origen de contenido o imágenes con
texto alternativo y aria-hidden explícito. También señala posibles
discrepancias de idioma y alternativas multimedia próximas.
`review_prompt_count` incluye las
preguntas que superan las 20 muestras. No alteran la puntuación. La
[captura ACT complementaria](docs/ACT-SUPPLEMENT.md) también registra cambios
de foco y estructura en ejemplos locales de confianza.

El contenido de un `<details>` cerrado no se acusa como sin nombre ni sin
foco. `a11y_snapshot` puede ejecutarse justo después de una auditoría de
navegador en la misma sesión, y `a11y_contrast_dom` devuelve un timeout de
carga como objeto de error. Si `load` agota el timeout pero el DOM está
completo, `a11y_audit_dom` audita la página renderizada y la anota en
`page_errors`; sube `timeout` en sitios lentos. Los iframes del mismo origen
que superan el presupuesto de marcos (o los que no responden) también van
ahí: los hallazgos se conservan, y presupuestos, packs de evidencia y
`a11y_disprove` tratan la medición como no completa.

Cuando `coverage_truncated` vale `true`, la nota solo describe lo medido.
Los presupuestos, el historial, SARIF y las reauditorías rechazan informes
incompletos, incluso dentro de un lote. Los paquetes de evidencia los marcan
como `partial`. Mostrar hasta seis ejemplos permite comparar siempre que
`count` incluya el total medido.

La auditoría renderizada comprueba hasta ocho controles con máscara por
documento examinado al recibir el foco de teclado. Compara los píxeles con
y sin la máscara. La ocultación total tiene severidad alta. La parcial
genera un aviso de revisión de severidad baja. Las mediciones omitidas
o inestables figuran en `coverage`. La herramienta MCP `a11y_forced_colors`
compara hasta ocho controles por identidad de nodo. Verifica los indicadores
con el teclado en el modo de contraste alto de Windows.

Las capturas incluyen los controles de raíces abiertas de Shadow DOM.
Si `focus_coverage` indica `identity-incomplete` o `limit-incomplete`,
la comparación devuelve `ok=false` y `focus_inconclusive=true`. Si una
captura antigua omitía controles internos, vuelve a tomar ambas capturas
tras actualizar. [Mediciones y pruebas de regresión](docs/PRECISION.md#15-stability-checks)

`scroll_region_native_focus` señala zonas desplazables que dependen del
navegador actual para recibir el foco. El aviso de severidad baja pide una
comprobación con Tab y las flechas en los navegadores compatibles. Usa
`a11y_audit_dom` con `browser: "webkit"` para inspeccionar WebKit si está
instalado. Las zonas sin parada de foco en el navegador auditado siguen
generando `scroll_region_unfocusable` (2.1.1).

`computed_names` muestra hasta 200 nombres no vacíos de elementos visibles
y prioriza los controles. Cada campo usa su etiqueta, y un control al que
hace referencia la etiqueta de otro componente puede aportar su valor.
`line_clamp_truncation` pide revisar el texto recortado. Un control de
expansión visible y alcanzable por teclado, asociado mediante
`aria-controls`, queda exento de esta heurística. La revisión estática de
tablas se aplica a las visibles con varios niveles de cabeceras y sin
asociaciones explícitas.

</details>


## 🧭 Elige la comprobación adecuada

| Si necesitas… | Empieza por… |
| --- | --- |
| Auditar una página, un HTML local o un sitio pequeño | `audit --url`, `audit --file` o `audit --url … --pages 5` |
| Comprobar contraste, foco o tamaño de elementos interactivos en el navegador | `dom` o `contrast-dom` |
| Recorrer la página con el teclado o comprobar la redistribución a 320 píxeles CSS | `kbd`, `trace` o `reflow` |
| Observar cómo se anuncian los errores, qué aparece al pasar el puntero o cómo funciona el desplazamiento infinito | `forms`, `hover`, `scroll` o `patterns` |
| Saber si una tarea se puede completar sin ver la página | prompt `blindfold-task` y después `a11y_journey_verdict` |
| Inspeccionar qué expone el navegador a las tecnologías de apoyo | Herramienta MCP `a11y_sr_transcript` o prompt `blindfold-task` |
| Revisar la estructura de documentos o los subtítulos | `pdf`, `python -m a11y_toolkit.a11ydocx` o `vtt` |
| Preparar una revisión humana o exportar resultados a otras herramientas | `evidence`, `scope`, `sarif`, `earl`, `vpat` u `openacr` |

Las pruebas de formularios pueden enviar datos. Ejecútalas en un sitio
de pruebas o en un entorno preparado para recibir esos envíos.
[Ejemplos y opciones de los comandos](docs/cookbook.md)


## 🔧 Del hallazgo a la corrección verificada
<details>
<summary>Localizar, re-verificar, contraste, contraste sobre foto y regresiones en CI</summary>


### Localiza el problema y vuelve a comprobarlo

Ejecuta estos comandos sobre el mismo archivo HTML. La copia anotada
marca los elementos que el informe puede localizar en el código original, y
`marks.json` indica la ruta de cada elemento marcado.

```sh
# La auditoría estática continúa tras enteros muy largos en tabindex y ARIA.
# Se admiten referencias decimales largas y se lee el prefijo entero HTML de tabindex.
achander audit --file page.html > audit.json
achander annotate page.html --report audit.json -o annotated.html --marks marks.json
```

![El campo de correo de la demo aparece recuadrado con la marca m1. El panel marks.json muestra dos hallazgos con esa misma marca.](docs/annotated-page.png)

En la demo, la marca `m1` localiza los dos hallazgos en el campo de correo.
El campo usa un `placeholder` como única etiqueta y carece del atributo
`autocomplete`.

Aplica la corrección en `page.html` y repite la auditoría. El comando
`achander pair "#767676" "#ffffff"` mide el contraste entre ambos
colores e indica los umbrales aplicables. Usa el navegador para comprobar
texto sobre imágenes o degradados.

### Localiza un control y comprueba un color translúcido

```sh
achander locate --file page.html --query "Pagar" --role button --lang es
achander pair "#0008" "#ffffff" --lang es
```

El auditor y el localizador comparten etiquetas nativas, valores de botones
y texto de campos ARIA. La búsqueda compara los nombres completos antes
de acortar la vista previa. Si el HTML supera el límite, devuelve un error
sin selector. El contraste usa sRGB de 8 bits, redondea los canales RGB
fraccionarios y admite `transparent` y colores hexadecimales de cuatro cifras.
Si el fondo es translúcido, se presupone una base blanca. Los componentes
inválidos generan un error sin relación de contraste.

Ejecuta `achander mutants --seed 572 --n 2160 --lang es` para comparar
cada página con su versión modificada. Si falla una medición, la tasa queda
sin calcular. Consulta el [banco sintético](bench/README.md#paired-name-challenge).

### Comprueba el contraste del texto sobre una foto

Mide el contraste del texto blanco con los píxeles de la caja del titular.
`worst_zone` identifica la celda con el menor porcentaje de píxeles que
alcanzan el umbral de 4,5:1 para texto normal.

```sh
achander image docs/contrast-demo-photo.jpg --text "#ffffff" --region 40,108,720,126
```

![Un titular blanco cruza un acantilado oscuro y un cielo luminoso. La celda superior derecha de la caja del titular aparece resaltada.](docs/photo-contrast.png)

En esta muestra, el 50,5 % de los píxeles medidos alcanza 4,5:1. En la
celda resaltada, el 0 % llega al umbral. El contraste mínimo de la caja es 1,01:1.

### Bloquea regresiones en CI

Audita la página que quieres vigilar. El presupuesto registra los
hallazgos que ya has aceptado. Guárdalo en Git para que CI pueda usarlo
como referencia.

```sh
achander budget --init --audit audit.json > budget.json
```

Después de un cambio, audita de nuevo el **mismo** archivo y compara el
resultado con el presupuesto guardado.

```sh
achander audit --file page.html > next.json
achander budget --budget budget.json --audit next.json
```

| Código de salida | Resultado |
| --- | --- |
| `0` | Los cambios medidos están dentro del presupuesto. |
| `1` | Falló la captura o los informes no se pudieron comparar. |
| `2` | Al menos un hallazgo superó el presupuesto. |

Para comparar capturas web, mantén el mismo navegador, esquema de color
y tipo de sesión. Para revisar el HTML que cambió en una rama de Git,
usa `achander audit --changed --base origin/main`. Para comparar el
orden del foco en un recorrido con guion, usa `trace`. Una acción del guion puede declarar
`expect_announcement`, la región viva que debe anunciar tras ella (4.1.3): `trace` sale con 2
si el aviso no llega a esa región y con 1 si el paso no se puede concluir. El
veredicto casa por identidad de nodo (dos selectores equivalentes son la misma
región), una región oculta, inerte o en `aria-live="off"` nunca lo satisface,
una región aún `aria-busy` queda sin concluir y `document.ariaNotify()` queda
grabado como anuncio de documento. [Ejemplos de CI y
teclado](docs/cookbook.md)

En VS Code, **a11y: Audit what changed** muestra los hallazgos por archivo en
el panel Problemas e indica si la comprobación pasó. [Extensión de VS Code](vscode/README.md)

```sh
# Incluye los diagnósticos de regiones vivas en after.json.
achander trace https://mysite --script journey.json --capture-dialog-state -o after.json
achander trace diff before.json after.json --gate-dialog-state
achander trace https://mysite --script publish.json   # con expect_announcement: 2 = aviso perdido, 1 = revisión
```

`--capture-dialog-state` registra, después de cada paso, si hay un diálogo
abierto y si el foco está dentro. Usa el mismo guion y los mismos datos de
prueba en ambas capturas. `trace diff` devuelve código 1 si las secuencias
de acciones difieren o falta evidencia para el control de diálogos
solicitado. Mantén los mismos selectores de `expect_announcement` en los
mismos pasos de ambos guiones. Solo cuentan las actualizaciones elegibles
con contenido expuesto o las notificaciones elegibles con texto. Un
resultado positivo acredita lo observado en el navegador. No confirma lo
que verbalizó un lector de pantalla. En una comparación válida, una regresión del foco o del diálogo
devuelve código 2. El JSON conserva el detalle del foco. Añade `--lang es`
para los diagnósticos en español.

El JSON incluye el diagnóstico `announcement_storm` cuando una misma región
viva genera al menos ocho actualizaciones que pueden anunciarse durante el
recorrido. Agrupa las actualizaciones por región dentro de su documento.

El presupuesto empareja instancias por `stable_paths` (id, `data-testid`,
nombre ARIA) antes que por rutas posicionales. En un rastreo, las URLs
fallidas no gastan el cupo de páginas; el rastreo se detiene cuando los
fallos llegan al doble del cupo y el informe lo indica con
`failed_pages_capped`. Las rutas `/shop` y `/shop/` conservan identidades
distintas. Las redirecciones se deduplican por destino. Los enlaces mal
formados quedan registrados en `page_errors` y se siguen auditando los válidos.

`achander init` también instala una barrera al guardar en
`.claude/settings.json`. `guard` falla cerrado: un guardado que el motor no
puede auditar (más de 3 MB, no parseable) devuelve `decision: "error"` y sale con
código 1 en vez de `allow`; `A11Y_GATE=off` salta el hook y `--lang es`
responde en español.

Revisa la corrección propuesta en otro archivo y compara el archivo de trabajo con HEAD de Git.

```sh
achander audit --file page.html --lang es
# Cada casilla ARIA necesita su propio nombre, incluso con IDs ausentes o repetidos.
# Revisa link_contexts para textos genéricos y enlaces de igual nombre con destinos distintos.
# Revisa etiquetas vacías, campos con solo texto de ejemplo y grupos de opciones anidados.
# Las pruebas MCP con navegador reutilizan la alternativa activa si se repite la preferencia.
# Revisa el texto oculto de etiquetas, las alternativas de imágenes y el primer ID coincidente.
# Comprueba zoom_no y zoom_max juntos en el último viewport activo.
achander fix --file page.html --lang es -o propuesta.html
achander audit --file propuesta.html --lang es
achander guard --file page.html --lang es
achander patches --file page.html --lang es -o cambios.json --fixed revision.html
achander patches --file page.html --lang es --verify cambios.json --fixed copia.html
```

El corrector conserva las descripciones y respeta el formulario al que pertenece
cada campo. Los registros nuevos incluyen el SHA-256 del HTML corregido.
Comprueba `verification_scope` antes de usar la copia. Los registros antiguos
solo permiten comprobar la lista de arreglos. Si cambia el original, el comando
sale con código 2. Si falla la reproducción, sale con 1. En ambos casos deja
intacta la salida. Usa un registro de confianza para comparar.

La auditoría comprueba la asociación de etiquetas, el formulario de cada botón
de opción y los nombres derivados de texto e imágenes referenciados. El total
de etiquetas huérfanas incluye las que no caben en la muestra. El corrector
conserva los ejemplos de HTML en campos de texto multilínea y distingue
`data-autocomplete` de `autocomplete`. La barrera bloquea casos nuevos de
gravedad alta o media aunque ya exista otro del mismo tipo. Tanto la barrera
como el presupuesto registran una sustitución si cambia la identidad estable
conocida en una misma posición.
[Ejemplos, límites y pruebas de regresión en inglés](docs/ENGINE_PRECISION.md)

<details open>
<summary>Guardado bloqueado, correcciones y guardado permitido (GIF animado)</summary>

![La barrera rechaza un guardado con dos hallazgos nuevos, explica cómo corregir cada uno y permite guardar el archivo corregido.](docs/gate-demo.gif)

</details>

`fix` devuelve `error` cuando falla su auditoría final. Para volver a comprobar
un informe, `a11y_disprove` revisa cada hallazgo anterior en la página real;
con menos rutas guardadas que
instancias, solo confirma una señal que sigue en la misma página y solo
descarta con prueba completa. Una reauditoría con cobertura incompleta
(iframes saltados, una página que no terminó de cargar) no verifica nada:
los hallazgos quedan sin revisar.

### Entrega la evidencia para revisión

```sh
achander evidence next.json -o evidence-pack.json
```

El paquete incluye los informes originales, una matriz de 55 criterios y
las comprobaciones que quedan pendientes en la muestra. Desde una copia
local del repositorio, ejecuta
`python3 scripts/verify_pack.py /path/to/evidence-pack.json` para comprobar
el sello SHA-256 y los informes incluidos. La persona que audita puede
revisar el paquete y emitir el dictamen de conformidad. [Formato y verificador](docs/evidence-pack-schema.md)

`a11y_badge` muestra la fecha, la puntuación y el alcance del cribado. Estas
insignias proceden de auditar la demo de la CLI antes de corregirla, tras
añadir el texto alternativo de la imagen y tras aplicar el resto de las
correcciones de la demo.

![Antes de corregir, 64 de 100, cribado automatizado](docs/badges/demo-before.es.svg) ![Tras añadir el texto alternativo, 76 de 100, cribado automatizado](docs/badges/demo-partial.es.svg) ![Tras las correcciones de la demo, 94 de 100, cribado automatizado](docs/badges/demo-after.es.svg)


</details>

## 🙈 Prueba una tarea real a ciegas
<details>
<summary>El bucle de tarea a ciegas: percepción solo por árbol, registro de roce y veredicto</summary>


Los escáneres comprueban de qué está hecha una página. Esto comprueba qué
puede hacer una persona con ella. Tu agente de programación intenta una tarea
real («suscribirse al boletín», «restablecer la contraseña») percibiendo solo
el árbol de accesibilidad, que es lo que expone un lector de pantalla, y
actuando solo por nombre accesible y teclado. Cada dificultad que encuentra se
registra contra un criterio WCAG.

![El formulario del boletín Acme Weekly junto a su árbol de accesibilidad en Chromium, con el botón de flecha resaltado en ambos.](docs/blindfold-snapshot.png)

Chromium expone el botón de suscripción como `button "→"`. Su nombre
accesible es solo la flecha, así que al agente no le queda clara la acción.
La página de demostración está hecha para fallar.
[Mira el intento de suscripción y el veredicto de tarea bloqueada que produjo (GIF animado)](docs/blindfold.gif)

`a11y_sr_transcript` presenta el árbol de accesibilidad de esa misma página
en orden de lectura. En la demo, el encabezado y la descripción dan
paso al campo de correo `Your email` y al botón `→`.

![El orden de lectura de a11y_sr_transcript termina con el campo Your email y el botón de flecha.](docs/sr-transcript.png)

Pide a tu agente que ejecute el prompt `blindfold-task` con una URL y la
tarea. Al terminar, cierra con `a11y_journey_verdict`, que convierte el
registro de dificultades en un veredicto determinista: `pass`, `partial`,
`fail` o `blocked`, con una puntuación y cada hallazgo con su criterio y su
corrección. Para puntuar un registro a mano, ejecuta
`python3 -m a11y_toolkit.a11yjourney friction.json`. El veredicto es un
informe como las auditorías, así que `a11y_evidence` lo acepta y la lista de
dificultades llega a quien revisa.

Un `pass` significa que una tarea se pudo completar sin vista, por un agente
de IA, en una página. Es evidencia de usabilidad. No es una declaración de
conformidad ni sustituye la prueba con una persona usuaria de lector de
pantalla. El [ejemplo desarrollado](docs/journey-example.md) muestra el ciclo
completo, sobre una página de prueba con fallos y sobre dos sitios reales.


</details>

## 📊 Cobertura y validación

**50 de los 55 criterios A/AA de WCAG 2.2 cuentan con al menos una señal
automatizada (91 %)** en los modos de comprobación disponibles. Una señal
cubre una condición concreta dentro de un criterio. Cuenta cualquier señal,
incluso las parciales: un criterio entra en este recuento en cuanto se
comprueba una de sus condiciones, y eso no dice nada sobre las demás. La
muestra, las pruebas ejecutadas y la revisión manual determinan qué puede
concluir quien evalúa la conformidad. El paquete de evidencias lo detalla
criterio
por criterio. [Lista de comprobación manual](skills/a11y-toolkit/references/wcag22-manual-checklist.md) · [Estándares y correspondencias](docs/standards-coverage.md)

| Evidencia | Qué mide |
| --- | --- |
| [Informe ACT automático](docs/act-report-summary.md) | 34 de 37 reglas aprobadas y 11 de 42 propuestas completas según el algoritmo de consistencia del W3C. La versión en desarrollo detectó 238 de 253 fallos esperados y coincidió exactamente en 746 de 781 casos del commit `1255390`. Los 35 restantes requieren revisar el contenido. El acceso por teclado a las zonas desplazables se prueba en WebKit y las demás reglas renderizadas en Chromium. |
| [Comparación con axe-core](docs/PRECISION.md#12-detection-against-the-axe-core-rule-fixtures-11-december-2026) | Re-medida con el evaluador corregido de coincidencia exacta sobre las 93 suites publicadas (axe-core 4.14.1, motor 5.74.0): 463 de 731 fallos esperados con hallazgo en el mismo elemento (63,3%), 405 de 731 (55,4%) bajo el criterio WCAG de la propia regla; 209 de 1378 nodos conformes señalados para revisión (diferencias de alcance, no falsos positivos probados). Límites: 19 errores de suite, 38 selectores de marco sin resolver. JSON crudo: bench/results/axe-fixtures-remedida-2026-12-18.json. |
| [Revisión ACT asistida](docs/act-oracle-review.md) · [15 casos asistidos](docs/act-oracle-review.md#the-15-failures-requiring-content-review) | 37 reglas aprobadas y 12 propuestas completas con 35 registros verificados. De 253 fallos, 238 se detectaron automáticamente y 15 con asistencia. Coincidencia exacta de 781/781. La revisión no fue ciega. [430 ejemplos sin mapeo automático](docs/ACT-COVERAGE.md). |
| [Mapeo de roles con WPT](docs/PRECISION.md#11-computed-roles-from-html-aam-and-core-aam) | El motor coincidió en 219 de 219 pruebas de rol HTML-AAM en WebKit, 212 en Chromium y las 8 pruebas Core-AAM en ambos. El informe renderizado incluye una muestra en `computed_roles`. |
| [Sync con las specs ARIA](corpus/aria/README.md) | Las tablas ARIA del motor van pineadas contra el `roleInfo.js` y `html-aria` oficiales a commits exactos; un workflow semanal se pone rojo cuando las fuentes del W3C se mueven. Las divergencias medidas son excepciones documentadas (2 roles del borrador 1.3 aceptados, 3 atributos exigidos a propósito). |
| [Puerta de precisión](.github/workflows/precision.yml) | Los casos oficiales ACT del W3C se ejecutan en cada cambio a main y cada semana. La puerta exige un único resultado automático para cada uno de los 781 pares regla-caso. Rechaza falsos positivos en 779 pares (dos excepciones documentadas dependen de la maquetación) y protege 237 detecciones confirmadas de `tests/act_failures_locked.json`, incluidas las 2 de la zona desplazable en WebKit. Las pruebas de regresión en navegador cubren la regla de foco. El trabajo también detecta cambios en el corpus fijado del W3C. |
| [Corpus congelado](corpus/README.md) | El motor detectó los 18 fallos introducidos y evaluó los tres controles sin alertas. Los casos proceden de su propio banco de mutaciones. Otros motores pueden enviar sus resultados al mismo evaluador. |
| [Siete perfiles de motor en local](docs/PRECISION.md#23-criterion-panel-and-visibility-regressions) | 209 ejemplos conocidos con evidencia por regla. Los pases estático y renderizado combinados señalaron el criterio en 62 de 105 fallos esperados y en 4 de 104 controles. |
| [Comparación con axe-core en páginas reales](bench/README.md) | Se comparan cuatro páginas públicas mediante una auditoría estática, una renderizada y una pasada de axe. Las diferencias señalan casos para revisión manual. Los resultados originales y el método de validación son públicos. |

La nota es 100 menos 12, 6 o 2 puntos por cada hallazgo alto, medio o bajo.
Refleja lo que vieron las comprobaciones automáticas; no es un porcentaje de
WCAG. Quien usa el motor desde Python puede convertirla en un nivel con
`compute_verdict(findings, score)`: uno entre `serious_findings`, `clean`,
`high_score` o `needs_improvement`, donde `clean` solo significa que no hubo
hallazgos automáticos. Lo que exige juzgar el contenido sale como pregunta;
`a11y_oracle` registra la respuesta con su evidencia.

### Revisa las preguntas ACT

```sh
achander audit --url https://example.com --lang es > audit.json
# count incluye coincidencias más allá de las rutas de muestra. Consulta los avisos marcados.
python3 -c 'import json; print([(f["signal"], f.get("count")) for f in json.load(open("audit.json"))["findings"] if f.get("requires_review")])'
# Comprueba coverage_truncated antes de interpretar una ausencia. Véase docs/ENGINE_PRECISION.md.
# Evidencia local opcional. Consulta primero los identificadores de las preguntas.
python3 -m a11y_toolkit.a11ysemantic pagina.html --rule c4a8a4
python3 -m a11y_toolkit.a11ysemantic pagina.html --rule 0va7u6 --image "$QID=figura.png" --ocr-lang glg+spa --compare-ocr
# Consulta docs/SEMANTIC.md. El OCR requiere Tesseract local y nunca decide la conformidad.
# Revisa las preguntas heading_descriptive (b49b2e) con el siguiente contenido significativo.
# Consulta heading_questions_truncated si hay más de 50 encabezados que revisar.
# Omite --answers para la medición automática. El resumen separa las detecciones por origen.
python3 scripts/act_report.py --repo /ruta/a/wcag-act-rules --lang es --development --scroll-browser webkit \
  --answers docs/act-oracle-review-records.json --out-dir /tmp/act-assisted

# Revisa los otros 430 ejemplos por separado. Añade --capture para obtener evidencia local con Chromium.
python3 scripts/act_review.py --repo /tmp/act-rules --out-dir /tmp/act-review \
  --reviews docs/act-supplement-reviews.json
# Evalúa una revisión o una lista JSON con identificadores de captura y elemento coincidentes
python3 scripts/act_review.py --repo /tmp/act-rules --out-dir /tmp/act-review --evidence page.json
```

La [revisión complementaria](docs/ACT-SUPPLEMENT.md) cubre 38 propuestas. La primera lectura coincidió en 418/430 casos. Tras consultar la referencia, coincidió en 429/430. Queda una discrepancia de teclado. Estas revisiones no cambian las cifras automáticas.

Pasa el informe estático a la herramienta MCP `a11y_oracle` junto con
`answers`. Cada respuesta incluye `question_id`, `answer` (`yes` o `no`) y
una `observation` sobre el contenido. El motor formula preguntas sobre
imágenes con `src`, botones de imagen, URL de fondos CSS en línea, referencias
`image` de SVG y recursos de `object` identificados como imágenes. Estas
preguntas quedan fuera de la nota. La inspección visual corresponde a quien revisa.
Usa el informe estático original. Cada pregunta requiere un `question_id`
único y no vacío. El campo `binding` explica que el sello cubre la huella
`source_sha256` aportada del HTML decodificado y las preguntas. La verificación
comprueba la integridad y la reproducibilidad. No autentica la respuesta
original ni las imágenes remotas.

`scripts/act_report.py --answers` importa respuestas selladas de la misma
URL, el mismo hash del HTML y las mismas preguntas. Las preguntas de imagen
sin respuesta u omitidas dejan el caso en `cantTell`, salvo que una imagen
revisada ya incumpla la regla. Las capturas fallidas se registran como
`untested` y el generador termina con código 1. [Referencia MCP](docs/tools.md#a11y_oracle)

### Comprueba el mapeo de roles con Web Platform Tests

```sh
achander dom https://example.com --lang es > renderizado.json
python3 scripts/wpt_aam.py --repo /ruta/a/wpt --toolkit-browser webkit --output /tmp/wpt-aam.json
```

El campo `computed_roles` del informe muestra hasta 200 elementos con roles
específicos. El comparador usa un clon local de WPT y los navegadores
Chromium y WebKit de Playwright. [Corpus fijado y resultados](docs/PRECISION.md#11-computed-roles-from-html-aam-and-core-aam)

La transcripción se obtiene del árbol de accesibilidad del navegador.
Comprueba la salida hablada con un lector de pantalla.
[Comprobación con lectores de pantalla](docs/sr-crosscheck.md)


## Achander frente a otros motores de auditoría de accesibilidad

Siete motores contados sobre el mismo panel fijado: 105 fallos esperados y
104 controles (53 conformes, 51 no aplicables) del corpus ACT del W3C, un
par regla/ejemplo por fila. Datos conocidos, contados el 12-12-2026 con
cada motor en la versión indicada; la metodología completa, las exclusiones
y los perfiles están en el [registro de validación](docs/VALIDATION.md) y
en [PRECISION §23](docs/PRECISION.md#23-criterion-panel-and-visibility-regressions).

| Motor | Hallazgos explícitos sobre 105 fallos | Hallazgos explícitos sobre 104 controles |
|---|---:|---:|
| **Achander 5.64.0+dev** (unión de estático y renderizado) | **62** | **4** |
| AccessLint core 0.21.0 | 56 | 7 |
| QualWeb ACT rules 0.8.6 | 56 | 2 |
| Alfa rules 0.121.0 | 54 | 2 |
| axe-core 4.14.1 | 51 | 2 |
| IBM accessibility-checker-engine 4.0.35 | 44 | 8 |
| HTML_CodeSniffer 2.5.1 | 17 | 9 |

Léelo con honestidad, en ambos sentidos:

- Una coincidencia es **a nivel de criterio**: una señal del motor sobre el
  criterio seleccionado, que puede apuntar a otro elemento u otro problema.
  No es acuerdo a nivel de elemento. Sobre las 93 suites públicas de
  axe-core, re-medidas con un evaluador de elemento exacto, Achander coloca
  un hallazgo en el mismo elemento en 463 de 731 fallos esperados (63,3 %):
  el número menor y honesto que publicamos nosotros mismos (JSON crudo en
  [bench/results](bench/results/axe-fixtures-remedida-2026-12-18.json)).
- Las categorías de revisión y las comprobaciones activas varían por perfil;
  Achander cuenta alto y medio como explícito, bajo como solo revisión.
- **37 de los 105 fallos no tienen coincidencia explícita en ninguno de los
  siete motores.** La automatización deja huecos reales; el panel existe
  para estudiarlos.
- En el subconjunto aprobado (50 fallos, 44 controles): Achander señala 42
  fallos y 1 control, Alfa 42 y 1, AccessLint 43 y 2.
- Datos independientes de terceros: el benchmark de accessibility.build
  situó a Achander primero en su muestra de 30 incidencias (21 encontradas,
  6 para revisión, 3 perdidas), medido por ellos con su metodología, no por
  nosotros.

No reclamamos conformidad, y ningún otro escáner tampoco. El
[protocolo de evaluación reservada](docs/VALIDATION.md) existe para que una
adjudicación ciega independiente nos mida a todos en los mismos términos.

## 🧰 Herramientas MCP y prompts

El proyecto incluye 38 herramientas MCP, 5 prompts y una skill para
repetir auditorías y revisiones. La CLI incluye además comandos para
comprobar regresiones y evaluar entregas sobre el corpus.
[Skill para agentes](skills/a11y-toolkit/SKILL.md) · [Índice de documentación para agentes](llms.txt)

<details>
<summary>Consultar el catálogo de 38 herramientas</summary>

<!-- TOOLS:BEGIN -->
## Las herramientas (38)

La referencia completa incluye las descripciones, los argumentos y el
formato de respuesta. Salvo que se indique lo contrario, las herramientas
aceptan `lang` (`en` o `es`) y devuelven JSON. [Referencia MCP](docs/tools.md)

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
| [`a11y_suggest_color`](docs/tools.md#a11y_suggest_color) | Corrección y contraste | Color más cercano que cumple el contraste |
| [`a11y_generate_declaration`](docs/tools.md#a11y_generate_declaration) | Documentar | Borrador de declaración de accesibilidad |
| [`a11y_generate_vpat`](docs/tools.md#a11y_generate_vpat) | Documentar | Borrador de informe VPAT 2.5 (WCAG) |
| [`a11y_generate_openacr`](docs/tools.md#a11y_generate_openacr) | Documentar | Borrador de informe OpenACR en YAML |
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
| [`a11y_reflow`](docs/tools.md#a11y_reflow) | Interacciones | Comprueba la redistribución a 320 píxeles CSS |
| [`a11y_scroll`](docs/tools.md#a11y_scroll) | Interacciones | Auditoría de desplazamiento infinito (pasiva por defecto; con interactive=true pulsa solo el control que indiques) |
| [`a11y_sr_transcript`](docs/tools.md#a11y_sr_transcript) | Interacciones | Transcripción del árbol de accesibilidad del navegador |
| [`a11y_reduced_motion`](docs/tools.md#a11y_reduced_motion) | Interacciones | Comprueba la preferencia `prefers-reduced-motion` |
| [`a11y_forced_colors`](docs/tools.md#a11y_forced_colors) | Interacciones | Supervivencia en forced-colors e indicadores de foco que solo viven en una sombra |
| [`a11y_vtt_check`](docs/tools.md#a11y_vtt_check) | Interacciones | Calidad de subtítulos WebVTT |
| [`a11y_evidence`](docs/tools.md#a11y_evidence) | Cobertura y evidencia | Paquete de evidencias verificable |
| [`a11y_disprove`](docs/tools.md#a11y_disprove) | Cobertura y evidencia | Vuelve a comprobar los hallazgos de una auditoría |
| [`a11y_ledger`](docs/tools.md#a11y_ledger) | Cobertura y evidencia | Mantiene un registro de cobertura entre auditorías |
| [`a11y_wcag3_preview`](docs/tools.md#a11y_wcag3_preview) | Cobertura y evidencia | Vista previa del borrador WCAG 3 (sin puntuación) |
| [`a11y_scope`](docs/tools.md#a11y_scope) | Cobertura y evidencia | Propone el alcance y la aplicabilidad para revisión |
| [`a11y_oracle`](docs/tools.md#a11y_oracle) | Cobertura y evidencia | Registra las respuestas a las preguntas del motor con su evidencia |
| [`a11y_route`](docs/tools.md#a11y_route) | Diagnóstico | Propone comprobaciones según el objetivo o la página |
<!-- TOOLS:END -->

</details>

### Los 5 prompts

| Prompt | Para qué sirve |
| --- | --- |
| `audit-page` | Audita una página y planifica las pruebas con teclado, lector de pantalla y zoom. |
| `fix-contrast` | Encuentra y aplica un color de texto que cumple el contraste sobre el fondo medido. |
| `pre-deploy-check` | Audita una URL y la compara con una captura de accesibilidad guardada. |
| `declaration-eaa` | Prepara un borrador de declaración de accesibilidad para revisión humana. |
| `blindfold-task` | Intenta completar una tarea con nombres accesibles y acciones de teclado, y registra las dificultades de cada paso. |



## 🖥️ ¿Prefieres una extensión de navegador?

La extensión gratuita Lince ejecuta el mismo motor de auditoría en Chrome y Firefox:

[![Install Lince from the Chrome Web Store](https://img.shields.io/badge/Lince-Chrome_Web_Store-4285F4?logo=googlechrome&logoColor=white)](https://chromewebstore.google.com/detail/lince-%C2%B7-accessibility-aud/jeondfjhnmbjhpknofdioibhbhpophno) · [![Install Lince from Firefox Add-ons](https://img.shields.io/badge/Lince-Firefox_Add--ons-FF7139?logo=firefoxbrowser&logoColor=white)](https://addons.mozilla.org/firefox/addon/lince-accessibility-audit/)

## 🛡️ Confianza, seguridad y distribución

[![Downloads](https://img.shields.io/pypi/dm/a11y-toolkit)](https://pypistats.org/packages/a11y-toolkit)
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


## 🔒 Datos y seguridad

El motor se ejecuta con los permisos de tu usuario. Los argumentos de
archivo permiten leer o escribir en las rutas a las que tiene acceso ese
usuario. Las comprobaciones de URL y las del navegador se conectan a las
páginas que indiques. La validación HTML opcional con Nu envía la URL o
el HTML al validador configurado. Guarda en local los archivos de sesión
del navegador que contienen datos de autenticación.
[Política de seguridad y canal privado](SECURITY.md)

## 🤝 Contribuye

Quien mantenga el motor puede revisar todos los cambios, incluidos los archivos nuevos.
Sustituye la versión del ejemplo por la que quieras publicar. Solo la segunda orden
ejecuta las pruebas de publicación y sube main y la etiqueta. GitHub Actions publica
los paquetes por separado. Estas órdenes no despliegan la web.

```sh
python3 scripts/deploy.py 5.69.0
python3 scripts/deploy.py 5.69.0 --publish
```

Ejecuta `make test` desde la raíz del repositorio. Instala Playwright y
Chromium para ejecutar las pruebas con navegador. El catálogo de
herramientas y el índice para agentes se generan a partir de las
definiciones MCP. CI comprueba que estén sincronizados.
[Arquitectura](docs/ARCHITECTURE.md) · [Historial de cambios](CHANGELOG.md)

Puedes corregir un fallo, mejorar un ejemplo o añadir un idioma.
Comprueba los paquetes de traducción con `python3 tests/test_locales.py`.
[Guía de traducción](docs/i18n.md) ·
[Tareas para empezar](https://github.com/kinti/achander/issues?q=is%3Aissue+is%3Aopen+label%3A%22good%20first%20issue%22) ·
[Debates](https://github.com/kinti/achander/discussions)

## Sobre el proyecto

Construido en Galicia, España. Pensado para todo el mundo. El proyecto bebe
de más de dos décadas de experiencia auditando accesibilidad y del trabajo de
[Jesús Quintana Fernández](https://jquin.net/), que audita webs desde 2003.
El castellano es nuestra lengua de trabajo y llevamos el motor y las
traducciones de WCAG a más lenguas romances, el gallego incluido. Ejecútalo
tú mismo bajo licencia MIT. [achander.com](https://achander.com) lo usa en
su servicio de monitorización alojada.

Audito webs desde 2003. Construí este motor de accesibilidad para que quien corrige un problema pueda encontrarlo y quien revisa la corrección pueda comprobar la evidencia. Si algún resultado te sorprende, comparte la página más sencilla que permita reproducirlo. [Jesús Quintana Fernández](https://jquin.net/) ·
[Comunicar un problema](https://github.com/kinti/achander/issues/new/choose)

achander.com usa este motor en su servicio de monitorización de accesibilidad. [achander.com](https://achander.com)

El código se distribuye bajo licencia MIT. Las distribuciones modificadas
usan nombre e identidad propios. [Licencia](LICENSE)