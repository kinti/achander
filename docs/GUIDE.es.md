[← Achander](../README.es.md)

# Guía práctica

## ⚡ Inicio rápido

### Prueba la CLI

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
sitio. Sustituye la ruta de ejemplo por la del ejecutable de Python. Instalar
`certifi` en el mismo entorno también funciona: ante un fallo de verificación
TLS el motor reintenta una vez con su almacén de certificados (ayuda opcional,
nunca una dependencia).

```sh
uvx --python /ruta/a/python3 --from a11y-toolkit achander audit --url https://example.com --lang es
```

Si el informe requiere referencias europeas o francesas, añade el perfil
correspondiente. La guía recoge también las referencias de la EAA y las
correspondencias con Section 508. [Estándares y correspondencias](../docs/standards-coverage.md)

```sh
achander audit --url https://example.com --standard en301549 --lang es
achander audit --url https://example.com --standard rgaa --lang es
```

Si ya usas a11y-toolkit, tus instalaciones, configuraciones MCP y scripts con
`a11ytoolkit` siguen funcionando. El comando `achander` se incluye al actualizar.
[Migración y compatibilidad](../docs/migration-achander.md)

Cada hallazgo incluye el criterio WCAG, la gravedad, cómo corregirlo y un
`fix_prompt` listo para pegar en tu agente de programación. Los hallazgos de
elemento llevan además `locations`: la posición en el código de la etiqueta
de apertura de cada instancia (línea 1-based, columna del `<`), alineada con
`paths`: los editores, la exportación SARIF y las marcas de `annotate`
aterrizan en el elemento en vez de adivinar. Auditar un componente o
plantilla (`--file widget.astro`) va en modo fragmento: los hallazgos de
elemento saltan con su línea, las señales de página (idioma, título, bypass,
encabezados) no aplican a un fichero que no es un documento, y el informe
declara `mode: "fragment"`. Consulta
`not_measured` para ver qué criterios quedan pendientes en esta auditoría.
Ejecuta `achander route --url https://example.com` para ver qué
comprobaciones conviene hacer después, y `achander doctor` para ver qué
puede ejecutar esta máquina ahora mismo (sin red y sin lanzar navegador).
La CLI escribe en UTF-8 en todas las plataformas, así que un informe enviado
a un archivo o a otro comando (`> informe.json`) sigue siendo válido en Windows.

### Conecta tu agente de programación

> mcp-name: io.github.kinti/a11y-toolkit

Registra un servidor MCP por **stdio** con el comando y los argumentos
indicados. Usa el formato de configuración de tu cliente. [Guía de instalación por cliente](../docs/clients.md)

```text
command: uvx
args: --from a11y-toolkit a11y-toolkit-mcp
```

Para usar el lanzador de npm, ejecuta
`npx -y -p @kinti/a11y-toolkit a11y-toolkit-mcp`. Incluye el motor y
utiliza un intérprete local de Python 3.9+. Para Gemini CLI, instala el
repo como extensión: `gemini extensions install
https://github.com/kinti/achander` (incluye `gemini-extension.json`). Para
Claude Code, instala el plugin directo desde este repo:
`/plugin marketplace add kinti/achander` y luego
`/plugin install a11y-toolkit@achander` (incluye
`.claude-plugin/marketplace.json`).
[Opciones de instalación](../llms-install.md)

La publicación en npm usa OIDC de GitHub. La ficha oficial de MCP se
registra cuando PyPI y npm sirven esa versión. [Publicación de versiones](../docs/ARCHITECTURE.md#release-workflow)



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
achander reflow https://example.com --mode text-spacing > espaciado.json  # overrides de 1.4.12 inyectados: solo cuenta el recorte o solape NUEVOS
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
# Resuelve conflictos de alcance con motivo y revisor antes de cualquier dictamen de conformidad.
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
[Alcance, ejemplos y límites](../docs/PRECISION.md#16-act-target-selection-and-structural-rules)

La CLI no tiene opción de navegador: usa el primero que encuentre. Para
elegir uno, pasa `browser` a las herramientas MCP. Si tu cliente MCP usa un
entorno aislado de `uvx`, configúralo para que
ejecute `a11y-toolkit-mcp` desde el entorno donde instalaste Playwright.
Las comprobaciones con navegador también funcionan con Firefox, WebKit,
Chrome y Edge si están instalados.

Las [comprobaciones de medios y gráficos](../docs/MEDIA-REVIEW.md) piden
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
[captura ACT complementaria](../docs/ACT-SUPPLEMENT.md) también registra cambios
de foco y estructura en ejemplos locales de confianza.

La auditoría estática honra la exposición inicial del HTML como el pase
renderizado: el contenido de un `<dialog>` cerrado, de un `<details>`
cerrado (salvo su `summary`, que sigue expuesto), de un `[popover]` sin
abrir y de un `<noscript>` no se acusa como sin nombre ni sin foco, y un
`<a href="">` se audita como el enlace real que dice el HTML.
`a11y_snapshot` puede ejecutarse justo después de una auditoría de
navegador en la misma sesión, y `a11y_contrast_dom` devuelve un timeout de
carga como objeto de error. Si `load` agota el timeout pero el DOM está
completo, `a11y_audit_dom` audita la página renderizada y la anota en
`page_errors`; sube `timeout` en sitios lentos. Los iframes del mismo origen
que superan el presupuesto de marcos (o los que no responden) también van
ahí: los hallazgos se conservan, y presupuestos y `a11y_disprove` tratan
la medición como no completa.

Cuando `coverage_truncated` vale `true`, la nota solo describe lo medido.
Los presupuestos, el historial y las reauditorías rechazan informes
incompletos, incluso dentro de un lote. Mostrar hasta seis ejemplos permite
comparar siempre que `count` incluya el total medido.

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
tras actualizar. [Mediciones y pruebas de regresión](../docs/PRECISION.md#15-stability-checks)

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
| Preparar una revisión humana o exportar resultados a otras herramientas | `scope`, `sarif` o `earl` |

Las pruebas de formularios pueden enviar datos. Ejecútalas en un sitio
de pruebas o en un entorno preparado para recibir esos envíos.
[Ejemplos y opciones de los comandos](../docs/cookbook.md)


## 🔧 Del hallazgo a la corrección verificada
<details>
<summary>Localizar, re-verificar, contraste, contraste sobre foto y regresiones en CI</summary>


### Localiza el problema y vuelve a comprobarlo

Ejecuta estos comandos sobre el mismo archivo HTML. La copia anotada
marca los elementos que el informe puede localizar en el código original, y
`marks.json` indica la ruta de cada elemento marcado más su `line` y su
`column` en el código.

```sh
# La auditoría estática continúa tras enteros muy largos en tabindex y ARIA.
# Se admiten referencias decimales largas y se lee el prefijo entero HTML de tabindex.
# Revisa los roles button/link sin tabindex o con un valor que no se puede interpretar.
# Comprueba el teclado tras ejecutar los scripts. Cada control SVG cuenta una vez.
# Revisa roles alternativos, acceso por teclado y regiones dinámicas
A11Y_FORBID_PRIVATE_ORIGIN=1 achander audit --url https://example.com  # control estricto de origen en cada redirección HTTP
achander audit --file page.html --strict-encoding  # falla si se pierden datos al leer UTF-8
achander audit --file buttons.html  # comprueba nombres de botones con content-visibility:hidden y visibility:initial
achander audit --file controls.html  # comprueba botones que recuperan visibility:visible en línea
achander dom https://example.com  # el texto y las imágenes inertes no dan nombre al botón por contenido
achander audit --file page.html > audit.json  # detecta valores ARIA numéricos inválidos como NaN y 1_0
# Busca un botón por su nombre accesible
achander locate --file page.html --query "Save" --role button
# Compara el redondeo de HSL y RGB
achander pair "hsl(0 0% 30%)" "rgb(30% 30% 30%)"
achander annotate page.html --report audit.json -o annotated.html --marks marks.json
```

![El campo de correo de la demo aparece recuadrado con la marca m1. El panel marks.json muestra dos hallazgos con esa misma marca.](../docs/annotated-page.png)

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
sin calcular. Consulta el [banco sintético](../bench/README.md#paired-name-challenge).

### Comprueba el contraste del texto sobre una foto

Mide el contraste del texto blanco con los píxeles de la caja del titular.
`worst_zone` identifica la celda con el menor porcentaje de píxeles que
alcanzan el umbral de 4,5:1 para texto normal.

```sh
achander image docs/contrast-demo-photo.jpg --text "#ffffff" --region 40,108,720,126
```

![Un titular blanco cruza un acantilado oscuro y un cielo luminoso. La celda superior derecha de la caja del titular aparece resaltada.](../docs/photo-contrast.png)

En esta muestra, el 50,5 % de los píxeles medidos alcanza 4,5:1. En la
celda resaltada, el 0 % llega al umbral. El contraste mínimo de la caja es 1,01:1.

### Bloquea regresiones en CI

Audita la página que quieres vigilar. El presupuesto registra los
hallazgos que ya has aceptado. Guárdalo en Git para que CI pueda usarlo
como referencia.

```sh
achander budget --init --audit audit.json > budget.json
```

En desarrollo, CI rechaza páginas sin medir, recuentos de cobertura incoherentes e informes antiguos de bloqueo antibots. Los presupuestos por instancia exigen una fila por señal activa y página, con su número de apariciones. Un error de entrada devuelve el código 1 y no confirma una corrección.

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
teclado](../docs/cookbook.md)

### Audita el HTML en staging antes del commit (pre-commit)

El motor trae un hook de [pre-commit](https://pre-commit.com). Se añade una
vez y cada archivo HTML en staging se audita antes de entrar en Git; el hook
bloquea cuando hay hallazgos que alcanzan el umbral de severidad (medium por
defecto, se cambia con `args: [--fail-severity, high]`).

[pre-commit](../README.es.md#pre-commit)

En VS Code, **a11y: Audit what changed** muestra los hallazgos por archivo en
el panel Problemas e indica si la comprobación pasó. [Extensión de VS Code](../vscode/README.md)
Despliega un hallazgo agrupado para saltar a las demás ubicaciones detectadas. Selecciona el número de criterio para abrir la guía del W3C.

```sh
# Incluye los diagnósticos de regiones vivas en after.json.
achander trace https://mysite --script journey.json --capture-dialog-state -o after.json
achander trace diff before.json after.json --gate-dialog-state
achander trace https://mysite --script publish.json   # con expect_announcement: 2 = aviso perdido, 1 = revisión
achander trace https://mysite --script save.json      # watch_transition opcional: revisión experimental de campos, avisos, paneles y reintento (docs/TRANSITIONS.md)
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
achander fix --file page.html --page-lang es -o propuesta.html
achander fix --file productos.html -o revisado.html  # name por sí solo ya no implica el nombre de una persona
achander audit --file propuesta.html --lang es
achander guard --file page.html --lang es
achander patches --file page.html --page-lang es -o cambios.json --fixed revision.html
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
[Ejemplos, límites y pruebas de regresión en inglés](../docs/ENGINE_PRECISION.md)

`fix` devuelve `error` cuando falla su auditoría final. Para volver a comprobar
un informe, `a11y_disprove` revisa cada hallazgo anterior en la página real;
con menos rutas guardadas que
instancias, solo confirma una señal que sigue en la misma página y solo
descarta con prueba completa. Una reauditoría con cobertura incompleta
(iframes saltados, una página que no terminó de cargar) no verifica nada:
los hallazgos quedan sin revisar.

`a11y_badge` muestra la fecha, la puntuación y el alcance del cribado. Estas
insignias proceden de auditar la demo de la CLI antes de corregirla, tras
añadir el texto alternativo de la imagen y tras aplicar el resto de las
correcciones de la demo.

![Antes de corregir, 64 de 100, cribado automatizado](../docs/badges/demo-before.es.svg) ![Tras añadir el texto alternativo, 76 de 100, cribado automatizado](../docs/badges/demo-partial.es.svg) ![Tras las correcciones de la demo, 94 de 100, cribado automatizado](../docs/badges/demo-after.es.svg)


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

![El formulario del boletín Acme Weekly junto a su árbol de accesibilidad en Chromium, con el botón de flecha resaltado en ambos.](../docs/blindfold-snapshot.png)

Chromium expone el botón de suscripción como `button "→"`. Su nombre
accesible es solo la flecha, así que al agente no le queda clara la acción.
La página de demostración está hecha para fallar.
[Mira el intento de suscripción y el veredicto de tarea bloqueada que produjo (GIF animado)](../docs/blindfold.gif)

`a11y_sr_transcript` presenta el árbol de accesibilidad de esa misma página
en orden de lectura. En la demo, el encabezado y la descripción dan
paso al campo de correo `Your email` y al botón `→`.

![El orden de lectura de a11y_sr_transcript termina con el campo Your email y el botón de flecha.](../docs/sr-transcript.png)

Pide a tu agente que ejecute el prompt `blindfold-task` con una URL y la
tarea. Al terminar, cierra con `a11y_journey_verdict`, que convierte el
registro de dificultades en un veredicto determinista: `pass`, `partial`,
`fail` o `blocked`, con una puntuación y cada hallazgo con su criterio y su
corrección. Para puntuar un registro a mano, ejecuta
`python3 -m a11y_toolkit.a11yjourney friction.json`. El veredicto es un
informe como las auditorías, listo para quien revise la muestra.

Un `pass` significa que una tarea se pudo completar sin vista, por un agente
de IA, en una página. Es evidencia de usabilidad. No es una declaración de
conformidad ni sustituye la prueba con una persona usuaria de lector de
pantalla. El [ejemplo desarrollado](../docs/journey-example.md) muestra el ciclo
completo, sobre una página de prueba con fallos y sobre dos sitios reales.


</details>

## 📊 Cobertura y validación

> Las cifras ACT automáticas corresponden al informe archivado de 5.81.2. Los resultados asistidos se presentan por separado.

El contraste sobre imágenes admite texto semitransparente. [Consulta los límites de medición y las pruebas](../docs/FIVE-FRONTS.md).

En entornos restringidos, `make browser-smoke` permite [probar el motor en una pestaña abierta](../docs/BROWSER-SMOKE.md).

El análisis estático detecta cabeceras finales de columna sin celdas de datos en tablas HTML y cuadrículas ARIA sencillas.

La auditoría renderizada señala los campos de formulario visibles que un paseo completo de Tab nunca alcanza (`field_taborder_excluded`, medium, 2.1.1; exentos los widgets roving, los input file y la decoración oculta al AT) y formula una pregunta de revisión sin nota cuando un texto corto queda sin atar justo después de un campo.

**50 de los 55 criterios A/AA de WCAG 2.2 cuentan con al menos una señal
automatizada (91 %)** en los modos de comprobación disponibles. Una señal
cubre una condición concreta dentro de un criterio. Cuenta cualquier señal,
incluso las parciales: un criterio entra en este recuento en cuanto se
comprueba una de sus condiciones, y eso no dice nada sobre las demás. La
muestra, las pruebas ejecutadas y la revisión manual determinan qué puede
concluir quien evalúa la conformidad. El paquete de evidencias lo detalla
criterio
por criterio. [Lista de comprobación manual](../skills/a11y-toolkit/references/wcag22-manual-checklist.md) · [Estándares y correspondencias](../docs/standards-coverage.md)

| Evidencia | Qué mide |
| --- | --- |
| [Informe ACT automático](../docs/act-report-summary.md) | 34 de 37 reglas aprobadas y 11 de 42 propuestas completas según el algoritmo de consistencia del W3C. La versión en desarrollo detectó 238 de 253 fallos esperados y coincidió exactamente en 746 de 781 casos del commit `1255390`. Los 35 restantes requieren revisar el contenido. El acceso por teclado a las zonas desplazables se prueba en WebKit y las demás reglas renderizadas en Chromium. |
| [Comparación con axe-core](../docs/PRECISION.md#12-detection-against-the-axe-core-rule-fixtures-11-december-2026) | Re-medida con el evaluador corregido de coincidencia exacta sobre las 93 suites publicadas (axe-core 4.14.1, motor 5.74.0): 463 de 731 fallos esperados con hallazgo en el mismo elemento (63,3%), 405 de 731 (55,4%) bajo el criterio WCAG de la propia regla; 209 de 1378 nodos conformes señalados para revisión (diferencias de alcance, no falsos positivos probados). Límites: 19 errores de suite, 38 selectores de marco sin resolver. JSON crudo: bench/results/axe-fixtures-remedida-2026-12-18.json. |
| [Revisión ACT asistida](../docs/act-oracle-review.md) · [15 casos asistidos](../docs/act-oracle-review.md#the-15-failures-requiring-content-review) | 37 reglas aprobadas y 12 propuestas completas con 35 registros verificados. De 253 fallos, 238 se detectaron automáticamente y 15 con asistencia. Coincidencia exacta de 781/781. La revisión no fue ciega. [430 ejemplos sin mapeo automático](../docs/ACT-COVERAGE.md). |
| [Mapeo de roles con WPT](../docs/PRECISION.md#11-computed-roles-from-html-aam-and-core-aam) | El motor coincidió en 219 de 219 pruebas de rol HTML-AAM en WebKit, 212 en Chromium y las 8 pruebas Core-AAM en ambos. El informe renderizado incluye una muestra en `computed_roles`. |
| [Sync con las specs ARIA](../corpus/aria/README.md) | Las tablas ARIA del motor van pineadas contra el `roleInfo.js` y `html-aria` oficiales a commits exactos; un workflow semanal se pone rojo cuando las fuentes del W3C se mueven. Las divergencias medidas son excepciones documentadas (2 roles del borrador 1.3 aceptados, 3 atributos exigidos a propósito). |
| [Puerta de precisión](../.github/workflows/precision.yml) | Los casos oficiales ACT del W3C se ejecutan en cada cambio a main y cada semana. La puerta exige un único resultado automático para cada uno de los 781 pares regla-caso. Rechaza falsos positivos en 779 pares (dos excepciones documentadas dependen de la maquetación) y protege 237 detecciones confirmadas de `tests/act_failures_locked.json`, incluidas las 2 de la zona desplazable en WebKit. Las pruebas de regresión en navegador cubren la regla de foco. El trabajo también detecta cambios en el corpus fijado del W3C. |
| [Corpus congelado](../corpus/README.md) | El motor detectó los 18 fallos introducidos y evaluó los tres controles sin alertas. Los casos proceden de su propio banco de mutaciones. Otros motores pueden enviar sus resultados al mismo evaluador. |
| [Siete perfiles de motor en local](../docs/PRECISION.md#23-criterion-panel-and-visibility-regressions) | 209 ejemplos conocidos con evidencia por regla. El análisis en navegador señaló el criterio en 44 de 105 fallos esperados y en 1 de 104 controles. |
| [Comparación con axe-core en páginas reales](../bench/README.md) | Se comparan cuatro páginas públicas mediante una auditoría estática, una renderizada y una pasada de axe. Las diferencias señalan casos para revisión manual. Los resultados originales y el método de validación son públicos. |
| [Fixture externo de defectos sembrados](../bench/README.md) | La página pública del benchmark de accessibility.build, 30 defectos sembrados (su corrida del 14-10-2026): con la rúbrica del propio estudio el motor marca los 30 elementos y halla 29 de 30, incluidos los 5 defectos que ninguna de sus cuatro herramientas vio; su mejor herramienta halló 19. El defecto de id duplicada queda como nota baja porque WCAG 2.2 eliminó el criterio 4.1.1. Sus ficheros van sellados por sha256, jamás vendorizados, y una puerta de CI repite la regresión. |

La nota es 100 menos 12, 6 o 2 puntos por cada hallazgo alto, medio o bajo.
Cada hallazgo agrupa todas las instancias de una misma señal en una página:
100 imágenes sin alt son un hallazgo con `count: 100`, así que la nota mide
tipos de señal, no número de elementos. Los hallazgos heurísticos que piden
revisión, como un encabezado vago, pesan como cualquier hallazgo de su
severidad.
`control_coverage` informa de controles `examined`, `affected` y `pending`.
Los controles sin nombre dentro de un contenedor que empieza oculto
(`dialog` cerrado, `details` contraído, `popover` cerrado, `noscript`) no
bajan todavía la nota; aparecen en `potential_findings` con su
`initial_state` para planificar la barrera antes de abrir ese estado.
Refleja lo que vieron las comprobaciones automáticas; no es un porcentaje de
WCAG. Quien usa el motor desde Python puede convertirla en un nivel con
`compute_verdict(findings, score)`: uno entre `serious_findings`, `clean`,
`high_score` o `needs_improvement`, donde `clean` solo significa que no hubo
hallazgos automáticos. Lo que exige juzgar el contenido sale como pregunta;
`a11y_oracle` registra la respuesta con su evidencia.

<details>
<summary>Reproducir las comprobaciones ACT y Web Platform Tests</summary>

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

La [revisión complementaria](../docs/ACT-SUPPLEMENT.md) cubre 38 propuestas. La primera lectura coincidió en 418/430 casos. Tras consultar la referencia, coincidió en 429/430. Queda una discrepancia de teclado. Estas revisiones no cambian las cifras automáticas.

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
`untested` y el generador termina con código 1. [Referencia MCP](../docs/tools.md#a11y_oracle)

### Comprueba el mapeo de roles con Web Platform Tests

```sh
achander dom https://example.com --lang es > renderizado.json
python3 scripts/wpt_aam.py --repo /ruta/a/wpt --toolkit-browser webkit --output /tmp/wpt-aam.json
```

El campo `computed_roles` del informe muestra hasta 200 elementos con roles
específicos. El comparador usa un clon local de WPT y los navegadores
Chromium y WebKit de Playwright. [Corpus fijado y resultados](../docs/PRECISION.md#11-computed-roles-from-html-aam-and-core-aam)

La transcripción se obtiene del árbol de accesibilidad del navegador.
Comprueba la salida hablada con un lector de pantalla.
[Comprobación con lectores de pantalla](../docs/sr-crosscheck.md)


</details>

## Solo en desarrollo local

Estos comandos requieren la copia de desarrollo con los módulos experimentales. No están en v5.93.13.

```sh
achander cluster report.json
achander predict before.json after.json
achander repro report.json -o kit/
```

Cluster agrupa hallazgos parecidos. Predict compara informes y propone comprobaciones. La similitud por sí sola no demuestra una causa común. Repro genera ejemplos sintéticos para los hallazgos compatibles. Comprueba que reproduzcan el fallo y su corrección antes de compartirlos.
