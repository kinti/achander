[← Achander](../README.gl.md)

# Guía práctica

## ⚡ Comezo rápido

### Proba a CLI

Instala a CLI con `uv tool install a11y-toolkit` ou executa
`python -m pip install a11y-toolkit` no entorno Python do teu proxecto.
Despois, audita unha páxina pública ou engade `--file page.html` para
auditar un ficheiro HTML local. Os informes están dispoñibles en español, inglés e portugués do Brasil.

```sh
achander audit --url https://example.com
```

Na 5.80.1, busca no informe un encabezado principal tardío (`h1_not_first`), contido en movemento (`motion_moving`, gravidade media) e unha pregunta de revisión se un formulario repite un valor de autocompletado (3.3.7). A versión 5.80.1 aínda pode puntuar unha barreira antibots. Na versión en desenvolvemento, un posible bloqueo devolve `error_code: waf_blocked` e `measurement_status: unmeasured`, sen nota. Trátao como unha medición fallida.

Na versión en desenvolvemento, as preguntas sobre datos repetidos agrupan os campos por formulario, incluídos os externos. Consulta `redundant_questions_truncated` para saber cantas preguntas superan as cinco amosadas. A análise no navegador distingue as animacións CSS en pausa das activas.

Cada achado inclúe o criterio WCAG, a gravidade, como corrixilo e un
`fix_prompt` listo para pegar no teu axente de programación. Consulta
`not_measured` para ver que criterios quedan pendentes nesta auditoría.
Executa `achander route --url https://example.com` para ver que
comprobacións convén facer despois, e `achander doctor` para ver que pode
executar esta máquina agora mesmo (sen rede e sen lanzar navegador).
A CLI escribe en UTF-8 en todas as plataformas, así que un informe enviado
a un ficheiro ou a outro comando é un ficheiro válido tamén en Windows.

Se xa usas a11y-toolkit, as túas instalacións, configuracións MCP e
scripts con `a11ytoolkit` seguen funcionando. O comando `achander`
inclúese ao actualizar. [Migración e compatibilidade](../docs/migration-achander.md)

### Conecta o teu axente de programación

> mcp-name: io.github.kinti/a11y-toolkit

Rexistra un servidor MCP por **stdio** co comando e os argumentos
indicados. Usa o formato de configuración do teu cliente.
[Guía de instalación por cliente](../docs/clients.md)

```text
command: uvx
args: --from a11y-toolkit a11y-toolkit-mcp
```

Para usar o lanzador de npm, executa
`npx -y -p @kinti/a11y-toolkit a11y-toolkit-mcp`. Inclúe o motor e
utiliza un intérprete local de Python 3.9+. Para Gemini CLI, instala o
repo como extensión: `gemini extensions install
https://github.com/kinti/achander` (inclúe `gemini-extension.json`). Para
Claude Code, instala o plugin directo desde este repo:
`/plugin marketplace add kinti/achander` e despois
`/plugin install a11y-toolkit@achander` (inclúe
`.claude-plugin/marketplace.json`).
[Opcións de instalación](../llms-install.md)


### Activa as comprobacións con navegador

Usa o mesmo entorno Python para Playwright e para a CLI ou o servidor
MCP. Instala Chromium para as probas con navegador e Pillow para
decodificar imaxes ao medir o contraste por píxeles.

<details>
<summary>Todas as comprobacións con navegador (exemplos coa evidencia esperada)</summary>

```sh
python -m pip install a11y-toolkit playwright pillow
python -m playwright install chromium
# Comproba os permisos sen abrir un navegador. A instalación e o renderizado verifícanse á parte.
python -c "from a11y_toolkit.a11ydom import check_browser_launch; check_browser_launch()"
# A11Y_BROWSER_LAUNCH=0 bloquea novos arranques locais. Se macOS nega o rexistro Mach, usa CI para as probas de navegador.
# Comproba o desprazamento con teclado e captura o foco coas animacións de fondo en pausa.
achander kbd https://example.com > teclado.json  # revisa o ciclo, as saídas inversas e act_skipped (a1b64e)
# review_prompts lista os ciclos detectados que non son trampa confirmada (2.1.1: está documentada a saída?)
# Só nun entorno de probas propio. Este comando envía datos de proba.
achander forms https://staging.example.test/form > formularios.json
# Revisa measurement_status e measurement_gaps antes de interpretar o informe.
achander dom https://example.com > renderizado.json  # inclúe o foco de teclado baixo máscaras CSS
achander dom https://example.com --browser webkit > wk.json  # o motor de Safari, de primeira: o informe sella motor, versión e o navegador que correu de verdade
achander dom https://example.com --browser chrome-beta > deriva.json  # vixilancia da deriva: o Blink de mañá, hoxe; auto nunca escolle un canal, o selo di que correu
# Unha comprobación de nomes incompleta detén o gardado. Consulta strict_identity en docs/AUDIT-2026-12.md.
achander guard --file paxina.html
# Compara os canais exactos. Se falta un, a execución queda incompleta (saída 1).
achander engines https://example.com --engines chromium,chrome-beta,webkit -o matriz.json
# Revisa complete, engines_failed e browser_version. Un bloqueo de arranque devolve browser_launch_blocked.
# Matriz de motores: chromium (máis chrome/msedge e seis canais de vixilancia), firefox, webkit: os tres motores con usuarios reais.
# Dous candidatos declarados coa súa condición de entrada: Ladybird (cuarto motor independente, WebDriver en alfa desde nov-2026) entra cando a súa árbore de accesibilidade e a súa cobertura de automatización maduren; safaridriver entra como adaptador do Safari real cando un cliente esixa Safari verificado fisicamente.
achander earl --from-audit catalogo.json -o achados.json  # ligazóns ás propostas ACT
achander snapshot https://example.com --out antes.json
achander diff antes.json despois.json                     # código 1 se o recorrido de foco quedou incompleto
achander audit --url https://example.com/docs/ --pages 5 --no-sitemap
```

A auditoría en navegador comproba os roles ARIA requiridos para pais e
fillos, as propiedades globais prohibidas e as cabeceiras de táboa sen
cela asociada. `act_targets` conta os candidatos dalgunhas regras e
`act_skipped` indica as comprobacións de estrutura sen resolver.
[Alcance, exemplos e límites](../docs/PRECISION.md#16-act-target-selection-and-structural-rules)

O JSON renderizado pode incluir `review_prompts` con preguntas e
selectores sobre marcos de igual nome e distinta orixe de contido ou
imaxes con texto alternativo e aria-hidden explícito.
`review_prompt_count` inclúe as preguntas que superan as 20 mostras. Non
alteran a puntuación.

Cando `coverage_truncated` vale `true`, a nota só describe o medido. Os
orzamentos, o historial, SARIF e as reauditorías rexeitan informes
incompletos. A auditoría renderizada comproba até oito controis con
máscara por documento ao recibir o foco de teclado: a ocultación total
ten gravidade alta, a parcial xera un aviso de revisión. Se
`focus_coverage` indica `identity-incomplete` ou `limit-incomplete`, a
comparación devolve `ok=false` e `focus_inconclusive=true`.
[Medicións e probas de regresión](../docs/PRECISION.md#15-stability-checks)

</details>

## 🧭 Elixe a comprobación adecuada

| Se precisas… | Comeza por… |
| --- | --- |
| Auditar unha páxina, un HTML local ou un sitio pequeno | `audit --url`, `audit --file` ou `audit --url … --pages 5` |
| Comprobar contraste, foco ou tamaño de elementos interactivos no navegador | `dom` ou `contrast-dom` |
| Recorrer a páxina co teclado ou comprobar a redistribución a 320 píxeles CSS | `kbd`, `trace` ou `reflow` |
| Observar como se anuncian os erros, que aparece ao pasar o punteiro ou como funciona o desprazamento infinito | `forms`, `hover`, `scroll` ou `patterns` |
| Saber se unha tarefa se pode completar sen ver a páxina | prompt `blindfold-task` e despois `a11y_journey_verdict` |
| Inspeccionar que expón o navegador ás tecnoloxías de apoio | Ferramenta MCP `a11y_sr_transcript` ou prompt `blindfold-task` |
| Revisar a estrutura de documentos ou os subtítulos | `pdf`, `python -m a11y_toolkit.a11ydocx` ou `vtt` |
| Preparar unha revisión humana ou exportar resultados a outras ferramentas | `scope`, `sarif` ou `earl` |

As probas de formularios poden enviar datos. Execútaas nun sitio de
probas ou nun entorno preparado para recibir eses envíos.
[Exemplos e opcións dos comandos](../docs/cookbook.md)

## 🔧 Do achado á corrección verificada

<details>
<summary>Localizar, re-verificar, contraste, contraste sobre foto e regresións en CI</summary>

Executa estes comandos sobre o mesmo ficheiro HTML. A copia anotada marca
os elementos que o informe pode localizar no código orixinal, e
`marks.json` indica a ruta de cada elemento marcado.

```sh
# Revisa os roles button/link sen tabindex ou cun valor que non se pode interpretar.
# Comproba o teclado tras executar os scripts. Cada control SVG conta unha vez.
# Revisa roles alternativos, acceso por teclado e rexións dinámicas
A11Y_FORBID_PRIVATE_ORIGIN=1 achander audit --url https://example.com  # control estrito de orixe en cada redirección HTTP
achander audit --file page.html --strict-encoding  # falla se se perden datos ao ler UTF-8
achander audit --file buttons.html  # comproba nomes de botóns con content-visibility:hidden e visibility:initial
achander audit --file page.html > audit.json  # detecta valores ARIA numéricos inválidos como NaN e 1_0
# Busca un botón polo seu nome accesible
achander locate --file page.html --query "Save" --role button
# Compara o redondeo de HSL e RGB
achander pair "hsl(0 0% 30%)" "rgb(30% 30% 30%)"
achander annotate page.html --report audit.json -o annotated.html --marks marks.json
# Corrixe e pecha a lingua do documento só se falta (a lingua dos mensaxes vai en --lang)
achander fix --file page.html --page-lang gl -o proposta.html
```

![O campo de correo da demo aparece enmarcado coa marca m1.](../docs/annotated-page.png)

Na demo, a marca `m1` localiza os dous achados no campo de correo. O campo
usa un `placeholder` como única etiqueta e carece do atributo
`autocomplete`.

Aplica a corrección en `page.html` e repite a auditoría. O comando
`achander pair "#767676" "#ffffff"` mide o contraste entre ambas as cores
e indica os limiares aplicables. Usa o navegador para comprobar texto
sobre imaxes ou degradados.

### Comproba o contraste do texto sobre unha foto

```sh
achander image docs/contrast-demo-photo.jpg --text "#ffffff" --region 40,108,720,126
```

![Un titular branco cruza un acantilado escuro e un ceo luminoso.](../docs/photo-contrast.png)

Nesta mostra, o 50,5 % dos píxeles medidos alcanza 4,5:1. Na cela
resaltada, o 0 % chega ao limiar. O contraste mínimo da caixa é 1,01:1.

### Bloquea regresións en CI

Audita a páxina que queres vixiar. O orzamento rexistra os achados que xa
aceptaches. Gárdao en Git para que CI poida usalo como referencia.

```sh
achander budget --init --audit audit.json > budget.json
```

Na versión en desenvolvemento, CI rexeita páxinas sen medir, recontos de cobertura incoherentes e informes antigos de bloqueo antibots. Os orzamentos por instancia esixen unha fila por sinal activo e páxina, co seu número de aparicións. Un erro de entrada devolve o código 1 e non confirma unha corrección.

Despois dun cambio, audita de novo o **mesmo** ficheiro e compara o
resultado co orzamento gardado. O guard de escritura valida cada gardado
contra o HEAD de Git: os achados novos de gravidade alta ou media refusan
o gardado coa corrección alí mesmo, e unha comprobación de nomes
incompleta detén o gardado. [Contratos de auditoría](../docs/AUDIT-2026-12.md)

### Audita o HTML en staging antes do commit (pre-commit)

O motor trae un hook de [pre-commit](https://pre-commit.com). Engádese unha
vez e cada ficheiro HTML en staging audítase antes de entrar en Git; o hook
bloquea cando hai achados que acadan o umbral de gravidade (medium por
defecto, cámbiase con `args: [--fail-severity, high]`).

[pre-commit](../README.gl.md#pre-commit)

`a11y_badge` mostra a data, a puntuación e o alcance do cribado:

![Antes de corrixir, 64 de 100, cribado automatizado](../docs/badges/demo-before.es.svg) ![Tras engadir o texto alternativo, 76 de 100, cribado automatizado](../docs/badges/demo-partial.es.svg) ![Tras as correccións da demo, 94 de 100, cribado automatizado](../docs/badges/demo-after.es.svg)

</details>

## 🙈 Fai unha tarefa real ás cegas

<details>
<summary>O bucle de tarefa ás cegas: percepción só por árbore, rexistro de roz e veredicto</summary>

Os escáneres comproban de que está feita unha páxina. Isto comproba que
pode facer unha persoa con ela. O teu axente de programación intenta unha
tarefa real («subscribirse ao boletín», «restablecer o contrasinal»)
percibindo só a árbore de accesibilidade, que é o que expón un lector de
pantalla, e actuando só por nome accesible e teclado. Cada dificultade que
atopa rexístrase contra un criterio WCAG.

![O formulario do boletín Acme Weekly xunto á súa árbore de accesibilidade en Chromium.](../docs/blindfold-snapshot.png)

Chromium expón o botón de subscrición como `button "→"`. O seu nome
accesible é só a frecha, así que ao axente non lle queda clara a acción. A
páxina de demostración está feita para fallar.
[Vexa o intento de subscrición e o veredicto bloqueado (GIF animado)](../docs/blindfold.gif)

`a11y_sr_transcript` presenta a árbore de accesibilidade desa mesma
páxina en orde de lectura. Pídelle ao teu axente que executa o prompt
`blindfold-task` cunha URL e a tarefa. Ao rematar, pecha con
`a11y_journey_verdict`, que converte o rexistro de dificultades nun
veredicto determinista: `pass`, `partial`, `fail` ou `blocked`, cunha
puntuación e cada achado co seu criterio e a súa corrección. O veredicto é
un informe como as auditorías, listo para quen revise a mostra.

Un `pass` significa que unha tarefa se puido completar sen vista, por un
axente de IA, nunha páxina. É evidencia de usabilidade. Non é unha
declaración de conformidade nin substitúe a proba cunha persoa usuaria de
lector de pantalla. O [exemplo desenvolvido](../docs/journey-example.md) mostra
o ciclo completo, sobre unha páxina de proba con fallos e sobre dous
sitios reais.

</details>

## 📊 Cobertura e validación

> As cifras ACT automáticas corresponden ao informe arquivado de 5.81.2. Os resultados asistidos preséntanse por separado.

O contraste sobre imaxes admite texto semitransparente. [Consulta os límites da medición e as probas](../docs/FIVE-FRONTS.md).

En contornas restrinxidas, `make browser-smoke` permite [probar o motor nunha lapela aberta](../docs/BROWSER-SMOKE.md).

A análise estática detecta cabeceiras finais de columna sen celas de datos en táboas HTML e cuadrículas ARIA sinxelas.

A auditoría renderizada sinala os campos de formulario visibles que unha peregrinación completa de Tab nunca alcanza (`field_taborder_excluded`, medium, 2.1.1; exentos os widgets roving, os input file e a decoración oculta ao AT) e formula unha pregunta de revisión sen nota cando un texto curto queda sen atar xusto despois dun campo.

**50 dos 55 criterios A/AA de WCAG 2.2 contan con polo menos un sinal
automatizada (91 %)** nos modos de comprobación dispoñibles. Un sinal
cobre unha condición concreta dentro dun criterio. Conta calquera sinal,
mesmo as parciais. A mostra, as probas executadas e a revisión manual
determinan que pode concluír quen avalía a conformidade. O paquete de
evidencias detálao criterio a criterio.
[Lista de comprobación manual](../skills/a11y-toolkit/references/wcag22-manual-checklist.md) · [Estándares e correspondencias](../docs/standards-coverage.md)

| Evidencia | Que mide |
| --- | --- |
| [Informe ACT automático](../docs/act-report-summary.md) | 34 de 37 regras aprobadas e 11 de 42 propostas completas segundo o algoritmo de consistencia do W3C. Detectáronse 238 de 253 fallos esperados e coincidiuse exactamente en 746 de 781 casos do commit `1255390`. Os 35 restantes requiren revisar o contido. O acceso por teclado ás zonas desprazables próbase en WebKit e as demais regras renderizadas en Chromium. |
| [Comparación con axe-core](../docs/PRECISION.md#12-detection-against-the-axe-core-rule-fixtures-11-december-2026) | Re-medida co avaliador corrixido de coincidencia exacta sobre as 93 suites publicadas (axe-core 4.14.1): 463 de 731 fallos esperados con achado no mesmo elemento (63,3 %), 405 de 731 (55,4 %) baixo o criterio WCAG da propia regra; 209 de 1378 nodos conformes sinalados para revisión. JSON crudo: bench/results/axe-fixtures-remedida-2026-12-18.json. |
| [Revisión ACT asistida](../docs/act-oracle-review.md) | 37 regras aprobadas e 12 propostas completas con 35 rexistros verificados. De 253 fallos, 238 detectáronse automaticamente e 15 con asistencia. Coincidencia exacta de 781/781. A revisión non foi ás cegas. [430 exemplos sen mapeo automático](../docs/ACT-COVERAGE.md). |
| [Mapeo de roles con WPT](../docs/PRECISION.md#11-computed-roles-from-html-aam-and-core-aam) | O motor coincidiu en 219 de 219 probas de rol HTML-AAM en WebKit, 212 en Chromium e as 8 probas Core-AAM en ambos. |
| [Sync coas specs ARIA](../corpus/aria/README.md) | As táboas ARIA do motor van pineadas contra o `roleInfo.js` e `html-aria` oficiais a commits exactos; un workflow semanal ponse vermello cando as fontes do W3C se moven. |
| [Porta de precisión](../.github/workflows/precision.yml) | Os casos oficiais ACT do W3C execútanse en cada cambio a main e cada semana. A porta esixe un único resultado automático para cada un dos 781 pares regra-caso e protexe 237 deteccións confirmadas. Detecta tamén cambios no corpus fixado do W3C. |
| [Corpus conxelado](../corpus/README.md) | O motor detectou os 18 fallos introducidos e avaliou os tres controis sen alertas. Os casos proceden do seu propio banco de mutacións. |
| [Comparación con axe-core en páxinas reais](../bench/README.md) | Compáranse catro páxinas públicas mediante unha auditoría estática, unha renderizada e unha pasada de axe. As diferenzas sinalan casos para revisión manual. |
| [Fixture externo de defectos sementados](../bench/README.md) | A páxina pública do benchmark de accessibility.build, 30 defectos sementados (a súa corrida do 14-10-2026): coa rúbrica do propio estudo o motor marca os 30 elementos e atopa 29 de 30, incluídos os 5 defectos que ningunha das súas catro ferramentas viu; a súa mellor ferramenta atopou 19. O defecto de id duplicada queda como nota baixa porque WCAG 2.2 eliminou o criterio 4.1.1. Os seus ficheiros van selados por sha256, xamais vendorizados, e unha porta de CI repite a regresión. |

A nota é 100 menos 12, 6 ou 2 puntos por cada achado alto, medio ou baixo.
Cada achado agrupa todas as instancias dun mesmo sinal nunha páxina: 100
imaxes sen alt son un achado con `count: 100`, así que a nota mide tipos de
sinal, non número de elementos. Os achados heurísticos que piden revisión,
como un encabezado vago, pesan como calquera achado da súa severidade.
Reflexiona o que viran as comprobacións automáticas; non é unha
porcentaxe de WCAG. O que esixe xulgar o contido sae como pregunta;
`a11y_oracle` rexistra a resposta coa súa evidencia.

## Só en desenvolvemento local

Estes comandos requiren a copia de desenvolvemento cos módulos experimentais. Non están en v5.93.13.

```sh
achander cluster report.json
achander predict before.json after.json
achander repro report.json -o kit/
```

Cluster agrupa achados semellantes. Predict compara informes e propón comprobacións. A semellanza por si soa non demostra unha causa común. Repro xera exemplos sintéticos para os achados compatibles. Comproba que reproduzan o fallo e a súa corrección antes de compartilos.
