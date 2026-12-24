#!/usr/bin/env python3
"""M-09 de la auditoría 24-dic: DOCX no marca como genérico un enlace
descriptivo solo porque su texto aparezca dentro de la URL.

`contact` enlazando a https://example.com/contact es un enlace CORRECTO
(y antes: marcado como genérico por una subcadena case-sensitive; lo
mismo con `inicio` → /inicio). Lo que sí es genérico: el texto ES la URL
cruda y las frases vacías.
"""
import io
import os
import re
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a11y_toolkit.a11ydocx import docx_screen  # noqa: E402

failures = []


def check(name, ok, detail=''):
    print(('  ✓ ' if ok else '  ✗ ') + name + ((' — %s' % detail) if detail and not ok else ''))
    if not ok:
        failures.append(name)


_W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
_R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'


def hyperlink(rid, text):
    return ('<w:p><w:hyperlink r:id="%s"><w:r><w:t xml:space="preserve">%s</w:t></w:r>'
            '</w:hyperlink></w:p>' % (rid, text))


# A y E: descriptivos-cortos cuyo texto vive en la URL → NO genéricos.
# B: la URL cruda como texto → genérico. C/C2: frase vacía REPETIDA →
# genérico (la primera aparición se dedica a dedupe, semántica del motor).
# D: descriptivo-largo → NO genérico.
DOC = ('<w:document xmlns:w="%s" xmlns:r="%s"><w:body>' % (_W, _R)
       + hyperlink('rIdA', 'contact')
       + hyperlink('rIdE', 'inicio')
       + hyperlink('rIdB', 'https://example.com/contact')
       + hyperlink('rIdC', 'click here')
       + hyperlink('rIdF', 'click here')
       + hyperlink('rIdD', 'Contact us for pricing details')
       + '</w:body></w:document>')

_LINKS = (
    ('rIdA', 'https://example.com/contact'),
    ('rIdE', 'https://example.com/inicio'),
    ('rIdB', 'https://example.com/contact'),
    ('rIdC', 'https://example.com/pricing'),
    ('rIdF', 'https://example.com/pricing'),
    ('rIdD', 'https://example.com/pricing'),
)
RELS = ('<Relationships xmlns="%s">' % _PKG
        + ''.join('<Relationship Id="%s" Type="%s/hyperlink" Target="%s" TargetMode="External"/>' % (r, _R, t)
                  for r, t in _LINKS)
        + '</Relationships>')


def build_docx():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml',
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr('word/document.xml', DOC)
        z.writestr('word/_rels/document.xml.rels', RELS)
        z.writestr('word/styles.xml', '<w:styles xmlns:w="%s"/>' % _W)
    return buf.getvalue()


with tempfile.TemporaryDirectory(prefix='a11y-docx-') as work:
    p = os.path.join(work, 'links.docx')
    with open(p, 'wb') as f:
        f.write(build_docx())
    rep = docx_screen(p, lang='en')
    generic = [h for h in rep.get('findings', []) if h.get('signal') == 'docx_generic_link']

    n = 0
    if generic:
        m = re.search(r'(\d+) links?', generic[0].get('issue', ''))
        if m:
            n = int(m.group(1))
    # con la subcadena actual: A, E, B y las dos C = 5 genéricos. Tras el
    # arreglo, solo B (URL cruda) y la repetición de C: 2.
    check('exactamente 2 genéricos (URL cruda + click here repetido)', n == 2,
          'issue=%r' % (generic[0].get('issue') if generic else '(sin hallazgo)'))

print('\nOK test_docx_links' if not failures else '')
if failures:
    print('FALLOS:', failures)
    sys.exit(1)
