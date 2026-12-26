const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const { EventEmitter } = require('node:events');
const { mkdtempSync, readFileSync, writeFileSync } = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { PassThrough } = require('node:stream');
const { test } = require('node:test');
const { pathToFileURL } = require('node:url');
const { runInNewContext } = require('node:vm');

const translations = require('./l10n/bundle.l10n.es.json');
const source = readFileSync(path.join(__dirname, 'extension.js'), 'utf8');
const workspace = path.resolve('test-workspace');
const uri = (name) => pathToFileURL(path.resolve(workspace, name));

// M-18: el test consume la SALIDA REAL del motor (CLI vía python3). El
// finding inventado con `line: 12` ocultaba que audit_html nunca emitía
// líneas y todos los diagnósticos caían en la 0. Con el informe real, la
// línea esperada se escribe AQUÍ desde el fixture y cualquier mentira del
// motor (o de la extensión) rompe el test.
const ROOT = path.resolve(__dirname, '..');
const ENGINE_SHIM = 'import sys; sys.path.insert(0, ' + JSON.stringify(ROOT) + '); '
  + 'from a11y_toolkit.a11y import main; sys.exit(main(sys.argv[1:]))';

const DOC = [
  '<!doctype html>',
  '<html>',
  '<head><title>t</title></head>',
  '<body>',
  '  <main><h1>k</h1>',
  '  <img src="x.png">',
  '  <button>ok</button></main>',
  '</body>',
  '</html>',
].join('\n');            // el <img> sin alt vive en la línea 6 (1-based), columna 2

const ASTRO = [
  '---',
  'const src = "hero.png";',
  '---',
  '<img src="hero.png">',
].join('\n');             // componente astro: el img vive en la línea 4, col 0

const VUE = [
  '<template>',
  '  <img src="hero.png">',
  '  <input type="email" name="c">',
  '</template>',
].join('\n');             // un componente NO es un documento: modo fragmento
                          // (el <template> raíz es contenido inerte para el
                          // motor: el audit del FUENTE no es el del build)

function engineReport(name, fixture, lang) {
  try {
    const dir = mkdtempSync(path.join(os.tmpdir(), 'a11y-vscode-'));
    const file = path.join(dir, name);
    writeFileSync(file, fixture);
    const run = spawnSync('python3',
      ['-c', ENGINE_SHIM, 'audit', '--file', file, '--lang', lang],
      { encoding: 'utf8', cwd: ROOT, timeout: 60000 });
    if (run.error || run.status !== 0 || !run.stdout) return null;
    return JSON.parse(run.stdout);
  } catch {
    return null;
  }
}

const DOC_REPORT = engineReport('doc.html', DOC, 'en');
const ES_REPORT = engineReport('doc-es.html', DOC, 'es');
const ASTRO_REPORT = engineReport('Hero.astro', ASTRO, 'en');
const VUE_REPORT = engineReport('widget.vue', VUE, 'en');
const ENGINE_LIVE = !!(DOC_REPORT && ES_REPORT && ASTRO_REPORT && VUE_REPORT);
if (!ENGINE_LIVE) {
  console.error('DECLARED SKIP: the real engine could not run here '
    + '(python3 or a11y_toolkit unavailable) — the M-18 line contract is '
    + 'UNVERIFIED in this environment, not passing.');
}

const bySignal = (report, signal) => (report.findings || []).find((f) => f.signal === signal);

test('the npm engine version is pinned to the extension version', () => {
  assert.match(source, /NPM_PKG = '@kinti\/a11y-toolkit@' \+ require\('\.\/package\.json'\)\.version/);
  const editor = activate();
  editor.reply(0, DOC_REPORT);
  const promise = editor.run('a11y.auditFile');
  return promise.then(() => {
    assert.equal(editor.calls[0].args[0], '-y');
    assert.equal(editor.calls[0].args[1], '@kinti/a11y-toolkit@' + require('./package.json').version);
  });
});
const imgFinding = (report) => bySignal(report, 'img_no_alt');

function activate(language = 'en') {
  const commands = new Map(), diagnostics = new Map(), responses = [];
  const warnings = [], errors = [], infos = [], calls = [];
  const collection = {
    set(target, rows) {
      if (Array.isArray(target)) {
        for (const [file, entries] of target) this.set(file, entries);
      } else {
        diagnostics.set(target.href, rows);
      }
    },
    delete: (file) => diagnostics.delete(file.href),
  };
  const vscode = {
    DiagnosticSeverity: { Error: 0, Warning: 1, Information: 2 },
    Diagnostic: class {
      constructor(range, message, severity) { Object.assign(this, { range, message, severity }); }
    },
    Range: class { constructor(line, start, endLine, end) { Object.assign(this, { line, start, endLine, end }); } },
    Uri: { file: pathToFileURL, parse: (url) => new URL(url) },
    Position: class { constructor(line, character) { Object.assign(this, { line, character }); } },
    Location: class { constructor(uri, start) { Object.assign(this, { uri, start }); } },
    DiagnosticRelatedInformation: class {
      constructor(location, message) { Object.assign(this, { location, message }); }
    },
    env: { language },
    l10n: { t(key, ...args) {
      if (language === 'es') assert.ok(Object.hasOwn(translations, key), key);
      const message = language === 'es' ? translations[key] : key;
      return message.replace(/\{(\d+)\}/g, (_, i) => args[i]);
    } },
    workspace: { workspaceFolders: [{ uri: { fsPath: workspace } }] },
    window: {
      showWarningMessage: (message) => warnings.push(message),
      showErrorMessage: (message) => errors.push(message),
      showInformationMessage: (message) => infos.push(message),
      setStatusBarMessage() {},
      activeTextEditor: { document: {
        fileName: path.resolve(workspace, 'manual.html'), uri: uri('manual.html'),
        save: async () => true,
      } },
    },
    languages: { createDiagnosticCollection: () => collection },
    commands: { registerCommand: (id, command) => commands.set(id, command) },
  };
  const childProcess = { spawn(_program, args, { cwd }) {
    calls.push({ args, cwd });
    const process = Object.assign(new EventEmitter(), { stdout: new PassThrough(), stderr: new PassThrough() });
    const respond = responses.shift();
    queueMicrotask(() => respond(process));
    return process;
  } };
  const extension = { exports: {} };
  runInNewContext(source, { module: extension, process, require(id) {
    if (id === 'vscode') return vscode;
    if (id === 'child_process') return childProcess;
    return require(id);
  } });
  extension.exports.activate({ subscriptions: [] });

  function reply(code, report, stderr = '') {
    responses.push((child) => {
      if (report) child.stdout.write(JSON.stringify(report));
      if (stderr) child.stderr.write(stderr);
      child.emit('close', code);
    });
  }
  return { run: (command) => commands.get(command)(), reply, responses, diagnostics, warnings, errors, infos, calls };
}

test('real engine report: diagnostics land on the element line, not line 0', async (t) => {
  if (!ENGINE_LIVE) return t.skip('engine unavailable (declared)');
  // el informe REAL dice la verdad que el fixture escribe: img en la línea 6
  assert.deepEqual(imgFinding(DOC_REPORT).locations[0], { line: 6, column: 2 });
  assert.equal(imgFinding(DOC_REPORT).locations.length, imgFinding(DOC_REPORT).paths.length);
  assert.ok(!('locations' in bySignal(DOC_REPORT, 'lang_missing')),
    'a document-level finding has no single line to point at');

  const editor = activate();
  editor.reply(0, DOC_REPORT);
  await editor.run('a11y.auditFile');
  const diagnostics = editor.diagnostics.get(uri('manual.html').href);
  const img = diagnostics.find((d) => d.message.includes('img_no_alt'));
  assert.equal(img.range.line, 5, 'VS Code lines are 0-based: file line 6');
  assert.equal(img.range.start, 2, "the squiggle starts at the tag's '<'");
  const docLevel = diagnostics.find((d) => d.message.includes('lang_missing'));
  assert.equal(docLevel.range.line, 0, 'no single line → top of file, honestly');
  assert.equal(editor.errors.length, 0);

  editor.reply(2, { blocking: 2, reports: ['pages/inicio.html', 'pages/catálogo.html'].map((url) => ({
    url, findings: DOC_REPORT.findings,
  })) });
  await editor.run('a11y.auditChanged');
  assert.equal(editor.calls.at(-1).cwd, workspace);
  assert.match(editor.warnings[0], /2 blocking/);
  assert.equal(editor.errors.length, 0);
  const changed = editor.diagnostics.get(uri('pages/catálogo.html').href);
  assert.equal(changed.find((d) => d.message.includes('img_no_alt')).range.line, 5);
  assert.ok(editor.diagnostics.get(uri('pages/inicio.html').href).length >= 1);

  editor.reply(0, { blocking: 0, reports: [] });
  await editor.run('a11y.auditChanged');
  assert.match(editor.infos[0], /gate passed/);
  assert.deepEqual([...editor.diagnostics.keys()], [uri('manual.html').href]);
});

test('exit 1 surfaces a JSON error even when stderr is empty', async () => {
  const editor = activate();
  editor.reply(1, { error: 'git diff failed: missing HEAD' });
  await editor.run('a11y.auditChanged');
  assert.deepEqual(editor.errors, ['Achander: git diff failed: missing HEAD']);
  assert.equal(editor.warnings.length, 0);
});

test('Spanish editor uses the Spanish audit and translated failure message', async (t) => {
  if (!ENGINE_LIVE) return t.skip('engine unavailable (declared)');
  const editor = activate('es');
  editor.reply(2, { blocking: 1, reports: [{ url: 'página.html', findings: ES_REPORT.findings }] });
  await editor.run('a11y.auditChanged');
  assert.equal(editor.calls[0].args.at(-1), 'es');
  assert.match(editor.warnings[0], /panel Problemas/);
  const diagnostic = editor.diagnostics.get(uri('página.html').href)
    .find((d) => d.message.includes('img_no_alt'));
  assert.ok(diagnostic.message.includes(imgFinding(ES_REPORT).remediation),
    'the diagnostic carries the engine remediation verbatim, in Spanish');
});

test('real CLI output: components audit in fragment mode', async (t) => {
  if (!ENGINE_LIVE) return t.skip('engine unavailable (declared)');
  // .astro: markup sin envolver — la señal de elemento VIVE con su línea
  assert.equal(ASTRO_REPORT.mode, 'fragment');
  const astro = ASTRO_REPORT.findings.map((f) => f.signal);
  assert.ok(astro.includes('img_no_alt'), astro.join());
  assert.deepEqual(imgFinding(ASTRO_REPORT).locations[0], { line: 4, column: 0 });
  // .vue: el <template> raíz es contenido inerte para el motor; el modo
  // fragmento mata los FANTASMAS de documento (lang/title/bypass), que es
  // lo que la extensión listaba como falsos positivos (M-18)
  assert.equal(VUE_REPORT.mode, 'fragment');
  const vue = VUE_REPORT.findings.map((f) => f.signal);
  for (const doc of ['lang_missing', 'title_missing', 'no_bypass', 'no_headings']) {
    assert.ok(!vue.includes(doc), `${doc} is a document signal; a fragment is not a document`);
  }
  assert.ok(!vue.includes('img_no_alt'),
    'the source audit is not the build audit: template content is inert');
});

test('grouped findings link to W3C and the other affected elements', async (t) => {
  if (!ENGINE_LIVE) return t.skip('engine unavailable (declared)');
  const report = engineReport('two.html', DOC.replace('<button>', '<img src="y.png"><button>'), 'en');
  const editor = activate();
  editor.reply(0, report);
  await editor.run('a11y.auditFile');
  const rows = editor.diagnostics.get(uri('manual.html').href);
  assert.equal(rows.length, report.findings.length);
  const img = rows.find((d) => d.message.includes('img_no_alt'));
  assert.equal(img.code.value, '1.1.1');
  assert.equal(img.code.target.href, 'https://www.w3.org/WAI/WCAG22/Understanding/non-text-content.html');
  const [other] = img.relatedInformation;
  assert.equal(other.location.uri.href, uri('manual.html').href);
  assert.equal(other.location.start.line, 6);
  assert.equal(other.location.start.character, 2);
});
