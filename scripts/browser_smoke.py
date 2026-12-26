"""Serve fixed Achander checks to an existing browser. No Playwright launch."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import base64
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ydom as dom

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<title>Achander browser checks</title>
<style>body{font:18px system-ui;color:#222;background:white;margin:24px}
button{font:inherit;padding:8px}button:focus{outline:4px solid blue}
iframe{position:absolute;left:0;top:800px;width:650px;height:240px}
pre{font:16px monospace}p{margin:8px 0}</style>
<h1>Achander browser checks</h1>
<button id="start">Start</button> <button id="cycle">Cycle</button>
<button id="end">Exit</button>
<p>Tab and Shift+Tab stay on Cycle until Escape. Then Tab reaches Exit.</p>
<output id="trace">Waiting for keyboard</output>
<pre id="results"></pre>
<div id="sample" style="background:white;color:rgba(0,0,0,.5);width:240px;height:40px;font:bold 24px/40px system-ui">Half opacity</div>
<p style="color:black">Opaque on white</p>
<button id="hide">Hide test text</button>
<label>Visible crop <input id="before"></label>
<label>Background crop <input id="after"></label>
<button id="compare">Compare crops</button><output id="report"></output>
<script src="/checks.js"></script></html>"""

KEYBOARD = r"""
const stopId = (__STOP__);
let locked = true, count = 0;
const cycle = document.querySelector('#cycle');
document.addEventListener('keydown', e => {
  if (!['Tab','Escape'].includes(e.key)) return;
  if (e.key === 'Escape') locked = false;
  if (locked && e.target === cycle && e.key === 'Tab') e.preventDefault();
  setTimeout(() => {
    const trace = document.querySelector('#trace');
    if (!count) trace.textContent = '';
    trace.textContent += (e.shiftKey ? 'Shift+' : '') + e.key + '→' +
      document.activeElement.id + '(' + stopId(++count) + ') ';
  }, 75);
});
document.querySelector('#hide').onclick = () => document.querySelector('#sample').style.color='transparent';
"""
CROP = r"""async function crop(id){
 const image = new Image();
 const data = document.querySelector(id).value;
 if (!/^data:image\/(png|jpeg);base64,/.test(data)) throw Error('Expected PNG or JPEG');
 image.src = data;
 await image.decode();
 if (image.width !== 240 || image.height !== 40) throw Error('Use 240 by 40 crops');
 const canvas = document.createElement('canvas');
 canvas.width=240; canvas.height=40;
 const ctx=canvas.getContext('2d');
 ctx.drawImage(image,0,0);
 const rgb=ctx.getImageData(0,0,240,40).data.filter((_,i)=>i%4!==3);
 return btoa(String.fromCharCode(...rgb));
}
document.querySelector('#compare').onclick = async () => {
 const report=document.querySelector('#report');
 try {
   const response=await fetch('/compare',{method:'POST',headers:{'Content-Type':'application/json'},
     body:JSON.stringify([await crop('#before'),await crop('#after')])});
   report.textContent=await response.text();
 }catch(e){report.textContent=String(e)}
};
"""
CASES = r"""const cases = [
 ['ARIA invalid','badOwned','<div role="list"><span role="link">More</span></div>',1],
 ['ARIA valid','badOwned','<div role="list"><div role="listitem"><span role="link">More</span></div></div>',0],
 ['Table short','unassignedHeaders','<table><tr><th>A</th><th>B</th></tr><tr><td>1</td></tr></table>',1],
 ['Table full','unassignedHeaders','<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>',0],
 ['Name missing','fields','<label>Search</label><input>',1],
 ['Name referenced','fields','<input aria-labelledby="b"><input id="b" type="button" value="Search">',0],
 ['Alpha','contrastTotal','<p style="color:rgba(0,0,0,.5)">Text</p>',1],
 ['Opacity','contrastTotal','<p style="color:black;opacity:.3">Text</p>',1],
 ['Busy list','badOwned','<div role="list" aria-busy="true"><span role="link">More</span></div>',0],
 ['Hidden child','badOwned','<div role="list"><span role="link" hidden>More</span><div role="listitem">Item</div></div>',0],
 ['Column span','unassignedHeaders','<table><tr><th>A</th><th>B</th></tr><tr><td colspan="2">Both</td></tr></table>',0],
 ['Native label','fields','<label>Search<input></label>',0],
 ['Opaque','contrastTotal','<p style="color:black">Text</p>',0]
];
async function run(){
 const results = document.querySelector('#results');
 for (const [label,key,markup,want] of cases){
   const frame = document.createElement('iframe');
   try {
     await new Promise(resolve => {
       frame.onload = resolve;
       frame.srcdoc = '<!doctype html><html lang="en"><title>Sample</title><body style="background:white">' + markup;
       document.body.append(frame);
     });
     const script = frame.contentDocument.createElement('script');
     if (typeof window.auditSource === 'string') {
       script.textContent = window.auditSource;
       frame.contentDocument.body.append(script);
     } else {
       script.src = '/audit.js';
       await new Promise((ok,fail) => {
         script.onload = ok; script.onerror = fail; frame.contentDocument.body.append(script);
       });
     }
     const data = await frame.contentWindow.audit(10);
     const value = Array.isArray(data[key]) ? data[key].length : data[key];
     results.textContent += (value === want ? 'PASS ' : 'FAIL ') + label + ' ' + value + '/' + want + '\n';
   } catch(e) {results.textContent += 'ERROR ' + label + ' ' + String(e) + '\n'}
   finally {frame.remove()}
 }
}
run();
"""
KEYBOARD = KEYBOARD.replace('__STOP__', dom._JS_STOP)
CHECKS = KEYBOARD + CROP + CASES

ROUTES = {'/': PAGE, '/checks.js': CHECKS, '/audit.js': 'window.audit = (' + dom._JS + ');'}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        origin = f'http://127.0.0.1:{self.server.server_port}'
        if (self.path != '/compare' or self.headers.get('Origin') != origin
                or self.headers.get('Content-Type') != 'application/json'):
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 0 < size < 80000:
                raise ValueError
            pair = json.loads(self.rfile.read(size))
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError
            clips = [(240, 40, base64.b64decode(item, validate=True)) for item in pair]
            if any(len(rgb) != 240 * 40 * 3 for _, _, rgb in clips):
                raise ValueError
        except (ValueError, TypeError, RecursionError):
            return self.send_error(400)
        result = dom._sample_clips(*clips, dom.parse_color('rgba(0,0,0,.5)'))
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path not in ROUTES:
            return self.send_error(404)
        data = ROUTES[self.path].encode()
        self.send_response(200)
        self.send_header('Content-Type', ('text/html' if self.path == '/' else 'text/javascript') + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def standalone():
    """Run fixed DOM and keyboard probes without HTTP or a browser driver."""
    checks = KEYBOARD + 'window.auditSource = ' + json.dumps(ROUTES['/audit.js']) + ';' + CASES
    page = PAGE[:PAGE.index('<label>Visible crop')]
    return page + '<script>' + checks.replace('</script', r'<\/script') + '</script></html>'


if __name__ == '__main__':
    if sys.argv[1:] == ['--standalone']:
        print(standalone())
        raise SystemExit(0)
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        print(f'http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
