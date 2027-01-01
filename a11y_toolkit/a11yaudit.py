#!/usr/bin/env python3
"""Express WCAG 2.2 audit over HTML (heuristics, zero dependencies).

a11y_audit_url / audit_html check automatic signals mapped to concrete WCAG
2.2 criteria. Every finding carries concrete remediation.

Criteria covered (static): 1.1.1, 1.2.2, 1.3.1, 1.4.4, 2.1.1, 2.2.1, 2.4.1,
2.4.2, 2.4.3, 3.1.1, 3.2.5, 3.3.2, 4.1.2 (+ 1.3.5, 1.4.2, 2.4.4 and ARIA
value validation since v3.1+).

Automation covers ~one third of WCAG: manual review remains irreplaceable.
This tool is a filter, not a verdict.

CLI:
  a11yaudit.py --url https://example.com [--lang es]
  a11yaudit.py --file page.html
"""

import argparse
import json
import math
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from urllib.parse import unquote, urlsplit
from html.parser import HTMLParser
from . import __version__ as _ENGINE_VERSION
from . import a11yi18n

MAX_HTML = 3_000_000

# alt_quality (1.1.1): alt que "existe" pero no comunica. La mina de
# patentes lo confirma (el plugin alt-text de GitHub): filenames, palabras
# genéricas y marcadores PASAN el chequeo de presencia y aun así fallan.
_ALT_EXT_RX = re.compile(r'\.(jpe?g|png|gif|webp|svg|avif|bmp)$', re.I)
_ALT_DUMP_RX = re.compile(
    r'^(dsc[f]?[-_ ]?\d+|img[-_ ]?\d+|imagen\d*|foto\d*|screenshot[\w-]*)$', re.I)
_ALT_GENERIC = {
    'image', 'imagen', 'photo', 'foto', 'picture', 'pic', 'img',
    'grafico', 'gráfico', 'grafica', 'gráfica', 'graphic', 'chart',
    'icon', 'icono', 'logo', 'logotipo', 'spacer', 'banner', 'avatar',
    'drawing', 'dibujo', 'figure', 'figura', 'media', 'button', 'botón',
    'boton', 'link', 'enlace', 'svg', 'png', 'jpg', 'jpeg',
    # artefactos de plantilla JS: «pasan» el chequeo de presencia de alt y
    # no describen nada en ningún idioma
    'null', 'undefined', 'none', 'n/a', 'nan', 'nil', 'string',
}

# icon_font_name (4.1.2): glifos del Área de Uso Privado Unicode
# (U+E000–U+F8FF y los planos 15/16). Las icon fonts mapean ahí sus
# pictogramas: un «nombre» de glifos privados no significa nada para
# ningún lector (anuncia el glifo, o nada). También vale para alt.
_PUA_RX = re.compile(
    r'^[\ue000-\uf8ff\U000F0000-\U000FFFFD\U00100000-\U0010FFFD]+$')

# Campos de formulario que necesitan etiqueta visible o nombre accesible
# 3.3.7 entrada redundante: el ÚLTIMO token del autocomplete identifica el
# dato (el prefijo section-Shipping diferencia propósitos, no repeticiones)
_REDUNDANT_TOKENS = frozenset((
    'email', 'name', 'given-name', 'additional-name', 'family-name',
    'username', 'nickname', 'organization', 'street-address', 'address-line1',
    'address-line2', 'postal-code', 'country', 'country-name', 'tel',
    'tel-national', 'cc-name', 'cc-number', 'bday', 'sex', 'language'))

_FIELDS = {'text', 'email', 'tel', 'url', 'search', 'password', 'number',
           'date', 'time', 'datetime-local', 'month', 'week', 'checkbox',
           'radio', 'file', 'range', 'color'}
_CONTROLS = ('a', 'button', 'summary')

# elementos vacíos: sin endtag en HTML — no empujan pila de visibilidad ni profundidad
_VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
         'meta', 'param', 'source', 'track', 'wbr'}

# object_no_name (1.1.1, regla ACT 8fc3b6): un <object> que incrusta un
# recurso de imagen, audio o vídeo necesita nombre accesible. En estático el
# MIME del recurso no se conoce: se decide por el atributo type y, si no lo
# hay, por la extensión del data (o el mediatipo de una URI data:). Sin type
# y sin extensión reconocida NO se acusa (puede ser un HTML incrustado).
_OBJECT_MEDIA_PREFIX = ('image/', 'audio/', 'video/')
_OBJECT_IMAGE_EXT = frozenset((
    'png', 'jpg', 'jpeg', 'jpe', 'jfif', 'gif', 'svg', 'webp', 'bmp', 'ico',
    'tif', 'tiff', 'avif', 'apng', 'heic', 'heif',
))
_OBJECT_MEDIA_EXT = _OBJECT_IMAGE_EXT | frozenset((
    'mp3', 'wav', 'ogg', 'oga', 'opus', 'm4a', 'aac', 'flac', 'weba',
    'mp4', 'm4v', 'webm', 'ogv', 'mov',
))


def _object_renders_nontext(a, *, images_only=False):
    """¿El <object> incrusta contenido NO textual (imagen/audio/vídeo)?"""
    data = (a.get('data') or '').strip()
    if not data:
        return False   # sin recurso no hay nada incrustado: se ve la reserva
    prefix = 'image/' if images_only else _OBJECT_MEDIA_PREFIX
    extensions = _OBJECT_IMAGE_EXT if images_only else _OBJECT_MEDIA_EXT
    mime = (a.get('type') or '').split(';', 1)[0].strip().lower()
    if mime:
        return mime.startswith(prefix)
    if data[:5].lower() == 'data:':
        return data[5:].split(',', 1)[0].split(';', 1)[0].strip().lower() \
            .startswith(prefix)
    # sin urlsplit: un data hostil («http://[») levanta ValueError
    path = data.split('#', 1)[0].split('?', 1)[0].replace('\\', '/').rsplit('/', 1)[-1]
    return '.' in path and path.rsplit('.', 1)[1].lower() in extensions

# ── kernel de anotación por elemento (a11yannotate) ────────────────────────
# Fuente única de la identidad de elemento: la comparten el auditor (que
# graba rutas mientras parsea) y el localizador de a11yannotate (que vuelve a
# parsear el MISMO html para inyectar marcas). Mismo algoritmo, mismo orden.
VOID_TAGS = _VOID


def path_segment(tag, nth):
    """Segmento de ruta CSS determinista (nth SIEMPRE: los id duplicados no
    pueden romper la identidad)."""
    return f'{tag}:nth-of-type({nth})'


_CSS_IDENT = re.compile(r'^[A-Za-z][A-Za-z0-9_-]*$')


def _css_string(value):
    """Valor entre comillas CSS (selector válido para cualquier atributo)."""
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\a ') + '"'


def _stable_anchor(attrs):
    """Selector ESTABLE de un elemento cuando lo tiene — id, data-testid o un
    nombre ARIA (aria-label / aria-labelledby) —; None si solo cabe
    identificarlo por posición. No sustituye a `paths` (la ruta determinista
    tag:nth-of-type que comparten annotate/locate): la acompaña para quien
    necesite una identidad que sobreviva a insertar un hermano delante, como
    el presupuesto (revisión 2026-11-25). Degradación honesta: sin atributo
    estable no se inventa nada."""
    value = (attrs.get('id') or '').strip()
    if value:
        return '#' + value if _CSS_IDENT.match(value) else '[id=' + _css_string(value) + ']'
    value = (attrs.get('data-testid') or '').strip()
    if value:
        return '[data-testid=' + _css_string(value) + ']'
    for name in ('aria-label', 'aria-labelledby'):
        value = (attrs.get(name) or '').strip()
        if value:
            return '[' + name + '=' + _css_string(value) + ']'
    return None


class _ElementPaths:
    """Store one segment and parent index per distinct route."""

    def __init__(self, implicit_tbody=True):
        self.stack = []
        self._root_siblings = {}
        self._implicit_tbody = implicit_tbody
        self._nodes = [None]
        self._node_ids = {}

    def _child(self, tag):
        if self.stack:
            _, parent, siblings = self.stack[-1]
        else:
            parent, siblings = 0, self._root_siblings
        nth = siblings[tag] = siblings.get(tag, 0) + 1
        key = (parent, path_segment(tag, nth))
        index = self._node_ids.get(key)
        if index is None:
            index = self._node_ids[key] = len(self._nodes)
            self._nodes.append(key)
        return index

    def start(self, tag):
        # Browsers insert a tbody for a row directly inside a table.
        if self._implicit_tbody and tag == 'tr' and self.stack and self.stack[-1][0] == 'table':
            self.stack.append(('tbody', self._child('tbody'), {}))
        index = self._child(tag)
        if tag not in VOID_TAGS:
            self.stack.append((tag, index, {}))
        return index

    def end(self, tag):
        if tag in VOID_TAGS:
            return
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def format(self, index):
        segments = []
        while index:
            index, segment = self._nodes[index]
            segments.append(segment)
        return '>'.join(reversed(segments))

    def lookup(self, path):
        index = 0
        for segment in path.split('>'):
            index = self._node_ids.get((index, segment))
            if index is None:
                break
        return index


class _SimpleColumns:
    """Track only flat, fully closed rows. Retain at most the first row."""
    ambiguous = frozenset('headers rowspan colspan aria-rowspan aria-colspan aria-owns '
                          'aria-rowindex aria-colindex aria-rowcount aria-colcount aria-busy'.split())

    def __init__(self, owner, native):
        self.owner = owner
        self.native = native
        self.valid = not self.ambiguous.intersection(owner)
        self.group = self.row = self.cell = None
        self.headers = []
        self.rows = self.width = self.widest = 0

    def start(self, tag, attrs, parent, hidden):
        if hidden or self.ambiguous.intersection(attrs):
            self.valid = False
            return
        role = (attrs.get('role') or '').strip().lower()
        if self.native:
            kind = tag if 'role' not in attrs else None
        else:
            kind = {'rowgroup': 'tbody', 'row': 'tr', 'columnheader': 'th',
                    'gridcell' if self.owner['role'].strip().lower() == 'grid' else 'cell': 'td'}.get(role)
        if parent is self.owner and kind in ('thead', 'tbody', 'tfoot'):
            self.group = attrs
        elif parent is (self.group if self.group is not None else self.owner) and kind == 'tr':
            self.row = attrs
            self.width = 0
        elif parent is self.row and kind == ('td' if self.rows else 'th'):
            if (attrs.get('scope') or 'col').strip().lower() != 'col':
                self.valid = False
            self.cell = attrs
            self.width += 1
        else:
            self.valid = False

    def close(self, attrs, buf):
        if attrs is self.cell:
            if not self.rows:
                self.headers.append(attrs if any(s.strip() for s in buf) else None)
            self.cell = None
        elif attrs is self.row:
            if not self.width:
                self.valid = False
            if self.rows:
                self.widest = max(self.widest, self.width)
            self.rows += 1
            self.row = None
        elif attrs is self.group:
            self.group = None


class _Table:
    def __init__(self, attrs, counted, hidden=False):
        self.attrs = attrs
        self.counted = counted
        # ACT a25f45: los headers= solo se juzgan si la tabla es visible, está
        # en el árbol de accesibilidad y su rol semántico (el primer rol válido
        # del atributo, o table si no hay) es table, grid o treegrid
        self.headers_apply = bool(counted and not hidden) and next(
            (_role for _role in (attrs.get('role') or '').lower().split()
             if _role in _ROLES_ARIA), 'table') in ('table', 'grid', 'treegrid')
        border = (attrs.get('border') or '0').strip()
        bordered = counted and border.isdecimal() and any(int(digit) for digit in border)
        self.suspect_layout = not bordered and bool(
            {'cellpadding', 'cellspacing', 'width', 'border'} & attrs.keys())
        self.data = bordered or 'summary' in attrs
        self.has_th = False
        self.header_ids = set()
        self.visible_header_ids = set()
        self.references = []
        self.has_scope = False
        self.header_rows = 0
        self.multilevel = False
        self.row_number = 0
        self.row_headers = 0
        self.row_has_data = False
        self.row_span_end = 0
        self.active_row_span_end = 0
        # 5effbb: celdas vivas (fila, columna con span) para asociar cabeceras
        # DENTRO de esta tabla al cerrarla. Se retienen los attrs para que
        # id() siga siendo válido: nunca se pide prestada la cabecera de otra
        # tabla (revisión externa del 28-dic: el último th global cruzaba
        # columnas y tablas).
        self.context_cells = []
        self.context_column = 0

    def record_cell(self, tag, attrs, hidden):
        raw = (attrs.get('colspan') or '1').strip()
        span = int(raw) if re.fullmatch('[0-9]{1,4}', raw) else 1
        span = max(1, min(1000, span))
        self.context_cells.append((self.row_number, self.context_column, span,
                                   tag, attrs, hidden))
        self.context_column += span

    def bind_headers(self, targets, buffers):
        """Al cerrar la tabla: id(attrs-de-celda) → texto de sus cabeceras
        asociadas (headers= explícito, o columna+fila cuando la tabla es
        sencilla). Sin span de fila: si el modelo no es plano, no se inventa."""
        if not self.headers_apply:
            return
        named, duplicates = {}, set()
        for _, _, _, tag, attrs, hidden in self.context_cells:
            key = attrs.get('id')
            if key and tag == 'th' and not hidden:
                if key in named:
                    duplicates.add(key)
                named[key] = buffers.get(id(attrs), '')
        columns = {}
        row = None
        row_text = ''
        simple = True
        for number, col, span, tag, attrs, hidden in self.context_cells:
            if row != number:
                row, row_text = number, ''
            if (attrs.get('rowspan') or '1').strip() != '1':
                simple = False
            if hidden:
                continue
            if tag == 'th':
                scope = (attrs.get('scope') or '').strip().lower()
                text = buffers.get(id(attrs), '')
                if scope == 'row':
                    row_text = text
                elif scope == 'col' or (not scope and number == 1):
                    for j in range(col, min(col + span, 4096)):
                        columns[j] = text
                continue
            if 'headers' in attrs:
                keys = dict.fromkeys((attrs.get('headers') or '').split())
                parts = [named.get(k, '') for k in keys if k not in duplicates]
            elif simple:
                parts = [row_text, *(columns.get(j, '')
                                     for j in range(col, min(col + span, 4096)))]
            else:
                parts = []
            text = ' '.join(dict.fromkeys(filter(None, parts)))[:200]
            if text:
                targets[id(attrs)] = (attrs, text)

    def finish_row(self):
        if self.row_has_data:
            # Las cabeceras de borde sencillas tienen como máximo un nivel
            # arriba y uno a la izquierda, aunque haya TH en muchas filas.
            self.multilevel |= (self.header_rows > 1 or self.row_headers > 1
                                or (self.row_headers > 0
                                    and self.row_number < self.active_row_span_end))
            self.active_row_span_end = max(self.active_row_span_end, self.row_span_end)
            self.header_rows = 0
        elif self.row_headers:
            self.header_rows += 1
        self.row_headers = 0
        self.row_has_data = False
        self.row_span_end = 0

    def add_visible_cell(self, header, attrs):
        if not header:
            self.row_has_data = True
        elif not self.row_has_data:
            self.row_headers += 1
            span = re.match(r'[0-9]{1,5}(?![0-9])', (attrs.get('rowspan') or '').lstrip())
            if span:
                # HTML: rowspan=0 abarca el resto del grupo de filas.
                length = int(span.group())
                self.row_span_end = max(self.row_span_end,
                                        self.row_number + length if length else float('inf'))
        if header and (attrs.get('scope') or '').strip().lower() in ('row', 'col', 'rowgroup', 'colgroup'):
            self.has_scope = True


# roles que convierten cualquier elemento en campo etiquetable (e086e5).
# OJO: 'search' NO está — es un LANDMARK (WAI-ARIA 1.2), no un widget: un
# <form role="search"> sin aria-label es un landmark sin etiqueta, no un
# campo sin label (el patrón del tutorial W3C no puede dar HIGH 3.3.2)
_ROLE_FIELDS = {'textbox', 'searchbox', 'spinbutton', 'combobox', 'listbox',
                'checkbox', 'radio', 'switch'}

# Subetiquetas BCP-47 REGISTRADAS (validación contra el registro IANA
# language-subtag-registry, File-Date 2026-11-18 — la fuente canónica de
# BCP-47): los 8275 subtags de idioma de 2 y 3 letras (190 + 8085), los 258 de
# idioma extendido con su prefijo, los 224 de escritura (ISO 15924, 4 letras:
# nunca son región), las 301 regiones (ISO 3166-1 alfa-2 y ONU M49, como
# es-419), las 141 variantes y las 26 etiquetas «grandfathered». Deprecados
# incluidos (in/iw/ji/jw/mo/sh siguen vivos en páginas reales): BCP-47 los
# sigue dando por válidos. Quedan fuera, a propósito, los rangos reservados a
# uso privado (idiomas qaa–qtz, escrituras Qaaa–Qzzz, regiones AA, QM–QZ,
# XA–XZ, ZZ).
# La lista corta de la era v3 (77 códigos) rechazaba válidos como gd/eo/yi —
# FP de la revisión externa de 2026-11; la de 5.35 rechazaba ast/fil, tomaba
# una escritura (zh-Hans) por región y había perdido 32 regiones (jp, pt, sk…).
_LANG_CODES = set('''aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn
    bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff
    fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii
    ik in io is it iu iw ja ji jv jw ka kg ki kj kk kl km kn ko kr ks ku kv kw
    ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mo mr ms mt my na nb nd ne
    ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc
    sd se sg sh si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn
    to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu aaa aab aac
    aad aae aaf aag aah aai aak aal aam aan aao aap aaq aas aat aau aav aaw aax
    aaz aba abb abc abd abe abf abg abh abi abj abl abm abn abo abp abq abr abs
    abt abu abv abw abx aby abz aca acb acd ace acf ach aci ack acl acm acn acp
    acq acr acs act acu acv acw acx acy acz ada adb add ade adf adg adh adi adj
    adl adn ado adp adq adr ads adt adu adw adx ady adz aea aeb aec aed aee aek
    ael aem aen aeq aer aes aeu aew aey aez afa afb afd afe afg afh afi afk afn
    afo afp afs aft afu afz aga agb agc agd age agf agg agh agi agj agk agl agm
    agn ago agp agq agr ags agt agu agv agw agx agy agz aha ahb ahg ahh ahi ahk
    ahl ahm ahn aho ahp ahr ahs aht aia aib aic aid aie aif aig aih aii aij aik
    ail aim ain aio aip aiq air ais ait aiw aix aiy aja ajg aji ajn ajp ajs ajt
    aju ajw ajz akb akc akd ake akf akg akh aki akj akk akl akm ako akp akq akr
    aks akt aku akv akw akx aky akz ala alc ald ale alf alg alh ali alj alk all
    alm aln alo alp alq alr als alt alu alv alw alx aly alz ama amb amc ame amf
    amg ami amj amk aml amm amn amo amp amq amr ams amt amu amv amw amx amy amz
    ana anb anc and ane anf ang anh ani anj ank anl anm ann ano anp anq anr ans
    ant anu anv anw anx any anz aoa aob aoc aod aoe aof aog aoh aoi aoj aok aol
    aom aon aor aos aot aou aox aoz apa apb apc apd ape apf apg aph api apj apk
    apl apm apn apo app apq apr aps apt apu apv apw apx apy apz aqa aqc aqd aqg
    aqk aql aqm aqn aqp aqr aqt aqz arb arc ard are arh ari arj ark arl arn aro
    arp arq arr ars art aru arv arw arx ary arz asa asb asc asd ase asf asg ash
    asi asj ask asl asn aso asp asq asr ass ast asu asv asw asx asy asz ata atb
    atc atd ate atg ath ati atj atk atl atm atn ato atp atq atr ats att atu atv
    atw atx aty atz aua aub auc aud aue auf aug auh aui auj auk aul aum aun auo
    aup auq aur aus aut auu auw aux auy auz avb avd avi avk avl avm avn avo avs
    avt avu avv awa awb awc awd awe awg awh awi awk awm awn awo awr aws awt awu
    awv aww awx awy axb axe axg axk axl axm axx aya ayb ayc ayd aye ayg ayh ayi
    ayk ayl ayn ayo ayp ayq ayr ays ayt ayu ayx ayy ayz aza azb azc azd azg azj
    azm azn azo azt azz baa bab bac bad bae baf bag bah bai baj bal ban bao bap
    bar bas bat bau bav baw bax bay baz bba bbb bbc bbd bbe bbf bbg bbh bbi bbj
    bbk bbl bbm bbn bbo bbp bbq bbr bbs bbt bbu bbv bbw bbx bby bbz bca bcb bcc
    bcd bce bcf bcg bch bci bcj bck bcl bcm bcn bco bcp bcq bcr bcs bct bcu bcv
    bcw bcy bcz bda bdb bdc bdd bde bdf bdg bdh bdi bdj bdk bdl bdm bdn bdo bdp
    bdq bdr bds bdt bdu bdv bdw bdx bdy bdz bea beb bec bed bee bef beg beh bei
    bej bek bem beo bep beq ber bes bet beu bev bew bex bey bez bfa bfb bfc bfd
    bfe bff bfg bfh bfi bfj bfk bfl bfm bfn bfo bfp bfq bfr bfs bft bfu bfw bfx
    bfy bfz bga bgb bgc bgd bge bgf bgg bgi bgj bgk bgl bgm bgn bgo bgp bgq bgr
    bgs bgt bgu bgv bgw bgx bgy bgz bha bhb bhc bhd bhe bhf bhg bhh bhi bhj bhk
    bhl bhm bhn bho bhp bhq bhr bhs bht bhu bhv bhw bhx bhy bhz bia bib bic bid
    bie bif big bih bij bik bil bim bin bio bip biq bir bit biu biv biw bix biy
    biz bja bjb bjc bjd bje bjf bjg bjh bji bjj bjk bjl bjm bjn bjo bjp bjq bjr
    bjs bjt bju bjv bjw bjx bjy bjz bka bkb bkc bkd bkf bkg bkh bki bkj bkk bkl
    bkm bkn bko bkp bkq bkr bks bkt bku bkv bkw bkx bky bkz bla blb blc bld ble
    blf blg blh bli blj blk bll blm bln blo blp blq blr bls blt blv blw blx bly
    blz bma bmb bmc bmd bme bmf bmg bmh bmi bmj bmk bml bmm bmn bmo bmp bmq bmr
    bms bmt bmu bmv bmw bmx bmy bmz bna bnb bnc bnd bne bnf bng bni bnj bnk bnl
    bnm bnn bno bnp bnq bnr bns bnt bnu bnv bnw bnx bny bnz boa bob boe bof bog
    boh boi boj bok bol bom bon boo bop boq bor bot bou bov bow box boy boz bpa
    bpb bpc bpd bpe bpg bph bpi bpj bpk bpl bpm bpn bpo bpp bpq bpr bps bpt bpu
    bpv bpw bpx bpy bpz bqa bqb bqc bqd bqf bqg bqh bqi bqj bqk bql bqm bqn bqo
    bqp bqq bqr bqs bqt bqu bqv bqw bqx bqy bqz bra brb brc brd brf brg brh bri
    brj brk brl brm brn bro brp brq brr brs brt bru brv brw brx bry brz bsa bsb
    bsc bse bsf bsg bsh bsi bsj bsk bsl bsm bsn bso bsp bsq bsr bss bst bsu bsv
    bsw bsx bsy bta btb btc btd bte btf btg bth bti btj btk btl btm btn bto btp
    btq btr bts btt btu btv btw btx bty btz bua bub buc bud bue buf bug buh bui
    buj buk bum bun buo bup buq bus but buu buv buw bux buy buz bva bvb bvc bvd
    bve bvf bvg bvh bvi bvj bvk bvl bvm bvn bvo bvp bvq bvr bvt bvu bvv bvw bvx
    bvy bvz bwa bwb bwc bwd bwe bwf bwg bwh bwi bwj bwk bwl bwm bwn bwo bwp bwq
    bwr bws bwt bwu bww bwx bwy bwz bxa bxb bxc bxd bxe bxf bxg bxh bxi bxj bxk
    bxl bxm bxn bxo bxp bxq bxr bxs bxu bxv bxw bxx bxz bya byb byc byd bye byf
    byg byh byi byj byk byl bym byn byo byp byq byr bys byt byv byw byx byy byz
    bza bzb bzc bzd bze bzf bzg bzh bzi bzj bzk bzl bzm bzn bzo bzp bzq bzr bzs
    bzt bzu bzv bzw bzx bzy bzz caa cab cac cad cae caf cag cah cai caj cak cal
    cam can cao cap caq car cas cau cav caw cax cay caz cba cbb cbc cbd cbe cbg
    cbh cbi cbj cbk cbl cbn cbo cbq cbr cbs cbt cbu cbv cbw cby cca ccc ccd cce
    ccg cch ccj ccl ccm ccn cco ccp ccq ccr ccs cda cdc cdd cde cdf cdg cdh cdi
    cdj cdm cdn cdo cdr cds cdy cdz cea ceb ceg cek cel cen cet cey cfa cfd cfg
    cfm cga cgc cgg cgk chb chc chd chf chg chh chj chk chl chm chn cho chp chq
    chr cht chw chx chy chz cia cib cic cid cie cih cik cim cin cip cir ciw ciy
    cja cje cjh cji cjk cjm cjn cjo cjp cjr cjs cjv cjy cka ckb ckh ckl ckm ckn
    cko ckq ckr cks ckt cku ckv ckx cky ckz cla clc cld cle clh cli clj clk cll
    clm clo cls clt clu clw cly cma cmc cme cmg cmi cmk cml cmm cmn cmo cmr cms
    cmt cna cnb cnc cng cnh cni cnk cnl cno cnp cnq cnr cns cnt cnu cnw cnx coa
    cob coc cod coe cof cog coh coj cok col com con coo cop coq cot cou cov cow
    cox coy coz cpa cpb cpc cpe cpf cpg cpi cpn cpo cpp cps cpu cpx cpy cqd cqu
    cra crb crc crd crf crg crh cri crj crk crl crm crn cro crp crq crr crs crt
    crv crw crx cry crz csa csb csc csd cse csf csg csh csi csj csk csl csm csn
    cso csp csq csr css cst csu csv csw csx csy csz cta ctc ctd cte ctg cth ctl
    ctm ctn cto ctp cts ctt ctu cty ctz cua cub cuc cug cuh cui cuj cuk cul cum
    cuo cup cuq cur cus cut cuu cuv cuw cux cuy cvg cvn cwa cwb cwd cwe cwg cwt
    cxh cya cyb cyo czh czk czn czo czt daa dac dad dae daf dag dah dai daj dak
    dal dam dao dap daq dar das dau dav daw dax day daz dba dbb dbd dbe dbf dbg
    dbi dbj dbl dbm dbn dbo dbp dbq dbr dbt dbu dbv dbw dby dcc dcr dda ddd dde
    ddg ddi ddj ddn ddo ddr dds ddw dec ded dee def deg deh dei dek del dem den
    dep deq der des dev dez dga dgb dgc dgd dge dgg dgh dgi dgk dgl dgn dgo dgr
    dgs dgt dgu dgw dgx dgz dha dhd dhg dhi dhl dhm dhn dho dhr dhs dhu dhv dhw
    dhx dia dib dic did dif dig dih dii dij dik dil dim din dio dip diq dir dis
    dit diu diw dix diy diz dja djb djc djd dje djf dji djj djk djl djm djn djo
    djr dju djw dka dkg dkk dkl dkr dks dkx dlg dlk dlm dln dma dmb dmc dmd dme
    dmf dmg dmk dml dmm dmn dmo dmr dms dmu dmv dmw dmx dmy dna dnd dne dng dni
    dnj dnk dnn dno dnr dnt dnu dnv dnw dny doa dob doc doe dof doh doi dok dol
    don doo dop doq dor dos dot dov dow dox doy doz dpp dra drb drc drd dre drg
    drh dri drl drn dro drq drr drs drt dru drw dry dsb dse dsh dsi dsk dsl dsn
    dso dsq dsz dta dtb dtd dth dti dtk dtm dtn dto dtp dtr dts dtt dtu dty dua
    dub duc dud due duf dug duh dui duj duk dul dum dun duo dup duq dur dus duu
    duv duw dux duy duz dva dwa dwk dwl dwr dws dwu dww dwy dwz dya dyb dyd dyg
    dyi dyl dym dyn dyo dyr dyu dyy dza dzd dze dzg dzl dzn eaa ebc ebg ebk ebo
    ebr ebu ecr ecs ecy eee efa efe efi ega egl egm ego egx egy ehs ehu eip eit
    eiv eja eka ekc eke ekg eki ekk ekl ekm eko ekp ekr eky ele elh eli elk elm
    elo elp elu elx ema emb eme emg emi emk emm emn emo emp emq ems emu emw emx
    emy emz ena enb enc end enf enh enl enm enn eno enq enr enu env enw enx eot
    epi era erg erh eri erk ero err ers ert erw ese esg esh esi esk esl esm esn
    eso esq ess esu esx esy etb etc eth etn eto etr ets ett etu etx etz eud euq
    eve evh evn ewo ext eya eyo eza eze faa fab fad faf fag fah fai faj fak fal
    fam fan fap far fat fau fax fay faz fbl fcs fer ffi ffm fgr fia fie fif fil
    fip fir fit fiu fiw fkk fkv fla flh fli fll fln flr fly fmp fmu fnb fng fni
    fod foi fom fon for fos fox fpe fqs frc frd frk frm fro frp frq frr frs frt
    fse fsl fss fub fuc fud fue fuf fuh fui fuj fum fun fuq fur fut fuu fuv fuy
    fvr fwa fwe gaa gab gac gad gae gaf gag gah gai gaj gak gal gam gan gao gap
    gaq gar gas gat gau gav gaw gax gay gaz gba gbb gbc gbd gbe gbf gbg gbh gbi
    gbj gbk gbl gbm gbn gbo gbp gbq gbr gbs gbu gbv gbw gbx gby gbz gcc gcd gce
    gcf gcl gcn gcr gct gda gdb gdc gdd gde gdf gdg gdh gdi gdj gdk gdl gdm gdn
    gdo gdq gdr gds gdt gdu gdx gea geb gec ged gef geg geh gei gej gek gel gem
    geq ges gev gew gex gey gez gfk gft gfx gga ggb ggd gge ggg ggk ggl ggn ggo
    ggr ggt ggu ggw gha ghc ghe ghh ghk ghl ghn gho ghr ghs ght gia gib gic gid
    gie gig gih gii gil gim gin gio gip giq gir gis git giu giw gix giy giz gji
    gjk gjm gjn gjr gju gka gkd gke gkn gko gkp gku glb glc gld glh gli glj glk
    gll glo glr glu glw gly gma gmb gmd gme gmg gmh gml gmm gmn gmq gmr gmu gmv
    gmw gmx gmy gmz gna gnb gnc gnd gne gng gnh gni gnj gnk gnl gnm gnn gno gnq
    gnr gnt gnu gnw gnz goa gob goc god goe gof gog goh goi goj gok gol gom gon
    goo gop goq gor gos got gou gov gow gox goy goz gpa gpe gpn gqa gqi gqn gqr
    gqu gra grb grc grd grg grh gri grj grk grm gro grq grr grs grt gru grv grw
    grx gry grz gse gsg gsl gsm gsn gso gsp gss gsw gta gti gtu gua gub guc gud
    gue guf gug guh gui guk gul gum gun guo gup guq gur gus gut guu guv guw gux
    guz gva gvc gve gvf gvj gvl gvm gvn gvo gvp gvr gvs gvy gwa gwb gwc gwd gwe
    gwf gwg gwi gwj gwm gwn gwr gwt gwu gww gwx gxx gya gyb gyd gye gyf gyg gyi
    gyl gym gyn gyo gyr gyy gyz gza gzi gzn haa hab hac had hae haf hag hah hai
    haj hak hal ham han hao hap haq har has hav haw hax hay haz hba hbb hbn hbo
    hbu hca hch hdn hds hdy hea hed heg heh hei hem hgm hgw hhi hhr hhy hia hib
    hid hif hig hih hii hij hik hil him hio hir hit hiw hix hji hka hke hkh hkk
    hkn hks hla hlb hld hle hlt hlu hma hmb hmc hmd hme hmf hmg hmh hmi hmj hmk
    hml hmm hmn hmp hmq hmr hms hmt hmu hmv hmw hmx hmy hmz hna hnd hne hng hnh
    hni hnj hnm hnn hno hns hnu hoa hob hoc hod hoe hoh hoi hoj hok hol hom hoo
    hop hor hos hot hov how hoy hoz hpo hps hra hrc hre hrk hrm hro hrp hrr hrt
    hru hrw hrx hrz hsb hsh hsl hsn hss hti hto hts htu htx hub huc hud hue huf
    hug huh hui huj huk hul hum huo hup huq hur hus hut huu huv huw hux huy huz
    hvc hve hvk hvn hvv hwa hwc hwo hya hyw hyx iai ian iap iar iba ibb ibd ibe
    ibg ibh ibi ibl ibm ibn ibr ibu iby ica ich icl icr ida idb idc idd ide idi
    idr ids idt idu ifa ifb ife iff ifk ifm ifu ify igb ige igg igl igm ign igo
    igs igw ihb ihi ihp ihw iin iir ijc ije ijj ijn ijo ijs ike ikh iki ikk ikl
    iko ikp ikr iks ikt ikv ikw ikx ikz ila ilb ilg ili ilk ill ilm ilo ilp ils
    ilu ilv ilw ima ime imi iml imn imo imr ims imt imy inb inc ine ing inh inj
    inl inm inn ino inp ins int inz ior iou iow ipi ipo iqu iqw ira ire irh iri
    irk irn iro irr iru irx iry isa isc isd ise isg ish isi isk ism isn iso isr
    ist isu isv itb itc itd ite iti itk itl itm ito itr its itt itv itw itx ity
    itz ium ivb ivv iwk iwm iwo iws ixc ixl iya iyo iyx izh izi izm izr izz jaa
    jab jac jad jae jaf jah jaj jak jal jam jan jao jaq jar jas jat jau jax jay
    jaz jbe jbi jbj jbk jbm jbn jbo jbr jbt jbu jbw jcs jct jda jdg jdt jeb jee
    jeg jeh jei jek jel jen jer jet jeu jgb jge jgk jgo jhi jhs jia jib jic jid
    jie jig jih jii jil jim jio jiq jit jiu jiv jiy jje jjr jka jkm jko jkp jkr
    jks jku jle jls jma jmb jmc jmd jmi jml jmn jmr jms jmw jmx jna jnd jng jni
    jnj jnl jns job jod jog jor jos jow jpa jpr jpx jqr jra jrb jrr jrt jru jsl
    jua jub juc jud juh jui juk jul jum jun juo jup jur jus jut juu juw juy jvd
    jvn jwi jya jye jyy kaa kab kac kad kae kaf kag kah kai kaj kak kam kao kap
    kaq kar kav kaw kax kay kba kbb kbc kbd kbe kbf kbg kbh kbi kbj kbk kbl kbm
    kbn kbo kbp kbq kbr kbs kbt kbu kbv kbw kbx kby kbz kca kcb kcc kcd kce kcf
    kcg kch kci kcj kck kcl kcm kcn kco kcp kcq kcr kcs kct kcu kcv kcw kcx kcy
    kcz kda kdc kdd kde kdf kdg kdh kdi kdj kdk kdl kdm kdn kdo kdp kdq kdr kdt
    kdu kdv kdw kdx kdy kdz kea keb kec ked kee kef keg keh kei kej kek kel kem
    ken keo kep keq ker kes ket keu kev kew kex key kez kfa kfb kfc kfd kfe kff
    kfg kfh kfi kfj kfk kfl kfm kfn kfo kfp kfq kfr kfs kft kfu kfv kfw kfx kfy
    kfz kga kgb kgc kgd kge kgf kgg kgh kgi kgj kgk kgl kgm kgn kgo kgp kgq kgr
    kgs kgt kgu kgv kgw kgx kgy kha khb khc khd khe khf khg khh khi khj khk khl
    khn kho khp khq khr khs kht khu khv khw khx khy khz kia kib kic kid kie kif
    kig kih kii kij kil kim kio kip kiq kis kit kiu kiv kiw kix kiy kiz kja kjb
    kjc kjd kje kjf kjg kjh kji kjj kjk kjl kjm kjn kjo kjp kjq kjr kjs kjt kju
    kjv kjx kjy kjz kka kkb kkc kkd kke kkf kkg kkh kki kkj kkk kkl kkm kkn kko
    kkp kkq kkr kks kkt kku kkv kkw kkx kky kkz kla klb klc kld kle klf klg klh
    kli klj klk kll klm kln klo klp klq klr kls klt klu klv klw klx kly klz kma
    kmb kmc kmd kme kmf kmg kmh kmi kmj kmk kml kmm kmn kmo kmp kmq kmr kms kmt
    kmu kmv kmw kmx kmy kmz kna knb knc knd kne knf kng kni knj knk knl knm knn
    kno knp knq knr kns knt knu knv knw knx kny knz koa koc kod koe kof kog koh
    koi koj kok kol koo kop koq kos kot kou kov kow kox koy koz kpa kpb kpc kpd
    kpe kpf kpg kph kpi kpj kpk kpl kpm kpn kpo kpp kpq kpr kps kpt kpu kpv kpw
    kpx kpy kpz kqa kqb kqc kqd kqe kqf kqg kqh kqi kqj kqk kql kqm kqn kqo kqp
    kqq kqr kqs kqt kqu kqv kqw kqx kqy kqz kra krb krc krd kre krf krh kri krj
    krk krl krm krn kro krp krr krs krt kru krv krw krx kry krz ksa ksb ksc ksd
    kse ksf ksg ksh ksi ksj ksk ksl ksm ksn kso ksp ksq ksr kss kst ksu ksv ksw
    ksx ksy ksz kta ktb ktc ktd kte ktf ktg kth kti ktj ktk ktl ktm ktn kto ktp
    ktq ktr kts ktt ktu ktv ktw ktx kty ktz kub kuc kud kue kuf kug kuh kui kuj
    kuk kul kum kun kuo kup kuq kus kut kuu kuv kuw kux kuy kuz kva kvb kvc kvd
    kve kvf kvg kvh kvi kvj kvk kvl kvm kvn kvo kvp kvq kvr kvs kvt kvu kvv kvw
    kvx kvy kvz kwa kwb kwc kwd kwe kwf kwg kwh kwi kwj kwk kwl kwm kwn kwo kwp
    kwq kwr kws kwt kwu kwv kww kwx kwy kwz kxa kxb kxc kxd kxe kxf kxh kxi kxj
    kxk kxl kxm kxn kxo kxp kxq kxr kxs kxt kxu kxv kxw kxx kxy kxz kya kyb kyc
    kyd kye kyf kyg kyh kyi kyj kyk kyl kym kyn kyo kyp kyq kyr kys kyt kyu kyv
    kyw kyx kyy kyz kza kzb kzc kzd kze kzf kzg kzh kzi kzj kzk kzl kzm kzn kzo
    kzp kzq kzr kzs kzt kzu kzv kzw kzx kzy kzz laa lab lac lad lae laf lag lah
    lai laj lak lal lam lan lap laq lar las lau law lax lay laz lba lbb lbc lbe
    lbf lbg lbi lbj lbk lbl lbm lbn lbo lbq lbr lbs lbt lbu lbv lbw lbx lby lbz
    lcc lcd lce lcf lch lcl lcm lcp lcq lcs lda ldb ldd ldg ldh ldi ldj ldk ldl
    ldm ldn ldo ldp ldq lea leb lec led lee lef leg leh lei lej lek lel lem len
    leo lep leq ler les let leu lev lew lex ley lez lfa lfb lfn lga lgb lgg lgh
    lgi lgk lgl lgm lgn lgo lgq lgr lgs lgt lgu lgz lha lhh lhi lhl lhm lhn lhp
    lhs lht lhu lia lib lic lid lie lif lig lih lii lij lik lil lio lip liq lir
    lis liu liv liw lix liy liz lja lje lji ljl ljp ljw ljx lka lkb lkc lkd lke
    lkh lki lkj lkl lkm lkn lko lkr lks lkt lku lky lla llb llc lld lle llf llg
    llh lli llj llk lll llm lln llo llp llq lls llu llx lma lmb lmc lmd lme lmf
    lmg lmh lmi lmj lmk lml lmm lmn lmo lmp lmq lmr lmu lmv lmw lmx lmy lmz lna
    lnb lnd lng lnh lni lnj lnl lnm lnn lno lns lnu lnw lnz loa lob loc loe lof
    log loh loi loj lok lol lom lon loo lop loq lor los lot lou lov low lox loy
    loz lpa lpe lpn lpo lpx lqr lra lrc lre lrg lri lrk lrl lrm lrn lro lrr lrt
    lrv lrz lsa lsb lsc lsd lse lsg lsh lsi lsl lsm lsn lso lsp lsr lss lst lsv
    lsw lsy ltc ltg lth lti ltn lto lts ltu lua luc lud lue luf luh lui luj luk
    lul lum lun luo lup luq lur lus lut luu luv luw luy luz lva lvi lvk lvl lvs
    lvu lwa lwe lwg lwh lwl lwm lwo lws lwt lwu lww lxm lya lyg lyn lzh lzl lzn
    lzz maa mab mad mae maf mag mai maj mak mam man map maq mas mat mau mav maw
    max maz mba mbb mbc mbd mbe mbf mbh mbi mbj mbk mbl mbm mbn mbo mbp mbq mbr
    mbs mbt mbu mbv mbw mbx mby mbz mca mcb mcc mcd mce mcf mcg mch mci mcj mck
    mcl mcm mcn mco mcp mcq mcr mcs mct mcu mcv mcw mcx mcy mcz mda mdb mdc mdd
    mde mdf mdg mdh mdi mdj mdk mdl mdm mdn mdp mdq mdr mds mdt mdu mdv mdw mdx
    mdy mdz mea meb mec med mee mef meg meh mei mej mek mel mem men meo mep meq
    mer mes met meu mev mew mey mez mfa mfb mfc mfd mfe mff mfg mfh mfi mfj mfk
    mfl mfm mfn mfo mfp mfq mfr mfs mft mfu mfv mfw mfx mfy mfz mga mgb mgc mgd
    mge mgf mgg mgh mgi mgj mgk mgl mgm mgn mgo mgp mgq mgr mgs mgt mgu mgv mgw
    mgx mgy mgz mha mhb mhc mhd mhe mhf mhg mhh mhi mhj mhk mhl mhm mhn mho mhp
    mhq mhr mhs mht mhu mhw mhx mhy mhz mia mib mic mid mie mif mig mih mii mij
    mik mil mim min mio mip miq mir mis mit miu miw mix miy miz mja mjb mjc mjd
    mje mjg mjh mji mjj mjk mjl mjm mjn mjo mjp mjq mjr mjs mjt mju mjv mjw mjx
    mjy mjz mka mkb mkc mke mkf mkg mkh mki mkj mkk mkl mkm mkn mko mkp mkq mkr
    mks mkt mku mkv mkw mkx mky mkz mla mlb mlc mld mle mlf mlh mli mlj mlk mll
    mlm mln mlo mlp mlq mlr mls mlu mlv mlw mlx mlz mma mmb mmc mmd mme mmf mmg
    mmh mmi mmj mmk mml mmm mmn mmo mmp mmq mmr mmt mmu mmv mmw mmx mmy mmz mna
    mnb mnc mnd mne mnf mng mnh mni mnj mnk mnl mnm mnn mno mnp mnq mnr mns mnt
    mnu mnv mnw mnx mny mnz moa moc mod moe mof mog moh moi moj mok mom moo mop
    moq mor mos mot mou mov mow mox moy moz mpa mpb mpc mpd mpe mpg mph mpi mpj
    mpk mpl mpm mpn mpo mpp mpq mpr mps mpt mpu mpv mpw mpx mpy mpz mqa mqb mqc
    mqe mqf mqg mqh mqi mqj mqk mql mqm mqn mqo mqp mqq mqr mqs mqt mqu mqv mqw
    mqx mqy mqz mra mrb mrc mrd mre mrf mrg mrh mrj mrk mrl mrm mrn mro mrp mrq
    mrr mrs mrt mru mrv mrw mrx mry mrz msb msc msd mse msf msg msh msi msj msk
    msl msm msn mso msp msq msr mss mst msu msv msw msx msy msz mta mtb mtc mtd
    mte mtf mtg mth mti mtj mtk mtl mtm mtn mto mtp mtq mtr mts mtt mtu mtv mtw
    mtx mty mua mub muc mud mue mug muh mui muj muk mul mum mun muo mup muq mur
    mus mut muu muv mux muy muz mva mvb mvd mve mvf mvg mvh mvi mvk mvl mvm mvn
    mvo mvp mvq mvr mvs mvt mvu mvv mvw mvx mvy mvz mwa mwb mwc mwd mwe mwf mwg
    mwh mwi mwj mwk mwl mwm mwn mwo mwp mwq mwr mws mwt mwu mwv mww mwx mwy mwz
    mxa mxb mxc mxd mxe mxf mxg mxh mxi mxj mxk mxl mxm mxn mxo mxp mxq mxr mxs
    mxt mxu mxv mxw mxx mxy mxz myb myc myd mye myf myg myh myi myj myk myl mym
    myn myo myp myq myr mys myt myu myv myw myx myy myz mza mzb mzc mzd mze mzg
    mzh mzi mzj mzk mzl mzm mzn mzo mzp mzq mzr mzs mzt mzu mzv mzw mzx mzy mzz
    naa nab nac nad nae naf nag nah nai naj nak nal nam nan nao nap naq nar nas
    nat naw nax nay naz nba nbb nbc nbd nbe nbf nbg nbh nbi nbj nbk nbm nbn nbo
    nbp nbq nbr nbs nbt nbu nbv nbw nbx nby nca ncb ncc ncd nce ncf ncg nch nci
    ncj nck ncl ncm ncn nco ncp ncq ncr ncs nct ncu ncx ncz nda ndb ndc ndd ndf
    ndg ndh ndi ndj ndk ndl ndm ndn ndp ndq ndr nds ndt ndu ndv ndw ndx ndy ndz
    nea neb nec ned nee nef neg neh nei nej nek nem nen neo neq ner nes net neu
    nev new nex ney nez nfa nfd nfl nfr nfu nga ngb ngc ngd nge ngf ngg ngh ngi
    ngj ngk ngl ngm ngn ngo ngp ngq ngr ngs ngt ngu ngv ngw ngx ngy ngz nha nhb
    nhc nhd nhe nhf nhg nhh nhi nhk nhm nhn nho nhp nhq nhr nht nhu nhv nhw nhx
    nhy nhz nia nib nic nid nie nif nig nih nii nij nik nil nim nin nio niq nir
    nis nit niu niv niw nix niy niz nja njb njd njh nji njj njl njm njn njo njr
    njs njt nju njx njy njz nka nkb nkc nkd nke nkf nkg nkh nki nkj nkk nkm nkn
    nko nkp nkq nkr nks nkt nku nkv nkw nkx nkz nla nlc nle nlg nli nlj nlk nll
    nlm nln nlo nlq nlr nlu nlv nlw nlx nly nlz nma nmb nmc nmd nme nmf nmg nmh
    nmi nmj nmk nml nmm nmn nmo nmp nmq nmr nms nmt nmu nmv nmw nmx nmy nmz nna
    nnb nnc nnd nne nnf nng nnh nni nnj nnk nnl nnm nnn nnp nnq nnr nns nnt nnu
    nnv nnw nnx nny nnz noa noc nod noe nof nog noh noi noj nok nol nom non noo
    nop noq nos not nou nov now noy noz npa npb npg nph npi npl npn npo nps npu
    npx npy nqg nqk nql nqm nqn nqo nqq nqt nqy nra nrb nrc nre nrf nrg nri nrk
    nrl nrm nrn nrp nrr nrt nru nrx nrz nsa nsb nsc nsd nse nsf nsg nsh nsi nsk
    nsl nsm nsn nso nsp nsq nsr nss nst nsu nsv nsw nsx nsy nsz ntd nte ntg nti
    ntj ntk ntm nto ntp ntr nts ntu ntw ntx nty ntz nua nub nuc nud nue nuf nug
    nuh nui nuj nuk nul num nun nuo nup nuq nur nus nut nuu nuv nuw nux nuy nuz
    nvh nvm nvo nwa nwb nwc nwe nwg nwi nwm nwo nwr nww nwx nwy nxa nxd nxe nxg
    nxi nxk nxl nxm nxn nxo nxq nxr nxu nxx nyb nyc nyd nye nyf nyg nyh nyi nyj
    nyk nyl nym nyn nyo nyp nyq nyr nys nyt nyu nyv nyw nyx nyy nza nzb nzd nzi
    nzk nzm nzr nzs nzu nzy nzz oaa oac oak oar oav obi obk obl obm obo obr obt
    obu oca och ocm oco ocu oda odk odt odu ofo ofs ofu ogb ogc oge ogg ogo ogu
    oht ohu oia oie oin ojb ojc ojg ojp ojs ojv ojw oka okb okc okd oke okg okh
    oki okj okk okl okm okn oko okr oks oku okv okx okz ola olb old ole olk olm
    olo olr olt olu oma omb omc ome omg omi omk oml omn omo omp omq omr omt omu
    omv omw omx omy ona onb one ong oni onj onk onn ono onp onr ons ont onu onw
    onx ood oog oon oor oos opa opk opm opo opt opy ora orc ore org orh orn oro
    orr ors ort oru orv orw orx ory orz osa osc osd osi osn oso osp ost osu osx
    ota otb otd ote oti otk otl otm otn oto otq otr ots ott otu otw otx oty otz
    oua oub oue oui oum oun ovd owi owl oyb oyd oym oyy ozm paa pab pac pad pae
    paf pag pah pai pak pal pam pao pap paq par pas pat pau pav paw pax pay paz
    pbb pbc pbe pbf pbg pbh pbi pbl pbm pbn pbo pbp pbr pbs pbt pbu pbv pby pbz
    pca pcb pcc pcd pce pcf pcg pch pci pcj pck pcl pcm pcn pcp pcr pcw pda pdc
    pdi pdn pdo pdt pdu pea peb ped pee pef peg peh pei pej pek pel pem peo pep
    peq pes pev pex pey pez pfa pfe pfl pga pgd pgg pgi pgk pgl pgn pgs pgu pgy
    pgz pha phd phg phh phi phj phk phl phm phn pho phq phr pht phu phv phw pia
    pib pic pid pie pif pig pih pii pij pil pim pin pio pip pir pis pit piu piv
    piw pix piy piz pjt pka pkb pkc pkg pkh pkn pko pkp pkr pks pkt pku pla plb
    plc pld ple plf plg plh plj plk pll pln plo plp plq plr pls plt plu plv plw
    ply plz pma pmb pmc pmd pme pmf pmh pmi pmj pmk pml pmm pmn pmo pmq pmr pms
    pmt pmu pmw pmx pmy pmz pna pnb pnc pnd pne png pnh pni pnj pnk pnl pnm pnn
    pno pnp pnq pnr pns pnt pnu pnv pnw pnx pny pnz poc pod poe pof pog poh poi
    pok pom pon poo pop poq pos pot pov pow pox poy poz ppa ppe ppi ppk ppl ppm
    ppn ppo ppp ppq ppr pps ppt ppu pqa pqe pqm pqw pra prb prc prd pre prf prg
    prh pri prk prl prm prn pro prp prq prr prs prt pru prw prx pry prz psa psc
    psd pse psg psh psi psl psm psn pso psp psq psr pss pst psu psw psy pta pth
    pti ptn pto ptp ptq ptr ptt ptu ptv ptw pty pua pub puc pud pue puf pug pui
    puj puk pum puo pup puq pur put puu puw pux puy puz pwa pwb pwg pwi pwm pwn
    pwo pwr pww pxm pye pym pyn pys pyu pyx pyy pze pzh pzn qua qub quc qud quf
    qug quh qui quk qul qum qun qup quq qur qus quv quw qux quy quz qva qvc qve
    qvh qvi qvj qvl qvm qvn qvo qvp qvs qvw qvy qvz qwa qwc qwe qwh qwm qws qwt
    qxa qxc qxh qxl qxn qxo qxp qxq qxr qxs qxt qxu qxw qya qyp raa rab rac rad
    raf rag rah rai raj rak ral ram ran rao rap raq rar ras rat rau rav raw rax
    ray raz rbb rbk rbl rbp rcf rdb rea reb ree reg rei rej rel rem ren rer res
    ret rey rga rge rgk rgn rgr rgs rgu rhg rhp ria rib rie rif ril rim rin rir
    rit riu rjg rji rjs rka rkb rkh rki rkm rkt rkw rma rmb rmc rmd rme rmf rmg
    rmh rmi rmk rml rmm rmn rmo rmp rmq rmr rms rmt rmu rmv rmw rmx rmy rmz rna
    rnb rnd rng rnl rnn rnp rnr rnw roa rob roc rod roe rof rog rol rom roo rop
    ror rou row rpn rpt rri rrm rro rrt rsb rsi rsk rsl rsm rsn rsw rtc rth rtm
    rts rtw rub ruc rue ruf rug ruh rui ruk ruo rup ruq rut ruu ruy ruz rwa rwk
    rwl rwm rwo rwr rxd rxw ryn rys ryu rzh saa sab sac sad sae saf sah sai saj
    sak sal sam sao sap saq sar sas sat sau sav saw sax say saz sba sbb sbc sbd
    sbe sbf sbg sbh sbi sbj sbk sbl sbm sbn sbo sbp sbq sbr sbs sbt sbu sbv sbw
    sbx sby sbz sca scb sce scf scg sch sci sck scl scn sco scp scq scs sct scu
    scv scw scx scz sda sdb sdc sde sdf sdg sdh sdj sdk sdl sdm sdn sdo sdp sdq
    sdr sds sdt sdu sdv sdx sdz sea seb sec sed see sef seg seh sei sej sek sel
    sem sen seo sep seq ser ses set seu sev sew sey sez sfb sfe sfm sfs sfw sga
    sgb sgc sgd sge sgg sgh sgi sgj sgk sgl sgm sgn sgo sgp sgr sgs sgt sgu sgw
    sgx sgy sgz sha shb shc shd she shg shh shi shj shk shl shm shn sho shp shq
    shr shs sht shu shv shw shx shy shz sia sib sid sie sif sig sih sii sij sik
    sil sim sio sip siq sir sis sit siu siv siw six siy siz sja sjb sjc sjd sje
    sjg sjk sjl sjm sjn sjo sjp sjr sjs sjt sju sjw ska skb skc skd ske skf skg
    skh ski skj skk skm skn sko skp skq skr sks skt sku skv skw skx sky skz sla
    slc sld sle slf slg slh sli slj sll slm sln slp slq slr sls slt slu slw slx
    sly slz sma smb smc smd smf smg smh smi smj smk sml smm smn smp smq smr sms
    smt smu smv smw smx smy smz snb snc sne snf sng snh sni snj snk snl snm snn
    sno snp snq snr sns snu snv snw snx sny snz soa sob soc sod soe sog soh soi
    soj sok sol son soo sop soq sor sos sou sov sow sox soy soz spb spc spd spe
    spg spi spk spl spm spn spo spp spq spr sps spt spu spv spx spy sqa sqh sqj
    sqk sqm sqn sqo sqq sqr sqs sqt squ sqx sra srb src sre srf srg srh sri srk
    srl srm srn sro srq srr srs srt sru srv srw srx sry srz ssa ssb ssc ssd sse
    ssf ssg ssh ssi ssj ssk ssl ssm ssn sso ssp ssq ssr sss sst ssu ssv ssx ssy
    ssz sta stb std ste stf stg sth sti stj stk stl stm stn sto stp stq str sts
    stt stu stv stw sty sua sub suc sue sug sui suj suk sul sum suo suq sur sus
    sut suv suw sux suy suz sva svb svc sve svk svm svr svs svx swb swc swf swg
    swh swi swj swk swl swm swn swo swp swq swr sws swt swu swv sww swx swy sxb
    sxc sxe sxg sxk sxl sxm sxn sxo sxr sxs sxu sxw sya syb syc syd syi syk syl
    sym syn syo syr sys syw syx syy sza szb szc szd sze szg szl szn szp szs szv
    szw szy taa tab tac tad tae taf tag tai taj tak tal tan tao tap taq tar tas
    tau tav taw tax tay taz tba tbb tbc tbd tbe tbf tbg tbh tbi tbj tbk tbl tbm
    tbn tbo tbp tbq tbr tbs tbt tbu tbv tbw tbx tby tbz tca tcb tcc tcd tce tcf
    tcg tch tci tck tcl tcm tcn tco tcp tcq tcs tct tcu tcw tcx tcy tcz tda tdb
    tdc tdd tde tdf tdg tdh tdi tdj tdk tdl tdm tdn tdo tdq tdr tds tdt tdu tdv
    tdx tdy tea teb tec ted tee tef teg teh tei tek tem ten teo tep teq ter tes
    tet teu tev tew tex tey tez tfi tfn tfo tfr tft tga tgb tgc tgd tge tgf tgg
    tgh tgi tgj tgn tgo tgp tgq tgr tgs tgt tgu tgv tgw tgx tgy tgz thc thd the
    thf thh thi thk thl thm thn thp thq thr ths tht thu thv thw thx thy thz tia
    tic tid tie tif tig tih tii tij tik til tim tin tio tip tiq tis tit tiu tiv
    tiw tix tiy tiz tja tjg tji tjj tjl tjm tjn tjo tjp tjs tju tjw tka tkb tkd
    tke tkf tkg tkk tkl tkm tkn tkp tkq tkr tks tkt tku tkv tkw tkx tkz tla tlb
    tlc tld tlf tlg tlh tli tlj tlk tll tlm tln tlo tlp tlq tlr tls tlt tlu tlv
    tlw tlx tly tma tmb tmc tmd tme tmf tmg tmh tmi tmj tmk tml tmm tmn tmo tmp
    tmq tmr tms tmt tmu tmv tmw tmy tmz tna tnb tnc tnd tne tnf tng tnh tni tnk
    tnl tnm tnn tno tnp tnq tnr tns tnt tnu tnv tnw tnx tny tnz tob toc tod toe
    tof tog toh toi toj tok tol tom too top toq tor tos tou tov tow tox toy toz
    tpa tpc tpe tpf tpg tpi tpj tpk tpl tpm tpn tpo tpp tpq tpr tpt tpu tpv tpw
    tpx tpy tpz tqb tql tqm tqn tqo tqp tqq tqr tqt tqu tqw tra trb trc trd tre
    trf trg trh tri trj trk trl trm trn tro trp trq trr trs trt tru trv trw trx
    try trz tsa tsb tsc tsd tse tsf tsg tsh tsi tsj tsk tsl tsm tsp tsq tsr tss
    tst tsu tsv tsw tsx tsy tsz tta ttb ttc ttd tte ttf ttg tth tti ttj ttk ttl
    ttm ttn tto ttp ttq ttr tts ttt ttu ttv ttw tty ttz tua tub tuc tud tue tuf
    tug tuh tui tuj tul tum tun tuo tup tuq tus tut tuu tuv tuw tux tuy tuz tva
    tvd tve tvg tvi tvk tvl tvm tvn tvo tvs tvt tvu tvw tvx tvy twa twb twc twd
    twe twf twg twh twl twm twn two twp twq twr twt twu tww twx twy txa txb txc
    txe txg txh txi txj txm txn txo txq txr txs txt txu txx txy tya tye tyh tyi
    tyj tyl tyn typ tyr tys tyt tyu tyv tyx tyy tyz tza tzh tzj tzl tzm tzn tzo
    tzx uam uan uar uba ubi ubl ubr ubu uby uda ude udg udi udj udl udm udu ues
    ufi uga ugb uge ugh ugn ugo ugy uha uhn uis uiv uji uka ukg ukh uki ukk ukl
    ukp ukq uks uku ukv ukw uky ula ulb ulc ule ulf uli ulk ull ulm uln ulu ulw
    uly uma umb umc umd umg umi umm umn umo ump umr ums umu una und une ung uni
    unk unm unn unp unr unu unx unz uok uon upi upv ura urb urc ure urf urg urh
    uri urj urk url urm urn uro urp urr urt uru urv urw urx ury urz usa ush usi
    usk usp uss usu uta ute uth utp utr utu uum uun uur uuu uve uvh uvl uwa uya
    uzn uzs vaa vae vaf vag vah vai vaj val vam van vao vap var vas vau vav vay
    vbb vbk vec ved vel vem veo vep ver vgr vgt vic vid vif vig vil vin vis vit
    viv vjk vka vki vkj vkk vkl vkm vkn vko vkp vkt vku vkz vlp vls vma vmb vmc
    vmd vme vmf vmg vmh vmi vmj vmk vml vmm vmp vmq vmr vms vmu vmv vmw vmx vmy
    vmz vnk vnm vnp vor vot vra vro vrs vrt vsi vsl vsn vsv vto vum vun vut vwa
    waa wab wac wad wae waf wag wah wai waj wak wal wam wan wao wap waq war was
    wat wau wav waw wax way waz wba wbb wbe wbf wbh wbi wbj wbk wbl wbm wbp wbq
    wbr wbs wbt wbv wbw wca wci wdd wdg wdj wdk wdt wdu wdy wea wec wed weg weh
    wei wem wen weo wep wer wes wet weu wew wfg wga wgb wgg wgi wgo wgu wgw wgy
    wha whg whk whu wib wic wie wif wig wih wii wij wik wil wim win wir wit wiu
    wiv wiw wiy wja wji wka wkb wkd wkl wkr wku wkw wky wla wlc wle wlg wlh wli
    wlk wll wlm wlo wlr wls wlu wlv wlw wlx wly wma wmb wmc wmd wme wmg wmh wmi
    wmm wmn wmo wms wmt wmw wmx wnb wnc wnd wne wng wni wnk wnm wnn wno wnp wnu
    wnw wny woa wob woc wod woe wof wog woi wok wom won woo wor wos wow woy wpc
    wra wrb wrd wrg wrh wri wrk wrl wrm wrn wro wrp wrr wrs wru wrv wrw wrx wry
    wrz wsa wsg wsi wsk wsr wss wsu wsv wtb wtf wth wti wtk wtm wtw wua wub wud
    wuh wul wum wun wur wut wuu wuv wux wuy wwa wwb wwo wwr www wxa wxw wya wyb
    wyi wym wyn wyr wyy xaa xab xac xad xae xag xai xaj xak xal xam xan xao xap
    xaq xar xas xat xau xav xaw xay xba xbb xbc xbd xbe xbg xbi xbj xbm xbn xbo
    xbp xbr xbw xbx xby xcb xcc xce xcg xch xcl xcm xcn xco xcr xct xcu xcv xcw
    xcy xda xdc xdk xdm xdo xdq xdy xeb xed xeg xel xem xep xer xes xet xeu xfa
    xga xgb xgd xgf xgg xgi xgl xgm xgn xgr xgu xgw xha xhc xhd xhe xhm xhr xht
    xhu xhv xia xib xii xil xin xip xir xis xiv xiy xjb xjt xka xkb xkc xkd xke
    xkf xkg xkh xki xkj xkk xkl xkn xko xkp xkq xkr xks xkt xku xkv xkw xkx xky
    xkz xla xlb xlc xld xle xlg xli xln xlo xlp xls xlu xly xma xmb xmc xmd xme
    xmf xmg xmh xmj xmk xml xmm xmn xmo xmp xmq xmr xms xmt xmu xmv xmw xmx xmy
    xmz xna xnb xnd xng xnh xni xnj xnk xnm xnn xno xnq xnr xns xnt xnu xny xnz
    xoc xod xog xoi xok xom xon xoo xop xor xow xpa xpb xpc xpd xpe xpf xpg xph
    xpi xpj xpk xpl xpm xpn xpo xpp xpq xpr xps xpt xpu xpv xpw xpx xpy xpz xqa
    xqt xra xrb xrd xre xrg xri xrm xrn xrq xrr xrt xru xrw xsa xsb xsc xsd xse
    xsh xsi xsj xsl xsm xsn xso xsp xsq xsr xss xsu xsv xsy xta xtb xtc xtd xte
    xtg xth xti xtj xtl xtm xtn xto xtp xtq xtr xts xtt xtu xtv xtw xty xtz xua
    xub xud xug xuj xul xum xun xuo xup xur xut xuu xve xvi xvn xvo xvs xwa xwc
    xwd xwe xwg xwj xwk xwl xwo xwr xwt xww xxb xxk xxm xxr xxt xya xyb xyj xyk
    xyl xyt xyy xzh xzm xzp yaa yab yac yad yae yaf yag yah yai yaj yak yal yam
    yan yao yap yaq yar yas yat yau yav yaw yax yay yaz yba ybb ybd ybe ybh ybi
    ybj ybk ybl ybm ybn ybo ybx yby ych ycl ycn ycp ycr yda ydd yde ydg ydk yds
    yea yec yee yei yej yel yen yer yes yet yeu yev yey yga ygi ygl ygm ygp ygr
    ygs ygu ygw yha yhd yhl yhs yia yif yig yih yii yij yik yil yim yin yip yiq
    yir yis yit yiu yiv yix yiy yiz yka ykg ykh yki ykk ykl ykm ykn yko ykr ykt
    yku yky yla ylb yle ylg yli yll ylm yln ylo ylr ylu yly yma ymb ymc ymd yme
    ymg ymh ymi ymk yml ymm ymn ymo ymp ymq ymr yms ymt ymx ymz yna ynb ynd yne
    yng ynh ynk ynl ynn yno ynq yns ynu yob yog yoi yok yol yom yon yos yot yox
    yoy ypa ypb ypg yph ypk ypm ypn ypo ypp ypz yra yrb yre yri yrk yrl yrm yrn
    yro yrs yrw yry ysc ysd ysg ysl ysm ysn yso ysp ysr yss ysy yta ytl ytp ytw
    yty yua yub yuc yud yue yuf yug yui yuj yuk yul yum yun yup yuq yur yut yuu
    yuw yux yuy yuz yva yvt ywa ywg ywl ywn ywq ywr ywt ywu yww yxa yxg yxl yxm
    yxu yxy yyr yyu yyz yzg yzk zaa zab zac zad zae zaf zag zah zai zaj zak zal
    zam zao zap zaq zar zas zat zau zav zaw zax zay zaz zba zbc zbe zbl zbt zbu
    zbw zca zcd zch zdj zea zeg zeh zem zen zga zgb zgh zgm zgn zgr zhb zhd zhi
    zhk zhn zhw zhx zia zib zik zil zim zin zir ziw ziz zka zkb zkd zkg zkh zkk
    zkn zko zkp zkr zkt zku zkv zkz zla zle zlj zlm zln zlq zls zlu zlw zma zmb
    zmc zmd zme zmf zmg zmh zmi zmj zmk zml zmm zmn zmo zmp zmq zmr zms zmt zmu
    zmv zmw zmx zmy zmz zna znd zne zng znk zns zoc zoh zom zoo zoq zor zos zpa
    zpb zpc zpd zpe zpf zpg zph zpi zpj zpk zpl zpm zpn zpo zpp zpq zpr zps zpt
    zpu zpv zpw zpx zpy zpz zqe zra zrg zrn zro zrp zrs zsa zsk zsl zsm zsr zsu
    zte ztg ztl ztm ztn ztp ztq zts ztt ztu ztx zty zua zuh zum zun zuy zwa zxx
    zyb zyg zyj zyn zyp zza zzj'''.split())

# Subtags de idioma extendido (extlang) → el idioma base con el que se usan
_EXTLANG_PREFIX = {pair.split(':')[1]: pair.split(':')[0] for pair in '''
    ar:aao ar:abh ar:abv ar:acm ar:acq ar:acw ar:acx ar:acy
    ar:adf ar:aeb ar:aec ar:afb ar:ajp ar:apc ar:apd ar:arb ar:arq
    ar:ars ar:ary ar:arz ar:auz ar:avl ar:ayh ar:ayl ar:ayn ar:ayp
    ar:bbz ar:pga ar:shu ar:ssh kok:gom kok:knn lv:ltg lv:lvs ms:bjn
    ms:btj ms:bve ms:bvu ms:coa ms:dup ms:hji ms:jak ms:jax ms:kvb
    ms:kvr ms:kxd ms:lce ms:lcf ms:liw ms:max ms:meo ms:mfa ms:mfb
    ms:min ms:mqg ms:msi ms:mui ms:orn ms:ors ms:pel ms:pse ms:tmw
    ms:urk ms:vkk ms:vkt ms:xmm ms:zlm ms:zmi ms:zsm sgn:ads sgn:aed
    sgn:aen sgn:afg sgn:ajs sgn:ase sgn:asf sgn:asp sgn:asq sgn:asw
    sgn:bfi sgn:bfk sgn:bog sgn:bqn sgn:bqy sgn:bvl sgn:bzs sgn:cds
    sgn:csc sgn:csd sgn:cse sgn:csf sgn:csg sgn:csl sgn:csn sgn:csq
    sgn:csr sgn:csx sgn:doq sgn:dse sgn:dsl sgn:dsz sgn:dyl sgn:ecs
    sgn:ehs sgn:esl sgn:esn sgn:eso sgn:eth sgn:fcs sgn:fse sgn:fsl
    sgn:fss sgn:gds sgn:gse sgn:gsg sgn:gsm sgn:gss sgn:gus sgn:hab
    sgn:haf sgn:hds sgn:hks sgn:hos sgn:hps sgn:hsh sgn:hsl sgn:icl
    sgn:iks sgn:ils sgn:inl sgn:ins sgn:ise sgn:isg sgn:isr sgn:jcs
    sgn:jhs sgn:jks sgn:jls sgn:jos sgn:jsl sgn:jus sgn:kgi sgn:kvk
    sgn:lbs sgn:lgs sgn:lls sgn:lsb sgn:lsc sgn:lsg sgn:lsl sgn:lsn
    sgn:lso sgn:lsp sgn:lst sgn:lsv sgn:lsw sgn:lsy sgn:lws sgn:mdl
    sgn:mfs sgn:mre sgn:msd sgn:msr sgn:mzc sgn:mzg sgn:mzy sgn:nbs
    sgn:ncs sgn:nsi sgn:nsl sgn:nsp sgn:nsr sgn:nzs sgn:okl sgn:pgz
    sgn:pks sgn:prl sgn:prz sgn:psc sgn:psd sgn:psg sgn:psl sgn:pso
    sgn:psp sgn:psr sgn:pys sgn:rib sgn:rms sgn:rnb sgn:rsi sgn:rsl
    sgn:rsm sgn:rsn sgn:sdl sgn:sfb sgn:sfs sgn:sgg sgn:sgx sgn:slf
    sgn:sls sgn:sqk sgn:sqs sgn:sqx sgn:ssp sgn:ssr sgn:svk sgn:swl
    sgn:syy sgn:szs sgn:tse sgn:tsm sgn:tsq sgn:tss sgn:tsy sgn:tza
    sgn:ugn sgn:ugy sgn:ukl sgn:uks sgn:vgt sgn:vsi sgn:vsl sgn:vsv
    sgn:wbs sgn:xki sgn:xml sgn:xms sgn:yds sgn:ygs sgn:yhs sgn:ysl
    sgn:ysm sgn:zhk sgn:zib sgn:zsl sw:swc sw:swh uz:uzn uz:uzs
    zh:cdo zh:cjy zh:cmn zh:cnp zh:cpx zh:csp zh:czh zh:czo zh:gan
    zh:hak zh:hnm zh:hsn zh:luh zh:lzh zh:mnp zh:nan zh:sjc zh:wuu
    zh:yue'''.split()}

_SCRIPTS = set('''adlm afak aghb ahom arab aran armi armn avst bali bamu bass
    batk beng berf bhks blis bopo brah brai bugi buhd cakm cans cari cham cher
    chis chrs cirt copt cpmn cprt cyrl cyrs deva diak dogr dsrt dupl egyd egyh
    egyp elba elym ethi gara geok geor glag gong gonm goth gran grek gujr gukh
    guru hanb hang hani hano hans hant hatr hebr hira hluw hmng hmnp hntl hrkt
    hung inds ital jamo java jpan jurc kali kana kawi khar khmr khoj kitl kits
    knda kore kpel krai kthi lana laoo latf latg latn leke lepc limb lina linb
    lisu loma lyci lydi mahj maka mand mani marc maya medf mend merc mero mlym
    modi mong moon mroo mtei mult mymr nagm nand narb nbat newa nkdb nkgb nkoo
    nshu ogam olck onao orkh orya osge osma ougr palm pauc pcun pelm perm phag
    phli phlp phlv phnx piqd plrd prti psin ranj rjng rohg roro runr samr sara
    sarb saur seal sgnw shaw shrd shui sidd sidt sind sinh sogd sogo sora soyo
    sund sunu sylo syrc syre syrj syrn tagb takr tale talu taml tang tavt tayo
    telu teng tfng tglg thaa thai tibt tirh tnsa todr tols toto tutg ugar vaii
    visp vith wara wcho wole xpeo xsux yezi yiii zanb zinh zmth zsye zsym zxxx
    zyyy zzzz'''.split())

_REGIONS = set('''001 002 003 005 009 011 013 014 015 017 018 019 021 029 030
    034 035 039 053 054 057 061 142 143 145 150 151 154 155 202 419 ac ad ae af
    ag ai al am an ao aq ar as at au aw ax az ba bb bd be bf bg bh bi bj bl bm
    bn bo bq br bs bt bu bv bw by bz ca cc cd cf cg ch ci ck cl cm cn co cp cq
    cr cs cu cv cw cx cy cz dd de dg dj dk dm do dz ea ec ee eg eh er es et eu
    ez fi fj fk fm fo fr fx ga gb gd ge gf gg gh gi gl gm gn gp gq gr gs gt gu
    gw gy hk hm hn hr ht hu ic id ie il im in io iq ir is it je jm jo jp ke kg
    kh ki km kn kp kr kw ky kz la lb lc li lk lr ls lt lu lv ly ma mc md me mf
    mg mh mk ml mm mn mo mp mq mr ms mt mu mv mw mx my mz na nc ne nf ng ni nl
    no np nr nt nu nz om pa pe pf pg ph pk pl pm pn pr ps pt pw py qa re ro rs
    ru rw sa sb sc sd se sg sh si sj sk sl sm sn so sr ss st su sv sx sy sz ta
    tc td tf tg th tj tk tl tm tn to tp tr tt tv tw tz ua ug um un us uy uz va
    vc ve vg vi vn vu wf ws yd ye yt yu za zm zr zw'''.split())

_VARIANTS = set('''1606nict 1694acad 1901 1959acad 1994 1995 1996 2026 abl1943
    akhmimic akuapem alalc97 aluku anpezo ao1990 aranes arevela arevmda arkaika
    asante auvern baku1926 balanka barla basiceng bauddha bciav bcizbl biscayan
    biske blasl bohairic bohoric boont bornholm cisaup colb1945 cornu creiss
    dajnko ekavsk emodeng fascia fayyumic fodom fonipa fonkirsh fonnapa fonupa
    fonxsamp gallo gascon gherd grclass grital grmistr hanoi hepburn heploc
    hognorsk hsistemo huett ijekavsk itihasa ivanchov jauer jyutping kkcor
    kleinsch kociewie kscor laukika leidentr lemosin lengadoc lipaw ltg1929
    ltg2007 luna1918 lycopol mdcegyp mdctrans mesokem metelko moderat monoton
    ndyuka nedis newfound nicard njiva nulik osojs oxendict pahawh2 pahawh3
    pahawh4 pamaka peano pehoeji petr1708 pinyin polyton provenc puter radikalt
    rigik rozaj rumgr sahidic saigon scotland scouse simple slepe solba sotav
    spanglis stadi surmiran sursilv sutsilv synnejyl taglish tailo tarask
    tongyong tunumiit uccor ucrcor ulster unifon vaidika valbadia valencia
    vallader vecdruka viennese vivaraup wadegile xsistemo'''.split())

# Las 26 etiquetas «grandfathered» (RFC 3066), válidas enteras aunque casi
# todas estén deprecadas (zh-min-nan → nan, sgn-BE-FR → sfb). Las 13 que
# empiezan por i- (i-klingon, i-lux…) no llevan subtag primario de idioma y el
# lector no sabe qué voz usar: de46e4 y bf051a las suspenden, aquí también
_GRANDFATHERED = set('''art-lojban cel-gaulish en-gb-oed i-ami i-bnn i-default
    i-enochian i-hak i-klingon i-lux i-mingo i-navajo i-pwn i-tao i-tay i-tsu
    no-bok no-nyn sgn-be-fr sgn-be-nl sgn-ch-de zh-guoyu zh-hakka zh-min
    zh-min-nan zh-xiang'''.split())
_GRANDFATHERED_NO_LANG = frozenset(t for t in _GRANDFATHERED if t.startswith('i-'))

# un subtag: 1-8 caracteres alfanuméricos ASCII (BCP-47 §2.1)
_LANG_PART_RX = re.compile(r'[a-z0-9]{1,8}')
_LANG_EXTLANG_RX = re.compile(r'[a-z]{3}')
_LANG_SCRIPT_RX = re.compile(r'[a-z]{4}')
_LANG_REGION_RX = re.compile(r'[a-z]{2}|[0-9]{3}')
_LANG_VARIANT_RX = re.compile(r'[a-z0-9]{5,8}|[0-9][a-z0-9]{3}')


def _lang_bad_subtag(value):
    """BCP-47 contra el registro IANA. `value` llega tal cual del atributo.
    Devuelve None si la etiqueta es válida, o vacía ("" no declara idioma y
    decide quien llama); si no, (subtag, es_idioma_base): True cuando el
    idioma base no se puede determinar (solo espacios, subtag principal sin
    registrar, «grandfathered» con i-), False para un subtag secundario sin
    registrar EN SU SITIO (idioma extendido, escritura, región, variante).

    No se acusa lo que no impide determinar el idioma (de46e4 solo pide eso):
    las subetiquetas repetidas (de-DE-1901-1901) o sobrantes detrás de las
    válidas (en-US-GB, de-1996-x1) y todo lo que va en extensiones o en uso
    privado (u-ca-gregory…, x-…). Tampoco se exige el campo Prefix de las
    variantes: RFC 5646 §2.2.9 no lo incluye en la validez. Lo reservado a uso
    privado registrado (idiomas qaa–qtz, escrituras Qaaa–Qzzz, regiones AA,
    QM–QZ, XA–XZ, ZZ) se marca como inválido: no identifica nada real."""
    raw = (value or '').strip()
    if not raw:
        # None = atributo ausente o vacío; (value, True) = solo espacios
        return (value, True) if value else None
    tag = raw.lower()
    if tag in _GRANDFATHERED:
        return (tag, True) if tag in _GRANDFATHERED_NO_LANG else None
    parts = tag.split('-')
    for index, part in enumerate(parts):
        if not _LANG_PART_RX.fullmatch(part):
            return (part, index == 0)
    if parts[0] == 'x':
        return None                      # uso privado entero
    first = parts[0]
    if not (first.isalpha() and first in _LANG_CODES):
        return (first, True)
    i = 1
    # idioma extendido: 3 letras justo detrás del idioma base, con su prefijo
    if i < len(parts) and _LANG_EXTLANG_RX.fullmatch(parts[i]):
        if _EXTLANG_PREFIX.get(parts[i]) != first:
            return (parts[i], False)
        i += 1
    if i < len(parts) and _LANG_SCRIPT_RX.fullmatch(parts[i]):
        if parts[i] not in _SCRIPTS:
            return (parts[i], False)
        i += 1
    if i < len(parts) and _LANG_REGION_RX.fullmatch(parts[i]):
        if parts[i] not in _REGIONS:
            return (parts[i], False)
        i += 1
    while i < len(parts) and _LANG_VARIANT_RX.fullmatch(parts[i]):
        if parts[i] not in _VARIANTS:
            return (parts[i], False)
        i += 1
    # lo que queda no cambia el idioma: extensiones, uso privado o subtags
    # sobrantes (en-US-GB) o repetidos (de-DE-1901-1901)
    return None

# Roles ARIA concretos (WAI-ARIA 1.2); doc- se admite como prefijo de DPUB.
# Fuera los ABSTRACTOS (command, composite, input, landmark, range, roletype,
# section, sectionhead, select, structure, widget, window): la especificación
# prohíbe usarlos y el navegador los ignora. sectionheader y sectionfooter sí
# están: son roles concretos del borrador 1.3, no el abstracto sectionhead.
_ABSTRACT_ROLES = frozenset(
    'command composite input landmark range roletype section sectionhead select structure widget window'.split())
_ROLES_ARIA = set('''alert alertdialog application article banner button caption cell
checkbox code columnheader combobox complementary contentinfo definition deletion dialog
directory document emphasis feed figure form generic grid gridcell group heading img image
insertion link list listbox listitem log main mark marquee math menu menubar menuitem
menuitemcheckbox menuitemradio meter navigation none note option paragraph presentation
progressbar radio radiogroup region row rowgroup rowheader scrollbar search searchbox
section sectionhead sectionheader sectionfooter select separator slider spinbutton status strong subscript superscript
switch tab table tablist tabpanel term textbox time timer toolbar tooltip tree treegrid
searchfield comment suggestion blockquote text
treeitem'''.split()) - {'input', 'section', 'sectionhead', 'select'}

# Texto de enlace sin propósito (2.4.4), es + en
_GENERIC_TEXT = {'more', 'read more', 'learn more', 'click here', 'here', 'this',
                   'this link', 'link', 'details', 'view', 'see more', 'continue',
                   'más', 'leer más', 'saber más', 'pincha aquí', 'aquí', 'ver más',
                   'seguir leyendo', 'detalle', 'detalles', 'enlace', 'continuar', 'ver'}

# 1.3.3: instructions that rely on position/shape alone (es + en, review-only)
_SENSORIAL = re.compile(
    r'(?:el|la|los|las)?\s*(?:bot[oó]n|enlace|icono)\s+(?:de|a|hacia)\s+(?:la\s+)?'
    r'(?:derecha|izquierda|arriba|abajo)|(?:pulsa|haz clic en)\s+(?:el|la)\s+'
    r'(?:redondo|verde|cuadrado)|(?:the\s+)?(?:button|link|icon)\s+(?:on|to)\s+(?:the\s+)?'
    r'(?:right|left|top|bottom)|(?:click|press)\s+(?:the\s+)?(?:round|green|square)', re.I)

# detección extendida de autocomplete (1.3.5)


# Campos que con frecuencia recogen datos personales (1.3.5)
_PERSONAL_DATA = re.compile(
    r'(^|[\W_])(full[_-]?name|first[_-]?name|last[_-]?name|name|nombre|email|correo|'
    r'phone|telefono|tel|address|direccion|postal|zip|city|ciudad|country|pais|'
    r'organi[sz]ation|company|empresa|street|user(name)?|usuario)([\W_]|$)', re.I)

# Tokens autofill válidos (HTML §7.5 — subconjunto práctico del estándar;
# one-time-code incluido: los campos OTP lo exigen y los lectores lo usan)
_AUTOFILL_TOKENS = {
    'name', 'honorific-prefix', 'given-name', 'additional-name', 'family-name',
    'nickname', 'username', 'new-password', 'current-password', 'one-time-code',
    'organization', 'street-address', 'address-line1', 'address-line2',
    'address-line3', 'address-level4', 'address-level3', 'address-level2',
    'address-level1', 'country', 'country-name', 'postal-code', 'cc-name',
    'cc-given-name', 'cc-family-name', 'cc-number', 'cc-exp', 'cc-exp-month',
    'cc-exp-year', 'cc-csc', 'cc-type', 'transaction-currency',
    'transaction-amount', 'language', 'bday', 'bday-day', 'bday-month',
    'bday-year', 'sex', 'url', 'photo',
    'tel', 'tel-country-code', 'tel-national', 'tel-area-code', 'tel-local',
    'email', 'impp',
    # esquemas de contacto (WHATWG §7.5: «work email», «mobile tel»…)
    'home', 'work', 'mobile', 'fax', 'pager',
    # nombres de campo que faltaban
    'cc-additional-name', 'tel-extension', 'webauthn',
    'honorific-suffix', 'organization-title', 'tel-local-prefix', 'tel-local-suffix',
}
# 1.3.5 contradicción de propósito: el type y el token de autocomplete que
# dicen cosas incompatibles (type=email con autocomplete="postal-code").
# Solo contradicciones DURAS por familia de dato del estándar; lo raro pero
# legal queda fuera (type=email + username es EL patrón de login por correo y
# es legítimo: username queda exento en todas las familias).
_AC_FAMILIA_TEL = {'tel', 'tel-country-code', 'tel-national', 'tel-area-code',
                   'tel-local', 'tel-local-prefix', 'tel-local-suffix', 'tel-extension'}
_AC_FAMILIA_ADDR = {'street-address', 'address-line1', 'address-line2',
                    'address-line3', 'address-level1', 'address-level2',
                    'address-level3', 'address-level4', 'country',
                    'country-name', 'postal-code'}
_AC_FAMILY_TEXT = {'name', 'given-name', 'additional-name', 'family-name',
                      'nickname', 'honorific-prefix', 'honorific-suffix',
                      'organization', 'cc-name', 'cc-given-name',
                      'cc-additional-name', 'cc-family-name'}
_AC_MISC = {'bday', 'bday-day', 'bday-month', 'bday-year', 'sex', 'language',
             'photo', 'impp', 'cc-number', 'cc-exp', 'cc-exp-month',
             'cc-exp-year', 'cc-csc', 'cc-type', 'transaction-currency',
             'transaction-amount'}
_AUTOCOMPLETE_CONTRA = {
    'email': _AC_FAMILIA_TEL | _AC_FAMILIA_ADDR | _AC_FAMILY_TEXT | _AC_MISC,
    'tel': {'email', 'url'} | _AC_FAMILIA_ADDR | _AC_FAMILY_TEXT | _AC_MISC,
    'url': {'email'} | _AC_FAMILIA_TEL | _AC_FAMILIA_ADDR | _AC_FAMILY_TEXT | _AC_MISC,
}

# sección-*: comodín del estándar (section-main, section-top…)
_SECTION = __import__('re').compile(r'^section-[a-z0-9-]+$')

# gramática de modificadores (WHATWG §7.5): el modificador exige un campo
# de su familia detrás — "work email" ✓, "work photo" ✗, "shipping" solo ✗
_MOD_CONTACT = {'home', 'work', 'mobile', 'fax', 'pager'}
_MOD_ADDRESS = {'shipping', 'billing'}
# el modificador de contacto solo vale pegado a estos campos (ABNF 73f2c2)
_FIELDS_AFTER_CONTACT = {'email', 'impp', 'tel', 'tel-country-code', 'tel-national',
                         'tel-area-code', 'tel-local', 'tel-local-prefix', 'tel-local-suffix', 'tel-extension'}
_FIELDS_AFTER_ADDRMOD = {'street-address', 'address-line1', 'address-line2', 'address-line3',
                         'address-level1', 'address-level2', 'address-level3', 'address-level4',
                         'country', 'country-name', 'postal-code'}
_AUTOFILL_FIELDS = _AUTOFILL_TOKENS - _MOD_CONTACT - _MOD_ADDRESS

# Cuántos elementos localiza y ejemplos lista cada hallazgo del pase estático:
# el total real va en count. Los scripts de medición los suben en memoria para
# comprobar nodo a nodo qué detecta el motor y qué solo localiza.
MAX_PATHS = 5
MAX_EXAMPLES = 5


class _FindingPaths(list):
    """Bounded display paths plus compact, complete stable identities when available."""
    identities = None
    remaining_locations = None
    # M-18: (line, col) por instancia, ALINEADA con las paths mostradas
    # (mismo orden, mismo tope) — None si el elemento no tiene posición.
    locations = None


def _anchor_id(anchor):
    import hashlib
    return hashlib.sha256(anchor.encode('utf-8', 'replace')).hexdigest()[:32]


class _FindingSample(list):
    """Count every match while retaining only bounded evidence."""
    def __init__(self):
        super().__init__()
        self.total = 0

    def append(self, item):
        self.total += 1
        if len(self) < max(5, MAX_PATHS, MAX_EXAMPLES):
            super().append(item)


# Validación de VALORES aria-* (estilo axe aria-valid-attr-value)
_ARIA_BOOL = {'aria-hidden', 'aria-expanded', 'aria-selected', 'aria-pressed',
              'aria-checked', 'aria-disabled', 'aria-required', 'aria-readonly',
              'aria-multiline', 'aria-multiselectable', 'aria-modal', 'aria-grabbed',
              'aria-atomic', 'aria-busy'}
_ARIA_INT = {'aria-level', 'aria-posinset', 'aria-setsize', 'aria-colcount',
             'aria-rowcount', 'aria-colindex', 'aria-rowindex', 'aria-colspan',
             'aria-rowspan'}
_ARIA_NUM = {'aria-valuenow', 'aria-valuemin', 'aria-valuemax'}
_ARIA_TOKENS = {
    'aria-sort': {'ascending', 'descending', 'none', 'other'},
    'aria-current': {'page', 'step', 'location', 'date', 'time', 'true', 'false', ''},
    'aria-autocomplete': {'inline', 'list', 'both', 'none', ''},
    'aria-live': {'off', 'polite', 'assertive'},
    'aria-orientation': {'horizontal', 'vertical', 'undefined'},
    'aria-haspopup': {'false', 'true', 'menu', 'listbox', 'tree', 'grid', 'dialog', ''},
    'aria-invalid': {'false', 'true', 'grammar', 'spelling', ''},
    # listas: se validan token a token
    'aria-relevant': {'additions', 'removals', 'text', 'all'},
    'aria-dropeffect': {'copy', 'move', 'link', 'execute', 'popup', 'none'},
}
_ARIA_TOKEN_LISTS = frozenset(('aria-relevant', 'aria-dropeffect'))
# Attribute tokens are lowercased before validation. Avoid Python-only
# float spellings (nan, inf, digit separators and non-ASCII digits).
_ARIA_NUMBER = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:e[+-]?[0-9]+)?')
_INT_VALUE = re.compile(r'-?[0-9]+')
# los enteros empiezan en 1 (posición, nivel, índice y extensión de celda); el
# -1 de los tres totales significa «desconocido» (WAI-ARIA 1.2 §6.5)
_ARIA_INT_MIN = {'aria-level': 1, 'aria-posinset': 1, 'aria-colindex': 1, 'aria-rowindex': 1,
                 'aria-colspan': 1, 'aria-rowspan': 1, 'aria-setsize': -1,
                 'aria-colcount': -1, 'aria-rowcount': -1}
_ARIA_IDREFS = {'aria-labelledby', 'aria-describedby', 'aria-errormessage', 'aria-details'}
# referencias cuya validez depende de las demás y del estado del control
_ARIA_LINK_REFS = frozenset(('aria-controls', 'aria-activedescendant', 'aria-owns',
                             'aria-flowto'))
# atributos cuyo tipo tristate aún incluye 'undefined' en ARIA (casos 6a7281)
_ARIA_BOOL_UNDEFINED = {'aria-expanded', 'aria-selected', 'aria-grabbed'}

# ── Tablas de la especificación para las reglas ACT de roles y atributos ──────
# Estados y propiedades definidos en WAI-ARIA 1.2 (§6: 48 atributos). Los otros
# dos documentos que la regla 5f99a7 agrupa como «WAI-ARIA specifications»
# (Graphics ARIA 1.0 y DPUB ARIA 1.0) solo definen roles, ningún aria-*.
_ARIA_ATTRS = frozenset('''aria-activedescendant aria-atomic aria-autocomplete aria-busy
    aria-checked aria-colcount aria-colindex aria-colspan aria-controls aria-current
    aria-describedby aria-details aria-disabled aria-dropeffect aria-errormessage
    aria-expanded aria-flowto aria-grabbed aria-haspopup aria-hidden aria-invalid
    aria-keyshortcuts aria-label aria-labelledby aria-level aria-live aria-modal
    aria-multiline aria-multiselectable aria-orientation aria-owns aria-placeholder
    aria-posinset aria-pressed aria-readonly aria-relevant aria-required
    aria-roledescription aria-rowcount aria-rowindex aria-rowspan aria-selected
    aria-setsize aria-sort aria-valuemax aria-valuemin aria-valuenow aria-valuetext'''.split()) | frozenset((
    # …más los seis que añade el borrador WAI-ARIA 1.3 (Working Draft, 4-jun-2026).
    # La regla fija 1.2, pero no son erratas: son atributos reales del W3C (sus
    # propias reglas ACT más recientes los usan) y acusarlos sería un falso positivo.
    # aria-actions (objetos de acción, idrefs global): ronda 34, replay axe 4.14.1,
    # la declara lib/standards/aria-attrs.js de axe (idrefs, global, allowEmpty).
    'aria-braillelabel', 'aria-brailleroledescription', 'aria-colindextext',
    'aria-description', 'aria-rowindextext', 'aria-actions'))
# Estados y propiedades globales (WAI-ARIA 1.2 §6.5; la lista es la misma en
# 1.1 §6.4): sobre un elemento marcado como decorativo obligan al agente a
# exponerlo con su rol implícito (resolución de conflictos de roles
# presentacionales, ACT 46ca7f).
_ARIA_GLOBAL = frozenset('''aria-atomic aria-busy aria-controls aria-current aria-describedby aria-details
    aria-disabled aria-dropeffect aria-errormessage aria-flowto aria-grabbed aria-haspopup
    aria-hidden aria-invalid aria-keyshortcuts aria-label aria-labelledby aria-live
    aria-owns aria-relevant aria-roledescription'''.split())
# Estados y propiedades REQUERIDOS por rol: WAI-ARIA 1.2, tabla de
# características de cada rol (fila «Required States and Properties» más los
# heredados marcados «(required)»: menuitemradio hereda aria-checked y treeitem
# aria-selected). Queda fuera option → aria-selected porque tiene valor
# implícito (false): la regla 4e8ab6 lo exime.
_ROLE_REQUIRED = {
    'checkbox': ('aria-checked',), 'combobox': ('aria-controls', 'aria-expanded'),
    'heading': ('aria-level',), 'menuitemcheckbox': ('aria-checked',),
    'menuitemradio': ('aria-checked',), 'meter': ('aria-valuenow',),
    'radio': ('aria-checked',), 'scrollbar': ('aria-controls', 'aria-valuenow'),
    'separator': ('aria-valuenow',), 'slider': ('aria-valuenow',),
    'switch': ('aria-checked',), 'treeitem': ('aria-selected',),
}
# El atributo nativo que provee el estado ARIA cumple el requisito (WAI-ARIA 1.2
# §5.2.2; mapeos de HTML-AAM 3.6): checked → aria-checked en input checkbox y
# radio; value → aria-valuenow en los input de texto, fecha, número y rango y
# en meter/progress; list → aria-controls; selected → aria-selected en option;
# open → aria-expanded en details.
_HOST_PROVIDES = {
    'aria-checked': lambda tag, a: tag == 'input' and (a.get('type') or 'text').lower() in ('checkbox', 'radio'),
    'aria-valuenow': lambda tag, a: bool((a.get('value') or '').strip()) and (
        (tag == 'input' and (a.get('type') or 'text').lower() not in (
            'button', 'checkbox', 'hidden', 'image', 'radio', 'reset', 'submit'))
        or tag in ('meter', 'progress')),
    'aria-selected': lambda tag, a: tag == 'option',
    'aria-controls': lambda tag, a: tag == 'input' and bool((a.get('list') or '').strip()),
    'aria-expanded': lambda tag, a: tag == 'details',
}


def _no_host_attr(tag, attrs):
    """Estado ARIA sin atributo nativo que lo provea."""
    return False


def _href_present(attrs):
    """¿El atributo href EXISTE? HTML distingue ausente de vacío: un
    <a href=""> es un hipervínculo a la URL del documento; un <a> sin
    atributo es un ancla pura. Las reglas que miran la semántica de enlace
    deben usar esta función, nunca la verdad booleana del valor."""
    # Un atributo booleano escrito sin valor llega como {'href': None};
    # 'in' es la ÚNICA prueba fiel de presencia (F01/F02, 2ª auditoría).
    return 'href' in attrs


# Roles cuyos hijos se presentan como decorativos: WAI-ARIA 1.2 «Children
# Presentational: True», la misma lista del fondo de la regla ACT 307n5z.
_PRESENTATIONAL_CHILDREN = frozenset('''button checkbox img menuitemcheckbox menuitemradio meter
    option progressbar radio scrollbar separator slider switch tab'''.split())
# Roles del módulo Graphics ARIA 1.0: válidos según el glosario ACT.
_GRAPHICS_ROLES = frozenset(('graphics-document', 'graphics-object', 'graphics-symbol'))
# Rol implícito de los elementos que importan a las reglas de roles ACT (HTML-AAM
# 3.5): los que tienen estados requeridos o hijos presentacionales.
_IMPLICIT_ROLE = {'button': 'button', 'hr': 'separator', 'meter': 'meter', 'img': 'img',
                  'option': 'option', 'progress': 'progressbar', 'h1': 'heading',
                  'h2': 'heading', 'h3': 'heading', 'h4': 'heading', 'h5': 'heading',
                  'h6': 'heading'}
_INPUT_ROLE = {'button': 'button', 'submit': 'button', 'reset': 'button', 'image': 'button',
               'checkbox': 'checkbox', 'radio': 'radio', 'range': 'slider',
               'number': 'spinbutton'}
_INPUT_TEXTUAL = frozenset(('text', 'search', 'tel', 'url', 'email'))
_HTML_TABINDEX_RX = re.compile(r'[\t\n\f\r ]*([+-]?[0-9]+)')


def _role_known(role):
    return role in _ROLES_ARIA or role.startswith('doc-') or role in _GRAPHICS_ROLES


def _explicit_role(attrs):
    """Rol semántico explícito: el primer token VÁLIDO del atributo role (glosario
    ACT); None si no hay atributo o ningún token es válido."""
    for token in (attrs.get('role') or '').strip().lower().split():
        if _role_known(token):
            return token
    return None


def _implicit_role(tag, attrs):
    """Rol implícito (HTML-AAM 3.5) de los elementos de la tabla de arriba; None si
    el elemento no tiene ninguno de esos roles."""
    if tag == 'input':
        kind = (attrs.get('type') or 'text').strip().lower()
        if kind in _INPUT_TEXTUAL and attrs.get('list'):
            return 'combobox'        # con origen de sugerencias es un combobox
        return _INPUT_ROLE.get(kind)
    if tag == 'select':
        return _implicit_context(tag, attrs) or 'combobox'
    return _IMPLICIT_ROLE.get(tag)


# ── ACT 5c01ea: estado o propiedad ARIA permitido en el rol del elemento ──────
# Regla PROPUESTA. Solo se miran los atributos de esta tabla: el resto de estados
# y propiedades no globales queda sin comprobar (no se acusa). Los globales
# (_ARIA_GLOBAL) los admite cualquier rol. aria-sort: WAI-ARIA 1.2 lo limita a
# columnheader y rowheader. aria-orientation: los roles que lo listan 1.2
# (scrollbar, select, separator, slider, tablist, tree) más los que añade 1.3 y
# la tabla del motor de referencia (combobox, listbox, menu, menubar, radiogroup,
# toolbar, treegrid) — se cita la UNIÓN para no acusar un uso que alguna de las
# dos versiones permite. El valor del atributo no se mira: la regla no lo valora.
_ARIA_ATTR_ROLES = {
    'aria-sort': frozenset(('columnheader', 'rowheader')),
    'aria-orientation': frozenset(('combobox', 'listbox', 'menu', 'menubar', 'radiogroup',
                                   'scrollbar', 'select', 'separator', 'slider', 'tablist',
                                   'toolbar', 'tree', 'treegrid')),
}
# Elementos SIN rol implícito (HTML-AAM 3.5): solo admiten estados y propiedades
# globales. Quedan fuera, y nunca se acusan, los que dependen del contexto
# (section, aside, header, footer, form, td, th, menu), los SVG, los custom
# elements y cualquier etiqueta que no esté en una de las dos tablas.
_HTML_NO_ROLE = frozenset('''div span p audio video canvas embed iframe object label figcaption
    blockquote pre dl address small b i em strong u s mark abbr cite q code kbd samp var sub
    sup br wbr time data hgroup center font big tt ins del bdi bdo nobr caption'''.split())
# Rol implícito FIJO, fuera de _IMPLICIT_ROLE (la tabla de las reglas de roles)
_IMPLICIT_ROLE_FIXED = {'article': 'article', 'nav': 'navigation', 'main': 'main',
                        'ul': 'list', 'ol': 'list', 'li': 'listitem', 'table': 'table',
                        'dialog': 'dialog', 'fieldset': 'group', 'details': 'group',
                        'textarea': 'textbox', 'optgroup': 'group', 'output': 'status',
                        'search': 'search', 'figure': 'figure'}

# ── 4.1.2: elementos a los que su rol PROHÍBE dar nombre ─────────────────────
# WAI-ARIA 1.2, «Name from author: prohibited»: el agente de usuario descarta el
# aria-label o aria-labelledby, y el nombre que quiso dar quien desarrolló no
# llega a ningún lector de pantalla.
_NAME_PROHIBITED_ROLES = frozenset('''caption code deletion emphasis generic insertion mark
    paragraph strong subscript superscript suggestion'''.split())
# Etiquetas sin rol implícito, o con uno que prohíbe nombre (HTML-AAM 3.5:
# caption; dd es definition; del y s, deletion; em, emphasis; ins y u, insertion;
# code, mark, strong, sub, sup). a y area solo sin href: con él son un enlace.
# No están, y nunca se acusan, las que tienen un rol que admite nombre ni los
# custom elements (pueden definir el suyo con ElementInternals).
_NAME_PROHIBITED_TAGS = frozenset('''a area abbr b bdi bdo caption cite code data dd del div em
    figcaption i ins kbd label legend mark p pre q rt s samp small span strong sub sup
    time u var'''.split())


# Roles con nombre accesible OBLIGATORIO (WAI-ARIA 1.2, «Accessible Name
# Required») que no son campos ni controles de la pila: entran en la pila de
# controles para exigirles nombre. En los dos primeros el nombre solo puede
# venir del autor: el contenido de un progressbar o de un meter no lo nombra.
_NAME_REQUIRED_CONTROLS = frozenset(('progressbar', 'meter', 'tab', 'tooltip', 'slider',
                                     'menuitemcheckbox', 'menuitemradio', 'option'))
_AUTHOR_ONLY_NAME = frozenset(('progressbar', 'meter'))
_REQUIRED_NAMED_ROLES = _NAME_REQUIRED_CONTROLS.union(
    _ROLE_FIELDS, ('button', 'link', 'img', 'menuitem', 'heading', 'treeitem',
                   'dialog', 'alertdialog', 'radiogroup', 'scrollbar', 'region'))


def _name_prohibited(tag, attrs, stack):
    """True si el rol del elemento prohíbe nombrarlo con aria-label o
    aria-labelledby (4.1.2). Con rol explícito manda su primer token válido:
    role="foo dialog" es un diálogo y role="foo bar" no tiene rol. Sin rol, un
    ancestro con rol de control (botón, enlace…) absorbe el nombre del hijo y
    no se acusa; cualquier otro ancestro con rol, o ninguno, deja el elemento
    como generic."""
    explicit = _explicit_role(attrs)
    if explicit:
        return explicit in _NAME_PROHIBITED_ROLES
    if tag not in _NAME_PROHIBITED_TAGS or '-' in tag:
        return False
    if tag in ('a', 'area') and _href_present(attrs):
        return False
    for _atag, _a, _, _ in reversed(stack):
        if (_a.get('role') or '').strip():
            _first = _explicit_role(_a)
            if _first in (None, 'none', 'presentation'):
                continue
            return _first not in _PRESENTATIONAL_CHILDREN
        if _atag in ('button', 'summary') or (_atag == 'a' and _href_present(_a)) \
                or (_atag == 'input' and (_a.get('type') or '').strip().lower() in (
                    'button', 'submit', 'reset', 'image')):
            return False
    return True


def _naming_example(tag, attrs):
    """div[role=paragraph][aria-label], p[aria-labelledby]: el elemento y los
    dos atributos que lo nombran."""
    _role = _explicit_role(attrs)
    _names = ''.join('[%s]' % _k for _k in ('aria-label', 'aria-labelledby')
                     if (attrs.get(_k) or '').strip())
    return '%s[role=%s]%s' % (tag, _role, _names) if _role else tag + _names


def _attr_not_permitted(tag, attrs):
    """Atributo de _ARIA_ATTR_ROLES que el rol semántico del elemento no admite
    (ACT 5c01ea): (atributo, rol explícito o None). None si lo admite o si el rol no
    se sabe con certeza: rol explícito none/presentation (resolución de conflictos
    de roles) o de otro módulo, un role sin ningún token válido, o un rol implícito
    que depende del contexto."""
    hits = [attr for attr in _ARIA_ATTR_ROLES if attr in attrs]
    if not hits:
        return None
    explicit = _explicit_role(attrs)
    if explicit is not None:
        if explicit not in _ROLES_ARIA or explicit in ('none', 'presentation'):
            return None
        role = explicit
    elif (attrs.get('role') or '').strip():
        return None        # role="foo": ningún token válido, no se sabe qué aplica el agente
    elif tag == 'img' and 'alt' in attrs and not (attrs.get('alt') or '').strip():
        return None        # decorativo: fuera del árbol de accesibilidad
    elif tag in ('a', 'area'):
        role = 'link' if _href_present(attrs) else None
    elif tag in _IMPLICIT_ROLE_FIXED:
        role = _IMPLICIT_ROLE_FIXED[tag]
    elif tag in _HTML_NO_ROLE:
        role = None
    elif tag in _IMPLICIT_ROLE or tag in ('input', 'select'):
        role = _implicit_role(tag, attrs)
        if role is None:
            return None    # input de un tipo sin rol en la tabla: no se sabe
    else:
        return None
    for attr in hits:
        if role not in _ARIA_ATTR_ROLES[attr]:
            return attr, explicit
    return None


def _bounded_attribute_int(raw):
    """Validated decimal input. Saturate beyond 18 significant digits for comparisons."""
    start = int(raw[0] in '+-')
    if len(raw) - start > 18:
        while start < len(raw) and int(raw[start]) == 0:
            start += 1
        if len(raw) - start > 18:
            return -10**18 if raw.startswith('-') else 10**18
        value = int(raw[start:] or '0')
        return -value if raw.startswith('-') else value
    return int(raw)


def _numeric_example(raw):
    return raw if len(raw) <= 32 else raw[:16] + '…' + raw[-16:]


def _tabindex_value(attrs):
    """Valor de tabindex según las reglas de parseo de enteros del HTML; None si
    falta el atributo o no parsea."""
    match = _HTML_TABINDEX_RX.match(attrs.get('tabindex') or '')
    return _bounded_attribute_int(match.group(1)) if match else None


def _is_native_focusable(tag, attrs):
    """Control nativo que recibe foco (no deshabilitado, sin type=hidden)."""
    kind = (attrs.get('type') or 'text').lower()
    return (tag in ('button', 'select', 'textarea', 'summary', 'iframe')
            or (tag in ('a', 'area') and _href_present(attrs))
            or (tag == 'input' and kind != 'hidden')
            or (tag in ('video', 'audio') and 'controls' in attrs))


def _disabled_attr(tag, attrs):
    """Only native controls support disabled here. ARIA roles do not add support."""
    return 'disabled' in attrs and tag in (
        'button', 'input', 'textarea', 'select', 'option', 'optgroup', 'fieldset')


def _is_focusable(tag, attrs):
    """¿Puede recibir el foco (glosario ACT)? Está en la navegación secuencial o
    tiene un tabindex de valor no nulo —el negativo también cuenta: se le puede
    dar foco por script o con el puntero—."""
    return not _disabled_attr(tag, attrs) and (
        _tabindex_value(attrs) is not None or _is_native_focusable(tag, attrs))


def _in_tab_order(tag, attrs):
    """¿Está en la navegación secuencial por tab? Control nativo no deshabilitado
    o tabindex ≥ 0. El tabindex negativo NO cuenta: es el foco programático de
    los componentes (role="presentation" tabindex="-1" de React Aria) y no
    cambia nada para quien usa el lector."""
    return not _disabled_attr(tag, attrs) and (
        _is_native_focusable(tag, attrs)
        or (_tabindex_value(attrs) is not None and _tabindex_value(attrs) >= 0))


# ── 1.3.4: bloqueo de orientación por CSS (ACT b33eff) ───────────────────────
# La página no debe quedar girada 90° en una orientación respecto a la otra:
# html o body con la propiedad `rotate`, o `transform` con una función de giro
# (rotate, rotateZ, rotate3d, matrix, matrix3d), DENTRO de un @media que prueba
# la característica orientation. La rotación relativa es la diferencia entre lo
# que gira en portrait y en landscape (lo incondicional y el estilo en línea
# cuentan en las dos). Lo que solo se decide renderizando NO se acusa: hojas
# externas, tamaños, var()/calc(), y cualquier elemento que no sea html o body
# (un icono que gira al cambiar la orientación no es un bloqueo).
_ORIENTATION_MEDIA_RX = re.compile(r'\(\s*orientation\s*:\s*[\'"]?(portrait|landscape)\b', re.I)
_CSS_STRING_RX = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.S)
_CSS_COMPOUND_RX = re.compile(r'\*|[a-zA-Z][\w-]*|[.#][\w-]+|:root\b')
_CSS_ANGLE_RX = re.compile(r'([+-]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)(deg|grad|rad|turn)?', re.I)
_CSS_ANGLE_UNITS = {'deg': 1.0, 'grad': 0.9, 'rad': 180.0 / math.pi, 'turn': 360.0}
_CSS_FUNC_RX = re.compile(r'([-\w]+)\s*\(\s*([^()]*)\s*\)', re.S)
_CSS_UNKNOWN_FN = ('var(', 'calc(', 'env(', 'attr(', 'min(', 'max(', 'clamp(')
_ORIENTATION_TOLERANCE_DEG = 0.5     # 1.5708rad son 89,9998°
_ORIENTATION_TRACKED = ('transform', 'rotate', 'display', 'visibility')


def _css_angle_deg(text):
    """Ángulo CSS → grados; None si no se puede saber sin renderizar."""
    match = _CSS_ANGLE_RX.fullmatch((text or '').strip().lower())
    if not match:
        return None
    number, unit = float(match.group(1)), match.group(2)
    if not math.isfinite(number):       # 1e999: desborda; no es un ángulo utilizable
        return None
    if unit:
        return number * _CSS_ANGLE_UNITS[unit]
    return 0.0 if number == 0 else number     # sin unidad solo vale 0; se toma como grados


def _css_matrix_deg(a, b, c, d):
    """Giro alrededor de Z de una matriz 2D de CSS matrix(a, b, c, d, …): None si
    no es rotación × escala uniforme (reflexión, giro fuera del plano, matriz
    degenerada)."""
    if not all(math.isfinite(v) for v in (a, b, c, d)):
        return None
    first, second = math.hypot(a, b), math.hypot(c, d)
    if not first or not second or abs(first - second) > 1e-6 * max(first, second) \
            or abs(a * c + b * d) > 1e-6 * first * second or a * d - b * c <= 0:
        return None
    return math.degrees(math.atan2(b, a))


def _css_axis_deg(x, y, z, angle_deg):
    """Giro rotate3d(x, y, z, ángulo) proyectado al plano de la pantalla."""
    norm = math.sqrt(x * x + y * y + z * z)
    if not norm:
        return 0.0
    ux, uy, uz = x / norm, y / norm, z / norm
    rad = math.radians(angle_deg)
    # coseno y seno (sen x = cos(x − π/2): el identificador `sin` es español y
    # test_naming lo rechaza)
    cosine, sine, rest = math.cos(rad), math.cos(rad - math.pi / 2), 1.0 - math.cos(rad)
    return _css_matrix_deg(rest * ux * ux + cosine, rest * ux * uy + sine * uz,
                           rest * ux * uy - sine * uz, rest * uy * uy + cosine)


def _css_transform_deg(value):
    """Giro alrededor de Z de un valor de `transform` (suma de sus funciones de
    giro); None si no se puede saber."""
    value = (value or '').strip().lower()
    if value in ('none', 'initial', ''):
        return 0.0
    if any(token in value for token in _CSS_UNKNOWN_FN):
        return None
    total, rest = 0.0, value
    for match in _CSS_FUNC_RX.finditer(value):
        name = match.group(1)
        args = [x for x in re.split(r'[,\s]+', match.group(2).strip()) if x]
        rest = rest.replace(match.group(0), '', 1)
        if name in ('rotate', 'rotatez', 'rotatex', 'rotatey'):
            turn = _css_angle_deg(args[0]) if len(args) == 1 else None
            if turn is not None and name != 'rotate' and name != 'rotatez' \
                    and abs(turn) % 360.0 > _ORIENTATION_TOLERANCE_DEG:
                turn = None          # gira fuera del plano de la pantalla
        elif name == 'rotate3d':
            turn = None
            if len(args) == 4 and _css_angle_deg(args[3]) is not None:
                try:
                    turn = _css_axis_deg(float(args[0]), float(args[1]), float(args[2]),
                                         _css_angle_deg(args[3]))
                except ValueError:
                    turn = None
        elif name in ('matrix', 'matrix3d'):
            size = 6 if name == 'matrix' else 16
            turn = None
            if len(args) == size:
                try:
                    numbers = [float(v) for v in args]
                    turn = _css_matrix_deg(*numbers[:4]) if size == 6 else \
                        _css_matrix_deg(numbers[0], numbers[1], numbers[4], numbers[5])
                except ValueError:
                    turn = None
        elif name.startswith(('translate', 'scale', 'skew', 'perspective')):
            turn = 0.0              # no gira en el plano
        else:
            return None             # función desconocida: no se sabe lo que hace
        if turn is None:
            return None
        total += turn
    return total if not rest.strip() else None


def _css_rotate_prop_deg(value):
    """Giro alrededor de Z de la propiedad `rotate` (none | <ángulo> | eje y
    <ángulo>); None si no se puede saber."""
    tokens = (value or '').lower().replace(',', ' ').split()
    if not tokens or tokens[0] in ('none', 'initial'):
        return 0.0
    if len(tokens) == 1:
        return _css_angle_deg(tokens[0])
    angle = _css_angle_deg(tokens[-1])
    if angle is None:
        return None
    if len(tokens) == 2 and tokens[0] in ('x', 'y', 'z'):
        axis = {'x': (1.0, 0.0, 0.0), 'y': (0.0, 1.0, 0.0), 'z': (0.0, 0.0, 1.0)}[tokens[0]]
    elif len(tokens) == 4:
        try:
            axis = tuple(float(v) for v in tokens[:3])
        except ValueError:
            return None
    else:
        return None
    return _css_axis_deg(axis[0], axis[1], axis[2], angle)


def _css_compound(text):
    """Selector compuesto → (etiqueta, clases, ids, pseudos); None si usa sintaxis
    que el motor estático no sabe atribuir (pseudo-clases salvo :root,
    atributos, pseudo-elementos…)."""
    text = (text or '').strip()
    tag, classes, ids, pseudos, pos = '', set(), set(), set(), 0
    for match in _CSS_COMPOUND_RX.finditer(text):
        if match.start() != pos:
            return None
        token = match.group(0)
        if token.startswith('.'):
            classes.add(token[1:].lower())
        elif token.startswith('#'):
            ids.add(token[1:].lower())
        elif token == ':root':
            pseudos.add('root')
        elif token != '*':
            tag = token.lower()
        pos = match.end()
    return (tag, frozenset(classes), frozenset(ids), frozenset(pseudos)) \
        if pos == len(text) and pos else None


def _css_selector(text):
    """Selector → (especificidad, [(combinador, compuesto)]) con combinadores
    descendiente (' ') e hijo ('>'); None si no se puede evaluar estáticamente."""
    text = (text or '').strip()
    out, combinator, pos = [], '', 0
    while pos < len(text):
        char = text[pos]
        if char in ' \t\n\r\f':
            combinator = combinator or ' '
        elif char == '>':
            if not out:
                return None
            combinator = '>'
        elif char in '+~,[]()':
            return None
        else:
            match = re.match(r'[^ \t\n\r\f>+~]+', text[pos:])
            compound = _css_compound(match.group(0))
            if compound is None or (out and not combinator):
                return None
            out.append((combinator if out else '', compound))
            combinator = ''
            pos += len(match.group(0))
            continue
        pos += 1
    if combinator == '>' or not out:
        return None
    return (sum(len(c[2]) for _, c in out), sum(len(c[1]) + len(c[3]) for _, c in out),
            sum(1 for _, c in out if c[0])), out


def _css_matches(chain, selector):
    """¿El selector casa con el ÚLTIMO elemento de la cadena (raíz → elemento)?
    `:root` solo casa con html."""
    def hit(compound, element):
        tag, classes, ids, pseudos = compound
        if pseudos and element[0] != 'html':
            return False
        return (not tag or tag == element[0]) and classes <= element[1] and ids <= element[2]

    def walk(index, depth):
        combinator, compound = selector[1][index]
        if not hit(compound, chain[depth]):
            return False
        if not index:
            return True
        if combinator == '>':
            return depth > 0 and walk(index - 1, depth - 1)
        return any(walk(index - 1, k) for k in range(depth - 1, -1, -1))

    return len(selector[1]) <= len(chain) and walk(len(selector[1]) - 1, len(chain) - 1)


def _css_rules(css):
    """(selector, declaración, orientación, posición) de una hoja: la orientación
    es None (incondicional) o 'portrait'/'landscape' cuando la declaración vive
    dentro de un @media que prueba la característica orientation; la posición es
    el desplazamiento en la hoja (el orden de fuente decide los empates de la
    cascada). Acepta reglas anidadas y bloques @media/@supports a cualquier
    profundidad —sin recursión: una hoja hostil con miles de llaves no rompe
    nada—; los @keyframes y las sentencias sin bloque se saltan."""
    css = _CSS_STRING_RX.sub('""', _CSS_COMMENT_RX.sub(' ', css or ''))
    css = css.replace('<!--', ' ').replace('-->', ' ')     # hojas dentro de comentarios HTML
    out = []

    def nest(parent, prelude):
        """Selector de una regla anidada respecto a la de su padre ('&')."""
        if not parent:
            return prelude
        if ',' in parent:
            return None
        return prelude.replace('&', parent) if '&' in prelude else parent + ' ' + prelude

    pending = [(css, 0, None, '')]        # (texto, desplazamiento en la hoja, orientación, ámbito)
    while pending:
        text, base, orientation, scope = pending.pop()
        pos, size = 0, len(text)
        while pos < size:
            brace = text.find('{', pos)
            semi = text.find(';', pos)
            if brace < 0 or 0 <= semi < brace:
                # declaración suelta: solo cuenta dentro de una regla (ámbito)
                end = semi + 1 if semi >= 0 else size
                if scope and ':' in text[pos:end]:
                    out.append((scope, text[pos:end], orientation, base + pos))
                pos = end
                continue
            prelude = text[pos:brace].strip()
            end, level = brace + 1, 1
            while end < size and level:
                level += (text[end] == '{') - (text[end] == '}')
                end += 1
            if level:
                # hoja truncada: el bloque llega al final sin cerrarse
                end = size + 1
            body, pos = text[brace + 1:end - 1], min(end, size)
            inner = base + brace + 1
            if not prelude:
                continue        # bloque sin selector: CSS lo descarta ({{ … }})
            elif prelude.startswith('@'):
                prelude = prelude.lower()
                if 'keyframes' in prelude:
                    continue
                found = _ORIENTATION_MEDIA_RX.search(prelude) \
                    if prelude.startswith('@media') else None
                pending.append((body, inner, found.group(1).lower() if found else orientation, scope))
            else:
                scoped = nest(scope, prelude)
                if scoped is not None:
                    pending.append((body, inner, orientation, scoped))
    return out


def _orientation_css_locks(css, root_attrs):
    """Bloqueos de orientación por CSS (ACT b33eff) en html y body →
    [(etiqueta, ejemplo)]. `root_attrs`: html y body → sus atributos."""
    if any('hidden' in a for a in root_attrs.values()):
        return []            # html o body con hidden: no hay nada visible que girar
    roots = {tag: (frozenset((a.get('class') or '').lower().split()),
                   frozenset(x for x in [(a.get('id') or '').strip().lower()] if x))
             for tag, a in root_attrs.items()}
    inline = {tag: a.get('style') or '' for tag, a in root_attrs.items()}
    order = ('html', 'body')
    chains = {tag: [(t, *roots[t]) for t in order[:order.index(tag) + 1] if t in roots]
              for tag in roots}
    candidates = {tag: [] for tag in roots}
    for tag, style in inline.items():
        if tag in candidates:
            # el estilo en línea gana a cualquier selector del autor
            candidates[tag].extend(
                (bool(important), (1 << 20, 0, 0), -1, None, prop, value)
                for prop, (value, important) in _css_declarations(style).items()
                if prop in _ORIENTATION_TRACKED)
    parsed_cache = {}
    for selector, chunk, orientation, position in _css_rules(css):
        low = chunk.lower()
        if not any(prop in low for prop in _ORIENTATION_TRACKED):
            continue
        declarations = [(prop, value, important) for prop, (value, important)
                        in _css_declarations(chunk).items() if prop in _ORIENTATION_TRACKED]
        for part in selector.split(','):
            if part not in parsed_cache:
                parsed_cache[part] = _css_selector(part)
            parsed = parsed_cache[part]
            if parsed is None:
                continue
            for tag, chain in chains.items():
                if _css_matches(chain, parsed):
                    candidates[tag].extend(
                        (bool(important), parsed[0], position, orientation, prop, value)
                        for prop, value, important in declarations)

    def winning(tag, prop, orientation):
        """Declaración que manda en esa orientación: !important, luego
        especificidad, luego posición en la fuente."""
        best = None
        for item in candidates[tag]:
            if item[4] == prop and item[3] in (None, orientation) \
                    and (best is None or item[:3] > best[:3]):
                best = item
        return best

    locks = []
    for tag in roots:
        if not any(item[3] and item[4] in ('transform', 'rotate')
                   for item in candidates[tag]):
            continue        # ningún giro condicionado a la orientación: no aplica
        angles, shown, visible = {}, [], True
        for orientation in ('portrait', 'landscape'):
            display, visibility = winning(tag, 'display', orientation), winning(tag, 'visibility', orientation)
            if (display and display[5].strip().lower() == 'none') \
                    or (visibility and visibility[5].strip().lower() in ('hidden', 'collapse')):
                visible = False
            total = 0.0
            for prop in ('rotate', 'transform'):
                item = winning(tag, prop, orientation)
                if item is None:
                    continue
                turn = _css_rotate_prop_deg(item[5]) if prop == 'rotate' \
                    else _css_transform_deg(item[5])
                if turn is None:
                    total = None
                    break
                total += turn
                if item[3] == orientation:
                    shown.append('%s {%s: %s} @media (orientation: %s)'
                                 % (tag, prop, item[5].strip()[:60], orientation))
            angles[orientation] = total
        if not visible or angles['portrait'] is None or angles['landscape'] is None:
            continue        # oculto o giro indescifrable: no se acusa
        delta = abs(angles['portrait'] - angles['landscape']) % 360.0
        if min(abs(delta - 90.0), abs(delta - 270.0)) <= _ORIENTATION_TOLERANCE_DEG:
            locks.append((tag, shown[0] if shown else tag))
    return locks


CRIT = {
    'es': {
        '1.1.1': '1.1.1 Contenido no textual',
        '1.2.1': '1.2.1 Solo audio y solo vídeo (pregrabado)',
        '1.2.2': '1.2.2 Subtítulos (pregrabado)',
        '1.3.1': '1.3.1 Información y relaciones',
        '1.4.4': '1.4.4 Cambio de tamaño del texto',
        '2.1.1': '2.1.1 Teclado',
        '2.2.1': '2.2.1 Tiempo ajustable',
        '2.4.1': '2.4.1 Evitación de bloques',
        '2.4.2': '2.4.2 Página con título',
        '2.4.3': '2.4.3 Orden del foco',
        '3.1.1': '3.1.1 Idioma de la página',
        '3.2.5': '3.2.5 Cambio a petición',
        '3.3.2': '3.3.2 Etiquetas o instrucciones',
        '1.3.5': '1.3.5 Identificar el propósito de la entrada',
        '2.5.2': '2.5.2 Cancelación del puntero',
        '2.5.3': '2.5.3 Etiqueta en el nombre',
        '3.1.2': '3.1.2 Idioma de las partes',
        '3.3.8': '3.3.8 Autenticación accesible',
        '3.3.1': '3.3.1 Identificación de errores',
        '3.3.4': '3.3.4 Prevención de errores (legal, financiero)',
        '2.4.6': '2.4.6 Encabezados y etiquetas (calidad)',
        '2.1.4': '2.1.4 Atajos de carácter único',
        '2.5.7': '2.5.7 Movimientos de arrastre',
        '3.2.1': '3.2.1 Al recibir foco',
        '3.2.2': '3.2.2 Al recibir entrada',
        '4.1.3': '4.1.3 Mensajes de estado',
        '3.2.6': '3.2.6 Ayuda coherente',
        '1.4.5': '1.4.5 Imágenes de texto',
        '1.4.11': '1.4.11 Contraste no textual',
        '1.4.12': '1.4.12 Espaciado de texto',
        '1.4.13': '1.4.13 Contenido al pasar el foco o el puntero',
        '3.3.3': '3.3.3 Sugerencia ante errores',
        '1.4.2': '1.4.2 Control del audio',
        '1.4.3': '1.4.3 Contraste (mínimo)',
        '2.4.4': '2.4.4 Propósito de los enlaces (en contexto)',
        '4.1.2': '4.1.2 Nombre, función, valor',

        # criterios evaluados por el modo renderizado (a11ydom) — explícitos
        # aquí para que el catálogo sea completo sin depender de import colateral
        '2.4.7': '2.4.7 Foco visible',
        '2.2.2': '2.2.2 Poner en pausa, detener, ocultar',
        '2.5.1': '2.5.1 Gestos de puntero',
        '2.5.4': '2.5.4 Activación por movimiento',
        '1.4.1': '1.4.1 Uso del color',
        '1.3.2': '1.3.2 Secuencia significativa',
        '1.3.3': '1.3.3 Características sensoriales',
        '1.3.4': '1.3.4 Orientación',
        '1.2.3': '1.2.3 Audiodescripción o alternativa media',
        '1.2.5': '1.2.5 Audiodescripción (pregrabado)',
        '3.2.3': '3.2.3 Navegación coherente',
        '3.2.4': '3.2.4 Identificación coherente',
        '2.4.5': '2.4.5 Múltiples vías',
        '2.5.8': '2.5.8 Tamaño del objetivo (mínimo)',
        '1.4.10': '1.4.10 Reflujo',
        '2.1.2': '2.1.2 Sin trampa de teclado',
        '2.4.11': '2.4.11 Foco no ocultado (mínimo)',
        '2.3.3': '2.3.3 Animación de interacciones',
    },
    'en': {
        '1.1.1': '1.1.1 Non-text Content',
        '1.2.1': '1.2.1 Audio-only and Video-only (Prerecorded)',
        '1.2.2': '1.2.2 Captions (Prerecorded)',
        '1.3.1': '1.3.1 Info and Relationships',
        '1.4.4': '1.4.4 Resize Text',
        '2.1.1': '2.1.1 Keyboard',
        '2.2.1': '2.2.1 Timing Adjustable',
        '2.4.1': '2.4.1 Bypass Blocks',
        '2.4.2': '2.4.2 Page Titled',
        '2.4.3': '2.4.3 Focus Order',
        '3.1.1': '3.1.1 Language of Page',
        '3.2.5': '3.2.5 Change on Request',
        '3.3.2': '3.3.2 Labels or Instructions',
        '1.3.5': '1.3.5 Identify Input Purpose',
        '2.5.2': '2.5.2 Pointer Cancellation',
        '2.5.3': '2.5.3 Label in Name',
        '3.1.2': '3.1.2 Language of Parts',
        '3.3.8': '3.3.8 Accessible Authentication',
        '3.3.1': '3.3.1 Error Identification',
        '3.3.4': '3.3.4 Error Prevention (Legal, Financial)',
        '2.4.6': '2.4.6 Headings and Labels (quality)',
        '2.1.4': '2.1.4 Character Key Shortcuts',
        '2.5.7': '2.5.7 Dragging Movements',
        '3.2.1': '3.2.1 On Focus',
        '3.2.2': '3.2.2 On Input',
        '4.1.3': '4.1.3 Status Messages',
        '3.2.6': '3.2.6 Consistent Help',
        '1.4.5': '1.4.5 Images of Text',
        '1.4.11': '1.4.11 Non-text Contrast',
        '1.4.12': '1.4.12 Text Spacing',
        '1.4.13': '1.4.13 Content on Hover or Focus',
        '3.3.3': '3.3.3 Error Suggestion',
        '1.4.2': '1.4.2 Audio Control',
        '1.4.3': '1.4.3 Contrast (Minimum)',
        '2.4.4': '2.4.4 Link Purpose (In Context)',
        '4.1.2': '4.1.2 Name, Role, Value',

        '2.4.7': '2.4.7 Focus Visible',
        '2.2.2': '2.2.2 Pause, Stop, Hide',
        '2.5.1': '2.5.1 Pointer Gestures',
        '2.5.4': '2.5.4 Motion Actuation',
        '1.4.1': '1.4.1 Use of Color',
        '1.3.2': '1.3.2 Meaningful Sequence',
        '1.3.3': '1.3.3 Sensory Characteristics',
        '1.3.4': '1.3.4 Orientation',
        '1.2.3': '1.2.3 Audio Description or Media Alternative',
        '1.2.5': '1.2.5 Audio Description (Prerecorded)',
        '3.2.3': '3.2.3 Consistent Navigation',
        '3.2.4': '3.2.4 Consistent Identification',
        '2.4.5': '2.4.5 Multiple Ways',
        '2.5.8': '2.5.8 Target Size (Minimum)',
        '1.4.10': '1.4.10 Reflow',
        '2.1.2': '2.1.2 No Keyboard Trap',
        '2.4.11': '2.4.11 Focus Not Obscured (Minimum)',
        '2.3.3': '2.3.3 Animation from Interactions',
    },
    # A-04 (auditoría 24-dic): nombres oficiales de la traducción AUTORIZADA
    # del W3C (WCAG22-pt-BR, Ceweb.br), copiados exactos — sin normalización
    # a mano. El fallback de idioma desconocido pasa a inglés, que es lo que
    # docs/i18n.md siempre prometió (antes caía a español en silencio).
    'pt-BR': {
        '1.1.1': '1.1.1 Conteúdo Não Textual',
        '1.2.1': '1.2.1 Apenas Áudio e Apenas Vídeo (Pré-gravado)',
        '1.2.2': '1.2.2 Legendas (Pré-Gravadas)',
        '1.2.3': '1.2.3 Audiodescrição ou Mídia Alternativa (Pré-gravada)',
        '1.2.5': '1.2.5 Audiodescrição (Pré-gravada)',
        '1.3.1': '1.3.1 Informações e Relações',
        '1.3.2': '1.3.2 Sequência com Significado',
        '1.3.3': '1.3.3 Características Sensoriais',
        '1.3.4': '1.3.4 Orientação',
        '1.3.5': '1.3.5 Identificar o Propósito de Entrada',
        '1.4.1': '1.4.1 Uso de Cores',
        '1.4.2': '1.4.2 Controle de Áudio',
        '1.4.3': '1.4.3 Contraste (Mínimo)',
        '1.4.4': '1.4.4 Redimensionar Texto',
        '1.4.5': '1.4.5 Imagens de Texto',
        '1.4.10': '1.4.10 Realinhar',
        '1.4.11': '1.4.11 Contraste Não textual',
        '1.4.12': '1.4.12 Espaçamento de Texto',
        '1.4.13': '1.4.13 Conteúdo em foco por mouse ou teclado',
        '2.1.1': '2.1.1 Teclado',
        '2.1.2': '2.1.2 Sem Bloqueio do Teclado',
        '2.1.4': '2.1.4 Atalhos de teclado por caractere',
        '2.2.1': '2.2.1 Tempo ajustável',
        '2.2.2': '2.2.2 Colocar em Pausa, Parar, Ocultar',
        '2.3.3': '2.3.3 Animação de Interações',
        '2.4.1': '2.4.1 Contornar Blocos',
        '2.4.2': '2.4.2 Página com Título',
        '2.4.3': '2.4.3 Ordem do Foco',
        '2.4.4': '2.4.4 Finalidade do Link (Em contexto)',
        '2.4.5': '2.4.5 Várias Formas',
        '2.4.6': '2.4.6 Cabeçalhos e Rótulos',
        '2.4.7': '2.4.7 Foco Visível',
        '2.4.11': '2.4.11 Foco não Obscurecido (Mínimo)',
        '2.5.1': '2.5.1 Gestos de Acionamento',
        '2.5.2': '2.5.2 Cancelamento de Acionamento',
        '2.5.3': '2.5.3 Rótulo em Nome',
        '2.5.4': '2.5.4 Atuação por Movimento',
        '2.5.7': '2.5.7 Movimentos de arrastar',
        '2.5.8': '2.5.8 Tamanho do Alvo (Mínimo)',
        '3.1.1': '3.1.1 Idioma da Página',
        '3.1.2': '3.1.2 Idioma das Partes',
        '3.2.1': '3.2.1 Em Foco',
        '3.2.2': '3.2.2 Em Entrada',
        '3.2.3': '3.2.3 Navegação Consistente',
        '3.2.4': '3.2.4 Identificação Consistente',
        '3.2.5': '3.2.5 Mudança Mediante Solicitação',
        '3.2.6': '3.2.6 Ajuda Consistente',
        '3.3.1': '3.3.1 Identificação do Erro',
        '3.3.2': '3.3.2 Rótulos ou Instruções',
        '3.3.3': '3.3.3 Sugestão de Erro',
        '3.3.4': '3.3.4 Prevenção de erros (legais, financeiros, de dados)',
        '3.3.8': '3.3.8 Autenticação Acessível (Mínimo)',
        '4.1.2': '4.1.2 Nome, Função, Valor',
        '4.1.3': '4.1.3 Mensagens de Status',
    },
}

T = a11yi18n.pair('audit')  # locales/<lang>.json — community-editable

# Aviso de ventana nueva: texto que lo indica o icono con nombre
_BLANK_HINT = re.compile(r'nueva|nuevo|ventana|pesta|tab\b|window|external|externo|exterior', re.I)

# Widgets de accesibilidad de terceros ("overlays"): detección por dominio del
# script cargado. NO es un fallo WCAG (ningún criterio dice "no uses overlays";
# la posición pública es comunitaria: overlayfactsheet.com) — se reporta como
# dato del informe para la diligencia de compra. Detección ≠ juicio: la página
# puede seguir teniendo fallos reales, y esto no toca score ni findings.
_OVERLAY_WIDGETS = (
    ('accessiBe', ('accessibe.com', 'acsbapp.com')),
    ('UserWay', ('userway.org',)),
    ('AudioEye', ('audioeye.com',)),
    ('EqualWeb', ('equalweb.com',)),
    ("FACIL'ITI", ('facil-iti.com', 'facil-iti.org')),
    # los históricos del sector público (la investigación 17-nov: Birmingham
    # 2010 recomendaba Browsealoud; el linaje overlay va de Browsealoud a las
    # barras modernas) y el resto del overlayfactsheet común
    ('Texthelp (Browsealoud/ReachDeck)', ('texthelp.com', 'browsealoud.com', 'reachdeck.com')),
    ('Recite Me', ('recite.me',)),
    ('User1st', ('user1st.com',)),
    ('UsableNet', ('usablenet.com',)),
    # ronda 18-nov contra overlayfactsheet.com (46 productos nombrados allí;
    # solo entran dominios verificados contra la web oficial de cada vendedor)
    ('Eye-Able', ('eye-able.com',)),
    ('AccessiWay', ('accessiway.com',)),
    ('Equally AI', ('equally.ai',)),
)

# texto de un skip link (es/en/pt/fr — el vocabulario del patrón 3e12e1)
_SKIP_TEXT = re.compile(
    r'skip|jump to|saltar|ir al contenido|ir para o conte[uú]do|passer au contenu', re.I)

# Un select[autofocus] solo cambia el contexto si lleva un script que lo haga
# (el atributo solo no cambia nada). Dos precisiones:
# - El EVENTO que ejecuta el script decide el criterio, como WCAG los separa:
#   al recibir el foco es 3.2.1 (el foco llega solo al cargar); al cambiar la
#   opción, al recibir entrada o al pulsar una tecla es 3.2.2.
# - Solo cuenta un script que CAMBIA el contexto: asignar la URL, navegar,
#   abrir una ventana, enviar o mover el foco. LEER location.href no cambia
#   nada y no es hallazgo.
_FOCUS_EVENT = ('onfocus',)
_INPUT_EVENTS = ('onchange', 'oninput', 'onkeydown', 'onkeyup', 'onkeypress')
_CTX_CHANGE = re.compile(
    r'\blocation(?:\.href)?\s*=(?!=)|\blocation\.(?:replace|assign|reload)\s*\('
    r'|\bwindow\.open\s*\(|\.submit\s*\(|\.focus\s*\(', re.I)

# Joya 5 (oro-extra 3): las doce comprobaciones de alto contraste de Firefox
# (HCMCSSChecklist) traducidas a señales ESTÁTICAS. La walker expone las
# declaraciones que viven dentro de un @media que prueba forced-colors (a
# cualquier profundidad; los @media anidados heredan el contexto del
# ancestro). Solo <style> embebido: una hoja externa no se ve aquí y esa
# limitación va declarada en el informe.
_FORCED_COLOR_PROPS = re.compile(
    r'^-{0,2}(color|background(?:-color)?|border(?:-(?:top|right|bottom|left))?'
    r'-color|outline(?:-color)?|fill|stroke|text-decoration-color|caret-color'
    r'|column-rule-color)\s*:', re.I)
_FORCED_NONSYSTEM = re.compile(
    r'#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(|(?:linear|radial|conic)-gradient\('
    r'|light-dark\(|color-mix\(', re.I)
_FORCED_BLEND_EFFECTS = re.compile(
    r'^-{0,2}(box-shadow|filter|backdrop-filter|opacity|background-image)\s*:', re.I)

def _forced_colors_css(css):
    """[(selector, declaración, prelude @media)] de lo declarado bajo una
    consulta forced-colors. Mismo andamiaje sin recursión que la walker de
    orientación: hojas hostiles con miles de llaves no rompen nada."""
    css = _CSS_STRING_RX.sub('""', _CSS_COMMENT_RX.sub(' ', css or ''))
    css = css.replace('<!--', ' ').replace('-->', ' ')
    out = []
    pending = [(css, None, '')]          # (texto, prelude forced vigente, ámbito)
    while pending:
        text, forced, scope = pending.pop()
        pos, size = 0, len(text)
        while pos < size:
            brace = text.find('{', pos)
            semi = text.find(';', pos)
            if brace < 0 or 0 <= semi < brace:
                end = semi + 1 if semi >= 0 else size
                if forced and scope and ':' in text[pos:end]:
                    out.append((scope, text[pos:end].strip(), forced.strip()))
                pos = end
                continue
            prelude = text[pos:brace].strip()
            end, level = brace + 1, 1
            while end < size and level:
                level += (text[end] == '{') - (text[end] == '}')
                end += 1
            if level:
                end = size + 1
            body, pos = text[brace + 1:end - 1], min(end, size)
            if not prelude:
                continue
            if prelude.startswith('@'):
                prelude = prelude.lower()
                if 'keyframes' in prelude:
                    continue
                nxt = prelude if ('@media' in prelude and 'forced-colors' in prelude) else forced
                pending.append((body, nxt, scope))
            else:
                scoped = scope
                if scoped and ',' not in scoped:
                    scoped = (prelude.replace('&', scoped) if '&' in prelude
                              else scoped + ' ' + prelude)
                elif not scoped:
                    scoped = prelude
                if scoped:
                    pending.append((body, forced, scoped))
    return out

# contexto requerido por rol (ARIA 1.2; la misma tabla que la regla
# aria-required-parent del motor de referencia). El ancestro vale por rol
# explícito o por la etiqueta implícita de ese rol. `group` nunca es destino:
# vale como paso intermedio y entonces hace falta el contexto DEL grupo (un
# treeitem en un group solo está bien si el group vive en un tree o en otro
# treeitem del mismo tipo).
_ROLE_PARENTS = {
    'listitem': ('list',),
    'menuitem': ('group', 'menu', 'menubar'),
    'menuitemcheckbox': ('group', 'menu', 'menubar'),
    'menuitemradio': ('group', 'menu', 'menubar'),
    'option': ('group', 'listbox'),
    'tab': ('tablist',),
    'treeitem': ('group', 'tree'),
}
_IMPLICIT_PARENT = {'list': ('ul', 'ol'), 'menu': ('menu',)}
# roles para los que, dentro de un group, un ancestro del MISMO rol cierra el
# contexto (un treeitem carpeta agrupa sus hijos en un group)
_OWN_GROUP_ROLE = {'treeitem'}
_IMPLICIT_CONTEXT = {tag: role for role, tags in _IMPLICIT_PARENT.items() for tag in tags}
_HTML_UNSIGNED_INTEGER = re.compile(r'[\t\n\f\r ]*\+?([0-9]+)')
# Roles con contexto requerido que un <script> mete en una RAÍZ SOMBRA: lo que
# recibe `raiz.innerHTML = '…'` es hijo del anfitrión en el flat tree, y el
# anfitrión solo se sabe si el script lo busca por su id. Con cualquier otra
# forma de inyectar no se sabe a qué árbol llega: no se acusa (ACT ff89c9).
_RE_SHADOW_ROOT = re.compile(r'\b(\w+)\s*=\s*(\w+)\.attachShadow\s*\(')
_RE_RUNTIME_ROLE = re.compile(r'''\.setAttribute\s*\(\s*["']role["']|\.role\s*=[^=]''')
_RE_ROLE_MARKUP = re.compile(r'''\brole\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))''', re.I)


def _implicit_context(tag, attrs):
    if tag == 'select':
        if 'multiple' in attrs:
            return 'listbox'
        size = _HTML_UNSIGNED_INTEGER.match(attrs.get('size') or '')
        if size and size.group(1).lstrip('0') not in ('', '1'):
            return 'listbox'
    return _IMPLICIT_CONTEXT.get(tag)


def _shadow_injected_roles(script):
    """[(id del anfitrión, roles con contexto requerido)] que un <script> inyecta
    en una raíz sombra, cuando el anfitrión se resuelve por su id estático."""
    if 'attachShadow' not in script or 'innerHTML' not in script:
        return []
    if _RE_RUNTIME_ROLE.search(script):
        return []     # un rol puesto en ejecución cambia el árbol: no se sabe
    out = []
    for root, host in _RE_SHADOW_ROOT.findall(script):
        m = re.search(r'\b%s\s*=\s*document\s*\.\s*(?:querySelector|getElementById)'
                      r'\s*\(\s*["\']#?([\w-]+)["\']' % re.escape(host), script)
        if not m:
            continue
        roles = []
        for literal in re.finditer(re.escape(root) + r'\s*\.\s*innerHTML\s*=\s*'
                                   r'(["\'`])(.*?)\1', script, re.S):
            for _q1, _q2, _q3 in _RE_ROLE_MARKUP.findall(literal.group(2)):
                role = _explicit_role({'role': _q1 or _q2 or _q3 or ''})
                if role in _ROLE_PARENTS and role not in roles:
                    roles.append(role)
        if roles:
            out.append((m.group(1), roles))
    return out


class _RoleContext:
    __slots__ = ('role', 'element_id', 'parent', 'opaque')

    def __init__(self, role, element_id, parent):
        self.role = role
        self.element_id = element_id
        self.parent = parent
        # nodo con rol PROPIO en el árbol de accesibilidad (los hijos son hijos
        # suyos, no del ancestro); False en los transparentes (ACT ff89c9)
        self.opaque = bool(role) and role not in ('none', 'presentation')


def _ctx_opaque(tag, a, role):
    """¿El elemento es un nodo con rol propio en el árbol de accesibilidad? Lo es
    quien tiene un rol explícito que no es none/presentation; quien se marca como
    decorativo pero lleva un aria-* global o tabindex (la resolución de conflictos
    de roles le devuelve el implícito); y el genérico que el agente expone porque
    carga atributos (un div aria-live entre una lista y su listitem rompe la
    relación). Un div desnudo no se expone: es transparente y no se acusa."""
    if role:
        if role not in ('none', 'presentation'):
            return True
    return any(k in _ARIA_GLOBAL for k in a) or _tabindex_value(a) is not None

# encabezados cortos legítimos (acrónimos y términos técnicos): «FAQ», «API»…
_SHORT_HEADINGS = {'FAQ', 'API', 'CSS', 'SVG', 'APP', 'MAP', 'EN', 'DE', 'ES', 'PT', 'FR',
                   'IT', 'UI', 'UX', 'ID', 'TV', 'HR', 'PR', 'AI', 'PC', 'OK', '3D',
                   'IOS', 'OS', 'GB', 'MB', 'KB', 'PDF', 'RSS', 'URL', 'WWW', 'XML',
                   'HTTP', 'FAQS', 'BLOG', 'HOME', 'INICIO', 'NOTAS', 'AGENDA'}


def _t(lang, key, n=None):
    """Message by key; `{"one","other"}` entries resolve via the locale's
    CLDR plural rule when the caller passes the count."""
    value = T.get(lang, T['en']).get(key, key)
    return a11yi18n.plural_entry(value, lang, n) if n is not None else value


def _crit(lang, code):
    return CRIT.get(lang, CRIT['en'])[code]


# ── 1.4.12 text spacing (ACT 24afc2/78fd32/9e45ec) ──────────────────────────
# Un !important EN LÍNEA impide al usuario re-espaciar el texto con su hoja de
# estilos — pero solo incumple 1.4.12 si el valor ya es más estrecho que el
# mínimo del criterio: letter-spacing ≥ 0,12em, word-spacing ≥ 0,16em y
# line-height ≥ 1,5 veces el tamaño de la letra. Lo que el HTML estático no
# puede saber (ex, ch, vw…; un tamaño de letra que depende de una hoja externa
# o de un selector que no se sabe si casa) NO se acusa.
_SPACING_MIN = {'letter-spacing': 0.12, 'word-spacing': 0.16, 'line-height': 1.5}
_CSS_NUMBER = r'[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:e[-+]?\d+)?'
_CSS_LENGTH_RX = re.compile('(' + _CSS_NUMBER + r')(px|pt|pc|in|cm|mm|q|em|rem|'
                            r'ex|ch|vw|vh|vmin|vmax|%)?')
_CSS_UNIT_PX = {'px': 1.0, 'pt': 4 / 3, 'pc': 16.0, 'in': 96.0,
                'cm': 96 / 2.54, 'mm': 96 / 25.4, 'q': 96 / 101.6}
_DEFAULT_FONT_PX = 16.0        # tamaño inicial del navegador si nada lo declara
# la hoja del agente fija el tamaño de estas etiquetas: factor exacto (em) o
# desconocido (smaller/larger, monoespaciada: depende del navegador)
_UA_FONT_FACTOR = {'h1': 2.0, 'h2': 1.5, 'h3': 1.17, 'h5': 0.83, 'h6': 0.67}
_UA_FONT_UNKNOWN = frozenset(('small', 'sub', 'sup', 'big', 'code', 'kbd', 'samp',
                              'pre', 'tt', 'button', 'xmp'))
_CSS_COMMENT_RX = re.compile(r'/\*.*?\*/', re.S)
# Start only once per property token, even when a long token has no colon.
_CSS_DECL_RX = re.compile(r'(?<![-a-zA-Z])([-a-zA-Z]+)\s*:\s*([^;]*)')
_CSS_VISIBILITY_RX = re.compile(r'(?:^|;)\s*(display|visibility|content-visibility)\s*:\s*([^;]*)', re.I)
_CSS_IMPORTANT_RX = re.compile(r'!\s*important\s*$', re.I)
_CSS_SIMPLE_RX = re.compile(r'(?:[a-zA-Z][\w-]*)?(?:[.#][\w-]+)*$')
# sin salto de línea posible, el line-height no recorta nada (ACT 78fd32 pide
# un soft wrap break dentro del texto)
_CSS_NOWRAP_RX = re.compile(r'white-space\s*:\s*(?:nowrap|pre)\s*(?:;|$)', re.I)
# texto fuera de la vista (ACT: no es «visible»): posición absoluta o fija con
# top/left lejanos, u opacidad nula — en el propio estilo o en el de un ancestro
_CSS_OFFSCREEN_RX = re.compile(r'position\s*:\s*(?:absolute|fixed)', re.I)
_CSS_FAR_RX = re.compile(r'(?:^|;)\s*(?:top|left)\s*:\s*-\d{3,}', re.I)
_CSS_INVISIBLE_RX = re.compile(r'(?:^|;)\s*opacity\s*:\s*0(?:\.0+)?\s*(?:;|$)', re.I)
# prechequeo barato por nodo de texto: el estilo en línea nombra un spacing
_SPACING_QUICK_RX = re.compile(r'letter-spacing|word-spacing|line-height', re.I)
# ACT 78fd32 solo aplica si el texto tiene un soft wrap break. Dentro de un
# ancho FIJO (longitud absoluta en línea, el propio o el de un ancestro de
# bloque) un texto que cabe no salta de línea aunque cambie el viewport. Cota
# inferior del ancho medio de un carácter en fuentes proporcionales (por debajo
# de las habituales: Times ≈ 0,46em, Arial ≈ 0,55em): si NI ASÍ cabe, hay
# salto seguro; si cabe, no se acusa. Etiquetas en línea por defecto: su
# width no aplica salvo display explícito.
_TEXT_MIN_EM = 0.4
_CSS_INLINE_TAGS = frozenset((
    'a', 'abbr', 'b', 'bdi', 'bdo', 'big', 'br', 'cite', 'code', 'data', 'del',
    'dfn', 'em', 'font', 'i', 'img', 'ins', 'kbd', 'label', 'mark', 'nobr',
    'output', 'q', 's', 'samp', 'small', 'span', 'strong', 'sub', 'sup',
    'time', 'tt', 'u', 'var', 'wbr'))
_CSS_ABS_UNIT_RX = re.compile(r'(px|pt|pc|in|cm|mm|q)$')


def _fixed_width_px(frames):
    """Ancho máximo (px) que el texto no supera sea cual sea el viewport: el
    MENOR width/max-width de longitud absoluta declarado en línea por el propio
    elemento o un ancestro de bloque (ACT 78fd32: sin soft wrap break). None si
    no se puede saber: nada fijo, unidades relativas (%, em, vw…), hoja de
    estilos, o un posicionado absolute/fixed cuyo contenedor es otro."""
    limit = None
    for _fr in frames:
        declarations = _css_declarations(_fr[1].get('style') or '')
        display = (declarations.get('display') or ('', False))[0].strip().lower()
        if _CSS_OFFSCREEN_RX.search('position:' + (declarations.get('position') or ('',))[0]):
            return None
        if display in ('inline', 'contents') \
                or (not display and _fr[0] in _CSS_INLINE_TAGS):
            continue
        for prop in ('width', 'max-width'):
            value = (declarations.get(prop) or ('', False))[0].strip().lower()
            match = _CSS_LENGTH_RX.fullmatch(value) if _CSS_ABS_UNIT_RX.search(value) else None
            if not match:
                continue
            px = float(match.group(1)) * _CSS_UNIT_PX[match.group(2).lower()]
            if limit is None or px < limit:
                limit = px
    return limit


# ACT 7d6734: los roles explícitos que convierten un elemento SVG en contenido
# no textual con nombre exigido. Un <title> hijo nombra al ancestro más cercano
# con uno de estos roles (o al <svg>); lo que cuelga de un contenedor que no se
# renderiza (defs, symbol, pattern…) no entra en el árbol de accesibilidad.
_SVG_NAMED_ROLES = frozenset(('img', 'graphics-document', 'graphics-symbol'))
_SVG_UNRENDERED = frozenset(tag.lower() for tag in (
    'defs', 'symbol', 'pattern', 'mask', 'marker', 'clipPath', 'filter',
    'linearGradient', 'radialGradient', 'view', 'cursor', 'font', 'metadata',
    'style', 'script', 'title', 'desc', 'animate', 'set', 'animateMotion',
    'animateTransform'))


def _own_important_spacing(frames):
    """{prop: valor} que el ÚLTIMO frame de la pila declara EN LÍNEA con
    !important (aplicabilidad de las tres reglas ACT). `inherit !important`
    (o unset) toma la declaración del ancestro más cercano: si esa no es
    important, no hay nada del autor que evaluar."""
    state = {}
    declarations = _css_declarations(frames[-1][1].get('style') or '')
    for prop in _SPACING_MIN:
        declaration = declarations.get(prop)
        depth = len(frames) - 1
        while declaration and declaration[1] \
                and declaration[0].strip().lower() in ('inherit', 'unset'):
            depth -= 1
            declaration = _css_declarations(
                frames[depth][1].get('style') or '').get(prop) if depth >= 0 else None
        if declaration and declaration[1] \
                and not declaration[0].strip().lower().startswith('revert'):
            state[prop] = declaration[0].strip()
    return state


_CSS_GLOBAL_VALUES = frozenset('initial inherit unset revert revert-layer'.split())
_DISPLAY_OUTER = frozenset('inline block run-in'.split())
_DISPLAY_INNER = frozenset('flow flow-root flex grid table ruby math'.split())
_DISPLAY_SINGLE = frozenset((
    'none contents inline-block inline-table inline-flex inline-grid '
    'table-row-group table-header-group table-footer-group table-row table-cell '
    'table-column-group table-column table-caption ruby-base ruby-text '
    'ruby-base-container ruby-text-container -webkit-box -webkit-inline-box '
    '-webkit-flex -webkit-inline-flex -ms-flexbox -ms-inline-flexbox'
).split())


def _valid_visibility_value(prop, value):
    """Filter invalid literals before cascade. Leave substitutions unresolved."""
    value = value.lower()
    if value in _CSS_GLOBAL_VALUES or 'var(' in value or 'env(' in value or '\\' in value:
        return True
    if prop == 'visibility':
        return value in ('visible', 'hidden', 'collapse')
    if prop == 'content-visibility':
        return value in ('visible', 'hidden', 'auto')
    if value in _DISPLAY_SINGLE:
        return True
    tokens = value.split()
    if not 1 <= len(tokens) <= 3:
        return False
    parts = set(tokens)
    inner = parts & _DISPLAY_INNER
    return (len(parts) == len(tokens) and len(parts & _DISPLAY_OUTER) <= 1
            and len(inner) <= 1 and parts <= _DISPLAY_OUTER | _DISPLAY_INNER | {'list-item'}
            and ('list-item' not in parts or inner <= {'flow', 'flow-root'}))


def _css_declarations(style, pattern=_CSS_DECL_RX):
    """Declaraciones de un atributo style o del cuerpo de una regla →
    {propiedad: (valor, important)} con la cascada del mismo origen: gana la
    última, salvo que haya alguna !important (entonces la última importante)."""
    out = {}
    for prop, value in pattern.findall(style or ''):
        prop = prop.lower()
        value = value.strip()
        important = _CSS_IMPORTANT_RX.search(value)
        if important:
            value = value[:important.start()].rstrip()
        if not value:
            continue
        if pattern is _CSS_VISIBILITY_RX and not _valid_visibility_value(prop, value):
            continue
        previous = out.get(prop)
        if previous is None or important or not previous[1]:
            out[prop] = (value, bool(important))
    return out


def _inline_css_visibility(attrs):
    """(display, visibility, content-visibility) resueltos del estilo EN LÍNEA, con comentarios,
    strings y repeticiones saneados. display:none no es restaurable por un
    descendiente; visibility:hidden/collapse SÍ (F03, 2ª auditoría)."""
    if not attrs.get('style'):
        return '', '', ''
    style = attrs['style']
    # Anchor names at declaration boundaries. Retrying an unanchored
    # property match at every byte of a long invalid token is quadratic.
    if '/*' in style:
        style = _CSS_COMMENT_RX.sub(' ', style)
    if '"' in style or "'" in style:
        style = _CSS_STRING_RX.sub('""', style)
    declarations = _css_declarations(style, _CSS_VISIBILITY_RX)
    return (declarations.get('display', ('',))[0].strip().lower(),
            declarations.get('visibility', ('',))[0].strip().lower(),
            declarations.get('content-visibility', ('',))[0].strip().lower())


def _inline_hidden(attrs):
    """Resolve repeated inline declarations before testing visibility."""
    display, visibility, _ = _inline_css_visibility(attrs)
    return display == 'none' or visibility in ('hidden', 'collapse')


def _inline_display_visible(attrs):
    """¿Un estilo EN LÍNEA reabre un contenedor que HTML cierra por defecto?

    Un <dialog> sin open o un [popover] sin defaultopen están display:none
    por la hoja del agente, pero el estilo de autor (origen author) vence a
    la hoja UA: display:block/flex/contents los muestra en el estado inicial.
    display:revert devuelve el valor del agente, así que NO reabre."""
    value = _inline_css_visibility(attrs)[0]
    return (bool(value) and value != 'none'
            and not value.startswith(('revert', 'var(', 'env(')))


def _css_blocks(css, conditional=False):
    """(selector, cuerpo, condicional) de cada regla de una hoja. Lo que está
    dentro de un at-rule con bloque (@media, @supports…) es condicional: no se
    sabe si aplica."""
    out, pos, size = [], 0, len(css)
    while pos < size:
        brace = css.find('{', pos)
        if brace < 0:
            break
        end, depth = brace + 1, 1
        while end < size and depth:
            depth += (css[end] == '{') - (css[end] == '}')
            end += 1
        selector, body = css[pos:brace].strip(), css[brace + 1:end - 1]
        # @import/@charset… son sentencias sin bloque: lo que sigue ya es una regla
        while selector.startswith('@') and ';' in selector:
            selector = selector.split(';', 1)[1].strip()
        if selector.startswith('@'):
            out.extend(_css_blocks(body, True))
        else:
            out.append((selector, body, conditional))
        pos = end
    return out


def _simple_selector(selector):
    """Selector compuesto sin combinadores — 'p.intro#x' → ('p', {'intro'}, 'x');
    None si no es simple (descendiente, pseudo-clase, atributo, *…)."""
    if not selector or not _CSS_SIMPLE_RX.fullmatch(selector):
        return None
    tag = re.match(r'[a-zA-Z][\w-]*', selector)
    id_match = re.search(r'#([\w-]+)', selector)
    return (tag.group(0).lower() if tag else '',
            frozenset(c.lower() for c in re.findall(r'\.([\w-]+)', selector)),
            id_match.group(1).lower() if id_match else '')


def _css_px(value, font_px, root_px):
    """Longitud CSS → px; None si no se puede saber sin renderizar (ex, ch,
    unidades de viewport, calc, palabras clave…). font_px / root_px: tamaño de
    letra del elemento y de la raíz, para em, % y rem."""
    match = _CSS_LENGTH_RX.fullmatch((value or '').strip().lower())
    if not match or font_px is None:
        return None
    number, unit = float(match.group(1)), match.group(2)
    if unit == 'px':
        return number
    if unit in _CSS_UNIT_PX:
        return number * _CSS_UNIT_PX[unit]
    if unit == 'em':
        return number * font_px
    if unit == '%':
        return number * font_px / 100
    if unit == 'rem':
        return number * (root_px if root_px is not None else _DEFAULT_FONT_PX)
    return None


def _font_size_px(chain, rules, unknown):
    """(tamaño de letra del elemento en px, el de la raíz) — o (None, None) si
    no se puede saber. `chain`: de la raíz al elemento, (tag, id, clases,
    (valor, important) de font-size en línea, o None). `rules`: font-size de
    los selectores simples de la hoja. `unknown`: hay algún font-size que no
    se puede atribuir con certeza (selector complejo, @media, hoja externa…):
    solo vale lo que el propio elemento fija en línea con !important."""
    last = chain[-1] if chain else None
    inline = last[3] if last else None
    if unknown:
        match = _CSS_LENGTH_RX.fullmatch(inline[0].lower()) \
            if inline and inline[1] and inline[0] else None
        unit = match.group(2) if match else None
        if match and unit in _CSS_UNIT_PX:
            return float(match.group(1)) * _CSS_UNIT_PX[unit], None
        return None, None
    size, root = _DEFAULT_FONT_PX, _DEFAULT_FONT_PX
    for index, (tag, id_, classes, inline) in enumerate(chain):
        if inline is not None and inline[0] is None:
            return None, None       # shorthand font sin font-size: tamaño desconocido
        best = None
        for r_tag, r_classes, r_id, spec, order, value, important in rules:
            if (not r_tag or r_tag == tag) and (not r_id or r_id == id_) \
                    and r_classes <= classes:
                if best is None or (important, spec, order) > best[0]:
                    best = ((important, spec, order), value)
        if best is not None and best[0][0]:
            value = best[1]
        elif inline is not None and inline[1]:
            value = inline[0]
        elif best is not None:
            value = best[1]
        elif inline is not None:
            value = inline[0]
        else:
            value = None
        if value is None:
            # nada lo declara: manda la hoja del agente (o hereda)
            if tag in _UA_FONT_FACTOR:
                size *= _UA_FONT_FACTOR[tag]
            elif tag in _UA_FONT_UNKNOWN:
                return None, None
        else:
            size_px = _css_px(value, size, root)
            if size_px is None or size_px <= 0:
                return None, None
            size = size_px
        if index == 0 and tag == 'html':
            root = size
    return size, root


def _stylesheet_font_rules(css):
    """font-size de una hoja <style> → (reglas, unknown). reglas: (tag,
    clases, id, especificidad, orden, valor, important) de los selectores
    simples. unknown: hay algún font-size que no se puede atribuir con
    certeza (selector complejo, at-rule, anidación, shorthand font, llaves
    desiguales) — el tamaño de letra puede depender de él."""
    css = _CSS_COMMENT_RX.sub(' ', css or '')
    rules, unknown, order = [], False, 0
    if css.count('{') != css.count('}'):
        unknown = True
    for selector, body, conditional in _css_blocks(css):
        declarations = _css_declarations(body)
        size = declarations.get('font-size')
        if size is None and 'font' not in declarations:
            continue
        order += 1
        if conditional or '{' in body or size is None:
            unknown = True
            continue
        for part in selector.split(','):
            simple = _simple_selector(part.strip())
            if simple is None:
                unknown = True
                continue
            rules.append((simple[0], simple[1], simple[2],
                          (bool(simple[2]), len(simple[1]), bool(simple[0])),
                          order, size[0], size[1]))
    return rules, unknown


def _spacing_ratio(prop, value, font):
    """Valor de spacing declarado → proporción sobre el tamaño de la letra, o
    None si no se puede saber sin renderizar. `font`: (px del elemento, px de
    la raíz), de _font_size_px."""
    font_px, root_px = font if font else (None, None)
    value = (value or '').strip().lower()
    if value in ('normal', 'initial'):
        return 1.2 if prop == 'line-height' else 0.0      # normal ≈ 1,2 (ACT 78fd32)
    match = _CSS_LENGTH_RX.fullmatch(value)
    if not match:
        return None
    number, unit = float(match.group(1)), match.group(2)
    if unit is None:
        # sin unidad: el line-height es un multiplicador del tamaño de letra;
        # en letter/word-spacing solo es válido el cero (CSS: «0» = 0px, la
        # separación más estrecha posible — 24afc2/9e45ec), lo demás no se sabe
        return number if prop == 'line-height' else (0.0 if number == 0 else None)
    if unit in ('em', '%'):
        return number / 100 if unit == '%' else number
    px = _css_px(value, font_px, root_px)
    return px / font_px if px is not None and font_px else None


# HTMLParser converts decimal references with int(), including in attributes.
# Keep the original text for the source hash. A value beyond Unicode's range
# is left for the standard HTML decoder to map to the replacement character.
_LONG_DECIMAL_REF = re.compile(r'&#([0-9]{640,})')


def _short_decimal_ref(match):
    digits = match.group(1).lstrip('0') or '0'
    return '&#' + (digits if len(digits) <= 7 else '1114112')


class _Auditor(HTMLParser):
    # Older Python versions otherwise tokenize example markup as live controls.
    if not hasattr(HTMLParser, 'RCDATA_CONTENT_ELEMENTS'):
        CDATA_CONTENT_ELEMENTS = HTMLParser.CDATA_CONTENT_ELEMENTS + ('textarea', 'title')

    def feed(self, data):
        if '&#' in data:
            data = _LONG_DECIMAL_REF.sub(_short_decimal_ref, data)
        super().feed(data)

    # rasgos contados para el scope (evidencia positiva de aplicabilidad)
    FEATURE_TAGS = ('video', 'audio', 'track', 'embed', 'object', 'iframe',
                    'form', 'input', 'select', 'textarea', 'table')
    # elementos labelables: su asociación por id (label for=) depende de que
    # el id sea único en la página
    _ID_HARM_TAGS = frozenset(('input', 'select', 'textarea', 'button',
                               'output', 'meter', 'progress'))

    def __init__(self):
        # ── anotación por elemento (kernel a11yannotate) ──────────────────
        # identidad determinista: cada elemento del parseo recibe su ruta
        # CSS (tag:nth-of-type(n) desde la raíz). id(attrs) es estable dentro
        # del parseo (cada attrs es un dict nuevo) → los recolectores pueden
        # resolver la ruta de LO QUE COGIERON sin cambiar sus tuplas.
        self._paths = _ElementPaths()
        self._elem_paths = {}      # id(attrs) → índice de ruta
        self._elem_pos = {}        # id(attrs) → (línea, col) del '<' (getpos, M-18)
        self._path_anchors = {}    # ruta posicional → selector estable (si lo tiene)
        super().__init__(convert_charrefs=True)
        self.imgs_no_alt = []
        self.alt_quality_bad = []   # (razón, alt, attrs) — emitida en findings
        # elementos (attrs) detrás de cada ejemplo, para el kernel de anotación
        self.imgs_no_alt_elems = []
        self.canvas_no_layer = []        # canvas sin capa accesible (1.1.1)
        self.canvas_no_layer_elems = []
        self.objects_no_name = []        # <object> de imagen/audio/vídeo sin nombre (1.1.1)
        self.objects_no_name_elems = []
        self.iframes_no_title_elems = []
        self.placeholder_only_elems = []
        self.autocomplete_elems = []
        self.controls_by_kind = {}          # tag → lista de atributos de controles sin nombre
        self.fields_no_label = []
        self.fields_no_label_elems = []
        self.iframes_no_title = []
        self.lang = None
        self.lang_region_invalid = None
        self.lang_error = None       # (subtag, es_idioma_base) del <html lang> mal
        self.title = ''
        self._in_title = False
        self._in_script = False
        self._script_srcs = []   # src de cada <script>: huella de overlays de terceros
        self._flt_tokens = set() # marcadores Flutter web servidos (flt-*): semántica diferida
        self._in_style = False
        self.headings = []        # (nivel, texto)
        self._heading_level = None
        self._heading_text = []
        self._visible_text = []
        self.positive_tabindices = []
        self.positive_tabindex_elems = []
        self.blank_no_warning_elems = []   # anchors _blank sin aviso (paths)
        self.viewport = None
        self._viewport_elem = None          # attrs del meta viewport (path)
        self._meta_refresh_elems = []       # attrs de cada meta refresh (path)
        self.elements = 0
        # Pila de controles interactivos (a/button/summary) para recoger su
        # texto interno, que es la fuente más habitual de nombre accesible.
        self._ctrl = []
        self._first_targets = {}
        self._implicit_targets = []
        self._form_owners = []
        self._pending_choices = []
        self._pending_labels = []
        self._native_names = {}
        self._label_button = None
        self._label_depth = 0
        self._label_visible_stack = []   # ¿es visible el <label> abierto?
        self._label_for_pend = []        # (label, id del for): ¿existe? post-parse
        self._labels_for = {}     # id → nº de <label for> que lo apuntan
        self.orphan_labels = 0
        # Nuevas señales
        self.aria_hidden_focusable = []   # tag de interactivos con aria-hidden
        self.aria_hidden_focusable_elems = []
        self.stray_clicks = []           # tags no interactivos con onclick
        self.stray_click_elems = []      # attrs de cada uno (paths del kernel)
        self._stray_pend = []            # (tag, attrs, frame) hasta cerrar: se
        # confirma salvo que el subárbol contenga un control nativo (delegación)
        self.role_no_tabindex = []       # [role=button/link] sin tabindex (2.1.1)
        self.role_no_tabindex_elems = []
        self.meta_refresh = None
        self.meta_refreshes = []   # todos los meta refresh: gana el 1º parseable (spec HTML)
        self.saw_html = False
        self.saw_body = False
        self.root_tag = None
        self._in_template = 0
        self._title_buf = []
        self._challenge_component = None
        self._challenge_text = None
        self._titles_in_order = []
        # svg: <title> DENTRO de <svg> es el nombre del svg (accname), no el
        # título del documento — se rastrea por profundidad de svg abiertos
        self._svg_depth = 0
        self._in_svg_title = False
        self._svg_title_buf = []
        self._svg_titles = {}          # id(attrs del svg) → texto de su <title>
        # accname (ola de precisión ACT): visibilidad HEREDADA (aria-hidden con
        # re-activación por false, attr hidden, display:none/visibility:hidden)
        # y registro id→texto para resolver aria-labelledby a un salto — los ids
        # referenciados pueden declararse DESPUÉS del elemento, así que la
        # decisión de nombre se toma post-parse, no en streaming
        self._hidden_stack = [(False, False, False)]
        self._regular_css_hidden_stack = [False]  # display:none/[hidden] por autor, SIN el estado inicial HTML
        self._visibility_hidden_stack = [False]  # visibility:hidden heredable y REVERSIBLE por un descendiente
        self._css_hidden_stack = [False]        # hidden por hidden/display:none/visibility:hidden
        self._visual_hidden_stack = [False]     # oculto SOLO a la vista por estilo en línea (clip, 1px, opacity 0)
        # Estados HTML cuyo contenido está inicialmente no renderizado (F04/F05,
        # auditoría 25-dic). Las pilas guardan el contexto PARA LOS HIJOS:
        # <dialog> cerrado oculta todo su subárbol; <details> cerrado oculta
        # todo salvo el subárbol del <summary>; [popover] sin defaultopen está
        # cerrado; <noscript> no renderiza con JS habilitado.
        self._closed_dialog_stack = [False]
        self._closed_details_stack = [False]
        self._closed_popover_stack = [False]
        self._noscript_depth = 0
        self._ah_true_stack = []    # un bool por elemento abierto: ¿él mismo aria-hidden=true?
        self._ah_true_depth = 0     # ancestros abiertos con aria-hidden=true (6cfa84)
        self._inert_depth = 0       # elementos abiertos con [inert]: nada dentro es enfocable
        self._id_texts = {}
        self._id_text_parts = {}
        self._open_ids = []
        self._named_id_scopes = []
        self._depth = 0
        self._scripts_text = ''    # contenido de <script>: ids de centinelos de foco
        self._styles_text = ''     # contenido de <style>: clases ocultas y fuentes-icono
        self._styles_cached_src = None
        self._style_rules = []
        self._hidden_cls_set = set()     # clases que el <style> oculta (caché)
        self._nohiding_cls_set = set()   # subconjunto display:none/visibility (foco)
        self._icon_links = []
        self._ahf_deferred = []    # (tag, id) off-screen: decidir post-parse con los scripts completos
        self._language_owners = []
        self._columns = None
        self.unassigned_headers = []
        self._editable_scope = [False]
        self._fieldset_scope = [(False, False)]  # inherited disabled, first legend pending
        self._el_stack = []        # (tag, attrs, [texto directo], contexto ARIA)
        self._unexpected_children = {}
        self._role_field_text = {}  # parser element identity -> visible content
        self._role_text_stack = []
        self._nav_ids = set()      # ids de <nav>: bloque repetido abatible por botón (3e12e1)
        self._toggle_onclicks = []
        # candidatos en cruto para las decisiones de nombre post-parse
        self._native_images = set()
        self._disabled_controls = set()
        self.imgs_all = []       # (attrs, hidden)
        self.inputs_image = []   # (attrs, hidden)
        self.iframes_all = []    # (attrs, hidden)
        self.graphic_content = {}
        self.controls_raw = []   # (kind, attrs, texto, [nombres imgs internas], hidden)
        self.controls_initial_state = {}   # id(attrs) → estado inicial que lo oculta
        self.controls_potential_text = {} # id(attrs) → texto que nombraría al abrir
        self.controls_potential_imgs = {} # id(attrs) → imágenes internas para lo mismo
        self._picture_sources = {}
        self._responsive_images = {}
        self.oracle_images = []  # oráculo: (tag, attrs, hidden, rendered, ancestro con nombre)
        self._details_with_summary = {}  # id(attrs del details) → attrs: ya tiene SU summary (ACT 2t702h)
        self._summary_control = {}      # id(attrs summary) → ¿es el botón efectivo o control por rol?
        self.headings_raw = []   # (nivel, attrs, texto, hidden)
        self.fields_raw = []     # (tag, kind, attrs, dentro_de_label, hidden)
        self._heading_attrs = {}
        self.videos = 0
        self.videos_with_captions = 0
        self._media_tracks = {}  # id(attrs) -> direct track kinds of a candidate player
        self.videos_no_caps_elems = []
        self.videos_no_desc_elems = []
        self.media_autoplay_elems = []
        self.tables = 0
        self.tables_with_th = 0
        self._table_stack = []
        self.tables_no_th_elems = []
        self.tables_complex_unassoc_elems = []
        self.blank_no_warning = 0
        self.blank_total = 0
        self.hay_main = False
        self.hay_skip = False
        self.h1s = 0
        self.empty_h = 0
        self.ids = {}
        # ids cuyo duplicado rompe algo real: un for=/headers= o una
        # referencia ARIA resuelve SIEMPRE al primer elemento (HTML/accname),
        # y un id repetido en un control de formulario deja el segundo campo
        # sin nombre fiable. Ambos son fallo de nombre, no higiene.
        self.ids_on_controls = set()
        self.ids_referenced = set()
        self.input_img_no_alt = []
        self.canvases = []        # [(attrs, texto_interno, hidden)] — capa accesible del canvas
        self.canvas_hidden = {}   # id(attrs) → hidden, del starttag al endtag
        self.objects = []         # [(attrs, texto_de_reserva, hidden)] — <object> con recurso (1.1.1)
        self.object_hidden = {}   # id(attrs) → hidden, del starttag al endtag
        self._object_depth = 0    # <object> abiertos (solo entonces se hereda el texto)
        # v3.1: validez ARIA, autocomplete, enlaces, landmarks, accesskey, autoplay
        self.aria_lists = []      # (attr, (ids…), attrs) referenciados por el elemento
        self.aria_links = []      # (attr, id, attrs) de controls/activedescendant/owns/flowto
        self.aria_values = []    # valores aria-* inválidos
        self.mixed_role_count = 0
        self.mixed_role_samples = []
        self.unknown_roles = []
        # elemento de cada hallazgo de arriba: para localizarlo (paths)
        self.aria_value_elems = []
        self.aria_ref_elems = []
        self.unknown_role_elems = []
        self._hidden_ids = set()  # ids de elementos ocultos: sus referencias no nombran
        # 4.1.2: elementos cuyo rol prohíbe nombrarlos y llevan un nombre
        # (decisión POST-parse) y el texto de cada uno, por id(attrs)
        self._name_proh_pend = []
        self._name_proh_omitted = 0
        self._name_proh_open = set()
        self._name_proh_text = {}
        self._hidden_frames = set()   # id(attrs) de los elementos ocultos abiertos
        self.roles_without_state = _FindingSample()   # elementos con role que exige atributos ARIA (ACT 4e8ab6)
        self.roles_without_state_elems = _FindingSample()
        self.unknown_aria_attrs = _FindingSample()    # aria-* que WAI-ARIA 1.2 no define (ACT 5f99a7)
        self.unknown_aria_elems = _FindingSample()
        self.attr_not_permitted = _FindingSample()    # aria-* que el rol del elemento no admite (ACT 5c01ea)
        self.attr_not_permitted_elems = _FindingSample()
        self.decorative_exposed = _FindingSample()    # decorativo que el árbol sigue exponiendo (ACT 46ca7f)
        self.decorative_exposed_elems = _FindingSample()
        self.presentational_focusable = _FindingSample()  # rol de hijos presentacionales con foco dentro (ACT 307n5z)
        self.presentational_focusable_elems = _FindingSample()
        self._pc_open = []           # (profundidad, etiqueta, attrs) de roles con hijos presentacionales abiertos
        self._root_attrs = {}        # html y body → attrs (1.3.4: giro condicionado a la orientación)
        self.landmarks = {}       # tipo → [con_etiqueta, total]
        self.accesskeys = {}         # accesskey → tag
        self.missing_autocomplete = []
        self.autocomplete_invalid = []
        self.autocomplete_invalid_elems = []
        self.autocomplete_mismatch = []
        self.heading_role_removed = _FindingSample()   # h1-h6 con rol que sustituye al de heading
        self.text_spacing_important = _FindingSample()  # 1.4.12: spacing !important inline (ACT 24afc2/78fd32/9e45ec)
        self._spacing_pending = []     # (tag, prop, valor, cadena) con texto visible: decide post-parse
        self._spacing_fixed_open = []  # [caracteres, ancho px, attrs]: candidatos con ancho fijo aún abiertos (78fd32)
        self.a_no_href = _FindingSample()              # 2.1.1: <a> sin href usado como control
        self.nested_main = _FindingSample()            # 1.3.1: main anidado en seccionante
        self.fake_lists = _FindingSample()             # 1.3.1: lista falsa con viñetas y <br>
        self.alert_polite = _FindingSample()           # 4.1.2: role=alert gritando en aria-live=polite
        self.headers_bad = []            # 1.3.1: headers= apuntando fuera de tabla o a no-th (ACT d0f69e/a25f45)
        self.lang_xml_mismatch = _FindingSample()      # 3.1.2: lang y xml:lang discrepando (ACT 5b7ae0)
        self.nested_interactive = _FindingSample()    # 4.1.2: interactivo DENTRO de interactivo
        self.select_auto_focus = _FindingSample()      # 3.2.1: select[autofocus] + script de contexto en onfocus
        self.select_auto_focus_elems = _FindingSample()
        self.select_auto_focus_input = _FindingSample()   # 3.2.2: igual, en cambio de opción / entrada / tecla
        self.select_auto_focus_input_elems = _FindingSample()
        self.skip_broken = _FindingSample()           # 2.4.1: skip/fragmento a id inexistente (F89)
        self.skip_broken_elems = _FindingSample()
        self.role_orphans = []          # 1.3.1: rol sin su padre requerido (ACT ff89c9)
        self.role_orphan_elems = []
        self._skip_hrefs = []           # (fragmento, attrs) de enlaces de salto (vocabulario ya filtrado)
        self._name_anchors = set()      # <a name="…">: destino de fragmento legítimo
        self._role_ctx_pending = []     # (attrs, rol, ancestros DOM) a resolver post-parse
        self._owned_by = {}             # id → contexto del dueño por aria-owns
        self._ctx_of_id = {}            # id → contexto de sus hijos (raíz sombra en script)
        self.invoker_bad = _FindingSample()           # 4.1.2: commandfor sin destino o tipo erróneo
        self.aria_level_gt6 = _FindingSample()        # 1.3.1: aria-level>6 (los lectores lo degradan)
        self._invokers = []             # (idref, command, type, dueño_de_form)
        self._id_tag = {}               # id → (tag, popover?) para validar invokers
        self._form_depth = 0            # form abierto (invokers submit/reset)
        self.icon_fonts = _FindingSample()            # 4.1.2: nombre solo glifos de uso privado
        self.popover_targets_bad = _FindingSample()   # 4.1.2: popovertarget fuera de button/input
        self.popovers_no_role = _FindingSample()      # 4.1.2: popover genérico para revisión
        self.paste_blocks = _FindingSample()          # 3.3.8: onpaste que bloquea credenciales
        self.paste_block_elems = _FindingSample()
        self.dialogs_no_name = _FindingSample()       # 4.1.2: diálogo sin nombre accesible
        self.dialogs_no_name_elems = _FindingSample()
        self._dialogs_pend = []         # decisión POST-parse (labelledby)
        self.live_hidden = _FindingSample()           # 4.1.3: región viva oculta
        self.live_hidden_elems = _FindingSample()
        self.audio_no_tr_elems = []
        self.aria_hidden_doc = ''       # 1.3.1: aria-hidden=true en html/body
        self._p_bullets = None           # contador de viñetas del <p> abierto
        self._p_brs = 0
        self._pending_links = []  # Resolve forward references after parsing.
        self._generic_names = {}
        self.generics = 0
        self.generic_link_elems = []   # marcas 2.4.4
        # 5effbb: cada genérico con su CONTEXTO programático propuesto
        # (listitem, contenedor de bloque, celda+cabeceras, describedby)
        self.generic_link_context = []
        # mapa general id→texto DIRECTO del propio elemento (contexto de
        # contenedores y resolution de aria-describedby en post-parse);
        # claves DUPLAS: identidad del objeto (ancestros) y atributo id
        # (referencias aria-describedby y headers)
        self._el_text_by_obj = {}
        self._el_text_by_id = {}
        # 5effbb: contexto de celda resuelto POR TABLA al cerrarla
        # (id(attrs-del-td) → texto de cabecera asociada)
        self._cell_headers = {}
        self._label_elem_stack = []    # elem por <label> abierto (marcas 3.3.2)
        self.labels_for_dups = {}  # id → n labels (los >1, varios)
        self._label_for_stack = []   # valor `for` de cada <label> abierto (None = envolvente)
        self.media_autoplay = 0
        self._list_depth = 0
        self._li_depth = 0
        self._bad_list = 0
        self._dl_stack = []          # 1.3.1: contexto por <dl> abierto
        self._dl_bad = 0
        self._dl_bad_elems = []      # attrs de los nodos implicados
        self.label_in_name_raw = []     # (visible, aria-label, ids labelledby, attrs) — crudo, POST-parse decide
        self.label_in_name_seen = 0     # instancias TOTALES (el almacenamiento lleva tope, el conteo no)
        self.orphan_label_elems = []    # marcas 3.3.2
        self.lang_parts_invalid = []      # lang inválidos en elementos no-html
        self.lang_parts_elems = []        # el elemento de cada uno (para paths)
        self.down_events = []       # onmousedown/ontouchstart/onpointerdown
        self.captchas = []          # detección 3.3.8 — SOLO en contexto de autenticación
        self.redundant_fields = []  # 3.3.7: token autocomplete repetido en un mismo form
        self._pending_autocomplete = []
        self._form_captchas = []    # candidatos del <form> abierto (3.3.8 aplica a auth)
        self._form_auth = False     # form actual: acción de login o input password
        self._required_pend = []    # (tag, attrs) required: decide post-parse con el label
        self.mobiles = []           # marquee/blink/inline infinite animation (2.2.2)
        self._landmark_ids = set()  # ids de landmarks: objetivos válidos de skip link
        self.nav_hrefs = []         # hrefs inside <nav> EN ORDEN (3.2.3 juzga el ORDEN relativo)
        self.help_hrefs = []        # enlaces de ayuda/contacto EN ORDEN y sin repetidos (3.2.6)
        self.images_of_text = []
        self.vague_headings = []
        self.char_shortcuts = _FindingSample()
        self.drag_handlers = []
        self.status_regions = 0
        self.placeholder_only = []     # 3.3.2: placeholder sin label (decisión post-parse)
        self.required_no_indication = [] # 3.3.2: required sin * ni "obligatorio"
        self.missing_fieldsets = 0      # 1.3.1: radio/check groups sin fieldset
        self._radio_group = {}
        self._radio_in_fieldset = set()      # names con ≥1 radio en <fieldset>
        self._radio_in_group = set()         # names con ≥1 radio en grupo ARIA nombrado
        self.vague_labels = []         # 2.4.6: label quality
        self.financial_no_confirm = 0  # 3.3.4: financial form no confirm
        self._financial_form = False
        self._confirm_form = False    # 3.3.4: pista de confirmación en form financiero
        self._in_nav = 0
        self._fieldset_depth = 0    # <fieldset> abiertos (anidar no cierra al padre)
        self._named_groups = set()    # <div role=group/radiogroup> abierto (con nombre)
        self.has_search = False
        self.has_sitemap = False
        self.has_index = False    # índice/TOC/relacionados: vía 2.4.5 (4ª pasada)
        self.gestures = []            # touchmove/drag handlers (2.5.1)
        self.focus_blur = []          # onfocus="blur()": foco robado (2.1.1)
        self.focus_blur_elems = []
        self.features = {}            # tag → n (rasgos de aplicabilidad)
        self.motions = []           # deviceorientation/devicemotion (2.5.4)
        self.orientation_locks = [] # screen.orientation.lock / orientation MQ / CSS (1.3.4)
        self.orientation_lock_elems = [] # html o body girado por @media orientation (ACT b33eff)
        self.videos_descriptions = 0   # videos WITH descriptions track
        self.sensory = []           # sensory-only instruction patterns (1.3.3)

    def _summary_is_details_summary(self, a):
        """¿Es este <summary> un control al que exigir nombre (ACT 2t702h)?
        Sin rol explícito eficaz lo es SOLO el primer summary hijo directo de
        un details: el navegador usa ese como botón; los demás, o uno suelto
        fuera de un details, no son interactivos. none/presentation cuentan
        como «sin rol» (summary es enfocable: el navegador los ignora). Con
        otro rol válido distinto manda el rol y se exige nombre donde esté."""
        role = ''
        for token in (a.get('role') or '').lower().split():
            if token in _ROLES_ARIA:
                role = token
                break
        parent = self._el_stack[-2] if len(self._el_stack) > 1 else None
        first = False
        if parent is not None and parent[0] == 'details':
            first = id(parent[1]) not in self._details_with_summary
            self._details_with_summary.setdefault(id(parent[1]), parent[1])
        result = first if role in ('', 'none', 'presentation') else True
        self._summary_control[id(a)] = result
        return result

    def _close_control(self, tag):
        if not self._ctrl:
            return
        c = self._ctrl[-1]
        if c['tag'] != tag:
            return
        # oculto por CLASE, él mismo o por un ancestro abierto — se pregunta
        # con el control todavía en la pila: su propia clase también cuenta
        _hidden_by_class = self._hidden_class_style()
        self._ctrl.pop()
        a = c['attrs']
        # nombre accesible (accname 2F): el texto que sigue en el árbol de
        # accesibilidad — text_name excluye lo oculto por aria-hidden, [hidden],
        # display:none y visibility:hidden; el texto oculto SOLO por recorte
        # (.sr-only: clip, 1px, opacity 0) SÍ nombra, el lector lo anuncia. Y
        # el <title> de un svg interno entra por su canal (alternativo, no
        # renderizado, PERO sí nombre)
        text = ' '.join(x for x in (
            ''.join(c.get('text_name', [])).strip(),
            ' '.join(c.get('text_alt', [])).strip()) if x)
        # control dentro de un contenedor oculto por CLASE (desplegable
        # .sub{display:none}, menú móvil): su texto es el nombre que tiene
        # cuando se muestra — sin esto, todo menú con desplegables salía como
        # «N controles sin nombre accesible». Lo que NO cambia: un texto oculto
        # DENTRO de un control visible no es su nombre (accname) y ese control
        # sigue sin nombre
        if not text and not c.get('hidden') and (
                self._css_hidden_stack[-1] or _hidden_by_class):
            text = ''.join(c.get('text', [])).strip()
        # decisión de nombre POST-parse: los ids de un aria-labelledby pueden
        # declararse después del control; se registra todo en crudo
        if not c.get('author_only') and (c.get('img_attrs') or c.get('text_alt')):
            self.graphic_content[id(a)] = c.get('name_parts', [])
        if not c.get('unnamed_ok'):
            if _disabled_attr(tag, a):
                self._disabled_controls.add(id(a))
            self.controls_raw.append((c.get('kind') or tag, a,
                                      '' if c.get('author_only') else text,
                                      [] if c.get('author_only') else c.get('img_attrs', []),
                                      c.get('hidden', False)))
            if c.get('initial_state'):
                self.controls_initial_state[id(a)] = c['initial_state']
                self.controls_potential_text[id(a)] = ''.join(
                    c.get('potential_text', [])).strip()
                self.controls_potential_imgs[id(a)] = c.get(
                    'potential_img_attrs', [])
        # 4.1.2: icon fonts — el nombre son glifos de uso privado Unicode:
        # no vacío pero sin significado en ningún lector. aria-label manda
        # (precedencia accname): PUA ahí también es veneno; con
        # aria-labelledby el nombre se resuelve POST-parse y no se juzga aquí
        if not c.get('hidden'):
            _al_if = (a.get('aria-label') or '').strip()
            _lb_if = (a.get('aria-labelledby') or '').strip()
            _cand_if = _al_if if _al_if else ('' if _lb_if else (text or '').strip())
            if _cand_if and _PUA_RX.fullmatch(_cand_if):
                self.icon_fonts.append(a)
        # 2.5.3 label in name — el VEREDICTO se decide POST-parse (los ids de
        # aria-labelledby pueden declararse después del control). Aquí solo se
        # registra lo crudo; el algoritmo vive abajo, sobre el nombre EFECTIVO
        # por precedencia accname (revisión externa, 4ª pasada: comparar
        # contra aria-label penalizaba controles nombrados por labelledby y
        # aprobaba el caso inverso)
        _vis = ''.join(c.get('text_visible', [])).strip()
        _al = (a.get('aria-label') or '').strip()
        _lb_ids = (a.get('aria-labelledby') or '').split()
        # 2.5.3 aplica a enlaces y controles de FORMULARIO con etiqueta
        # visible (regla ACT 2ee8b8; el pase renderizado mira lo mismo): los
        # roles que solo EXIGEN nombre (tooltip, tab, progressbar…) quedan
        # fuera de label-in-name aunque compartan la pila de controles
        _lin_kind = (c.get('kind') or tag).split(':', 1)[-1]
        _lin_ok = not (c.get('kind') or '').startswith('role:') \
            or _lin_kind not in _NAME_REQUIRED_CONTROLS
        if not c.get('hidden') and _vis and (_al or _lb_ids) and _lin_ok:
            self.label_in_name_seen += 1
            if len(self.label_in_name_raw) < 200:
                self.label_in_name_raw.append((_vis, _al, _lb_ids, a))
        # enlaces de salto: el vocabulario se decide AQUÍ, con el texto ya
        # completo: se comprueban todos y solo se acotan los ejemplos
        # (antes se recogían los 12 primeros enlaces internos y un salto que
        # venía detrás de 12 notas al pie quedaba fuera sin ser examinado)
        if tag == 'a' and text:
            _skip_href = (a.get('href') or '').strip()
            if _skip_href.startswith('#') and len(_skip_href) > 1 \
                    and _SKIP_TEXT.search(text):
                self._skip_hrefs.append((_skip_href[1:], a))
        if tag == 'a' and not c.get('hidden'):
            if (a.get('target') or '').lower() == '_blank':
                self.blank_total += 1
                _img_alts = ' '.join((self.image_alt(ia) or '')
                                     for ia in c.get('img_attrs', []))
                # title NO cuenta como aviso: quien navega solo con teclado
                # jamás lo ve (hover-only). Salvan: texto visible, aria-label
                # (el lector lo anuncia) y el alt de una imagen interna
                if not _BLANK_HINT.search(text) and not _BLANK_HINT.search(a.get('aria-label') or '') \
                        and not _BLANK_HINT.search(_img_alts):
                    self.blank_no_warning += 1
                    self.blank_no_warning_elems.append(a)
            elif (a.get('href') or '').strip().startswith('#') \
                    and len((a.get('href') or '').strip()) > 1 and text:
                # skip link REAL: ancla interna cuyo objetivo es un landmark o
                # cuyo texto lo dice — un TOC/footnote no abate bloques (3e12e1)
                if (a.get('href') or '').strip()[1:] in self._landmark_ids \
                        or _SKIP_TEXT.search(text):
                    self.hay_skip = True
            href = (a.get('href') or '').strip()
            if href:
                self._pending_links.append((a, href, text, c.get('name_parts', [])))
                wording = (_vis or text or _al or a.get('title') or '').strip()
                key = ' '.join(wording.lower().split())
                if key in _GENERIC_TEXT:
                    self._generic_names[key] = None
                    self.generics += 1
                    if len(self.generic_link_elems) < MAX_PATHS:
                        self.generic_link_elems.append(a)
                    # 5effbb: identidades del CONTEXTO para resolver en
                    # post-parse (los buffers de los ancestros siguen
                    # abiertos aquí: texto directo del contenedor = la
                    # frase alrededor del enlace, sin el propio enlace)
                    owner_id = owner_tag = None
                    headers_ids = ()
                    for _ftag, _fattrs, _fbuf, _fctx in reversed(self._el_stack):
                        if owner_tag is None and _ftag in (
                                'p', 'li', 'td', 'th', 'dt', 'dd', 'blockquote'):
                            owner_id = id(_fattrs)
                            owner_tag = _ftag
                            if _ftag in ('td', 'th'):
                                headers_ids = tuple(
                                    (_fattrs.get('headers') or '').split())
                    self.generic_link_context.append(
                        (a, key, owner_id, owner_tag, headers_ids,
                         tuple((a.get('aria-describedby') or '').split())))

    def _note_spacing_text(self):
        """El elemento abierto acaba de recibir su primer nodo de texto no
        vacío y su estilo en línea nombra un spacing (1.4.12, ACT
        24afc2/78fd32/9e45ec): candidato si lo declara con !important (ACT:
        aplicabilidad) y el texto es VISIBLE — fuera display:none /
        visibility:hidden, lo que está fuera de la vista y lo transparente.
        El line-height, solo si el texto puede saltar de línea (white-space:
        nowrap/pre → no hay soft wrap break). El VALOR se decide post-parse:
        el tamaño de letra puede venir de un <style> posterior."""
        frames = self._el_stack
        if self._svg_depth or sum(1 for chunk in frames[-1][2] if chunk.strip()) != 1:
            return                   # no es HTML, o ya entró con un trozo anterior
        state = _own_important_spacing(frames)
        if not state:
            return
        if self._css_hidden_stack[-1] or self._class_hides('focus'):
            return
        styles = [(_fr[1].get('style') or '') for _fr in frames]
        if any(_CSS_OFFSCREEN_RX.search(s) and _CSS_FAR_RX.search(s) for s in styles) \
                or any(_CSS_INVISIBLE_RX.search(s) for s in styles):
            return
        # cadena raíz → elemento (tag, id, clases, font-size en línea), para
        # resolver el tamaño de letra post-parse
        chain = []
        for _fr in frames:
            _style_text = _fr[1].get('style') or ''
            _size = None
            if 'font' in _style_text.lower():
                _declarations = _css_declarations(_style_text)
                _size = _declarations.get('font-size')
                if _size is None and 'font' in _declarations:
                    _size = (None, False)   # shorthand font: tamaño desconocido
            chain.append((_fr[0], (_fr[1].get('id') or '').strip(),
                          frozenset((_fr[1].get('class') or '').split()), _size))
        nowrap = any(_CSS_NOWRAP_RX.search(s) for s in styles)
        # ACT 78fd32 exige un soft wrap break: dentro de un ancho fijo, el
        # texto que cabe no salta de línea. Se cuenta el texto VISIBLE del
        # subárbol (handle_data) y se decide post-parse, con el tamaño de
        # letra ya resuelto: [caracteres, ancho px, attrs]
        fixed = _fixed_width_px(frames) if 'line-height' in state and not nowrap else None
        for prop, value in state.items():
            if prop != 'line-height' or not nowrap:
                record = None
                if prop == 'line-height' and fixed is not None:
                    record = [0, fixed, frames[-1][1]]
                    self._spacing_fixed_open.append(record)
                self._spacing_pending.append(
                    (frames[-1][0], prop, value, tuple(chain), record))

    def _count_spacing_text(self, data):
        """Texto VISIBLE que entra en un candidato de line-height con ancho
        fijo aún abierto (ACT 78fd32): caracteres no blancos, para saber si el
        texto cabe sin saltar de línea. Lo oculto por clase o estilo no se
        renderiza y no cuenta."""
        if self._css_hidden_stack[-1] or self._hidden_class_style():
            return
        count = len(''.join(data.split()))
        for record in self._spacing_fixed_open:
            record[0] += count

    def _prune_spacing_fixed(self):
        """Al cerrar elementos: salen los candidatos de ancho fijo cuyo elemento
        ya no está abierto (identidad del dict, no id(): la dirección se reusa)."""
        self._spacing_fixed_open = [record for record in self._spacing_fixed_open if any(
            _fr[1] is record[2] for _fr in self._el_stack)]

    def resolve_id_texts(self):
        """One-hop names shared by static auditing and element lookup."""
        for key, parts in self._id_text_parts.items():
            # Nested tooltips are absent in Safari. Preserve the wording
            # used by Chrome and Firefox only with independent name content.
            if any(isinstance(part, tuple) for part in parts):
                if not any(isinstance(part, str) and part.strip() for part in parts):
                    continue
                parts = [part[0] if isinstance(part, tuple) else part for part in parts]
            self._id_texts[key] = ' '.join(parts).strip()
        for key, (tag, attrs, _) in self._first_targets.items():
            author = (attrs.get('aria-label') or '').strip()
            if tag == 'span' and not _explicit_role(attrs):
                # Only a direct ID reference may fall back to a generic tooltip.
                if author:
                    self._id_texts[key] = author
                elif not self._id_texts.get(key):
                    self._id_texts[key] = (attrs.get('title') or '').strip()
                continue
            if tag == 'img' and _explicit_role(attrs) == 'presentation' and not (
                    author or attrs.get('aria-labelledby') or 'alt' in attrs):
                # Presentation images behave differently as descendants.
                self._id_texts[key] = (attrs.get('title') or '').strip()
                continue
            if tag == 'svg' and author:
                self._id_texts[key] = author
                continue
            if author and (tag in ('button', 'img', 'input', 'select', 'textarea')
                           or _explicit_role(attrs) in ('img', 'button', 'link', 'heading')
                           or (not _explicit_role(attrs) and (
                               tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6')
                               or (tag in ('a', 'area') and _href_present(attrs))))):
                self._id_texts[key] = author
            elif tag == 'area' and _href_present(attrs) and not _explicit_role(attrs):
                self._id_texts[key] = (attrs.get('alt') or '').strip()
            elif tag == 'input' and (attrs.get('type') or '').lower() in ('button', 'submit', 'reset'):
                # Only button captions, never user-entered values or implicit defaults.
                self._id_texts[key] = (attrs.get('value') or '').strip()

            # Keep tooltip fallback local to controls with known naming rules.
            # Do not follow another aria-labelledby during IDREF traversal.
            role = _explicit_role(attrs)
            if not self._id_texts.get(key) and (
                    (tag == 'button' and (not role or role == 'button'))
                    or (tag == 'a' and _href_present(attrs) and (not role or role == 'link'))):
                tooltip = (attrs.get('title') or '').strip()
                if tooltip:
                    self._id_texts[key] = tooltip

        # Resolve forward references once. Explicit and wrapping labels
        # contribute in document order, including multiple labels per field.
        parts = {}
        self.vague_labels.clear()
        for reference, target, content, visible in self._pending_labels:
            # A hidden native label yields no text in the browser: the control
            # stays unnamed (Chromium leaves it empty even when the label is
            # display:none, hidden, aria-hidden or under a hidden ancestor).
            # A hidden fragment of a VISIBLE label is skipped by _content_name.
            if not visible:
                continue
            txt = self._content_name(content)
            lowered = txt.lower()
            if txt and (len(txt) < 2 or re.fullmatch(
                r'(campo|field|input|texto|text|dato|value|entrada|box|caja)[\s\d]*', lowered)):
                self.vague_labels.append(f'"{txt[:30]}"')
            if reference is not None:
                first = self._first_targets.get(reference)
                target = first[1] if first and first[2] else None
            if target is not None and txt:
                parts.setdefault(id(target), []).append(txt)
        self._native_names = {key: ' '.join(texts) for key, texts in parts.items()}

        # Native labels outrank button content and title, but not aria-label.
        for key, (tag, attrs, _) in self._first_targets.items():
            if tag != 'button':
                continue
            role = _explicit_role(attrs)
            if (not role or role == 'button') and not (attrs.get('aria-label') or '').strip():
                native = self.native_label(attrs)
                if native:
                    self._id_texts[key] = native

    def _content_name(self, content):
        """Resolve graphic references after parsing, preserving sibling order."""
        def part(value):
            if isinstance(value, str):
                return value
            value, native = value
            refs = (value.get('aria-labelledby') or '').split()
            resolved = ' '.join(self._id_texts.get(ref, '') for ref in refs).strip()
            return resolved or (value.get('aria-label') or '').strip() or (
                (value.get('alt') or '').strip() if native else '') or (value.get('title') or '').strip()
        return ' '.join(filter(None, map(part, content))).strip()

    def _collect_label_content(self, hidden):
        return (self._label_depth and self._label_button is None and not hidden)

    def _collect_graphic(self, attrs, hidden, native=False):
        if self._in_template:
            return
        if not hidden and self._role_text_stack:
            self._role_field_text[id(self._role_text_stack[-1])].append((attrs, native))
        if self._collect_label_content(hidden):
            self._label_text_current.append((attrs, native))

    def svg_title(self, attrs):
        # Keep the owner alive so a later element cannot reuse its identity.
        entry = self._svg_titles.get(id(attrs))
        return entry[1] if entry else ''

    def image_alt(self, attrs):
        """None distinguishes missing or unsupported alt from native alt=""."""
        return (attrs.get('alt') or '') if id(attrs) in self._native_images and 'alt' in attrs else None

    def control_disabled(self, attrs):
        return id(attrs) in self._disabled_controls

    def native_label(self, attrs):
        """Only the first native target of an ID can receive its explicit label."""
        return self._native_names.get(id(attrs), '')

    def role_content(self, kind, attrs):
        if kind.startswith('role:') and kind[5:] in (
                'checkbox', 'radio', 'switch', 'option', 'menuitem', 'menuitemcheckbox',
                'menuitemradio', 'tab', 'treeitem'):
            return self._content_name(self._role_field_text.get(id(attrs), ()))
        return ''

    def _wrap_labels(self, a):
        """Only the first labelable descendant consumes an implicit label."""
        if not self._label_for_stack:
            return False
        return self._label_for_stack[-1] is None and self._implicit_targets[-1] is a

    def _dl_bad_add(self, attrs):
        self._dl_bad += 1
        self._dl_bad_elems.append(attrs)

    def _dl_effective_parent(self, skip_items=False):
        """Primer ancestro real; skip_items ignora dt/dd abiertos sin cerrar."""
        for etag, _ea, _eb, _ec in reversed(self._el_stack):
            if skip_items and etag in ('dt', 'dd'):
                continue
            return etag
        return None

    def _dl_parent_ok(self):
        """dt/dd dentro de un <dl>, permitiendo <div> envolventes."""
        for etag, _ea, _eb, _ec in reversed(self._el_stack):
            if etag in ('dt', 'dd'):
                continue
            if etag == 'dl':
                return True
            if etag != 'div':
                return False
        return False

    def _dl_start(self, tag, a):
        """Estructura de listas de descripción (1.3.1).

        Un <dl> solo admite como hijos directos <dt>, <dd>, <div>, <script> y
        <template>. Cada grupo necesita al menos un <dt> y un <dd>; varios
        <dt>/<dd> seguidos son válidos. Un <dl> con rol explícito distinto de
        list/presentation/none no se juzga (mismo alcance que la referencia).
        """
        if not self._dl_stack:
            if tag == 'dl':
                role = (a.get('role') or '').strip().lower()
                # A4 (auditoría 27-dic): el ocultado por CSS del AUTOR también
                # saca el subárbol del árbol de accesibilidad — la pila de
                # atributos sola dejaba pasar display:none heredado
                hidden = (self._hidden_stack[-1][0] or 'hidden' in a
                          or self._css_hidden_stack[-1])
                skip = (role not in ('', 'list', 'presentation', 'none')
                        or hidden or _inline_hidden(a))
                ctx = {'skip': skip, 'group_dt': False, 'group_dd': False,
                       'dt_attrs': a}
                self._dl_stack.append(ctx)
                if not skip and self._dl_effective_parent() == 'dl':
                    # <dl> no puede ser hijo directo de otro <dl>
                    self._dl_bad_add(a)
            elif tag in ('dt', 'dd'):
                if not (self._hidden_stack[-1][0] or 'hidden' in a
                        or self._css_hidden_stack[-1] or _inline_hidden(a)):
                    self._dl_bad_add(a)
            return

        ctx = self._dl_stack[-1]
        if ctx['skip']:
            if tag == 'dl':
                self._dl_stack.append({'skip': True, 'group_dt': False,
                                       'group_dd': False, 'dt_attrs': a})
            return
        if tag == 'div' and self._dl_effective_parent() == 'dl':
            self._dl_stack.append({'skip': False, 'group_dt': False,
                                   'group_dd': False, 'dt_attrs': a, 'wrapper_attrs': a})
            return
        # div ENCAJADO dentro del wrapper: el content model de <dl> solo
        # admite UN nivel de div envolvente (hijos directos: dt, dd, div,
        # script, template). El pase renderizado ya lo acusa: alineado
        if tag == 'div' and self._dl_stack and not self._dl_stack[-1].get('skip')                 and self._dl_effective_parent() == 'div':
            self._dl_bad_add(a)
            self._dl_stack.append({'skip': False, 'group_dt': False,
                                   'group_dd': False, 'dt_attrs': a})
            return
        # hijo directo de <dl>: solo los permitidos
        if self._dl_effective_parent() == 'dl' \
                and tag not in ('dt', 'dd', 'div', 'script', 'template'):
            self._dl_bad_add(a)
        if tag == 'dl':
            role = (a.get('role') or '').strip().lower()
            skip = role not in ('', 'list', 'presentation', 'none')
            self._dl_stack.append({'skip': skip, 'group_dt': False,
                                   'group_dd': False, 'dt_attrs': a})
            return
        if tag not in ('dt', 'dd'):
            return
        if not self._dl_parent_ok():
            self._dl_bad_add(a)
            return
        if tag == 'dt':
            # Varios términos consecutivos comparten las descripciones del grupo.
            if not ctx['group_dt'] or ctx['group_dd']:
                ctx['dt_attrs'] = a
            ctx['group_dt'] = True
            ctx['group_dd'] = False
        else:
            if not ctx['group_dt']:
                self._dl_bad_add(a)
            ctx['group_dd'] = True

    def _dl_end(self):
        if not self._dl_stack:
            return
        ctx = self._dl_stack.pop()
        if not ctx['skip'] and ctx['group_dt'] and not ctx['group_dd']:
            self._dl_bad_add(ctx['dt_attrs'])

    def handle_starttag(self, tag, attrs):
        # atributos DUPLICADOS: gana el PRIMERO (spec HTML: los repetidos se
        # descartan) — dict(attrs) dejaría ganar al último y <img alt="x" alt="">
        # pasaría por decorativa
        a = {}
        for _k, _v in attrs:
            if _k not in a:
                a[_k] = _v
        # Author display can override the UA rule for ordinary hidden.
        # Leave until-found, unknown values and CSS-wide keywords alone.
        if ('hidden' in a and (a['hidden'] or '').lower() != 'until-found'
                and _inline_css_visibility(a)[0] in (
                    'block', 'inline', 'inline-block', 'flex', 'inline-flex',
                    'grid', 'inline-grid', 'flow-root', 'table', 'list-item')):
            del a['hidden']
        if not self._in_template and not self._challenge_component:
            if tag in ('script', 'iframe') and a.get('src'):
                self._challenge_component = _CHALLENGE_COMPONENT.search(a['src'])
            if not self._challenge_component and a.get('id'):
                self._challenge_component = _CHALLENGE_ID.match(a['id'])
        if not self._in_template and (tag in ('dl', 'dt', 'dd') or self._dl_stack):
            self._dl_start(tag, a)
        self.elements += 1
        labelable = tag in self._ID_HARM_TAGS and not (
            tag == 'input' and (a.get('type') or '').lower() == 'hidden')
        first_id = False
        if not self._in_template:
            if a.get('id'):
                first_id = self._first_targets.setdefault(a['id'], (tag, a, labelable))[1] is a
            if labelable and self._implicit_targets and self._implicit_targets[-1] is None:
                self._implicit_targets[-1] = a
        # delegación de eventos: un control interactivo REAL dentro de un
        # candidato a «click no enfocable» lo exime (wrapper de analytics
        # sobre un <button> real). «Interactivo» exige OPERABILIDAD: un <a>
        # SIN href no recibe foco, un input hidden/disabled tampoco, y el
        # contenido de <template> es inerte — ninguno salva al wrapper
        _ti_num = _tabindex_value(a)
        if self._stray_pend and not self._in_template:
            _rolemark = (a.get('role') or '').strip().lower() in ('button', 'link')
            _nav = (tag == 'a' and 'href' in a)
            _native = (tag in ('button', 'summary', 'select', 'textarea')
                       or _nav
                       or (tag == 'input' and (a.get('type') or 'text').lower() != 'hidden'
                           and 'disabled' not in a))
            if _native or _rolemark \
                    or (_ti_num is not None and _ti_num >= 0):
                for _sp in self._stray_pend:
                    _sp[3] = True
        self._elem_paths[id(a)] = self._paths.start(tag)
        # M-18: la posición del tag de apertura (getpos en handle_starttag
        # apunta AL '<' de ESTE tag) — la misma vida que _elem_paths
        self._elem_pos[id(a)] = self.getpos()
        anchor = _stable_anchor(a)
        if anchor:
            self._path_anchors[self._paths.format(self._elem_paths[id(a)])] = anchor
        # rasgos estructurales para el scope de aplicabilidad (a11yscope):
        # evidencia POSITIVA — cero <video> habilita proponer 1.2.x como no
        # aplicable; la ausencia de señal jamás cuenta como ausencia de
        # contenido. input type=hidden no es un campo visible.
        if tag in self.FEATURE_TAGS:
            if tag == 'input' and (a.get('type') or '').strip().lower() == 'hidden':
                pass
            else:
                self.features[tag] = self.features.get(tag, 0) + 1
        if a.get('id') and not self._in_template:
            # ids dentro de <template> no existen: ni dup_ids ni refs rotas
            self.ids[a['id']] = self.ids.get(a['id'], 0) + 1
            self._id_tag[a['id']] = (tag, 'popover' in a)
            if tag in self._ID_HARM_TAGS:
                self.ids_on_controls.add(a['id'])
        for _refattr in ('aria-labelledby', 'aria-describedby', 'aria-owns',
                         'aria-controls', 'aria-flowto', 'headers'):
            for _tok in (a.get(_refattr) or '').split():
                self.ids_referenced.add(_tok)
        if a.get('for'):
            self.ids_referenced.add(a['for'])
        if self.root_tag is None:
            self.root_tag = tag
        # aria-hidden=false cannot expose descendants of a hidden ancestor.
        # display:none/[hidden] tampoco; visibility:hidden SÍ se reabre desde
        # un descendiente con visibility:visible (F03, 2ª auditoría).
        _inline_display, _inline_visibility, _content_visibility = _inline_css_visibility(a)
        _own_hidden = ('hidden' in a or _inline_display == 'none'
                       or _inline_visibility in ('hidden', 'collapse'))
        _visibility_hidden = self._visibility_hidden_stack[-1]
        if _inline_visibility in ('hidden', 'collapse'):
            _visibility_hidden = True
        elif _inline_visibility in ('visible', 'initial'):
            _visibility_hidden = False
        _, _inh_aria, _subtree_hidden = self._hidden_stack[-1]
        _ah_val = (a.get('aria-hidden') or '').strip().lower()
        _hidden_aria = _inh_aria or _ah_val == 'true'
        # F04/F05 (auditoría 25-dic): el ESTADO INICIAL de ciertos contenedores
        # HTML también oculta su contenido. <dialog> cerrado es display:none;
        # <details> cerrado oculta todo salvo su <summary> directo; [popover]
        # sin defaultopen está cerrado; <noscript> no renderiza con JS.
        # El elemento contenedor en sí se juzga con su contexto heredado; el
        # estado que oculta HIJOS se empuja abajo.
        _parent_tag = self._el_stack[-1][0] if self._el_stack else None
        # HTML 4.10.19.5: only the first direct legend escapes this fieldset.
        # Restore the OUTER scope there, including any disabled ancestor.
        parent_editable = self._editable_scope[-1]
        edit_value = (a.get('contenteditable') or '').lower()
        editable = parent_editable
        if 'contenteditable' in a and edit_value in ('', 'true', 'plaintext-only', 'false'):
            editable = edit_value != 'false'
        editing_host = editable and not parent_editable and tag not in _VOID
        inherited_disabled, legend_pending = self._fieldset_scope[-1]
        if tag == 'legend' and legend_pending:
            self._fieldset_scope[-1] = (inherited_disabled, False)
            inherited_disabled = self._fieldset_scope[-2][0]
        native_summary = (tag == 'summary' and _parent_tag == 'details'
                          and id(self._el_stack[-1][1]) not in self._details_with_summary)
        _in_closed_dialog = self._closed_dialog_stack[-1]
        _in_closed_details = self._closed_details_stack[-1]
        _in_closed_popover = self._closed_popover_stack[-1]
        # Un details cerrado mantiene visibles TODOS sus summary directos
        # (la hoja UA usa `details:not([open]) > summary`); solo el PRIMERO
        # es el botón del desplegable. El matiz F04 no es de visibilidad,
        # sino de INTERACTIVIDAD: el resto no son hosts interactivos.
        _details_summary_exempt = (tag == 'summary' and _parent_tag == 'details'
                                   and _in_closed_details)
        _in_closed_details = _in_closed_details and not _details_summary_exempt
        _display_hidden = (_in_closed_dialog or _in_closed_details
                           or _in_closed_popover or self._noscript_depth > 0)
        # SVG resources and descriptions have no rendered text of their own.
        # Direct ID references still use the hidden-root traversal. A title
        # is processed separately as the graphic's native alternative.
        _svg_resource = self._svg_depth and tag != 'title' and tag in _SVG_UNRENDERED
        _regular_css_hidden = (self._regular_css_hidden_stack[-1] or _svg_resource
                               or 'hidden' in a or _inline_display == 'none')
        _initial_state = ('closed_dialog' if _in_closed_dialog else
                          'closed_details' if _in_closed_details else
                          'closed_popover' if _in_closed_popover else
                          'noscript' if self._noscript_depth > 0 else '')
        # inert (4ª pasada): el subtroke queda no interactivo Y fuera del
        # árbol de accesibilidad — un botón dentro de inert JAMÁS es enfocable
        _subtree_hidden = (_subtree_hidden or _regular_css_hidden or _hidden_aria
                           or 'inert' in a or _display_hidden or bool(self._in_template))
        _hidden = _subtree_hidden or _visibility_hidden
        # <template> es contenido INERTE (spec HTML): no renderiza, no recibe
        # foco, sus ids no existen — se audita como oculto y los colectores
        # que no consultan _hidden llevan guardia explícita
        if first_id and _hidden:
            self._hidden_ids.add(a['id'])
        parent_context = self._el_stack[-1][3] if self._el_stack else None
        _explicit = _explicit_role(a)
        role = _explicit or ''
        context = parent_context
        if not _hidden and tag != 'template':
            # An explicit link/button directly under a list or tablist cannot
            # supply its required item role. Leave reparenting to the DOM pass.
            if role in ('link', 'button') and tag in ('span', 'div', 'a', 'button') and 0 < len(self._el_stack) <= 64:
                parent_tag, parent, _, _ = self._el_stack[-1]
                if (parent_tag in ('div', 'ul', 'ol') and _explicit_role(parent) in ('list', 'tablist')
                        and not a.get('id') and 'aria-owns' not in parent
                        and not any('aria-busy' in frame[1] or 'aria-owns' in frame[1]
                                    or 'class' in frame[1] or 'slot' in frame[1] for frame in self._el_stack)
                        and 'class' not in a and 'slot' not in a and 'aria-busy' not in a):
                    self._unexpected_children.setdefault(id(parent), parent)
            if role in _ROLE_PARENTS:
                self._role_ctx_pending.append((a, role, parent_context))
            effective_role = role or _implicit_context(tag, a)
            # nodo del árbol de accesibilidad: lo tiene el elemento con rol, id u
            # aria-owns, y también el genérico EXPUESTO (aria-* global, tabindex):
            # sus hijos ya no son hijos del ancestro (ACT ff89c9)
            if effective_role or a.get('id') or a.get('aria-owns') \
                    or _ctx_opaque(tag, a, effective_role):
                context = _RoleContext(effective_role, a.get('id'), parent_context)
                context.opaque = _ctx_opaque(tag, a, effective_role)
                if a.get('id'):
                    # contexto de los HIJOS del elemento con ese id: decide a qué
                    # árbol llega lo que un script inyecta en su raíz sombra
                    self._ctx_of_id.setdefault(a['id'], (context, a))
                for owned_id in (a.get('aria-owns') or '').split():
                    if owned_id != context.element_id:
                        self._owned_by.setdefault(owned_id, context)
        # Estados que ocultan a los HIJOS de este elemento en su estado
        # inicial. open/defaultopen anulan el cierre declarativo.
        _dialog_hides_children = (tag == 'dialog' and 'open' not in a
                                   and not _inline_display_visible(a))
        _details_hides_children = tag == 'details' and 'open' not in a
        _popover_hides_children = ('popover' in a and 'defaultopen' not in a
                                   and 'open' not in a
                                   and not _inline_display_visible(a))
        if tag not in _VOID:
            self._depth += 1
            # Skipped contents cannot be restored by a descendant. Keep the
            # host itself available for explicit names and control checks.
            _skip_contents = _content_visibility == 'hidden'
            _regular_css_hidden = _regular_css_hidden or _skip_contents
            self._hidden_stack.append((_hidden or _skip_contents, _hidden_aria,
                                       _subtree_hidden or _skip_contents))
            self._regular_css_hidden_stack.append(_regular_css_hidden)
            self._visibility_hidden_stack.append(_visibility_hidden)
            self._css_hidden_stack.append(
                _regular_css_hidden or _visibility_hidden or _display_hidden)
            self._visual_hidden_stack.append(
                self._visual_hidden_stack[-1]
                or _regular_css_hidden or _visibility_hidden
                or bool(self._RE_VISUAL_ONLY.search(a.get('style') or ''))
                or _display_hidden)
            # Pilas de los estados iniciales PARA LOS HIJOS (el elemento
            # actual ya se juzgó con el contexto heredado).
            self._closed_dialog_stack.append(
                _in_closed_dialog or _dialog_hides_children)
            self._closed_details_stack.append(
                _in_closed_details or _details_hides_children)
            self._closed_popover_stack.append(
                _in_closed_popover or _popover_hides_children)
            if tag == 'noscript':
                self._noscript_depth += 1
            self._ah_true_stack.append(_ah_val == 'true')
            if _ah_val == 'true':
                self._ah_true_depth += 1
            if 'inert' in a:
                self._inert_depth += 1
            if tag == 'html' or a.get('lang') or a.get('xml:lang'):
                self._language_owners.append((tag, a))
            # A named subtree replaces its content for outer references.
            # IDs inside it can still be resolved independently.
            if (self._open_ids and not self._in_template and not _hidden
                    and (tag == 'svg' or (tag == 'span' and not _explicit_role(a)))
                    and not a.get('aria-labelledby')):
                subtree_name = (a.get('aria-label') or '').strip()
                if subtree_name:
                    for ref, depth, _ in self._open_ids:
                        if not self._named_id_scopes or depth >= self._named_id_scopes[-1]:
                            self._id_text_parts.setdefault(ref, []).append(subtree_name)
                    self._named_id_scopes.append(self._depth)
            if first_id:
                self._open_ids.append((a['id'], self._depth, _hidden or _skip_contents))
            if self._columns is not None:
                if self._columns.valid:
                    self._columns.start(tag, a, self._el_stack[-1][1], _hidden)
            elif not _hidden and ((tag == 'table' and 'role' not in a) or
                                  (tag == 'div' and (a.get('role') or '').strip().lower() in ('grid', 'table'))):
                self._columns = _SimpleColumns(a, tag == 'table')
            own_disabled = tag == 'fieldset' and 'disabled' in a
            self._editable_scope.append(editable)
            self._fieldset_scope.append((inherited_disabled or own_disabled, own_disabled))
            self._el_stack.append((tag, a, [], context))
            if _hidden:
                # marcos ocultos: su texto no sube a ningún candidato de
                # nombre prohibido (un lector no lo ve; un .sr-only sí,
                # porque el recorte NO entra en _hidden)
                self._hidden_frames.add(id(a))
            if tag == 'nav' and a.get('id'):
                self._nav_ids.add(a['id'])
            if a.get('onclick'):
                self._toggle_onclicks.append(a['onclick'])
        # A picture offers sources only to a following direct img child.
        if tag in ('source', 'img') and not self._in_template:
            picture = (self._el_stack[-1][1] if self._el_stack
                       and self._el_stack[-1][0] == 'picture' else None)
            candidates = (a.get('srcset') or '').strip(' ,\t\n\r\f')
            # Keep commas within URLs (notably data URLs). No viewport selection.
            first = candidates.split(None, 1)[0].rstrip(',') if candidates else ''
            if tag == 'source' and picture is not None and first:
                self._picture_sources.setdefault(id(picture), first)
            elif tag == 'img' and not (a.get('src') or '').strip():
                offered = self._picture_sources.get(id(picture)) if picture is not None else None
                if first or offered:
                    self._responsive_images[id(a)] = ('srcset', first) if first else ('picture', offered)
        image_input = tag == 'input' and (a.get('type') or '').strip().lower() == 'image'
        style = a.get('style') or ''
        if (tag in ('img', 'canvas', 'svg', 'object') or image_input
                or (tag == 'image' and self._svg_depth) or 'background' in style.lower()):
            # oráculo semiautomático (ACT qt1vmo / 0va7u6): candidatos en crudo,
            # la decisión de nombre es POST-parse (_oracle_questions). rendered =
            # dibujado en pantalla (hidden, display:none, template fuera;
            # aria-hidden NO cuenta: la imagen se ve aunque el árbol la ignore)
            if hasattr(self, '_review_roles'):
                context_roles = []
                for ancestor, attrs, _, _ in reversed(self._el_stack):
                    role = _explicit_role(attrs) or ('link' if ancestor == 'a' and 'href' in attrs else
                                                     ancestor if ancestor in ('button', 'figure', 'nav') else '')
                    if role in ('link', 'button', 'figure', 'navigation', 'nav') and role not in context_roles:
                        context_roles.append(role)
                if image_input:
                    context_roles.insert(0, 'button')
                self._review_roles[id(a)] = context_roles
            self.oracle_images.append(
                (tag, a, _hidden,
                 not (self._css_hidden_stack[-1] or self._in_template
                      or _own_hidden or self._class_hides('hidden')
                      or self._hidden_cls_set.intersection((a.get('class') or '').split())),
                 any((_fr[1].get('aria-label') or '').strip()
                     or (_fr[1].get('aria-labelledby') or '').strip()
                     for _fr in (self._el_stack if tag in _VOID else self._el_stack[:-1]))))
        if tag == 'template':
            self._in_template += 1
        elif tag == 'svg':
            self._svg_depth += 1
            # svg hijo de un control: su aria-label/aria-labelledby/<title>
            # aporta al nombre del control (accname 2F.ii: name-from-content
            # incluye el nombre accesible de cada descendiente — Chrome y
            # Firefox nombran «Submit Search» al botón-buscador del W3C WAI
            # así). aria-hidden en el svg lo excluye (icono decorativo).
            if self._ctrl and not _hidden \
                    and (a.get('aria-label') or a.get('aria-labelledby')) \
                    and (a.get('aria-hidden') or '').strip().lower() != 'true':
                self._ctrl[-1]['img_attrs'].append(a)
                self._ctrl[-1].setdefault('name_parts', []).append(a)
            # The generic role branch below opens the control exactly once.
            # A second push here would survive </svg> and swallow sibling text.
        elif tag == 'html':
            self.saw_html = True
            self.lang = (a.get('lang') or '').strip()
            # (subtag, es_idioma_base) del primer subtag inválido, o None.
            # Vacío o solo espacios no declara idioma: es lang_missing, que es
            # lo que espera b5c3f8
            self.lang_error = None if not self.lang else _lang_bad_subtag(self.lang)
            if self.lang_error and not self.lang_error[1]:
                self.lang_region_invalid = self.lang
        elif tag == 'body':
            self.saw_body = True
        elif tag == 'title' and not self._in_template and self._svg_depth == 0:
            # TODOS los <title> se acumulan en orden de documento: decide el
            # PRIMERO (modelo de ACT 2779a5: head vacío + body con texto falla;
            # title solo en body pasa; los de <template> son inertes). El
            # <title> de un <svg> es el NOMBRE del svg (accname): otra vía.
            self._in_title = True
        elif tag == 'title' and self._svg_depth > 0 and not self._in_template:
            self._in_svg_title = True
            self._svg_title_buf = []
        elif tag == 'script':
            self._in_script = True
            if a.get('src'):
                self._script_srcs.append(a['src'])
        if tag.startswith('flt-') or tag == 'flutter-view':
            # Joya 4 (oro-extra 3): Flutter web difiere su semántica — sin
            # activar el botón invisible de accesibilidad no hay flt-semantics
            # y el árbol medido está vacío. Los marcadores del HTML servido
            # (tags/atributos flt-*) son la pista demostrable estáticamente.
            self._flt_tokens.add(tag)
        for _v in a.values():
            for _m in re.findall(r'\bflt-[a-z][a-z0-9-]{2,}', str(_v)[:300]):
                self._flt_tokens.add(_m)
        if tag == 'style':
            self._in_style = True
        elif tag == 'link':
            if (a.get('rel') or '').lower() == 'stylesheet' and a.get('href'):
                self._icon_links.append(a['href'])
        elif tag == 'canvas':
            # attrs ahora; el texto de reserva se recoge en el endtag (pop)
            self.canvas_hidden[id(a)] = _hidden
        elif tag == 'meta':
            if not self._in_template and (a.get('name') or '').lower() == 'viewport':
                # el ÚLTIMO content decide (así se consume): su elem también
                self.viewport = (a.get('content') or '')
                self._viewport_elem = a
            elif (a.get('http-equiv') or '').lower() == 'refresh':
                self.meta_refresh = (a.get('content') or '')
                self.meta_refreshes.append((a.get('content') or ''))
                self._meta_refresh_elems.append(a)
        elif tag == 'img':
            # la decisión de nombre es POST-parse (nombre accesible = alt u
            # otras fuentes; presentación/none y hiddens quedan fuera)
            self._native_images.add(id(a))
            self.imgs_all.append((a, _hidden))
            alt = (a.get('alt') or '').strip()
            # una imagen oculta (aria-hidden, display:none…) NO aporta nombre
            # al control: accname la excluye del contenido
            decorative = (_explicit in ('none', 'presentation')
                          and not _is_focusable('img', a)
                          and not _ARIA_GLOBAL.intersection(a))
            if self._ctrl and not _hidden and not decorative:
                # la imagen interna aporta SU nombre completo al control
                # (alt, aria-label, title, labelledby — resuelto post-parse)
                self._ctrl[-1]['img_attrs'].append(a)
                self._ctrl[-1].setdefault('name_parts', []).append(a)
            elif self._ctrl and not decorative and _initial_state and not _hidden_aria \
                    and not _regular_css_hidden and not self._in_template:
                # E2: para el problema POTENCIAL al abrir el contenedor, la
                # imagen interna también aportaría nombre aunque ahora esté
                # bajo el display:none inicial.
                self._ctrl[-1].setdefault('potential_img_attrs', []).append(a)
            image_name = (a.get('aria-label') or '').strip() or alt
            # Keep explicit alt (including empty) and role overrides separate.
            tooltip = ''
            if (not image_name and 'alt' not in a and not _explicit
                    and not a.get('aria-labelledby') and not self._in_template):
                tooltip = (a.get('title') or '').strip()
            if not decorative:
                self._collect_graphic(a, _hidden, native=True)
            if (image_name or tooltip) and not decorative and not self._in_template:
                for ref, depth, root_hidden in self._open_ids:
                    if self._named_id_scopes and depth < self._named_id_scopes[-1]:
                        continue
                    if root_hidden or not _hidden:
                        self._id_text_parts.setdefault(ref, []).append(image_name or (tooltip,))
            if first_id and (image_name or tooltip):
                # el alt de una img ES su nombre accesible: un aria-labelledby
                # que apunte a esta img resuelve al alt (accname), no a ''
                self._id_text_parts.setdefault(a['id'], []).append(image_name or tooltip)
            if alt and not _hidden and not decorative:
                # el alt SE LEE: cuenta como texto bajo el lang de su
                # contexto (de46e4 — una img con alt es contenido textual)
                self._effective_lang_check()
            if self._heading_level is not None and not _hidden and not decorative:
                # nombre de la imagen (alt u otras fuentes) alimenta al
                # encabezado — salvo presentación/none u oculta (ffd0e9).
                # NOTA: una img DENTRO de un heading no es evidencia de
                # «imagen de texto» (1.4.5 exime logotipos; un gráfico de
                # datos no es texto) — solo el alt kilométrico sigue siendo
                # señal de revisión
                _nom_img = alt or (a.get('aria-label') or '').strip() \
                    or (a.get('title') or '').strip()
                if _nom_img:
                    self._heading_text.append(_nom_img)
            if len(alt) > 120:
                # solo el DATO (longitud del alt): el texto lo redacta la
                # emisión con el catálogo, en el idioma del informe
                self.images_of_text.append(len(alt))
        elif tag == 'object':
            # attrs ahora; el texto de reserva y la decisión de nombre (ACT
            # 8fc3b6) en el endtag y post-parse, como el canvas
            self.object_hidden[id(a)] = _hidden
            self._object_depth += 1
        elif tag == 'iframe':
            self.iframes_all.append((a, _hidden))
        elif tag == 'nav':
            self._in_nav += 1
        elif tag in _CONTROLS:
            if tag == 'button' and self._label_depth and self._label_button is None:
                self._label_button = a
            # Enlace no interactivo (ancla pura sin href): no se audita…
            # …salvo que declare un rol que exige nombre accesible: button,
            # link, menuitem, tab, progressbar… Entonces ES un control por rol
            # y sigue las mismas reglas que un div/span con ese rol (F03,
            # auditoría 25-dic): <a role="button" tabindex="0"></a> debe
            # producir ctrl_name como <button></button>.
            if tag == 'a' and not _href_present(a):
                _anchor_role = _explicit or ''
                if _anchor_role == 'menuitem' or _anchor_role in ('button', 'link') \
                        or _anchor_role in _NAME_REQUIRED_CONTROLS:
                    self._ctrl.append({'tag': tag, 'attrs': a, 'text': [], 'text_visible': [],
                                       'inner_img': False, 'img_attrs': [], 'hidden': _hidden,
                                       'depth': self._depth, 'kind': 'role:' + _anchor_role,
                                       'author_only': _anchor_role in _AUTHOR_ONLY_NAME,
                                       'initial_state': _initial_state})
            else:
                self._ctrl.append({'tag': tag, 'attrs': a, 'text': [], 'text_visible': [],
                                   'inner_img': False,
                                   'img_attrs': [], 'hidden': _hidden,
                                   # <summary> que no es el botón de un details:
                                   # no es control, no se le exige nombre (ACT 2t702h)
                                   'unnamed_ok': tag == 'summary'
                                   and not self._summary_is_details_summary(a),
                                   'initial_state': _initial_state})
                href = (a.get('href') or '').strip()
                if self._in_nav and href and not href.startswith('#'):
                    _nv = href.split('#')[0].rstrip('/')
                    if _nv not in self.nav_hrefs:
                        self.nav_hrefs.append(_nv)
                if href and re.search(r'help|contact|support|ayuda|contacto|soporte|asistencia',
                                      href, re.I):
                    # 3.2.6 juzga el ORDEN relativo de la ayuda repetida: lista
                    # ordenada y sin repetidos (un set perdía el orden)
                    _hp = href.split('#')[0].rstrip('/')
                    if _hp not in self.help_hrefs:
                        self.help_hrefs.append(_hp)
                if href and re.search(r'sitemap|site-map|mapa-del-sitio|mapa_web|mapaweb', href, re.I):
                    self.has_sitemap = True
                # 2.4.5 (G161): un ENLACE a la página de búsqueda también es una
                # vía — antes solo contaban <input type=search> y el landmark
                # search, y el buscador enlazado desde el menú no existía.
                # Solo una ruta RELATIVA A LA RAÍZ del propio sitio: un enlace
                # a un buscador externo (https://…/buscar/, //host/buscar) no
                # es una vía del sitio que se audita.
                if href and href.startswith('/') and not href.startswith('//') and re.search(
                        r'/(?:search|buscar|busqueda|b[uú]squeda|recherche)(?:[/?#]|$)',
                        href, re.I):
                    self.has_search = True
                # 2.4.5 vía adicional (4ª pasada, afinada 7ª): un índice/TOC
                # o bloque de relacionados SON formas de encontrar páginas —
                # por SUBCADENA en el último segmento: los límites de palabra
                # con puntuación dejaban fuera /blog/index.php, /articulos-relacionados
                if href:
                    _seg = href.split('#')[0].rstrip('/').split('/')[-1].lower()
                    if re.search(r'index|ind[ií]ce|contents|\btoc\b|related|relacionad|ver-tambien|see-also|sobre-este|more-like|similares|etiquetas|tags\b|categorias|categories|archivo|archive',
                                 _seg):
                        self.has_index = True
        elif tag == 'input':
            kind = (a.get('type') or 'text').lower()
            if kind == 'password':
                self._form_auth = True   # 3.3.8: form con password = autenticación
            if kind == 'image':
                self.inputs_image.append((a, _hidden))
            elif kind in ('submit', 'button', 'reset'):
                # decisión de nombre post-parse: el value es el nombre de un
                # input de botón (submit y reset tienen etiqueta por defecto
                # salvo que el value venga vacío)
                if _disabled_attr(tag, a):
                    self._disabled_controls.add(id(a))
                self.controls_raw.append((f'input:{kind}', a, '', [], _hidden))
                if _initial_state:
                    self.controls_initial_state[id(a)] = _initial_state
            if kind == 'search' or re.search(r'search|busqueda|b[uú]squeda', (a.get('name') or '') + (a.get('id') or ''), re.I):
                self.has_search = True
            if kind in _FIELDS:
                self.fields_raw.append((tag, kind, a, self._wrap_labels(a), _hidden))
                # 1.3.5 aplicabilidad y cobertura por SEPARADO (4ª pasada):
                # type=email asumía «dato de la persona usuaria» aunque fuera
                # el correo del DESTINATARIO, y autocomplete=off daba la
                # condición por cubierta — off/on no identifican propósito
                _recipient = re.search(
                    r'(?<![a-z0-9])(to|recipient|destinatari[oa]s?|destino|friend|amigo)(?![a-z0-9])',
                    ((a.get('name') or '') + ' ' + (a.get('id') or '')), re.I)
                _tok_ac = (a.get('autocomplete') or '').strip().lower()
                _covered = bool(_tok_ac) and _tok_ac not in ('off', 'on')
                if (not _covered) and kind != 'search' and not _recipient and (
                        kind in ('email', 'tel', 'password')
                        or _PERSONAL_DATA.search((a.get('name') or '') + ' ' + (a.get('id') or ''))):
                    self.missing_autocomplete.append(f'input type={kind} name={a.get("name") or "?"}'[:44])
                    self.autocomplete_elems.append(a)
        # ACT 73f2c2 excludes fixed-value inputs and disabled controls,
        # including disabled fieldsets except their first direct legend.
        if (tag in ('input', 'textarea', 'select') and 'autocomplete' in a
                and (tag != 'input' or kind not in (
                    'button', 'checkbox', 'file', 'image', 'radio', 'reset', 'submit', 'hidden'))
                and not inherited_disabled and 'disabled' not in a
                and (a.get('aria-disabled') or '').strip().lower() != 'true' and not _hidden):
            # ABNF exacta de la regla ACT 73f2c2 (HTML autofill): [section-*]?
            # [shipping|billing]? [home|work|mobile|fax|pager — solo si el
            # siguiente es email/impp/tel/tel-*]? campo [webauthn]? — los
            # campos disabled u hiddens quedan fuera (aplicabilidad)
            _toks = [t.lower() for t in (a['autocomplete'] or '').split()]
            _mal = None
            if not (_toks == ['on'] or _toks == ['off']):
                _i = 0
                if _toks and _SECTION.match(_toks[0]):
                    _i = 1
                if len(_toks) > _i and _toks[_i] in _MOD_ADDRESS:
                    _i += 1
                if len(_toks) > _i and _toks[_i] in _MOD_CONTACT:
                    if len(_toks) > _i + 1 and _toks[_i + 1].split(':')[-1] in _FIELDS_AFTER_CONTACT:
                        _i += 1
                    else:
                        _mal = _toks[_i]      # «work photo»: contacto exige su campo pegado
                if _mal is None:
                    _remainder = _toks[_i:]
                    if not _remainder or _remainder[0].split(':')[-1] not in _AUTOFILL_FIELDS:
                        _mal = _remainder[0] if _remainder else (_toks or [None])[0]
                    elif len(_remainder) == 2 and _remainder[1] != 'webauthn':
                        _mal = _remainder[1]
                    elif len(_remainder) > 2:
                        _mal = _remainder[1]
                    if _mal is None and _remainder:
                        # 1.3.5 propósito contradicho: el type y el token de
                        # autocomplete de familias de dato distintas (determinista:
                        # type=email + postal-code SIEMPRE es error; type=email +
                        # username es el login por correo y queda exento)
                        _contra = _AUTOCOMPLETE_CONTRA.get(kind or 'text') if tag == 'input' else None
                        if _contra and _remainder[0].split(':')[-1] in _contra:
                            self.autocomplete_mismatch.append(
                                f'type={kind} autocomplete="{(a.get("autocomplete") or "")[:20]}"'[:56])
            if _mal:
                self.autocomplete_invalid_elems.append(a)
                self.autocomplete_invalid.append(
                    f'{_mal} ({tag} name={a.get("name") or "?"})'[:60])
        if tag in ('select', 'textarea'):
            self.fields_raw.append((tag, tag, a, self._wrap_labels(a), _hidden))
        elif tag == 'label':
            self._label_depth += 1
            self._label_text_current = []
            self._label_elem_stack.append(a)
            self._label_for_stack.append((a.get('for') or '') if 'for' in a else None)
            self._implicit_targets.append(None)
            self._label_visible_stack.append(not _hidden)
            if 'for' in a and not self._in_template:
                self._label_for_pend.append((a, a.get('for') or ''))
            if a.get('for') and not self._in_template:
                self._labels_for[a['for']] = self._labels_for.get(a['for'], 0) + 1
                if self._labels_for[a['for']] > 1:
                    self.labels_for_dups[a['for']] = self._labels_for[a['for']]

        elif tag == 'marquee':
            self.mobiles.append('<marquee>')
        elif tag == 'blink':
            self.mobiles.append('<blink>')
        elif tag == 'track':
            # Only a missing kind defaults to subtitles. Empty is invalid.
            kind = (a.get('kind', 'subtitles') or '').lower()
            # Track is void. Only its immediate media parent owns it.
            if self._el_stack and not self._in_template:
                kinds = self._media_tracks.get(id(self._el_stack[-1][1]))
                if kinds is not None and (a.get('src') or '').strip():
                    kinds.add(kind)
        elif tag in ('video', 'audio'):
            if not self._in_template and not self._css_hidden_stack[-1]:
                if tag == 'video' and 'muted' not in a:
                    self.videos += 1
                    self._media_tracks[id(a)] = set()
                elif tag == 'audio' and 'controls' in a:
                    self._media_tracks[id(a)] = set()
            # 1.4.2 aplica a audio QUE SUENA sin control: muted = nada audible;
            # controls = el usuario puede pararlo — ambos pasan (el hero-video
            # muted de toda landing no es un fallo de Audio Control)
            if 'autoplay' in a and 'muted' not in a and 'controls' not in a \
                    and not self._in_template:
                self.media_autoplay += 1
                self.media_autoplay_elems.append(a)
        elif tag in ('ul', 'ol'):
            self._list_depth += 1
        elif tag == 'li':
            self._li_depth += 1
        if tag == 'br' and self._p_bullets is not None and not self._in_template:
            self._p_brs += 1
        if tag == 'p' and not self._in_template:
            self._p_bullets = 0
            self._p_brs = 0
        if tag == 'table':
            # A presentational role is ignored on focusable elements and
            # elements with global ARIA properties.
            counted = not self._in_template and not self._css_hidden_stack[-1] and (
                role not in ('presentation', 'none') or _is_focusable(tag, a)
                or bool(_ARIA_GLOBAL.intersection(a))
                or (a.get('contenteditable') or '').lower() == 'true'
                or a.get('contenteditable') == '')
            self._table_stack.append(_Table(a, counted, _hidden))
            self.tables += int(counted)
        elif tag in ('tr', 'thead', 'tbody', 'tfoot') and self._table_stack and not self._in_template:
            table = self._table_stack[-1]
            table.finish_row()
            if tag == 'tr':
                table.row_number += 1
                table.context_column = 0
            else:
                table.active_row_span_end = 0
        elif tag in ('th', 'td', 'caption') and self._table_stack and not self._in_template:
            table = self._table_stack[-1]
            if table.counted:
                if tag == 'caption':
                    table.data = True
                else:
                    table.record_cell(tag, a, _hidden)
                    table.has_th |= tag == 'th'
                    if table.headers_apply and not _hidden:
                        table.add_visible_cell(tag == 'th', a)
                    if tag == 'td' and ('scope' in a or 'headers' in a):
                        table.data = True
                    cell_id = a.get('id')
                    role = (a.get('role') or '').strip().lower()
                    if cell_id and (tag == 'th' or role in ('columnheader', 'rowheader')):
                        table.header_ids.add(cell_id)
                        if not _hidden:
                            table.visible_header_ids.add(cell_id)
                    if (a.get('headers') or '').strip(' \t\n\f\r'):
                        table.references.append((a, _hidden))
        elif tag == 'main' or (a.get('role') or '').lower() == 'main':
            self.hay_main = True
            if a.get('id'):
                self._landmark_ids.add(a['id'])
        elif tag not in _CONTROLS + ('input', 'select', 'textarea', 'label', 'option',
                                      'video', 'audio', 'details', 'summary'):
            _role_v = _explicit or ''
            # aria-hidden alone does not prevent pointer interaction. Keep
            # keyboard evidence separate from accessibility-tree visibility.
            pointer_candidate = (_role_v in ('button', 'link') or a.get('onclick')) and not (
                self._in_template or _own_hidden or self._css_hidden_stack[-1]
                or 'inert' in a or self._inert_depth or _is_native_focusable(tag, a)
                or self._focus_hidden_class()
                or ('contenteditable' in a and (a.get('contenteditable') or '').lower()
                    in ('', 'true', 'plaintext-only')))
            if _role_v in ('group', 'radiogroup') and not self._in_template:
                # grupo con nombre accesible = alternativa legítima al fieldset
                # (técnica ARIA de H71): se computa al abrir, se cierra en endtag
                if tag not in _VOID and ((a.get('aria-label') or '').strip()
                                         or (a.get('aria-labelledby') or '').strip()):
                    self._named_groups.add(id(a))
            if _role_v in _ROLE_FIELDS and _role_v not in ('none', 'presentation'):
                # campos por rol (textbox, searchbox…): mismos requisitos de
                # nombre — pero un <label> envolvente NO los etiqueta: el
                # label solo asocia con elementos LABELABLE (input, select,
                # textarea…), un div con role no lo es (e086e5)
                self.fields_raw.append((tag, 'role:' + _role_v, a, False, _hidden))
                if tag not in _VOID:
                    self._role_field_text[id(a)] = []
                    self._role_text_stack.append(a)
            elif _role_v in ('button', 'link', 'menuitem') or _role_v in _NAME_REQUIRED_CONTROLS:
                # controles por rol: también necesitan nombre (97a4e1, m6b1q3) —
                # entran en la pila de controles para recoger su texto interno
                self._ctrl.append({'tag': tag, 'attrs': a, 'text': [], 'text_visible': [],
                                   'inner_img': False,
                                   'img_attrs': [], 'hidden': _hidden, 'depth': self._depth,
                                   'kind': 'role:' + _role_v,
                                   'author_only': _role_v in _AUTHOR_ONLY_NAME,
                                   'initial_state': _initial_state})
                # 2.1.1: un rol interactivo en tag NO enfocable de nacimiento
                # exige tabindex — sin él el control es inalcanzable por
                # teclado (el JS podría añadirlo en runtime: señal de revisión,
                # el pase rendered confirma). Los <template> son inertes.
                if (_role_v in ('button', 'link') and not _hidden and pointer_candidate
                        and _ti_num is None):
                    self.role_no_tabindex.append(f'{tag}[role={_role_v}]')
                    self.role_no_tabindex_elems.append(a)
            elif _role_v == 'img' and tag != 'img':
                # div[role=img] con imagen de fondo: también necesita nombre (23a2a8)
                self.imgs_all.append((a, _hidden))
                image_name = (a.get('aria-label') or '').strip()
                if not _hidden and tag != 'svg' and self._ctrl and (
                        image_name or a.get('aria-labelledby') or a.get('title')):
                    self._ctrl[-1]['img_attrs'].append(a)
                    self._ctrl[-1].setdefault('name_parts', []).append(a)
                self._collect_graphic(a, _hidden)
                if image_name and not self._in_template:
                    for ref, depth, root_hidden in self._open_ids:
                        if self._named_id_scopes and depth < self._named_id_scopes[-1]:
                            continue
                        if depth < self._depth and (root_hidden or not _hidden):
                            self._id_text_parts.setdefault(ref, []).append(image_name)
            elif _role_v in _SVG_NAMED_ROLES - {'img'} and self._svg_depth and tag != 'use' \
                    and not any(_fr[0] in _SVG_UNRENDERED for _fr in self._el_stack):
                # elemento SVG con rol explícito graphics-document/graphics-symbol:
                # mismo nombre exigido que svg[role=img] (ACT 7d6734). Lo que
                # cuelga de defs/symbol/pattern… no se renderiza y queda fuera;
                # <use> puede heredar el <title> del símbolo referenciado: no se
                # sabe sin resolver el href, no se acusa
                self.imgs_all.append((a, _hidden))
            if a.get('onclick') and _role_v not in ('button', 'link') \
                    and _ti_num is None and pointer_candidate:
                # candidato a «click no enfocable»: se CONFIRMA al cerrar salvo
                # que el subárbol contenga un control nativo (delegación de
                # eventos / wrappers de analytics sobre un <button> real)
                if tag in _VOID:
                    self.stray_clicks.append(tag)
                    self.stray_click_elems.append(a)
                else:
                    self._stray_pend.append([tag, a, self._depth, False])
        # v3.9: 2.5.2 sospecha de activación en down-event — PERO solo si el
        # elemento no completa en up (onclick/onpointerup/onmouseup presentes):
        # un mousedown de arrastre/selección con click normal NO es down-event
        if not self._in_template:
            for _de in ('onmousedown', 'ontouchstart', 'onpointerdown'):
                if a.get(_de):
                    if not (a.get('onclick') or a.get('onpointerup') or a.get('onmouseup')):
                        self.down_events.append(f'{tag}[{_de}]')
                    break
        # v3.12: 2.2.2 inline looping animation
        style = a.get('style') or ''
        if 'animation' in style and 'infinite' in style:
            self.mobiles.append(f'{tag}[style animation…infinite]')
        # v3.12: 2.5.1 gesture without click alternative (attribute-level hint)
        if a.get('ontouchmove') or a.get('ondrag'):
            if not (a.get('onclick') or tag in ('input', 'button', 'a')):
                self.gestures.append(f'{tag}[{list(a)[0] if a else ""}]')
        # 2.1.1: onfocus="blur()" — el control se quita a sí mismo el foco
        # en cuanto el teclado lo deja ahí: inalcanzable por teclado. El
        # caso exacto que el scanner de GitHub no caza (issue 288 suyo).
        _of = (a.get('onfocus') or '')
        if 'blur' in _of.lower():
            self.focus_blur.append(f'<{tag} onfocus="{_of[:30]}">')
            self.focus_blur_elems.append(a)
        # forms: placeholder-only, required sin indicio, financial
        if tag == 'form':
            self._form_depth += 1
            self._form_owners.append(a)
            self._financial_form = False
            self._confirm_form = False
            self._form_captchas = []
            action = (a.get('action') or '').lower() + (a.get('id') or '').lower()
            if re.search(r'pay|purchase|checkout|buy|order|contract|legal|billing',
                         action, re.I):
                self._financial_form = True
            if re.search(r'login|log-in|signin|sign-in|auth|session|sso|register|'
                         r'registro|acces|password', action, re.I):
                self._form_auth = True
        if not self._in_template:
            _kind_f = ((a.get('type') or 'text').strip().lower()
                       if tag == 'input' else tag)
            # 3.3.2 required sin indicación — en TODO campo, con o sin
            # placeholder: la decisión es POST-parse, porque el «*» puede vivir
            # en el texto del <label for> (declarado después del campo)
            _is_required = 'required' in a \
                or (a.get('aria-required') or '').strip().lower() == 'true'
            if tag in ('input', 'select', 'textarea') and _is_required \
                    and _kind_f not in ('submit', 'button', 'reset', 'hidden',
                                        'image'):
                self._required_pend.append((tag, a))
            if (tag in ('input', 'textarea', 'select') and not _hidden
                    and 'disabled' not in a and 'readonly' not in a
                    and _kind_f not in ('hidden', 'submit', 'button', 'reset', 'image',
                                        'radio', 'checkbox', 'file')):
                tokens = (a.get('autocomplete') or '').lower().split()
                if tokens and tokens[-1] in _REDUNDANT_TOKENS:
                    owner = self._form_owners[-1] if self._form_owners else None
                    if owner is not None or 'form' in a:
                        self._pending_autocomplete.append((a, owner, ' '.join(tokens)))
            # 1.3.1: grupo de radios (mismo name, ≥2). El cierre es POST-parse:
            # hace falta fieldset O un grupo ARIA con nombre (H71 / ARIA17)
            if _kind_f == 'radio' and (a.get('name') or '').strip():
                owner = self._form_owners[-1] if self._form_owners else None
                self._pending_choices.append((a, owner, self._fieldset_depth, bool(self._named_groups)))
        if tag == 'fieldset':
            self._fieldset_depth += 1
        if tag in ('button', 'input'):
            val = (a.get('value') or a.get('data-action') or '').lower()
            if re.search(r'confirm|verificar|review|revisar|accept|aceptar', val):
                self._confirm_form = True
            # checkbox de términos
        if tag == 'input' and a.get('type') == 'checkbox':
            nm = (a.get('name') or '').lower()
            # el patrón español más común («confirmo», «revisado») era
            # invisible para un regex anglocéntrico: una casilla de
            # confirmación/revisión ES un paso de revisión (3.3.4)
            if re.search(r'terms|accept|agree|terminos|aceptar|legal|privacy'
                         r'|confirm|revisado|revisar', nm):
                self._confirm_form = True
        if a.get('draggable') and (a.get('draggable') or '').lower() != 'false':
            if not a.get('onclick') and tag not in ('input', 'button'):
                self.drag_handlers.append(f'{tag}[draggable]')
        live = (a.get('aria-live') or '').strip().lower()
        # Explicit off overrides implicit live roles. An invalid token alone
        # is reported by the ARIA validator and supplies no live semantics.
        if not self._in_template and (live in ('polite', 'assertive') or
                (live != 'off' and _explicit in ('status', 'alert', 'log'))):
            self.status_regions += 1
            if _hidden:
                _lr = a.get('role') or 'aria-live=' + live
                self.live_hidden.append(tag + '[' + _lr + ']')
                self.live_hidden_elems.append(a)
        # 1.3.1: aria-hidden="true" en el documento entero — la página
        # desaparece del árbol de accesibilidad (resto de depuración casi
        # siempre). "until-found" es legal: contenido revelable.
        if tag in ('html', 'body') and (a.get('aria-hidden') or '').strip() == 'true':
            self.aria_hidden_doc = tag
        # 4.1.2: popovertarget solo actúa en button/input; en cualquier otro
        # elemento la invocación declarativa jamás dispara. Con onclick el
        # autor puede abrir el popover por JS: fuera.
        if 'popovertarget' in a and tag not in ('button', 'input') \
                and not a.get('onclick') and not self._in_template:
            self.popover_targets_bad.append(a)
        # 4.1.2: diálogo sin nombre. Al CONTRARIO que las regiones vivas, los
        # diálogos EXIGEN nombre accesible (aria-label/aria-labelledby/title;
        # NO se nombran por su contenido). Solo visibles: un dialog nativo
        # cerrado aún no está en el árbol. La decisión labelledby es POST-parse
        if not self._in_template and not _hidden \
                and ((a.get('role') or '').strip().lower() in ('dialog', 'alertdialog')
                     or (tag == 'dialog' and 'open' in a)):
            self._dialogs_pend.append(a)
        # Only flag generic HTML containers. Context-dependent native roles
        # and custom elements need the accessibility tree when opened.
        if 'popover' in a and not self._in_template and tag in ('div', 'span') and (
                _explicit_role(a) in (None, 'generic', 'presentation', 'none')):
            self.popovers_no_role.append(a)
        # 3.3.8: bloquear PEGAR en un campo de credencial obliga a escribir
        # la contraseña de memoria (test de función cognitiva); los gestores
        # pegan. Solo credenciales: el bloqueo en editores rich-text suele
        # ser sanitización, no un test.
        if tag in ('input', 'textarea') and a.get('onpaste') \
                and not self._in_template:
            _op = a['onpaste'].lower()
            _cred = 'password' in (
                (a.get('type') or '') + ' ' + (a.get('autocomplete') or '')
                + ' ' + (a.get('name') or '') + ' ' + (a.get('id') or '')
                + ' ' + (a.get('autocomplete') or '')).lower()
            if _cred and ('return false' in _op or 'preventdefault' in _op):
                self.paste_blocks.append(f'{tag}[{a.get("type", "")} onpaste]')
                self.paste_block_elems.append(a)
        # v3.12: 2.5.4 motion actuation handlers
        for _ma in ('ondeviceorientation', 'ondevicemotion'):
            if a.get(_ma):
                self.motions.append(f'{tag}[{_ma}]')
        # v3.12: 1.3.4 orientation lock hints (attribute/inline level)
        if tag == 'meta' and 'orientation' in (a.get('content') or '').lower() \
                and 'lock' in (a.get('content') or '').lower():
            self.orientation_locks.append('meta orientation lock')
        # v3.9: 3.3.8 captcha — SOLO dentro de un form de autenticación (la
        # decisión es del endtag del form: ahí se sabe si hubo password/login)
        if not self._in_template:
            for _v in (a.get('src') or '', a.get('href') or '', a.get('id') or ''):
                if re.search(r'recaptcha|hcaptcha|turnstile|captcha', _v, re.I):
                    self._form_captchas.append(f'{tag} {_v[:50]}')
                    break
            if (a.get('name') or '').lower().find('captcha') >= 0:
                self._form_captchas.append(f'input name={a["name"][:30]}')
        # v3.1/v3.3: validez ARIA (atributos, referencias y VALORES) — el
        # contenido de <template> es inerte: sus aria-* no existen en el DOM
        for _ar in _ARIA_IDREFS if not self._in_template else ():
            # aria-errormessage solo se consulta cuando el campo es inválido:
            # con aria-invalid="false" (o sin él) una referencia muerta no
            # estorba a nadie
            if _ar == 'aria-errormessage' and (a.get('aria-invalid') or '').strip().lower() != 'true':
                continue
            if a.get(_ar):
                self.aria_lists.append((_ar, tuple(a[_ar].split()), a))
        # referencias a OTROS elementos: un combobox apunta a su lista, un
        # propietario a lo que reubica. Se deciden al cierre del documento (la
        # referencia puede ir por delante del elemento) y con matices:
        # aria-owns y aria-flowto bastan con que resuelva una sola; aria-controls
        # no exige nada con aria-expanded="false" ni con aria-haspopup (el panel
        # se crea al abrir)
        for _ar in _ARIA_LINK_REFS if not self._in_template else ():
            if a.get(_ar) and not (
                    _ar == 'aria-controls' and (
                        (a.get('aria-expanded') or '').strip().lower() == 'false'
                        or (a.get('aria-haspopup') or '').strip())):
                self.aria_links.extend((_ar, _ref, a) for _ref in a[_ar].split())
        for _ar, _val in a.items() if not self._in_template else ():
            if not _ar.startswith('aria-'):
                continue
            if _ar not in _ARIA_ATTRS:
                # ACT 5f99a7: WAI-ARIA 1.2 no define el atributo (errata,
                # atributo de otro framework…): el navegador lo ignora
                self.unknown_aria_attrs.append(f'{_ar}="{(_val or "")[:24]}"')
                self.unknown_aria_elems.append(a)
            _val = (_val or '').strip().lower()
            if not _val:
                continue    # atributo sin valor: nada que validar (6a7281)
            _before = len(self.aria_values)
            if _ar in _ARIA_BOOL and _val not in ('true', 'false') \
                    and not (_val == 'mixed' and _ar in ('aria-pressed', 'aria-checked')) \
                    and not (_val == 'undefined' and _ar in _ARIA_BOOL_UNDEFINED):
                self.aria_values.append({'attr': _ar, 'val': _val, 'type': 'bool'})
            elif _ar in _ARIA_INT and not _INT_VALUE.fullmatch(_val):
                self.aria_values.append({'attr': _ar, 'val': _val, 'type': 'int'})
            elif _ar in _ARIA_INT and _bounded_attribute_int(_val) < _ARIA_INT_MIN[_ar]:
                # nivel, posición, índice y extensión empiezan en 1; de los
                # totales solo -1 es «desconocido» (WAI-ARIA 1.2)
                self.aria_values.append({'attr': _ar, 'val': _numeric_example(_val), 'type': 'min',
                                         'min': _ARIA_INT_MIN[_ar]})
            elif _ar in _ARIA_NUM and not _ARIA_NUMBER.fullmatch(_val):
                self.aria_values.append({'attr': _ar, 'val': _val, 'type': 'num'})
            elif _ar in _ARIA_TOKEN_LISTS:
                # es una LISTA: cada token debe ser válido; una lista entera
                # válida nunca llega al caso genérico
                if any(_tk not in _ARIA_TOKENS[_ar] for _tk in _val.split()):
                    self.aria_values.append({'attr': _ar, 'val': _val, 'type': 'tokens',
                                             'valid_tokens': '/'.join(sorted(_ARIA_TOKENS[_ar]))})
            elif _ar in _ARIA_TOKENS and _val not in _ARIA_TOKENS[_ar]:
                self.aria_values.append({'attr': _ar, 'val': _val,
                                          'type': 'tokens',
                                          'valid_tokens': '/'.join(sorted(v for v in _ARIA_TOKENS[_ar] if v))})
            if len(self.aria_values) > _before:
                # un elemento por valor inválido: el informe lo localiza
                self.aria_value_elems.extend([a] * (len(self.aria_values) - _before))
        if a.get('role') and not self._in_template:
            # role admite LISTA de tokens con reserva: manda el PRIMER token
            # válido (role="foo button" es un botón). Sin ninguno el navegador
            # ignora el atributo y se acusa el primero; son roles desconocidos
            # también los abstractos, que la especificación prohíbe usar
            _role_raw = (a.get('role') or '').strip()
            if _role_raw:
                # role=" " llega como atributo presente pero sin tokens: nada
                # que acusar y nada que rompa (crash: _tokens[0] sin tokens)
                _tokens = _role_raw.lower().split()
                _effective = next((_tk for _tk in _tokens if _role_known(_tk)), None)
                if _effective is not None and len(_tokens) > 1:
                    # WAI-ARIA 1.2 prohibits abstract roles in markup. ACT
                    # 674b10 still accepts a list with a concrete fallback.
                    _abstract = list(dict.fromkeys(t for t in _tokens if t in _ABSTRACT_ROLES))
                    if _abstract:
                        self.mixed_role_count += 1
                        if len(self.mixed_role_samples) < MAX_PATHS:
                            self.mixed_role_samples.append((a, _effective, _abstract))
                if _effective is None:
                    self.unknown_roles.append(_tokens[0])
                    if len(self.unknown_role_elems) < 400:
                        self.unknown_role_elems.append(a)
        # 4.1.2: aria-label o aria-labelledby en un elemento cuyo rol prohíbe
        # nombrarlo. Candidato aquí; la decisión es POST-parse (hace falta el
        # texto del elemento y el de sus referencias, que pueden ir después)
        if ((a.get('aria-label') or '').strip() or (a.get('aria-labelledby') or '').strip()) \
                and not self._in_template and not _hidden and not self._focus_hidden_class() \
                and _name_prohibited(tag, a, self._el_stack):
            if len(self._name_proh_pend) < 400:
                self._name_proh_pend.append((tag, a))
                if tag not in _VOID:
                    self._name_proh_open.add(id(a))
            else:
                self._name_proh_omitted += 1
        # ── reglas ACT de roles (glosario: el rol explícito es el 1er token válido) ──
        # Lo oculto (hidden, display:none, aria-hidden, <template>) no está en el
        # árbol de accesibilidad: las reglas de roles no lo miran.
        _decorative = _explicit in ('none', 'presentation') or (
            tag == 'img' and _explicit is None and 'alt' in a and not (a.get('alt') or ''))
        if (_explicit or _decorative) and not self._in_template and not _hidden \
                and not self._focus_hidden_class():
            if _explicit in _ROLE_REQUIRED:
                # ACT 4e8ab6: el rol explícito exige sus estados y propiedades
                # (WAI-ARIA 1.2), salvo que el elemento ya tenga ese mismo rol
                # implícito: entonces mandan sus atributos nativos (un
                # input[type=range][role=slider] no necesita aria-valuenow) y la
                # regla no aplica. El separador solo exige valor si es enfocable.
                _applies = _implicit_role(tag, a) != _explicit \
                    and (_explicit != 'separator' or _is_focusable(tag, a))
                # aria-valuetext da el valor en palabras («3 minutos»): el
                # lector lo anuncia y aria-valuenow deja de faltar
                _missing = [prop for prop in _ROLE_REQUIRED[_explicit] if _applies
                            and not (a.get(prop) or '').strip()
                            and not (prop == 'aria-valuenow' and (a.get('aria-valuetext') or '').strip())
                            and not _HOST_PROVIDES.get(prop, _no_host_attr)(tag, a)]
                if _missing:
                    self.roles_without_state.append(f'{tag}[role={_explicit}] ({", ".join(_missing)})')
                    self.roles_without_state_elems.append(a)
            if _decorative:
                # ACT 46ca7f: marcado como decorativo pero ENFOCABLE o con un aria-*
                # global → el navegador lo expone con su rol implícito (resolución
                # de conflictos de roles presentacionales).
                _globals = sorted(k for k in a if k in _ARIA_GLOBAL and (a[k] or '').strip())
                if (_globals or _in_tab_order(tag, a)):
                    _tab = _tabindex_value(a)
                    _marks = _globals + (['tabindex'] if _tab is not None and _tab >= 0 else [])
                    self.decorative_exposed.append(
                        (f'{tag}[role={_explicit}]' if _explicit else f'{tag}[alt=""]')
                        + ('[' + ', '.join(_marks) + ']' if _marks else ''))
                    self.decorative_exposed_elems.append(a)
        # ACT 5c01ea: estado o propiedad ARIA que el rol del elemento no admite. Lo
        # oculto no está en el árbol de accesibilidad: la regla no aplica.
        _np = _attr_not_permitted(tag, a) if not self._in_template and not _hidden else None
        if _np and not self._focus_hidden_class():
            _attr, _exp = _np
            self.attr_not_permitted.append(
                f'{tag}[{_attr}]' if _exp is None else f'{tag}[role={_exp}][{_attr}]')
            self.attr_not_permitted_elems.append(a)
        if tag in ('html', 'body') and tag not in self._root_attrs:
            self._root_attrs[tag] = a     # 1.3.4: giro por @media orientation (ACT b33eff)
        landmark_role = a.get('role', '').lower() if a.get('role') in (
            'banner', 'contentinfo', 'navigation', 'complementary', 'main', 'form', 'search', 'region') else None
        lm = tag if tag in ('header', 'footer', 'nav', 'aside', 'main', 'search') else landmark_role
        if lm and not self._in_template:
            if a.get('id'):
                self._landmark_ids.add(a['id'])
            if lm == 'search':
                # un landmark search ES un mecanismo de búsqueda (2.4.5)
                self.has_search = True
            if not (a.get('aria-label') or a.get('aria-labelledby')):
                t = self.landmarks.setdefault(lm, [0, 0])
                t[0] += 1
                t[1] += 1
            else:
                self.landmarks.setdefault(lm, [0, 0])[1] += 1
        if a.get('accesskey') and not self._in_template:
            k = (a.get('accesskey') or '').strip().lower()
            if k:
                self.accesskeys[k] = self.accesskeys.get(k, 0) + 1
        if self._list_depth > 0 and self._li_depth == 0 \
                and tag not in ('li', 'script', 'template', 'ul', 'ol'):
            self._bad_list += 1
        # 4.1.2/2.1.2: enfocable dentro de un subárbol aria-hidden=true — el
        # aria-hidden=false anidado NO exime (ACT 6cfa84). No es enfocable:
        # hidden por CSS/hidden (fuera de la navegación por tab — INCLUIDO el
        # display:none POR CLASE, el patrón hamburguesa .menu{display:none}),
        # tabindex negativo (cualquiera, no solo -1), o disabled.
        _css_hidden = _own_hidden \
            or self._css_hidden_stack[-1] or self._focus_hidden_class()
        # Explicit tabindex cannot make a hidden input or disabled form
        # control tabbable. A non-primary summary needs explicit tabindex.
        blocked = (_disabled_attr(tag, a)
                   or (inherited_disabled and tag in ('button', 'input', 'select', 'textarea'))
                   or (tag == 'input' and (a.get('type') or '').lower() == 'hidden'))
        native = editing_host or (native_summary if tag == 'summary' else _is_native_focusable(tag, a))
        _enfocable = not blocked and not _css_hidden and (
            native if _ti_num is None else _ti_num >= 0)
        # [inert] — en el propio elemento o en un ancestro abierto — saca el
        # subárbol entero de la navegación por tab: nada dentro es enfocable
        # (el pase renderizado ya lo eximía; el estático lo acusaba en high)
        if 'inert' in a or self._inert_depth > 0:
            _enfocable = False
        # centinela de foco off-screen (patrón modal): un link fuera de vista
        # cuyo id aparece en los scripts (el wiring de focus) NO cuenta — la
        # regla lo define así (mueve el foco al recibirlo). El <script> suele
        # llegar DESPUÉS del link: la decisión se difiere a post-parse
        if (_hidden_aria or self._ah_true_depth > 0) and _enfocable:
            if re.search(r'(top|left)\s*:\s*-\d{3,}', a.get('style') or '', re.I):
                self._ahf_deferred.append((tag, a, a.get('id')))
            else:
                self.aria_hidden_focusable.append(tag)
                self.aria_hidden_focusable_elems.append(a)
        # 4.1.2/ACT 307n5z: un rol con hijos presentacionales (button, checkbox,
        # img…) que CONTIENE algo de la navegación secuencial: el foco cae en un
        # nodo que no está en el árbol de accesibilidad, sin nombre ni rol. Los
        # ancestros abiertos se guardan por profundidad; lo que ya cerró se
        # descarta aquí (un </div> suelto cierra varios a la vez).
        self._pc_open = [_open for _open in self._pc_open
                         if _open[0] <= self._depth - (0 if tag in _VOID else 1)]
        if self._pc_open and _enfocable and not self._in_template \
                and not (tag == 'button' and any(_fr[0] == 'button' for _fr in self._el_stack[:-1])):
            # el botón anidado en otro botón el navegador lo cierra: son hermanos
            self.presentational_focusable.append(f'{self._pc_open[-1][1]} > {tag}')
            self.presentational_focusable_elems.append(self._pc_open[-1][2])
        # solo importan los contenedores reales: el <button> nativo y cualquier
        # elemento con rol explícito de la lista (img, input y hr son vacíos; el
        # contenido de reserva de meter/progress no se renderiza)
        if tag not in _VOID and not self._in_template and (
                _explicit in _PRESENTATIONAL_CHILDREN or (tag == 'button' and not _explicit)):
            self._pc_open.append(
                (self._depth, f'{tag}[role={_explicit}]' if _explicit else tag, a))
        if tag == 'area' and _href_present(a):
            # <area> es void: sin pila de control — se registra directo (el
            # nombre le llega del alt)
            self.controls_raw.append(('area', a, '', [], _hidden))
            if _initial_state:
                self.controls_initial_state[id(a)] = _initial_state
        if tag == 'main' and not self._in_template:
            # main es top-level por definición: anidado
            # en section/aside/nav/article/main/header/footer no es ni landmark
            # válido ni estructura honesta (1.3.1)
            # [-1] es el PROPIO main (ya apilado cuando corre este chequeo):
            # el ancestro a mirar empieza uno antes
            for index in range(len(self._paths.stack) - 2, -1, -1):
                _utag = self._paths.stack[index][0]
                if _utag in ('section', 'aside', 'nav', 'article', 'main',
                             'header', 'footer'):
                    self.nested_main.append(f'<{_utag}> … <main>')
                    break
                if _utag == 'body':
                    break
        if tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            # role=none/presentation APAGA la semántica del encabezado; un
            # aria-level válido la SOBRESCRIBE (accname: h3[aria-level=4] ES 4)
            _hrole = (a.get('role') or '').strip().lower()
            # …salvo que lleve un atributo aria-* encima: entonces el
            # navegador NO lo apaga (Presentational Roles Conflict Resolution,
            # ARIA 1.2) y lo sigue exponiendo como encabezado — sin nombre, es
            # un encabezado vacío (ffd0e9)
            _presentational = _hrole in ('none', 'presentation') and not any(
                _name.startswith('aria-') for _name in a)
            if _presentational or self._in_template:
                pass
            elif _hrole and _hrole not in ('heading', 'none', 'presentation') \
                    and _hrole in _ROLES_ARIA:
                # un rol VALIDO distinto de heading SUSTITUYE al de heading
                # (la primera regla de ARIA): h2 role=button desaparece de la
                # navegación por encabezados del AT — se registra (1.3.1).
                # (7a pasada) un rol DESCONOCIDO (role="bogus heading") el
                # navegador lo IGNORA y el h2 SIGUE siendo heading: sin aviso
                if not _hidden:
                    _nm = (a.get('aria-label') or '').strip()[:24]
                    self.heading_role_removed.append(
                        f'{tag} role="{_hrole}"' + (f' "{_nm}"' if _nm else ''))
            else:
                self._heading_level = int(tag[1])
                _alv = re.match(r'\d+', str(a.get('aria-level') or ''))
                if _alv:
                    self._heading_level = _bounded_attribute_int(_alv.group())
                    if self._heading_level > 6:
                        self.aria_level_gt6.append(
                            f'{tag} aria-level="{_numeric_example(_alv.group())}"')
                self._heading_text = []
                self._heading_attrs = a
                self._heading_hidden = _hidden
                self._heading_tag = tag
        elif (a.get('role') or '').lower() == 'heading' and not self._in_template:
            # role=heading cuenta como encabezado para el nombre (ffd0e9); sin
            # aria-level el nivel por defecto de ARIA es 2 — y un aria-level
            # basura JAMÁS tira el parse (int guardado)
            _alv = re.match(r'\d+', str(a.get('aria-level') or ''))
            self._heading_level = _bounded_attribute_int(_alv.group()) if _alv else 2
            if _alv and self._heading_level > 6:
                self.aria_level_gt6.append(
                    f'[role=heading] aria-level="{_numeric_example(_alv.group())}"')
            self._heading_text = []
            self._heading_attrs = a
            self._heading_hidden = _hidden
            self._heading_tag = tag
        # select[autofocus]: el control recibe el foco al cargar, pero el
        # atributo SOLO no cambia nada (medido en Chromium 147 sin interfaz:
        # foco en el control, opción inicial intacta). Es hallazgo cuando
        # además lleva un script de cambio de contexto; el evento decide el
        # criterio (ver _FOCUS_EVENT / _INPUT_EVENTS). Un ejemplo por select y
        # criterio: con onfocus y onchange que navegan hay DOS hallazgos
        if tag == 'select' and 'autofocus' in a and not self._in_template \
                and not _hidden:
            for _events, _dest, _elems in (
                    (_FOCUS_EVENT, self.select_auto_focus, self.select_auto_focus_elems),
                    (_INPUT_EVENTS, self.select_auto_focus_input,
                     self.select_auto_focus_input_elems)):
                for _ev in _events:
                    _code = a.get(_ev) or ''
                    if _code and _CTX_CHANGE.search(_code):
                        _dest.append(f'select[autofocus][{_ev}="{_code[:40]}"]')
                        _elems.append(a)
                        break
        # destino clásico de fragmento: <a name="…"> también resuelve #…
        if tag == 'a' and a.get('name') and not self._in_template:
            self._name_anchors.add(a['name'])
        # interactivo dentro de interactivo (4.1.2): el modelo de contenido lo
        # prohíbe; el AT anuncia mal el interno y el externo pierde su límite.
        # Ancestros por el ÁRBOL REAL (_el_stack), no por _ctrl (malformados).
        # Exento a>a puro: todos los navegadores lo reparan a hermanos.
        _INTER_HOST = ('a', 'button', 'summary', 'select', 'textarea')
        if not _hidden and not self._in_template and (
                tag in _INTER_HOST
                or (tag == 'input' and (a.get('type') or 'text')
                    not in ('hidden', 'submit', 'button', 'reset', 'image'))
                or (a.get('role') or '').strip().lower() in ('button', 'link')):
            for _anc_tag, _anc_a, _, _ in reversed(self._el_stack):
                if _anc_a is a:
                    continue        # el propio elemento ya viaja en la pila
                _anc_inter = _anc_tag in _INTER_HOST
                if _anc_tag == 'summary':
                    # F04 (2ª auditoría): un summary NO efectivo (segundo
                    # summary de un details, o un summary huérfano) no es un
                    # host interactivo. El botón interno sigue visible y se
                    # audita; la pareja anidada no existe.
                    _anc_inter = self._summary_control.get(id(_anc_a), False)
                elif _anc_tag == 'a':
                    if not _href_present(_anc_a):
                        _anc_inter = False        # ancla sin href: no interactiva
                    elif tag == 'a' and not (_anc_a.get('role') or a.get('role')):
                        _anc_inter = False        # a>a puro: reparado a hermanos
                if _anc_inter:
                    # solo la PAREJA (interno, externo): el texto nace en la
                    # emisión, del catálogo
                    self.nested_interactive.append((tag, _anc_tag))
                    break
        # invoker commands (4.1.2): commandfor ha de resolver Y el comando casar
        # con el tipo de destino (show-modal/close → dialog; show/hide/toggle →
        # popover). Se valida POST-parse (el destino puede venir después)
        if tag == 'button' and a.get('commandfor'):
            # WHATWG 2025: un botón submit/reset con dueño de form NO
            # puede invocar comandos (el submit manda). Sin type dentro
            # de un form es submit implícito (HTML).
            _bt = (a.get('type') or '').strip().lower()
            _owner = self._form_depth > 0 or bool(a.get('form'))
            if not _bt and _owner:
                _bt = 'submit'
            self._invokers.append(((a.get('commandfor') or '').strip(),
                                    (a.get('command') or '').strip().lower(),
                                    _bt, _owner))
        # ── patrones de estructura y de estado ──
        if not self._in_template:
            # <a> SIN href con vida de control (2.1.1): tabindex>=0,
            # onclick o rol interactivo. Sin href NO es enlace: el AT no lo
            # anuncia como tal aunque sea enfocable y le echen un click.
            # Exento: tabindex=-1 (ancla objetivo legítima) y <a> puro con id
            # (ancla con nombre de toda la vida).
            if tag == 'a' and not _href_present(a):
                _anchor_role = (a.get('role') or '').strip().lower()
                _anchor_tabbable = _ti_num is not None and _ti_num >= 0
                _viva = ((a.get('onclick') or '')
                         or _anchor_role in ('button', 'link', 'tab', 'menuitem')
                         or _anchor_tabbable)
                # Con un rol de control explícito (distinto de link) y en el
                # orden de tabulación, el elemento SÍ se anuncia como ese
                # control: es el botón con <a> del ejemplo oficial de ARIA
                # (batería del 29-nov). La activación por teclado la pone el
                # script; desde el HTML no se puede saber.
                if _anchor_role not in ('', 'link') and _anchor_tabbable:
                    _viva = False
                if _viva:
                    _tx = ' '.join(self._ctrl[-1]['text']).strip()[:20] if self._ctrl else ''
                    self.a_no_href.append('<a>' + (f' "{_tx}"' if _tx else ''))
            # role=alert ES assertive en sí mismo (ARIA): un aria-live
            # polite encima lo contradice (4.1.2, estado que no es el que dice)
            if _explicit == 'alert' and live == 'polite':
                self.alert_polite.append('role="alert" + aria-live="polite"')
            if _lang_v := (a.get('lang') or '').strip():
                _xml = (a.get('{http://www.w3.org/XML/1998/namespace}lang')
                        or a.get('xml:lang') or '').strip()
                if _xml and _lang_v.lower() != _xml.lower():
                    self.lang_xml_mismatch.append(f'{tag} lang="{_lang_v}" xml:lang="{_xml}"')

        if _ti_num is not None and _ti_num > 0 and not self._in_template \
                and not _hidden:
            # A4 (auditoría 27-dic): un tabindex bajo contenido oculto (atributo,
            # display:none, visibility:hidden, estado inicial HTML) no entra —
            # el elemento no está en el árbol de accesibilidad
            ti = a['tabindex']
            self.positive_tabindices.append((tag, _numeric_example(ti) if len(ti) > 32 else _ti_num))
            self.positive_tabindex_elems.append(a)

    def handle_endtag(self, tag):
        self._paths.end(tag)
        if tag not in _VOID:
            # LAS PILAS SE SINCRONIZAN con las rutas: buscar el frame que
            # casa y descartar hasta él (un </span> suelto ya no arrastra el
            # elemento abierto de verdad — el texto no se malatribuye)
            _idx = None
            for _i in range(len(self._el_stack) - 1, -1, -1):
                if self._el_stack[_i][0] == tag:
                    _idx = _i
                    break
            if _idx is None:
                # endtag suelto… salvo controles: el navegador MANTIENE el
                # <a> abierto a través del </div> que lo arrastró (adoption
                # agency) — el enlace es real y hay que contarlo
                if tag in _CONTROLS:
                    self._close_control(tag)
                return
            _nframes = len(self._el_stack) - _idx
            for _ in range(_nframes):
                if not self._el_stack:
                    break
                _etag, _eattrs, _ebuf, _ = self._el_stack.pop()
                self._fieldset_scope.pop()
                if len(self._el_text_by_obj) < 2000 and _ebuf:
                    self._el_text_by_obj.setdefault(id(_eattrs),
                                                    ' '.join(_ebuf).strip()[:200])
                if len(self._el_text_by_id) < 2000 and _eattrs.get('id') and _ebuf:
                    self._el_text_by_id.setdefault(_eattrs['id'],
                                                   ' '.join(_ebuf).strip()[:200])
                self._editable_scope.pop()
                columns = self._columns
                if columns is not None:
                    if _nframes != 1:
                        columns.valid = False
                    if _eattrs is columns.owner:
                        if columns.valid and columns.widest:
                            self.unassigned_headers.extend(
                                h for h in columns.headers[columns.widest:] if h is not None)
                        self._columns = None
                    elif columns.valid:
                        columns.close(_eattrs, _ebuf)
                if _etag == 'picture':
                    self._picture_sources.pop(id(_eattrs), None)
                if self._language_owners and self._language_owners[-1][1] is _eattrs:
                    self._language_owners.pop()
                if _eattrs is self._label_button:
                    self._label_button = None
                self._name_proh_close(_eattrs, _ebuf)
                if _etag in ('video', 'audio'):
                    self._finish_media(_etag, _eattrs)
                if _etag == 'dl':
                    self._dl_end()
                elif (_etag == 'div' and self._dl_stack
                      and self._dl_stack[-1].get('wrapper_attrs') is _eattrs):
                    self._dl_end()
                if _etag == 'table':
                    self._finish_table(self._table_stack.pop())
                if _etag == 'canvas':
                    self.canvases.append((_eattrs, ' '.join(_ebuf).strip(),
                                          self.canvas_hidden.pop(id(_eattrs), False)))
                if _etag == 'object':
                    self._object_depth = max(0, self._object_depth - 1)
                    self.objects.append((_eattrs, ' '.join(_ebuf).strip(),
                                         self.object_hidden.pop(id(_eattrs), False)))
                elif _ebuf and self._object_depth and not self._hidden_stack[-1][0]:
                    # el texto de los descendientes VISIBLES es también texto de
                    # reserva del <object> abierto más cercano; el alt de una
                    # <img> interna no (es atributo, no texto: ACT 8fc3b6)
                    for _ofr in reversed(self._el_stack):
                        if _ofr[0] == 'object':
                            _ofr[2].append(' '.join(_ebuf))
                            break
                if self._role_text_stack and self._role_text_stack[-1] is _eattrs:
                    self._role_text_stack.pop()
                self._named_groups.discard(id(_eattrs))
                # candidato stray-click que cierra: confirmar salvo delegación
                for _sp in self._stray_pend[:]:
                    if _sp[1] is _eattrs:
                        self._stray_pend.remove(_sp)
                        if not _sp[3]:
                            self.stray_clicks.append(_sp[0])
                            self.stray_click_elems.append(_sp[1])
                if len(self._hidden_stack) > 1:
                    self._hidden_stack.pop()
                    if self._regular_css_hidden_stack:
                        self._regular_css_hidden_stack.pop()
                    if self._visibility_hidden_stack:
                        self._visibility_hidden_stack.pop()
                    self._css_hidden_stack.pop()
                    self._visual_hidden_stack.pop()
                    if self._closed_dialog_stack:
                        self._closed_dialog_stack.pop()
                    if self._closed_details_stack:
                        self._closed_details_stack.pop()
                    if self._closed_popover_stack:
                        self._closed_popover_stack.pop()
                if _etag == 'noscript':
                    self._noscript_depth = max(0, self._noscript_depth - 1)
                if self._ah_true_stack and self._ah_true_stack.pop():
                    self._ah_true_depth = max(0, self._ah_true_depth - 1)
                if 'inert' in _eattrs:
                    self._inert_depth = max(0, self._inert_depth - 1)
            self._depth = max(0, self._depth - _nframes)
            while self._named_id_scopes and self._named_id_scopes[-1] > self._depth:
                self._named_id_scopes.pop()
            while self._open_ids and self._open_ids[-1][1] > self._depth:
                self._open_ids.pop()
            if self._spacing_fixed_open:
                self._prune_spacing_fixed()
        # controles cierran con SU etiqueta Y a SU profundidad — un <div>
        # anidado dentro de un div[role=button] no cierra el control (React)
        if self._ctrl and self._ctrl[-1]['tag'] == tag \
                and self._depth == self._ctrl[-1].get('depth', 0) - 1:
            self._close_control(tag)
        if tag == 'template':
            self._in_template = max(0, self._in_template - 1)
        if tag == 'svg':
            self._svg_depth = max(0, self._svg_depth - 1)
        if tag == 'title':
            if self._in_svg_title:
                # <title> de svg: nombre del svg — alimenta al control abierto
                # (name-from-content: el botón-icono del W3C) y al registro
                # id→texto (labelledby al svg resuelve a su título)
                _svgtxt = ' '.join(self._svg_title_buf).strip()
                # el svg oculto (aria-hidden, display:none…) no aporta nombre
                if _svgtxt and not self._hidden_stack[-1][0]:
                    owner = self._el_stack[-1] if self._el_stack else None
                    named_svg = owner and owner[0] == 'svg' and (
                        owner[1].get('aria-label') or owner[1].get('aria-labelledby'))
                    if self._ctrl and not named_svg:
                        # nombre SÍ (accname from content); VISIBLE no — el
                        # <title> de svg es texto alternativo, no renderizado.
                        # Canal aparte (4ª pasada): el nombre del control parte
                        # del texto VISIBLE y el título-vía-svg entra aquí
                        self._ctrl[-1]['text'].append(_svgtxt)
                        self._ctrl[-1].setdefault('text_alt', []).append(_svgtxt)
                        self._ctrl[-1].setdefault('name_parts', []).append(' ' + _svgtxt + ' ')
                    if owner and (owner[0] == 'svg' or _explicit_role(owner[1]) in _SVG_NAMED_ROLES):
                        # handle_data has already registered the title for ID references.
                        self._svg_titles.setdefault(id(owner[1]), (owner[1], _svgtxt))
                self._in_svg_title = False
                self._svg_title_buf = []
            else:
                self._in_title = False
                self._titles_in_order.append(' '.join(self._title_buf))
                self._title_buf = []
        elif tag == 'script':
            self._in_script = False
        elif tag == 'style':
            self._in_style = False
        elif tag == 'label':
            self._label_depth = max(0, self._label_depth - 1)
            if hasattr(self, '_label_text_current'):
                # texto del label POR SU for: el «*» del required puede vivir aquí
                _lvisible = self._label_visible_stack.pop() if self._label_visible_stack else True
                if self._label_for_stack:
                    _lfor = self._label_for_stack.pop()
                    target = self._implicit_targets.pop()
                    element = self._label_elem_stack.pop()
                    if target is None and _lfor is None and not self._in_template:
                        self.orphan_labels += 1
                        if len(self.orphan_label_elems) < 40:
                            self.orphan_label_elems.append(element)
                    if self._label_text_current and not self._in_template:
                        self._pending_labels.append((_lfor, target, self._label_text_current, _lvisible))
        elif tag == 'fieldset':
            self._fieldset_depth = max(0, self._fieldset_depth - 1)
        elif tag == 'form':
            self._form_depth = max(0, self._form_depth - 1)
            if self._form_owners:
                self._form_owners.pop()
            if self._financial_form and not self._confirm_form:
                self.financial_no_confirm += 1
            # 3.3.8 Accessible Authentication: SOLO en proceso de autenticación
            # (form con password o acción de login) — un captcha en un form de
            # contacto no es un fallo de 3.3.8
            if self._form_auth:
                self.captchas.extend(self._form_captchas)
            self._form_captchas = []
            self._form_auth = False
        elif tag == 'nav':
            self._in_nav = max(0, self._in_nav - 1)
        elif tag == 'p':
            # lista falsa = ≥2 viñetas tipográficas + separadores <br>
            # en un párrafo fuera de listas reales
            if self._p_bullets is not None and self._p_bullets >= 2 \
                    and self._p_brs >= 1 and self._list_depth == 0:
                self.fake_lists.append(f'<p> • × {self._p_bullets}, '
                                       f'<br> × {self._p_brs}')
            self._p_bullets = None
            self._p_brs = 0
        elif tag == 'li':
            self._li_depth = max(0, self._li_depth - 1)
        elif tag in ('ul', 'ol'):
            self._list_depth = max(0, self._list_depth - 1)
        elif tag in _CONTROLS:
            self._close_control(tag)
        elif self._heading_level and tag == getattr(self, '_heading_tag', None):
            # el veredicto de nombre vacío es POST-parse (labelledby resuelto,
            # aria-label tras strip, nombres de imgs internas)
            self.headings_raw.append((self._heading_level, self._heading_attrs,
                                      ' '.join(self._heading_text).strip(),
                                      getattr(self, '_heading_hidden', False)))
            self._heading_level = None

    def _finish_media(self, tag, attrs):
        kinds = self._media_tracks.pop(id(attrs), None)
        if kinds is None:
            return
        if tag == 'video':
            if not kinds.intersection(('captions', 'subtitles')):
                self.videos_no_caps_elems.append(attrs)
            if 'descriptions' not in kinds:
                self.videos_no_desc_elems.append(attrs)
        elif not kinds.intersection(('captions', 'subtitles')):
            # Resolve ID references after parsing, including forward references.
            self.audio_no_tr_elems.append(attrs)

    def _finish_table(self, table):
        # 5effbb: la asociación cabecera↔celda se resuelve al cerrar la tabla,
        # cuando todas sus celdas y sus textos ya están (tablas no contadas
        # tienen headers_apply a False y bind es un no-op)
        table.bind_headers(self._cell_headers, self._el_text_by_obj)
        if not table.counted:
            return
        if table.has_th:
            self.tables_with_th += 1
        elif table.data or not table.suspect_layout:
            self.tables_no_th_elems.append(table.attrs)
        else:
            self.tables -= 1
        valid_association = table.has_scope
        for cell, hidden in table.references if table.headers_apply else ():
            tokens = re.split(r'[ \t\n\f\r]+', cell['headers'].strip(' \t\n\f\r'))
            for token in tokens:
                if token not in table.header_ids or token == cell.get('id'):
                    self.headers_bad.append((token, cell))
                    break
            else:
                valid_association |= not hidden and table.visible_header_ids.issuperset(tokens)
        table.finish_row()
        if table.headers_apply and table.multilevel and not valid_association:
            self.tables_complex_unassoc_elems.append(table.attrs)

    def _effective_lang_check(self):
        """El texto recién encontrado hereda el lang del ancestro (o propio) más
        cercano CON lang; si ese valor es inválido (BCP 47), el texto se lee
        mal. Sin pasaje de texto no hay 3.1.2 (un elemento vacío no declara el
        idioma de nada: la suite axe valid-lang lo deja en pass). Un valor
        VACÍO no declara idioma; el <html> es 3.1.1. xml:lang se valida igual."""
        if not self._language_owners:
            return
        tag, attrs = self._language_owners[-1]
        if tag == 'html':
            return
        for attr in ('lang', 'xml:lang'):
            value = attrs.get(attr)
            if value and _lang_bad_subtag(value):
                mark = f'{tag} {attr}="{value}"'
                if mark not in self.lang_parts_invalid:
                    self.lang_parts_invalid.append(mark)
                    self.lang_parts_elems.append(attrs)

    def close(self):
        super().close()
        while self._table_stack:
            self._finish_table(self._table_stack.pop())
        while self._dl_stack:
            self._dl_end()
        # lo que quedó sin cerrar (HTML truncado) tiene su texto igual: se
        # drena la pila de dentro hacia fuera, igual que los cierres reales
        while self._el_stack:
            _frame = self._el_stack.pop()
            self._fieldset_scope.pop()
            if len(self._el_text_by_obj) < 2000 and _frame[2]:
                self._el_text_by_obj.setdefault(id(_frame[1]),
                                                ' '.join(_frame[2]).strip()[:200])
            if len(self._el_text_by_id) < 2000 and _frame[1].get('id') and _frame[2]:
                self._el_text_by_id.setdefault(_frame[1]['id'],
                                               ' '.join(_frame[2]).strip()[:200])
            self._editable_scope.pop()
            if self._language_owners and self._language_owners[-1][1] is _frame[1]:
                self._language_owners.pop()
            self._name_proh_close(_frame[1], _frame[2])
            if _frame[0] in ('video', 'audio'):
                self._finish_media(_frame[0], _frame[1])

    def _name_proh_close(self, attrs, buffer):
        """Al cerrar un elemento: su texto sube al candidato abierto más
        cercano, A CUALQUIER profundidad (un <span><b>texto</b></span> dentro
        del candidato también es su texto), y si el elemento es candidato
        queda registrado el suyo. Lo que se cerró oculto (display:none,
        hidden, aria-hidden, inert) no sube ni cuenta: un lector no lo ve."""
        if buffer and id(attrs) not in self._hidden_frames:
            for _frame in reversed(self._el_stack):
                if id(_frame[1]) in self._name_proh_open:
                    _frame[2].append(' '.join(buffer))
                    break
        if id(attrs) in self._name_proh_open:
            self._name_proh_open.discard(id(attrs))
            self._name_proh_text[id(attrs)] = ' '.join(buffer).strip()

    def _name_paths(self, elements):
        """Keep individual name evidence without expanding unbounded selector trees.

        Large groups keep the established short sample plus source positions
        for every remaining instance, in the same parser order.
        """
        limit = max(MAX_PATHS, len(elements)) if len(elements) <= 4096 else MAX_PATHS
        paths = self._finding_paths(elements, limit=limit)
        if len(paths) < len(elements):
            paths.remaining_locations = [
                self._elem_pos.get(id(a)) for a in elements[len(paths):]]
        return paths

    def _finding_paths(self, elements, *, limit=None):
        bounded = limit is not None
        if limit is None:
            limit = MAX_PATHS
        chars = 0
        paths = _FindingPaths()
        identities = []
        locations = []
        for attrs in elements:
            path = self.element_path(attrs)
            if bounded and len(paths) >= MAX_PATHS and chars + len(path or '') > 1_000_000:
                limit = len(paths)
            if path and len(paths) < limit:
                chars += len(path)
                paths.append(path)
                # M-18: alineada con `paths` — solo entra cuando la path
                # entra; None = el elemento no tiene posición registrada
                locations.append(self._elem_pos.get(id(attrs)))
            anchor = self._path_anchors.get(path)
            if identities is not None:
                if anchor and len(identities) < 4096:
                    identities.append(_anchor_id(anchor))
                else:
                    identities = None
            if len(paths) >= limit and identities is None:
                break
        if identities and len(identities) > MAX_PATHS:
            paths.identities = identities
        if any(loc is not None for loc in locations):
            paths.locations = locations
        return paths

    def element_path(self, attrs):
        index = self._elem_paths.get(id(attrs))
        return self._paths.format(index) if index is not None else None

    def _context_satisfied(self, role, context, known):
        """Search DOM and aria-owns ancestors, sharing outcomes across widgets."""
        if context is None:
            return False
        initial = (context, _ROLE_PARENTS[role])
        todo = [initial]
        previous = {initial: None}
        while todo:
            state = todo.pop()
            node, need = state
            if known.get(state) is False:
                continue
            if known.get(state) or (node.role in need and node.role != 'group'):
                while state is not None:
                    known[state] = True
                    state = previous[state]
                return True
            in_group = node.role == 'group' and 'group' in need
            # Nested groups may be transparent to the container requirement.
            # Keep the state finite even when aria-owns introduces a cycle.
            if in_group and role in _OWN_GROUP_ROLE and role not in need:
                need = need + (role,)
            owner = (self._owned_by.get(node.element_id)
                     if node.role not in ('none', 'presentation') else None)
            if in_group:
                # se pregunta ahora por el contexto DEL group: su padre en el árbol
                # es el ancestro EXPUESTO más cercano (el transparente no es padre)
                ancestor = node.parent
                while ancestor is not None and not ancestor.opaque:
                    ancestor = ancestor.parent
                nxts = (ancestor, owner)
            elif node.opaque:
                # nodo con rol propio: ES el padre en el árbol de accesibilidad y
                # su rol no sirve — la relación se corta aquí (ACT ff89c9); solo
                # un dueño por aria-owns lo cambia de árbol
                nxts = (owner,)
            else:
                nxts = (node.parent, owner)
            for nxt in nxts:
                successor = (nxt, need)
                if nxt is not None and successor not in previous:
                    previous[successor] = state
                    todo.append(successor)
        known.update(dict.fromkeys(previous, False))
        return False

    _RE_CHAR_KEY = re.compile(r'key(?:Code)?\s*===?\s*["\']([a-zA-Z0-9])["\']', re.S)

    def handle_script_wait(self, data):
        self._scripts_text += ' ' + data
        for m in self._RE_CHAR_KEY.finditer(data):
            self.char_shortcuts.append(f"key === '{m.group(1)}'")
        if re.search(r'addEventListener\s*\(\s*["\'](?:dragstart|dragover|drop)["\']', data, re.I):
            self.drag_handlers.append('drag listener in script')
        # v3.12: signals that only appear in script bodies
        if 'screen.orientation.lock' in data:
            self.orientation_locks.append('screen.orientation.lock()')
        for _ma in ("addEventListener('deviceorientation'",
                    'addEventListener("deviceorientation"',
                    "addEventListener('devicemotion'", 'addEventListener("devicemotion"'):
            if _ma in data:
                self.motions.append(_ma.split('(')[1].strip('\'"'))

    def handle_style_wait(self, data):
        self._styles_text += ' ' + data

    _RE_RULE = re.compile(r'([^{}]+)\{([^}]*)\}')
    # oculto SOLO a la vista (sigue en el árbol de accesibilidad): recorte,
    # 1px, transparencia total. opacity:0 sin anclar casa también con 0.5
    _RE_VISUAL_ONLY = re.compile(r'clip-path'
                                  r'|height\s*:\s*1px|width\s*:\s*1px'
                                  r'|opacity\s*:\s*0(?:\.0+)?(?![.\d])')
    _RE_HIDDEN_STYLE = re.compile(_RE_VISUAL_ONLY.pattern + r'|display\s*:\s*none|visibility\s*:\s*hidden')
    # subconjunto ESTRICTO para focuseabilidad: solo lo que saca del tab
    _RE_RULE_DISPLAY = re.compile(r'display\s*:\s*none|visibility\s*:\s*hidden')

    def _hidden_class_style(self):
        """¿Algún ancestro abierto del control tiene una clase que el
        <style> de la página declara como oculta (clip-path, position
        absolute + 1px, display none, visibility hidden)? Las reglas se
        cachean: reparsear TODO el css por nodo de texto era cuadrático."""
        return self._class_hides('hidden')

    def _focus_hidden_class(self):
        """Clase que saca el elemento del TAB (display:none/visibility:hidden
        por <style>) — MÁS ESTRICTA que _hidden_class_style: un
        .visually-hidden (clip/1px) SIGUE enfocable (el skip link vive ahí)."""
        return self._class_hides('focus')

    def _class_hides(self, mode):
        """¿Una clase abierta (del control o de un ancestro) la declara el
        <style> como oculta? Los SETS de clases-ocultas se computan UNA VEZ
        por <style> (no por elemento: reglas×profundidad×elementos era
        cuadrático — 2.15 s en deep-800×413-reglas, ahora lineal)."""
        if self._styles_text is not self._styles_cached_src:
            self._styles_cached_src = self._styles_text
            # selectores agrupados (.a, .b {…}): cada clase del grupo cuenta.
            # Se recorta TODO el espacio en blanco alrededor: una hoja con
            # saltos de línea y sangría deja «\n\t.clase » y sin recortar la
            # clase nunca casaba (el .visually-hidden de toda hoja normal)
            self._style_rules = [
                (cls.strip().lstrip('.'), body)
                for sel, body in self._RE_RULE.findall(self._styles_text)
                for cls in sel.split(',')]
            self._hidden_cls_set = {_s for _s, _b in self._style_rules
                                    if self._RE_HIDDEN_STYLE.search(_b)}
            self._nohiding_cls_set = {_s for _s, _b in self._style_rules
                                      if self._RE_RULE_DISPLAY.search(_b)}
        _set = self._hidden_cls_set if mode == 'hidden' else self._nohiding_cls_set
        if not _set:
            return False
        _open_classes = [c.get('attrs', {}).get('class') for c in self._ctrl]
        _open_classes += (_fr[1].get('class') for _fr in self._el_stack)
        for _cls in filter(None, _open_classes):
            if _set.intersection(_cls.split()):
                return True
        return False

    def handle_data(self, data):
        in_code = getattr(self, '_in_script', False) or getattr(self, '_in_style', False)
        if not in_code and not self._in_template:
            # registro para resolver aria-labelledby a un salto: todo texto
            # dentro de un elemento con id alimenta su entrada (los ids dentro
            # de <template> no existen en el DOM)
            for _id, _d, root_hidden in self._open_ids:
                if self._named_id_scopes and _d < self._named_id_scopes[-1]:
                    continue
                if self._hidden_stack[-1][0] and not root_hidden:
                    continue
                # lista por id + join único post-parse: la concatenación por
                # nodo era cuadrática en páginas con wrappers id grandes
                self._id_text_parts.setdefault(_id, []).append(data)
        if self._in_template:
            return   # contenido INERTE: ni prosa visible, ni lang, ni nombres
        if data.strip() and not in_code and not self._in_title:
            if (getattr(self, '_review_remaining', 0) and not self._in_svg_title
                    and not self._hidden_stack[-1][0] and not self._hidden_class_style()):
                excerpt = ' '.join(data.split())[:self._review_remaining]
                self._review_excerpt.append(excerpt)
                self._review_remaining = max(0, self._review_remaining - len(excerpt) - 1)
            if not self._challenge_text and not self._hidden_stack[-1][0] and not self._in_svg_title:
                self._challenge_text = _CHALLENGE_TEXT.search(data)
            self._visible_text.append(data)  # prosa visible: ni JS, ni CSS, ni título
        if self._in_title:
            self._title_buf.append(data)
        elif self._in_svg_title:
            self._svg_title_buf.append(data)
        elif getattr(self, '_in_script', False):
            self.handle_script_wait(data)
        elif getattr(self, '_in_style', False):
            self.handle_style_wait(data)
        else:
            # Un texto puede pertenecer a la vez a un enlace dentro de un
            # encabezado (<h2><a>Guías</a></h2>): alimenta a ambos. El texto
            # dentro de un subárbol aria-hidden NO es nombre de nada (accname).
            _hidden_ah = self._hidden_stack[-1][1] or bool(self._inert_depth)
            if self._role_text_stack and not self._hidden_stack[-1][0]:
                self._role_field_text[id(self._role_text_stack[-1])].append(data)
            if self._el_stack:
                self._el_stack[-1][2].append(data)
                if data.strip() and not self._css_hidden_stack[-1] \
                        and not self._hidden_class_style():
                    self._effective_lang_check()
            if self._collect_label_content(self._hidden_stack[-1][0]):
                if not self._el_stack or self._el_stack[-1][0] not in \
                        ('select', 'option', 'optgroup', 'textarea', 'datalist'):
                    self._label_text_current.append(data)
            if self._ctrl and not _hidden_ah:
                self._ctrl[-1]['text'].append(data)
                if (self._ctrl[-1].get('initial_state')
                        and not self._regular_css_hidden_stack[-1]
                        and not self._hidden_class_style()):
                    self._ctrl[-1].setdefault('potential_text', []).append(data)
            if self._ctrl and not self._css_hidden_stack[-1] \
                    and not self._visual_hidden_stack[-1] \
                    and not self._hidden_class_style():
                # el texto VISIBLE es el que se presenta en pantalla (2.5.3
                # habla del texto que se ve): aria-hidden se ve, pero NO el
                # oculto por display:none, visibility:hidden ni el recortado
                # (.sr-only por <style> o clip/1px/opacity en línea) — ese
                # sigue dando nombre, pero no es etiqueta visible
                self._ctrl[-1]['text_visible'].append(data)
            if self._ctrl and not _hidden_ah and not self._css_hidden_stack[-1] \
                    and not self._class_hides('focus'):
                # texto que DA NOMBRE al control (accname 2F): lo que sigue en
                # el árbol de accesibilidad. Fuera: aria-hidden, [hidden],
                # display:none y visibility:hidden (en línea o por clase). El
                # oculto SOLO por recorte (.sr-only: clip, 1px, opacity 0)
                # queda: el lector lo anuncia igual
                self._ctrl[-1].setdefault('text_name', []).append(data)
                self._ctrl[-1].setdefault('name_parts', []).append(data)
            if data.strip() and self._el_stack:
                _top_style = self._el_stack[-1][1].get('style') or ''
                if '!' in _top_style and _SPACING_QUICK_RX.search(_top_style):
                    self._note_spacing_text()
                if self._spacing_fixed_open:
                    self._count_spacing_text(data)
            if self._heading_level is not None and not self._hidden_stack[-1][0]:
                self._heading_text.append(data)
            # las CITAS son menciones legítimas (un checklist que cita el
            # anti-patrón «el botón de la derecha» para enseñarlo no incumple:
            # espejo de _sin_citas del corrector de plantillas)
            m = _SENSORIAL.search(re.sub(r'«[^»]*»|“[^”]*”|"[^"]*"', ' ', data))
            if m and len(self.sensory) < 6:
                self.sensory.append(m.group(0).strip()[:60])
            # viñetas tipográficas en prosa = lista falsa (umbral ≥2;
            # un solo guion de cita o de lista de definición NO es lista)
            if self._p_bullets is not None:
                self._p_bullets += len(re.findall(
                    r'(?:^|\s)[•‣▪●◦∙]\s*\S', data))



# Señales renombradas en 5.11.0 (superficie pública 100% inglesa).
# Los informes y ledgers guardados antes del rename siguen siendo válidos:
# toda ingesta pasa por normalize_signal().
SIGNAL_ALIASES = {
    'imgs_alt': 'img_no_alt',
    'descarga_error': 'fetch_error',
    'lang_partes': 'element_lang_invalid',
    'lang_region_invalida': 'lang_region_invalid',
    'docx_falsos_encabezados': 'docx_fake_headings',
    'docx_sin_idioma': 'docx_no_lang',
    'docx_sin_tabla_header': 'docx_table_no_header',
}


def normalize_signal(signal):
    """Nombre canónico de una señal (acepta las formas españolas previas a 5.11.0)."""
    return SIGNAL_ALIASES.get(signal, signal)


def normalize_report(report):
    """Informe con señales normalizadas (no muta el original)."""
    if not isinstance(report, dict):
        return report
    findings = report.get('findings')
    if not isinstance(findings, list):
        if findings:
            return dict(report, findings=[])   # dict/str/… hostil: sin hallazgos
        return report
    out = dict(report)
    out['findings'] = [dict(h, signal=normalize_signal(h.get('signal', '')))
                       for h in findings if isinstance(h, dict)]
    return out


def page_identity(url):
    """Keep distinct HTTP paths. Only an observed redirect establishes an alias."""
    if not isinstance(url, str) or not url:
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            return url
        port = parts.port
    except ValueError:
        return url
    if port is None:
        port = 443 if parts.scheme == 'https' else 80
    return (parts.scheme, parts.hostname, port, parts.path or '/', parts.query)


def audit_conditions(report):
    """Identify recorded capture conditions that affect comparability."""
    if report.get('mode') == 'rendered':
        return {'color_scheme': report.get('color_scheme') or report.get('scheme'),
                'authenticated': report.get('authenticated'), 'browser': report.get('browser')}
    return {}


def rendered_conditions_recorded(conditions):
    return (conditions.get('color_scheme') in ('light', 'dark')
            and isinstance(conditions.get('authenticated'), bool)
            and isinstance(conditions.get('browser'), str) and bool(conditions['browser']))


def audit_conditions_match(mode, previous, current):
    return previous == current and (mode != 'rendered' or rendered_conditions_recorded(current))


def unmeasured_report(report):
    """Older challenge reports may carry a score without an error field."""
    return (not isinstance(report, dict) or bool(report.get('error'))
            or ('waf_blocked' in report and report['waf_blocked'] is not False)
            or report.get('error_code') in ('browser_launch_blocked', 'waf_blocked')
            or report.get('measurement_status') in ('unmeasured', 'untested', 'failed'))


def _coverage_gap(row, examined):
    """Allow flag-only legacy rows but reject invalid or inconsistent counters."""
    if not isinstance(row, dict) or row.get('truncated'):
        return True
    for key in ('skipped', 'unavailable'):
        count = row.get(key, 0)
        if type(count) is not int or count != 0:
            return True
    if 'found' not in row and examined not in row:
        return False
    found = row.get('found')
    checked = row.get(examined)
    return type(found) is not int or type(checked) is not int or found < 0 or checked != found


def incomplete_measurement(report):
    """Coverage gaps invalidate negative evidence. Sampled examples do not."""
    if unmeasured_report(report):
        return True
    children = report.get('reports')
    if 'reports' in report and (not isinstance(children, list) or not children):
        return True
    if children and 'pages' in report:
        if type(report['pages']) is not int or report['pages'] != len(children):
            return True
    coverage = report.get('coverage', [])
    errors = report.get('page_errors', [])
    return bool(report.get('truncated') or report.get('coverage_truncated')
                or report.get('measurement_status', 'measured') not in ('measured', 'complete')
                or report.get('measurement_gaps') or report.get('failed_pages_capped')
                or report.get('budget_exhausted') or not isinstance(errors, list) or errors
                or ('frame_coverage' in report and _coverage_gap(report['frame_coverage'], 'scanned'))
                or not isinstance(coverage, list)
                or any(_coverage_gap(row, 'examined') for row in coverage))


def completed_report_pages(report):
    """Return measured pages or the reason they cannot support a comparison."""
    if not isinstance(report, dict):
        return [], {'error': 'the audit failed or was not a report'}
    if report.get('error'):
        return [], {'error': report['error']}
    pages = report.get('reports', [report])
    if not isinstance(pages, list) or not pages:
        return [], {'error': 'the audit contains no page reports'}
    failures = report.get('page_errors', [])
    if not isinstance(failures, list) or any(not isinstance(page, dict) for page in failures):
        return [], {'error': 'the audit contains invalid page errors'}
    failures = failures[:]
    for page in pages:
        if not isinstance(page, dict):
            return [], {'error': 'the audit contains an invalid page report'}
        status = page.get('http_status')
        if (page.get('error') or incomplete_measurement(page) or not isinstance(page.get('findings'), list)
                or status is not None and (type(status) is not int or not 200 <= status < 400)):
            if not (page is report and failures):
                failures.append(page)
    if failures or incomplete_measurement(report):
        return [], {'error': 'the audit did not complete; compare after all pages are measured',
                    'pages_failed': [page.get('url') or page.get('file') for page in failures]}
    return pages, None


_SCORE_WEIGHTS = {'high': 12, 'medium': 6, 'low': 2}

# Niveles del cribado, como identificadores: la palabra con que se muestra
# cada uno vive en la capa de producto, nunca aquí.
VERDICT_LEVELS = ('serious_findings', 'clean', 'high_score', 'needs_improvement')


def compute_score(findings):
    """Puntuación 0-100: penalización ponderada por hallazgo (alta 12, media 6, baja 2)."""
    weights = _SCORE_WEIGHTS
    penal = sum(weights[h['severity']] for h in findings)
    return max(0, 100 - penal)


def penalty_counts(findings):
    """Conteo de hallazgos por severidad y penalización ponderada, con la misma
    tabla que compute_score: la aritmética de la nota, como dato. Una severidad
    desconocida no cuenta (no pesa en la nota)."""
    counts = {'high': 0, 'medium': 0, 'low': 0}
    for h in findings or []:
        sev = (h.get('severity') or '').lower()
        if sev in counts:
            counts[sev] += 1
    penalty = sum(_SCORE_WEIGHTS[s] * n for s, n in counts.items())
    return {'high': counts['high'], 'medium': counts['medium'], 'low': counts['low'],
            'total': sum(counts.values()), 'penalty': penalty}


def compute_verdict(findings, score=None):
    """Nivel del CRIBADO AUTOMÁTICO, derivado de la aritmética de la nota.

    El umbral 90 no es arbitrario: con la tabla de compute_score un único hallazgo
    alto resta 12 (la nota queda en 88), así que nota ≥ 90 equivale exactamente a
    «ninguno alto y penalización del resto ≤ 10»:

      serious_findings   · al menos uno alto: una persona debe mirarlo
      clean              · sin hallazgos: la parte que la máquina ve no reporta
                           nada (nota 100 por construcción)
      high_score         · ninguno alto y penalización ≤ 10
      needs_improvement  · penalización > 10

    Si llega `score` explícito manda él: la muestra de hallazgos puede venir
    recortada (por ejemplo, los cinco primeros) y, cuando la nota contradice la
    penalización de la muestra, la verdad es la nota.

    Ningún nivel es una afirmación de conformidad: `clean` significa «sin
    hallazgos automáticos», nunca «accesible»."""
    c = penalty_counts(findings)
    if c['high'] >= 1:
        return 'serious_findings'
    if c['total'] == 0:
        return 'clean'
    effective = score if score is not None else 100 - c['penalty']
    return 'high_score' if effective >= 90 else 'needs_improvement'


_VOCAL = re.compile(r'[aeiouyáéíóúàèìòùäëïöü]+', re.I)


def _syllables(word):
    """Heurística de sílabas por grupos vocálicos (suficiente para índices)."""
    return max(1, len(_VOCAL.findall(word)))


def _reading_level(text, lang='en'):
    """Flesch Reading Ease (en) / Fernández-Huerta (es) — 3.1.5 cognitivo.

    Informativo (AAA): se reporta, no penaliza el score. 100 = muy fácil;
    <50 = difícil (nivel universitario)."""
    clean = re.sub(r'<[^>]+>', ' ', text)
    words = re.findall(r"[\wáéíóúñü'-]{2,}", clean, re.UNICODE)
    phrases = [f for f in re.split(r'[.!?;:]+', clean) if f.strip()]
    if len(words) < 40 or not phrases:
        return None  # muestra insuficiente: no inventar un índice
    sil = sum(_syllables(w) for w in words)
    ppf = len(words) / len(phrases)   # palabras por frase
    spf = sil / len(words) * 100     # sílabas por 100 palabras
    if lang == 'es':
        # Fernández-Huerta: L = 206.84 − 0.60·P − 1.02·F
        # (P = sílabas por 100 palabras, F = palabras por frase)
        index = 206.84 - 0.60 * spf - 1.02 * ppf
        scale = ('muy fácil', 'fácil', 'estándar', 'difícil', 'muy difícil')
    else:
        index = 206.835 - 1.015 * ppf - 84.6 * (sil / len(words))
        scale = ('very easy', 'easy', 'standard', 'difficult', 'very difficult')
    index = round(max(0, min(100, index)), 1)
    level = scale[0] if index >= 90 else scale[1] if index >= 70 else \
        scale[2] if index >= 50 else scale[3] if index >= 30 else scale[4]
    return {'index': index, 'level': level, 'scale': 'fernandez-huerta' if lang == 'es' else 'flesch-reading-ease',
            'words': len(words), 'sentences': len(phrases),
            'note': 'informational (3.1.5 is level AAA): reported, never scored'}


def _not_measured(lang='en'):
    """Criterios que el pase estático NO mide: renderizado obligatorio.

    Honradez del informe: un 100 estático nunca debe leerse como
    "contraste bien" (la limitación que la crítica externa destapó:
    .btn-primary{background:var(--x)} es invisible para el HTML puro)."""
    from .a11ycrit import RENDERED_ONLY, _C
    reason_txt = (T.get(lang, T['es'])).get('rendered_reason') or T['es']['rendered_reason']
    return [{
        'criterion': f"{c} {_C[c][1]['en'][0]}",
        'reason': reason_txt,
    } for c in sorted(RENDERED_ONLY)]


# ── oráculo semiautomático: lo que el motor no puede juzgar ─────────────────
# Tres reglas ACT aprobadas exigen mirar el contenido (qué muestra la imagen,
# de qué va la página) y por eso ningún motor automático las decide. El motor
# PREGUNTA (informe['questions'], clave separada de findings) y una persona o
# un agente responde con evidencia (a11yoracle.oracle). Nunca son hallazgos:
# no pasan por add(), no entran en la nota ni en summary. El id de la regla
# viaja en cada pregunta; a11yact.ACT_MAP las mapea por su señal.
QUESTION_RULES = {
    'heading_descriptive': ('2.4.6', 'b49b2e'),
    'redundant_entry': ('3.3.7', 'redundant-entry'),  # identificador propio: el W3C no tiene regla ACT para 3.3.7
    'alt_descriptive': ('1.1.1', 'qt1vmo'),    # Image accessible name is descriptive
    'title_descriptive': ('2.4.2', 'c4a8a4'),  # HTML page title is descriptive
    'image_no_text': ('1.4.5', '0va7u6'),      # HTML images contain no text
    # 5effbb (propuesto): el automático es generic_link; el CONTEXTO no
    # decide «descriptivo» — los genéricos con contexto cualificado van
    # a pregunta, los sin contexto se quedan en el hallazgo
    'link_purpose_context': ('2.4.4', '5effbb'),
}
MAX_REDUNDANT_QUESTIONS = 5
MAX_LINK_PURPOSE_QUESTIONS = 20
MAX_HEADING_QUESTIONS = 50
MAX_IMAGE_QUESTIONS = 50   # 0va7u6: una pregunta por imagen, con tope


_IMAGE_CSS_URL = re.compile(r'''url\(\s*(?:"([^"]*)"|'([^']*)'|([^)]*))\s*\)''', re.I)
_BACKGROUND_SHORTHAND = re.compile(r'(^|;)\s*background\s*:', re.I)


def _background_images(style):
    # Protect semicolons inside URLs before reading the inline declarations.
    sources = {}

    def placeholder(match):
        src = next(part.strip() for part in match.groups() if part is not None)
        key = str(len(sources))
        sources[key] = src
        return f'url({key})'

    style = _IMAGE_CSS_URL.sub(placeholder, style or '')
    # The shorthand also resets background-image.
    style = _BACKGROUND_SHORTHAND.sub(r'\1background-image:', style)
    value, _important = _css_declarations(style).get('background-image', ('', False))
    return [sources[key] for key in re.findall(r'url\((\d+)\)', value) if sources.get(key)]


def _oracle_questions(p, lang, name_sources):
    """Preguntas del oráculo del parseo `p`: (lista, imágenes omitidas, encabezados omitidos).

    Aplicabilidad, la de cada regla en lo que el HTML estático puede ver:
      b49b2e  encabezado semántico con nombre accesible no vacío
      qt1vmo  img/canvas/svg visible con nombre accesible no vacío y sin un
              ancestro con aria-label/aria-labelledby (named from author)
      c4a8a4  el primer <title> del documento, si no está vacío
      0va7u6  img, botón de imagen, SVG image, object de imagen o fondo CSS inline
    La excepción de qt1vmo para imágenes que no llegan a cargarse no se puede
    saber sin descargarlas: por ellas también se pregunta. question_id es un
    hash corto y estable de regla + selector + contenido, independiente del
    idioma del informe (la respuesta vale igual en es y en)."""
    import hashlib
    omitted = 0

    def _clean(value):
        return ' '.join(str(value or '').split())

    def _name(a, tag):
        """(nombre accesible, de dónde sale) o ('', ''), con las fuentes que
        nombra cada elemento según su naturaleza: aria-label y aria-labelledby
        resuelto en los tres; el <title> hijo en el svg; alt y luego title en
        el img (HTML-AAM). Un canvas NO se nombra por su texto de reserva ni
        por title: eso es descripción, y sin nombre la regla no le aplica."""
        labelled = _clean(' '.join((p._id_texts.get(_i, '') or '')
                                   for _i in (a.get('aria-labelledby') or '').split()))
        sources = [('aria-labelledby', labelled),
                   ('aria-label', _clean(a.get('aria-label')))]
        if tag == 'svg':
            sources.append(('svg-title', _clean(p.svg_title(a))))
        elif tag == 'object':
            sources.append(('title', _clean(a.get('title'))))
        elif tag in ('img', 'input'):
            sources += [('alt', _clean(a.get('alt'))), ('title', _clean(a.get('title')))]
        for source, value in sources:
            if value:
                return value, source
        return '', ''

    def _ask(out, signal, selector, content, data, text=None):
        criterion, rule = QUESTION_RULES[signal]
        question = {
            'question_id': hashlib.sha256(
                f'{rule}\n{selector}\n{content}'.encode('utf-8', 'replace')).hexdigest()[:12],
            'rule': rule,
            'criterion': criterion,
            'signal': signal,
            'selector': selector,
        }
        question.update(data)
        # `text` solo da forma a la frase; los datos medibles son `data`
        question['question'] = _t(lang, signal + '_nota').format(**(text or data))
        out.append(question)

    out = []
    for tag, a, hidden, _rendered, named_ancestor in p.oracle_images:
        # qt1vmo: visible, con nombre y sin ancestro nombrado por el autor;
        # presentation/none es decorativo declarado (sin nombre accesible)
        if tag not in ('img', 'canvas', 'svg') or hidden or named_ancestor \
                or (a.get('role') or '').strip().lower() in ('presentation', 'none'):
            continue
        src = _clean(a.get('src'))
        responsive = p._responsive_images.get(id(a))
        if responsive:
            src = responsive[1]
        if tag == 'img' and not src:
            continue
        name, source = _name(a, tag)
        if not name:
            continue
        data = {'tag': tag, 'src': src, 'accessible_name': name, 'name_source': source}
        if responsive:
            data['resource_origin'] = responsive[0]
        _ask(out, 'alt_descriptive', p.element_path(a) or tag, f'{tag}|{name}|{src}', data,
             dict(data, src_label=f' ({src})' if src else ''))
        if hasattr(p, '_review_roles'):
            p._review_details[out[-1]['question_id']] = {
                'roles': p._review_roles.get(id(a), []),
                'logo_property': 'logo' in (a.get('itemprop') or '').split()}
    title = _clean(p.title)
    if title:
        # primer h1 con texto como pista de tema (uno vacío no dice nada)
        h1 = next((_clean(_text) for _lvl, _a, _text, _hidden in p.headings_raw
                   if _lvl == 1 and _clean(_text)), '')
        _ask(out, 'title_descriptive', path_segment('html', 1), f'{title}|{h1}',
             {'title': title, 'h1': h1})
    image_questions = 0
    for tag, a, _hidden, rendered, _named in p.oracle_images:
        # aria-hidden y role=presentation no cambian los píxeles visibles.
        if not rendered:
            continue
        resources = []
        if tag == 'img' or (tag == 'input' and (a.get('type') or '').strip().lower() == 'image'):
            src = (a.get('src') or '').strip()
            if src:
                resources.append(('src', src))
            elif id(a) in p._responsive_images:
                resources.append(p._responsive_images[id(a)])
        elif tag == 'object' and _object_renders_nontext(a, images_only=True):
            resources.append(('data', a['data'].strip()))
        elif tag == 'image':
            attr = 'href' if 'href' in a else 'xlink:href'
            src = (a.get(attr) or '').strip()
            if src:
                resources.append((attr, src))
        resources.extend(('background', src) for src in _background_images(a.get('style')))
        name, _source = _name(a, tag)
        for origin, src in dict.fromkeys(resources):
            if image_questions >= MAX_IMAGE_QUESTIONS:
                omitted += 1
                continue
            content = src if origin == 'src' else origin + '|' + src
            _ask(out, 'image_no_text', p.element_path(a) or tag, content,
                 {'src': src, 'accessible_name': name, 'resource_origin': origin})
            if hasattr(p, '_review_roles'):
                p._review_details[out[-1]['question_id']] = {
                    'roles': p._review_roles.get(id(a), []),
                    'logo_property': 'logo' in (a.get('itemprop') or '').split()}
            image_questions += 1
    # Keep the existing question order and image budget independent.
    heading_count = 0
    for level, attrs, text, hidden in p.headings_raw:
        if hidden:
            continue
        labelled, label, title = name_sources(attrs)
        name = _clean(labelled or label or text.strip() or title)
        if not name:
            continue
        heading_count += 1
        if heading_count <= MAX_HEADING_QUESTIONS:
            _ask(out, 'heading_descriptive', p.element_path(attrs) or 'heading', name,
                 {'accessible_name': name, 'level': level})
    # 3.3.7 entrada redundante: los datos medibles van en la pregunta; la
    # máquina no conoce los pasos del proceso, lo juzga quien revisa.
    for owner, rf in p.redundant_fields[:MAX_REDUNDANT_QUESTIONS]:
        _ask(out, 'redundant_entry', p.element_path(owner) or 'form', rf, {'fields': rf})
    # 5effbb (propuesto): genéricos CON contexto programático cualificado.
    # El texto del contexto ya se resolvió en el cuerpo (bare/ctx split);
    # aquí solo se pregunta. Los SIN contexto son el hallazgo generic_link.
    for _rec, _ctx_text in getattr(p, 'generic_link_with_context', [])[:MAX_LINK_PURPOSE_QUESTIONS]:
        _attrs, _key, _owner_id, _owner_tag = _rec[0], _rec[1], _rec[2], _rec[3]
        _ask(out, 'link_purpose_context', p.element_path(_attrs) or 'a', _key,
             {'wording': _key[:60],
              'context': _owner_tag or 'aria-describedby',
              'context_text': _ctx_text[:120]})
    return out, omitted, max(0, heading_count - MAX_HEADING_QUESTIONS)


def _refresh_delay(content):
    """Return bounded (seconds, display) or None for an invalid refresh.

    Only the zero and 20-hour boundaries matter. Keep oversized values out of
    integer conversion and out of the report, regardless of Python version.
    """
    match = re.match(r'\s*([0-9]+)\s*(?:[;,]|$)', content or '')
    if not match:
        return None
    digits = match.group(1).lstrip('0') or '0'
    if len(digits) > 16:
        return 72001, '>72000'
    return int(digits), digits


def _zoom_restrictions(viewport):
    """Return user scaling restriction and the offending maximum, if any."""
    if not viewport:
        return False, None
    disabled = False
    maximum = None
    user = re.search(r'(?:^|[,;\s])user-scalable\s*=\s*([\w.-]+)', viewport, re.I)
    if user:
        value = user[1].lower()
        try:
            disabled = not float(value) >= 1
        except ValueError:
            disabled = value not in ('yes', 'true')
    scale = re.search(r'(?:^|[,;\s])maximum-scale\s*=\s*([\w.-]+)', viewport, re.I)
    if scale:
        value = scale[1]
        try:
            blocked = 0 <= float(value) < 2
        except ValueError:
            blocked = value.lower() not in ('device-width', 'device-height',
                                            'initial-scale', 'width', 'height')
        if blocked:
            maximum = value
    return disabled, maximum


def _with_fix_prompt(lang, h):
    """Derived, ready-to-paste agent instruction built from the localized
    issue + remediation (+ first element path when present). No new signal:
    same finding, one extra convenience field."""
    fp = _t(lang, 'fix_prompt').format(issue=h.get('issue', '').rstrip('.'),
                                       rem=h.get('remediation', '').rstrip('.'))
    if h.get('paths'):
        fp += ' ' + _t(lang, 'fix_prompt_element').format(path=h['paths'][0])
    h['fix_prompt'] = fp
    return h


_REVIEW_SIGNALS = frozenset({
    'popover_no_role', 'live_region_hidden', 'audio_desc_missing',
    'video_autoplay', 'video_captions', 'audio_no_transcript', 'alt_quality',
    'svg_purpose_review', 'same_name_links', 'scroll_region_native_focus',
    'target_size_ua_review', 'forced_colors_hardcoded',
    'flutter_semantics_deferred',
})

# Qué hecho concreto falta para poder decidir cada revisión (identificadores
# estables en inglés, como los nombres de señal; la prosa localizada vive en
# el mensaje del hallazgo). Informe del fundador, 1-ene-2027: un booleano
# requires_review mezcla «incumple», «no se puede decidir» y «juicio humano»;
# el outcome + missing_facts separa los tres sin romper compatibilidad.
_REVIEW_MISSING_FACTS = {
    'popover_no_role': 'whether the popover exposes any role when it opens',
    'live_region_hidden': 'whether the hidden live region ever announces content',
    'audio_desc_missing': 'whether the video needs audio description to be understood',
    'video_autoplay': 'whether the autoplaying motion or sound blocks reading',
    'video_captions': 'whether the video has an audio track and captions exist for it',
    'audio_no_transcript': 'whether the audio clip needs a transcript',
    'alt_quality': 'whether the text alternative describes what the image is for',
    'svg_purpose_review': 'whether the unnamed shapes carry meaning',
    'same_name_links': 'whether same-name links lead to the same destination',
    'scroll_region_native_focus': 'whether this engine exposes scroll regions to keyboard focus',
    'target_size_ua_review': 'whether the user agent itself sizes the control below 24 px',
    'forced_colors_hardcoded': ('whether real user agents in forced mode override these '
                                'declarations and the pairs still separate'),
    'flutter_semantics_deferred': ('whether activating the Enable accessibility control '
                                   'exposes the semantics tree'),
}


def mark_review(finding):
    """Keep the legacy media flag for clients while exposing one review flag,
    plus an explicit outcome: 'cantTell' with the missing fact, or 'fail'."""
    signal = finding.get('signal')
    if signal in _REVIEW_SIGNALS or finding.get('requires_media_review'):
        finding['requires_review'] = True
        finding['outcome'] = 'cantTell'
        finding['missing_facts'] = _REVIEW_MISSING_FACTS.get(
            signal, 'human verification of the content')
    else:
        finding['outcome'] = 'fail'
    return finding


def explicit_finding(finding):
    return (finding.get('severity') in ('high', 'medium')
            and not finding.get('requires_review') and not finding.get('requires_media_review')
            and finding.get('signal') not in _REVIEW_SIGNALS)


def audit_html(html_text, url='(html)', lang='en', standard=None, target=None, *, review_context=False, _http_status=None):
    """Analiza una cadena HTML y devuelve el informe de hallazgos (es/en)."""
    if isinstance(html_text, str) and len(html_text) > MAX_HTML:
        return {'url': url, 'error': _t(lang, 'err_too_big').format(mb=MAX_HTML // 1000000)}
    p = _Auditor()
    if review_context:
        p._review_roles = {}
        p._review_details = {}
        p._review_excerpt = []
        p._review_remaining = 600
    try:
        p.feed(html_text)
        p.close()
    except Exception as e:  # noqa: BLE001
        # un atributo hostil NO puede tirar la auditoría de 3 MB de página
        # válida: el mensaje viaja por el catálogo (es/en), como todo lo visible
        return {'error': _t(lang, 'err_unparseable').format(e=str(e)[:120])}

    blocked = _blocked_page(html_text, p, _http_status, url, lang)
    if blocked:
        return blocked

    def form_owner(attrs, ancestor):
        if 'form' not in attrs:
            return ancestor
        target = p._first_targets.get(attrs['form'])
        return target[1] if target and target[0] == 'form' else None

    # Resolve explicit associations after parsing, including forward references.
    repeated = {}
    for attrs, ancestor, token in p._pending_autocomplete:
        owner = form_owner(attrs, ancestor)
        if owner is not None:
            key = (id(owner), token)
            repeated[key] = (owner, repeated.get(key, (None, 0))[1] + 1)
    for (_, token), (owner, count) in repeated.items():
        if count > 1:
            p.redundant_fields.append((owner, f'autocomplete="{token}" ×{count}'))

    # 1.3.1: radio groups use the same owner resolution.
    for radio, ancestor, fieldset, group in p._pending_choices:
        owner = form_owner(radio, ancestor)
        key = (id(owner), radio['name'])
        p._radio_group[key] = p._radio_group.get(key, 0) + 1
        if fieldset:
            p._radio_in_fieldset.add(key)
        if group:
            p._radio_in_group.add(key)
    for nm, count in p._radio_group.items():
        if count >= 2 and nm not in p._radio_in_fieldset \
                and nm not in p._radio_in_group:
            p.missing_fieldsets += 1
    # Resolve graphic references before any rule reads the native label.
    p.resolve_id_texts()
    # 3.3.2: required sin indicación — la marca («*», «obligatorio») puede
    # vivir en el TEXTO del <label for> o del <label> envolvente, que el
    # parser vio después del campo
    for tag, a in p._required_pend:
        ph = (a.get('placeholder') or '').lower()
        title_ = (a.get('title') or '').lower()
        _lbl = p.native_label(a).lower()
        if not re.search(r'\*|requerid|obligator|obrigat[oóò]ri|'
                         r'required|necesari|precisa',
                         ph + title_ + _lbl):
            p.required_no_indication.append(f'{tag}[name={a.get("name","?")}]')

    # 3.3.2: un <label for=…> cuyo id no existe en el documento etiqueta
    # nada (el target puede declararse después: decisión post-parse)
    for _la, _lfor in p._label_for_pend:
        target = p._first_targets.get(_lfor)
        # Custom elements may be form-associated at runtime.
        if not target or (not target[2] and '-' not in target[0]):
            p.orphan_labels += 1
            if len(p.orphan_label_elems) < 40:
                p.orphan_label_elems.append(_la)

    # 4.1.2: nombre puesto a un elemento cuyo rol lo prohíbe. Con texto (el
    # propio o el de una referencia visible) el lector tiene algo que leer y
    # queda a revisión; sin texto, el nombre se pierde y es fallo.
    p.name_prohibited, p.name_prohibited_review = [], []
    for _tag, _a in p._name_proh_pend:
        _review = bool(p._name_proh_text.get(id(_a)))
        _labelled = (_a.get('aria-labelledby') or '').strip()
        if _labelled:
            _found = [_r for _r in _labelled.split() if _r in p.ids]
            if not _found:
                # no resuelve ninguna: manda el aria-label, si lo hay
                _review = not (_a.get('aria-label') or '').strip()
            elif all(_r not in p._hidden_ids for _r in _found):
                # todas visibles: revisión, salvo que el nombre quede vacío y
                # mande entonces el aria-label prohibido
                _review = not ((_a.get('aria-label') or '').strip() and not ' '.join(
                    p._id_texts.get(_r, '') for _r in _found).strip())
            # con alguna referencia oculta manda el texto del propio elemento
        (p.name_prohibited_review if _review else p.name_prohibited).append((_tag, _a))

    # centinela off-screen: decidir con los scripts YA completos (el <script>
    # llega después del link en el documento) — sin id o sin wiring = fallo
    for _tag, _tattrs, _tid in p._ahf_deferred:
        if not _tid or _tid not in p._scripts_text:
            p.aria_hidden_focusable.append(_tag)
            p.aria_hidden_focusable_elems.append(_tattrs)
    # candidatos stray-click que nunca cerraron (HTML truncado): sin
    # interactivo dentro registrado, cuentan igual — el documento está roto
    for _sp in p._stray_pend:
        if not _sp[3]:
            p.stray_clicks.append(_sp[0])
            p.stray_click_elems.append(_sp[1])

    # ── decisiones de nombre POST-parse ─────────────────────────────────────
    # Los ids de un aria-labelledby pueden declararse DESPUÉS del elemento que
    # lo referencia: la resolución se hace con el registro completo id→texto.
    # Nombre accesible práctico (orden accname): aria-label (no vacío tras
    # strip) → aria-labelledby resuelto → texto/alt → title.
    def _name_sources(a):
        lb = ' '.join((p._id_texts.get(i, '') or '').strip()
                      for i in (a.get('aria-labelledby') or '').split()).strip()
        return (lb, (a.get('aria-label') or '').strip(),
                p.svg_title(a) or (a.get('title') or '').strip())

    def _control_name(kind, a, text, img_attrs):
        """Nombre candidato para el
        hallazgo visible y para el canal de problemas POTENCIALES en estados
        inicialmente ocultos (E2, análisis integral v5.88.1)."""
        lb, al, ti = _name_sources(a)
        if kind.startswith('input:'):
            # input de botón: su nombre es el value. submit y reset SIN el
            # atributo ponen la etiqueta por defecto del navegador; type=button
            # no pone ninguna, y value="" las deja a todas sin nombre
            return (lb or al or p.native_label(a)
                    or (a.get('value') or '').strip()
                    or ('default' if kind != 'input:button' and 'value' not in a else ti))
        _img_names = []
        for ia in img_attrs:
            # el interior aria-hidden NO es nombre (accname: excluido del
            # name-from-content) — el icono decorativo junto al texto no miente
            if (ia.get('aria-hidden') or '').strip().lower() == 'true':
                _img_names.append('')
                continue
            ilb, ial, iti = _name_sources(ia)
            _img_names.append(ilb or ial or (p.image_alt(ia) or '').strip() or iti)
        parts = [text.strip()] + _img_names
        content = ' '.join(x for x in parts if x).strip()
        return (lb or al or (kind == 'button' and p.native_label(a))
                or content or (kind == 'area' and (a.get('alt') or '').strip()) or ti)

    def _control_unnamed(kind, a, text, img_attrs):
        return not _control_name(kind, a, text, img_attrs)

    # 4.1.2: diálogos sin nombre (visibles). El nombre del diálogo viene del
    # autor: aria-label, aria-labelledby resuelto o title — nunca del contenido
    for a in p._dialogs_pend:
        lb, al, ti = _name_sources(a)
        if not (lb or al or ti):
            _dr = (a.get('role') or 'dialog').strip().lower()
            p.dialogs_no_name.append(a.get('id') or ('(%s)' % _dr))
            p.dialogs_no_name_elems.append(a)

    for a, hidden in p.imgs_all:
        if hidden:
            continue
        role = _explicit_role(a)
        # ARIA 1.2 presentational roles conflict resolution. A global ARIA
        # attribute or sequential focus restores the native image check.
        if role in ('none', 'presentation') and not _in_tab_order('img', a) and not any(
                k in _ARIA_GLOBAL and (v or '').strip() for k, v in a.items()):
            continue
        if role in ('cell', 'gridcell', 'separator') and not _is_focusable('img', a):
            continue
        native_alt = p.image_alt(a)
        if native_alt is not None and (native_alt == '' or native_alt.strip()):
            continue
        lb, al, ti = _name_sources(a)
        # <svg role=img> con <title> hijo: el título ES su nombre (accname)
        # — la vía recomendada por el W3C para gráficos accesibles
        _svgt = p.svg_title(a)
        if not (al or lb or ti or _svgt):
            p.imgs_no_alt.append((a.get('src') or a.get('aria-label')
                                  or '(role=%s)' % ((a.get('role') or 'img').strip().lower() or 'img'))[:100])
            p.imgs_no_alt_elems.append(a)

    # 1.1.1: alt PRESENTE pero basura — filenames, palabras genéricas o
    # marcadores que PASAN el chequeo de presencia (axe image-alt incluido)
    # y aun así no dicen nada. Filtro, no veredicto: media, con ejemplos y
    # rutas. alt="" no entra (decorativo legítimo); sin alt lo juzga arriba.
    _alt_bad = []
    _alt_seen = {}
    for a, hidden in p.imgs_all:
        if hidden or (a.get('role') or '').strip().lower() in ('presentation', 'none'):
            continue
        _altv = ' '.join((p.image_alt(a) or '').split())
        if not _altv:
            continue
        _low = _altv.casefold()
        _reason = ''
        if _ALT_EXT_RX.search(_low):
            _reason = 'filename'
        elif _ALT_DUMP_RX.match(_low):
            _reason = 'filename'
        elif _low in _ALT_GENERIC:
            _reason = 'generic'
        elif len(_low.replace('.', '').strip()) <= 2:
            _reason = 'placeholder'
        if _reason:
            _alt_bad.append((_reason, _altv, a))
        else:
            _alt_seen.setdefault(_low, []).append(a)
    # duplicación en masa: el MISMO alt no vacío en ≥4 imágenes casi siempre
    # es una icon-list que debía ser alt=""
    for _low, _elems in _alt_seen.items():
        if len(_elems) >= 4:
            _alt_bad.append(('repeated', _elems[0].get('alt', _low), _elems[0]))
    _alt_pair_seen = set()
    _alt_bad_d = []
    for _reason, _altv, _a in _alt_bad:
        _key = (_reason, _altv.casefold())
        if _key in _alt_pair_seen:
            continue
        _alt_pair_seen.add(_key)
        _alt_bad_d.append((_reason, _altv, _a))
    p.alt_quality_bad = _alt_bad_d
    for a, hidden in p.inputs_image:
        if hidden:
            continue
        lb, al, ti = _name_sources(a)
        # HTML-AAM 4.1.3: explicit and implicit labels can name image buttons.
        # A non-focusable cell or separator does not require an author name.
        if _explicit_role(a) in ('cell', 'gridcell', 'separator') and not _is_focusable('input', a):
            continue
        if not (lb or al or p.native_label(a) or (a.get('alt') or '').strip() or ti):
            p.input_img_no_alt.append(a)
    for a, fallback, hidden in p.canvases:
        # canvas: la capa accesible suele inyectarla JS al renderizar el
        # gráfico — la señal estática es FILTRO (media); el pase rendered
        # juzga el nombre computado. Conservador: oculto/decorativo no acusa;
        # con texto de reserva no acusa (fallback content)
        if hidden or (a.get('role') or '').strip().lower() in ('presentation', 'none'):
            continue
        lb, al, ti = _name_sources(a)
        if al or lb or ti or fallback:
            continue
        p.canvas_no_layer.append(a)
        p.canvas_no_layer_elems.append(a)
    for a, fallback, hidden in p.objects:
        # ACT 8fc3b6: el <object> que incrusta imagen/audio/vídeo necesita
        # nombre. Fuera: oculto, con rol explícito (role=img lo juzga
        # img_no_alt; presentation/none es decorativo; otros roles, otras
        # reglas) y sin recurso no textual. Nombre: aria-label,
        # aria-labelledby resuelto, title o texto de reserva — el alt del
        # object NO nombra (caso fallido oficial), ni el alt de una img interna
        if hidden or (a.get('role') or '').strip() or not _object_renders_nontext(a):
            continue
        lb, al, ti = _name_sources(a)
        if al or lb or ti or fallback:
            continue
        p.objects_no_name.append(f'object[data="{(a.get("data") or "")[:60]}"]')
        p.objects_no_name_elems.append(a)
    for a, hidden in p.iframes_all:
        # tabindex=-1 saca el iframe del orden de tab: la regla lo excluye;
        # role=none/presentation le quita la semántica de iframe (ACT cae760)
        # SALVO que siga expuesto: un aria-* global con valor o tabindex
        # re-activan el rol implícito (resolución de conflictos, 46ca7f) y el
        # frame vuelve a necesitar título (axe frame-title, violation7)
        _ti = _tabindex_value(a)
        if hidden or _ti == -1:
            continue
        if (a.get('role') or '').strip().lower() in ('none', 'presentation') \
                and not (_ti is not None and _ti >= 0) \
                and not any(k in _ARIA_GLOBAL and (a.get(k) or '').strip() for k in a):
            continue
        lb, al, ti = _name_sources(a)
        if not ((a.get('title') or '').strip() or al or lb):
            p.iframes_no_title.append((a.get('src') or '')[:100])
            p.iframes_no_title_elems.append(a)
    p.controls_pending = []      # (kind, attrs, estado inicial) sin nombre
    p.controls_examined = 0
    invisible_names = []
    for kind, a, text, img_attrs, hidden in p.controls_raw:
        # Disabled controls stay out of navigation. An explicit role with
        # a required name retains that obligation independently of focus.
        if p.control_disabled(a) and _explicit_role(a) not in _REQUIRED_NAMED_ROLES:
            continue
        if hidden:
            # E2: un control sin nombre dentro de un estado inicialmente
            # oculto NO puntúa como fallo presente, pero se conserva como
            # problema POTENCIAL con su estado de exposición.
            _state = p.controls_initial_state.get(id(a))
            if _state and _control_unnamed(
                    kind, a,
                    p.controls_potential_text.get(id(a), text),
                    p.controls_potential_imgs.get(id(a), img_attrs)):
                p.controls_pending.append((kind, a, _state))
            continue
        p.controls_examined += 1
        name = _control_name(kind, a, text, img_attrs)
        if name and not name.isascii():
            import unicodedata
            if all(ch.isspace() or unicodedata.category(ch) == 'Cf' for ch in name):
                invisible_names.append(a)
        if not name:
            p.controls_by_kind.setdefault(
                'button' if kind.startswith('input:') else kind, []).append(a)
    for level, a, text, hidden in p.headings_raw:
        if hidden:
            continue
        lb, al, _ti = _name_sources(a)
        heading_name = text.strip() or al or lb
        if not heading_name:
            p.empty_h += 1
        else:
            p.headings.append((level, heading_name[:80]))
            if level == 1:
                p.h1s += 1
            lowered = heading_name.lower().strip()
            # encabezado corto: solo SOSPECHOSO si no es un acrónimo/término
            # técnico conocido («FAQ», «API», «CSS»…) — len<4 en solitario
            # no prueba vaguedad
            _short_ok = heading_name.upper().replace(' ', '') in _SHORT_HEADINGS
            if (len(heading_name) < 4 and not _short_ok) or len(heading_name) > 120:
                p.vague_headings.append(f'h{level} "{heading_name[:40]}"')
            elif re.fullmatch(r'(secci[oó]n|section|chapter|cap[ií]tulo|m[aá]s|more|info|informaci[oó]n|information|details|detalle|click|ver|see|leer|read|continue|seguir)[\s\d.]*', lowered):
                p.vague_headings.append(f'h{level} "{heading_name[:40]}"')
            elif re.fullmatch(r'[\d.\s]+', lowered):
                p.vague_headings.append(f'h{level} "{heading_name[:40]}"')
    for tag, kind, a, en_label, hidden in p.fields_raw:
        if hidden or (a.get('role') or '').strip().lower() in ('none', 'presentation'):
            continue
        lb, al, ti = _name_sources(a)
        _is_labelable = tag in ('input', 'select', 'textarea', 'meter', 'progress', 'output')
        # name-from-content SOLO aplica a los roles que toman nombre del
        # contenido (checkbox, radio, switch, option…): un textbox NO — su
        # contenido no es su etiqueta (e086e5)
        _content_name = p.role_content(kind, a)
        supports_hint = tag == 'textarea' or (tag == 'input' and kind in (
            'text', 'search', 'url', 'tel', 'email', 'password', 'number'))
        _placeholder = (a.get('placeholder') or '').strip() if supports_hint else ''
        _has_real_name = bool(al or lb or ti or _content_name
                              or (_is_labelable and p.native_label(a)))
        if not (_has_real_name or _placeholder):
            p.fields_no_label.append((kind or tag, (a.get('name') or '')[:60], a.get('id')))
            p.fields_no_label_elems.append(a)
        elif _placeholder and not _has_real_name:
            p.placeholder_only.append(f'{tag}[placeholder="{(a.get("placeholder") or "")[:30]}"]')
            p.placeholder_only_elems.append(a)

    findings = []

    def add(severity, code, key_msg, **fmt):
        h = {'severity': severity, 'criterion': _crit(lang, code), 'signal': key_msg,
             'issue': _t(lang, key_msg, n=fmt.get('n')).format(**fmt)}
        h['remediation'] = _t(lang, key_msg + '_rem').format(**fmt)
        if type(fmt.get('n')) is int and fmt['n'] > 0:
            h['count'] = fmt['n']
        paths = fmt.pop('paths', None)
        if paths:
            h['paths'] = list(paths) if isinstance(paths, _FindingPaths) else paths[:MAX_PATHS]
            if getattr(paths, 'remaining_locations', None):
                h['remaining_locations'] = paths.remaining_locations
            if h.get('count', 0) > len(h['paths']):
                h['omitted_paths'] = h['count'] - len(h['paths'])
            identities = getattr(paths, 'identities', None)
            if identities and len(identities) == h.get('count'):
                h['instance_ids'] = identities
            anchors = [p._path_anchors.get(path) for path in h['paths']]
            if any(anchors):
                # alineada con `paths` (null = el elemento no tiene atributo
                # estable): identidad que sobrevive a insertar un hermano delante
                h['stable_paths'] = anchors
            _locs = getattr(paths, 'locations', None)
            if _locs:
                # M-18: posición del tag de apertura por instancia, alineada
                # con `paths` (línea 1-based, columna 0-based del '<'; null =
                # sin posición). Los hallazgos de documento no llevan
                # `locations`: no hay UNA línea que señalar.
                h['locations'] = [
                    {'line': _l, 'column': _c} if _l else None
                    for _l, _c in _locs]
        # Structure alone cannot establish audibility, equivalent
        # alternatives or the purpose of an image. Keep the observation.
        mark_review(h)
        findings.append(_with_fix_prompt(lang, h))

    def add_ej(severity, code, key_msg, examples, **fmt):
        add(severity, code, key_msg, **fmt)
        findings[-1]['examples'] = examples[:MAX_EXAMPLES]

    if p.alt_quality_bad:
        _p_q = p._finding_paths(a for _, _, a in p.alt_quality_bad)
        add_ej('medium', '1.1.1', 'alt_quality',
               [_alt[:40] for _r, _alt, _a in p.alt_quality_bad],
               n=len(p.alt_quality_bad), paths=_p_q)
    if p.imgs_no_alt:
        _p_img = p._name_paths(p.imgs_no_alt_elems)
        add_ej('high', '1.1.1', 'img_no_alt', p.imgs_no_alt,
               n=len(p.imgs_no_alt), paths=_p_img)
    if p.input_img_no_alt:
        add('high', '1.1.1', 'input_img_alt', n=len(p.input_img_no_alt),
            paths=p._name_paths(p.input_img_no_alt))
    if p.canvas_no_layer:
        _p_canvas = p._finding_paths(p.canvas_no_layer_elems)
        add_ej('medium', '1.1.1', 'canvas_no_accessible_layer', p.canvas_no_layer,
               n=len(p.canvas_no_layer), paths=_p_canvas)
    if p.objects_no_name:
        add_ej('medium', '1.1.1', 'object_no_name', p.objects_no_name,
               n=len(p.objects_no_name),
               paths=p._finding_paths(p.objects_no_name_elems))
    # contenido CSS generado (::before/::after con texto) que nombra: los
    # cuatro motores lo exponen en el nombre (interop #250). El estático no
    # calcula CSS: suprime el FP solo cuando una regla con content entre-
    # comillado menciona el tag, clase o id del control (conservador; el
    # pase renderizado manda y lo ve siempre).
    _sel_con = [sel for sel, body in getattr(p, '_RE_RULE').findall(p._styles_text)
                if re.search(r'content\s*:\s*([\"\'])', body)]
    for tag, controls in p.controls_by_kind.items():
        if _sel_con:
            controls = [a for a in controls
                        if not any(re.search(r'(?:[.\[#\s>~+*]|^)' + re.escape(tok) + r'(?![\w-])', sel)
                                   for sel in _sel_con
                                   for tok in [tag] + (a.get('class') or '').split() + [a.get('id')]
                                   if tok)]
        if controls:
            add('high', '4.1.2', 'ctrl_name', n=len(controls), tag=tag,
                paths=p._name_paths(controls))
    if p.aria_hidden_focusable:
        add('high', '4.1.2', 'aria_hidden_focusable',
            n=len(p.aria_hidden_focusable), tag=p.aria_hidden_focusable[0],
            paths=p._finding_paths(p.aria_hidden_focusable_elems))
    if p.aria_hidden_doc:
        # 1.3.1: el documento entero fuera del árbol de accesibilidad
        add('high', '1.3.1', 'aria_hidden_document', tag=p.aria_hidden_doc)
    if p.icon_fonts:
        _p_ifont = p._finding_paths(p.icon_fonts)
        add_ej('medium', '4.1.2', 'icon_font_name', _p_ifont,
               n=p.icon_fonts.total, paths=_p_ifont)
    if p.popover_targets_bad:
        _p_pop = p._finding_paths(p.popover_targets_bad)
        add_ej('low', '4.1.2', 'popover_target_bad', _p_pop,
               n=p.popover_targets_bad.total, paths=_p_pop)
    if p.popovers_no_role:
        _p_pnor = p._finding_paths(p.popovers_no_role)
        add_ej('low', '4.1.2', 'popover_no_role', _p_pnor,
               n=p.popovers_no_role.total, paths=_p_pnor)
    if p.dialogs_no_name:
        add('high', '4.1.2', 'dialog_unnamed',
            n=p.dialogs_no_name.total, det=', '.join(p.dialogs_no_name[:3]),
            paths=p._finding_paths(p.dialogs_no_name_elems))
    if p.fields_no_label:
        add_ej('high', '3.3.2', 'field_label',
               [f'{t} name={n or "(no name)"}' for t, n, _i in p.fields_no_label],
               n=len(p.fields_no_label),
               paths=p._finding_paths(p.fields_no_label_elems))
    if p.stray_clicks:
        add('high', '2.1.1', 'click_nonfocusable',
            n=len(p.stray_clicks), tag=p.stray_clicks[0],
            paths=p._finding_paths(p.stray_click_elems))
    if p.role_no_tabindex:
        add_ej('low', '2.1.1', 'role_no_tabindex', p.role_no_tabindex,
               n=len(p.role_no_tabindex), example=', '.join(p.role_no_tabindex[:3]),
               paths=p._finding_paths(p.role_no_tabindex_elems))
    if p.orphan_labels:
        add('low', '3.3.2', 'label_orphan', n=p.orphan_labels,
            paths=p._finding_paths(p.orphan_label_elems))
    if p._bad_list:
        add('medium', '1.3.1', 'list_structure', n=p._bad_list)
    if p._dl_bad:
        add('medium', '1.3.1', 'dl_structure', n=p._dl_bad,
            paths=p._finding_paths(p._dl_bad_elems))
    if p.root_tag in ('svg', 'math'):
        # documento no-HTML (svg/math como raíz): las señales de página
        # (idioma, título, bypass, encabezados) no aplican (ACT b5c3f8/3e12e1)
        pass
    elif not p.lang:
        add('medium', '3.1.1', 'lang_missing',
            paths=[path_segment('html', 1)])
    elif p.lang_error and p.lang_error[1]:
        add('medium', '3.1.1', 'lang_invalid', lang=p.lang)
    elif p.lang_error:
        # el idioma base existe; falla un subtag secundario (región, escritura)
        add('low', '3.1.1', 'lang_region_invalid', l=p.lang,
            sub=p.lang_error[0])
    # el PRIMER <title> del documento decide (modelo ACT 2779a5)
    p.title = p._titles_in_order[0] if p._titles_in_order else ''
    t_clean = (p.title or '').strip().lower()
    if not t_clean and p.root_tag not in ('svg', 'math'):
        add('medium', '2.4.2', 'title_missing')
    elif t_clean in ('untitled', 'documento', 'documento sin título', 'sin título',
                      'home', 'inicio', 'page 1', 'new page', 'página 1',
                      'untitled document', 'sin nombre', 'document'):
        add('low', '2.4.2', 'title_generic', t=t_clean)
    if p.iframes_no_title:
        add_ej('medium', '4.1.2', 'iframe_title', p.iframes_no_title,
               n=len(p.iframes_no_title),
               paths=p._finding_paths(p.iframes_no_title_elems))
    if p.videos and p.videos_no_caps_elems:
        add('medium', '1.2.2', 'video_captions', n=len(p.videos_no_caps_elems),
            paths=p._finding_paths(p.videos_no_caps_elems))
        findings[-1]['requires_media_review'] = True
    disabled, maximum = _zoom_restrictions(p.viewport)
    if disabled:
        add('high', '1.4.4', 'zoom_no', paths=p._finding_paths([p._viewport_elem]))
    if maximum is not None:
        add('high', '1.4.4', 'zoom_max', v=maximum,
            paths=p._finding_paths([p._viewport_elem]))
    # meta refresh (2.2.1/ACT bc659a): gana el PRIMER meta que parsea según
    # los pasos del HTML (dígitos + ; o , o fin — un «0: url» con dos puntos
    # NO parsea y se salta); 0 segundos = redirección inmediata y > 72000
    # (20 h) quedan EXENTOS
    _mr = None
    _mr_elem = None
    for _idx_mr, _content in enumerate(p.meta_refreshes
                                       or ([p.meta_refresh] if p.meta_refresh else [])):
        delay = _refresh_delay(_content)
        if delay is not None:
            _mr, display = delay
            _mr_elem = p._meta_refresh_elems[_idx_mr] if _idx_mr < len(p._meta_refresh_elems) else None
            break
    if _mr is not None and 0 < _mr <= 72000:
        add('medium', '2.2.1', 'meta_refresh', v=_mr,
            paths=p._finding_paths([_mr_elem]))
    elif _mr is not None and _mr > 72000:
        # más de 20 horas: exento de 2.2.1 (bc659a) pero la página sigue
        # recargándose sola — ACT bisz58 no tiene esa excepción (2.2.4/3.2.5 AAA)
        add('low', '2.2.1', 'meta_refresh_long', v=display,
            paths=p._finding_paths([_mr_elem]))
    if p.positive_tabindices:
        add_ej('medium', '2.4.3', 'tabindex_pos',
               [f'{t}[tabindex={i}]' for t, i in p.positive_tabindices],
               n=len(p.positive_tabindices),
               paths=p._finding_paths(p.positive_tabindex_elems))
    # un toggle cuenta como mecanismo de abatido SOLO si la función que
    # invoca colapsa de verdad (su cuerpo, en el script de la página, toca
    # `display`): mover off-screen o aria-hidden no colapsa el bloque (3e12e1)
    _nav_collapsible = False
    for _oc in p._toggle_onclicks:
        for _nid in p._nav_ids:
            if _nid not in _oc:
                continue
            _m = re.match(r'\s*(\w+)\s*\(', _oc)
            if not _m:
                continue
            if _nav_collapsible:
                break
            _fn = re.search(r'function\s+' + _m.group(1) + r'\s*\([^)]*\)\s*\{(.{0,180})',
                            p._scripts_text, re.S)
            if _fn:
                _nav_collapsible = 'display' in _fn.group(1)
            else:
                # función en JS externo (no descargable): el NOMBRE decide —
                # hide/collapse/display colapsan; visibility/aria no (3e12e1)
                _nom = _m.group(1).lower()
                _nav_collapsible = not re.search(r'visib|aria', _nom) \
                    and bool(re.search(r'hide|hidden|collapse|display', _nom))
    if p.root_tag not in ('svg', 'math') and not (p.hay_main or p.hay_skip or _nav_collapsible):
        # revisión (best-practice al nivel de axe «bypass»): 2.4.1 aplica a
        # bloques REPETIDOS — en estático no se puede saber si se repiten
        add('low', '2.4.1', 'no_bypass')

    levels = [n for n, _ in p.headings]
    if levels:
        if p.h1s == 0:
            # best-practice (axe page-has-heading-one), no fallo 1.3.1: WCAG
            # no exige h1 — y en SPAs el h1 suele llegar del render del cliente
            add('low', '1.3.1', 'no_h1')
        elif p.h1s > 1:
            add('low', '1.3.1', 'multi_h1', n=p.h1s)
        prev = 0
        jumps = []
        for n in levels:
            if prev and n > prev + 1:
                jumps.append(f'h{prev}→h{n}')
            prev = n
        if jumps:
            add('low', '1.3.1', 'heading_skips', skips=', '.join(jumps[:5]))
        if p.h1s and p.headings_raw and p.headings_raw[0][0] != 1:
            # F03/F30 (accessibility.build): la primera cabecera cruda del
            # documento no es el h1 — h1 rezagado tras el contenido o
            # primera cabecera profunda. El hero con h1 oculto en cabeza
            # NO dispara: la primera etiqueta cruda sigue siendo h1.
            add('low', '1.3.1', 'h1_not_first', n=p.headings_raw[0][0])
    elif p.root_tag not in ('svg', 'math'):
        add('low', '1.3.1', 'no_headings')
    if p.empty_h:
        add('low', '1.3.1', 'empty_heading', n=p.empty_h)
    if p.heading_role_removed:
        add_ej('medium', '1.3.1', 'heading_role_removed', p.heading_role_removed,
               n=p.heading_role_removed.total, example=', '.join(p.heading_role_removed[:4]))
    if p.nested_main:
        add_ej('medium', '1.3.1', 'nested_main', p.nested_main,
               n=p.nested_main.total, example=', '.join(p.nested_main[:4]))
    if p.fake_lists:
        add_ej('low', '1.3.1', 'fake_list', p.fake_lists,
               n=p.fake_lists.total, example=', '.join(p.fake_lists[:3]))
    if p.a_no_href:
        add_ej('medium', '2.1.1', 'a_no_href', p.a_no_href,
               n=p.a_no_href.total, example=', '.join(p.a_no_href[:4]))
    if p.alert_polite:
        add_ej('low', '4.1.2', 'alert_polite', p.alert_polite,
               n=p.alert_polite.total, example=', '.join(p.alert_polite[:3]))
    if p.lang_xml_mismatch:
        add_ej('low', '3.1.2', 'lang_xml_mismatch', p.lang_xml_mismatch,
               n=p.lang_xml_mismatch.total, example=', '.join(p.lang_xml_mismatch[:4]))
    if p.nested_interactive:
        _ej_ni = [_t(lang, 'nested_interactive_ej_nota').format(tag=_in, anc=_out)
                  for _in, _out in p.nested_interactive]
        add_ej('medium', '4.1.2', 'nested_interactive', _ej_ni,
               n=p.nested_interactive.total, example=', '.join(_ej_ni[:4]))
    if p.aria_level_gt6:
        add_ej('low', '1.3.1', 'aria_level_gt6', p.aria_level_gt6,
               n=p.aria_level_gt6.total, example=', '.join(p.aria_level_gt6[:4]))
    # invokers: validación POST-parse contra el registro de ids (el destino
    # puede declararse después del botón)
    for _ref, _cmd, _bt, _owner in p._invokers:
        _dst = p._id_tag.get(_ref)
        if _owner and _bt in ('submit', 'reset'):
            # WHATWG (feb-2025): un submit/reset con dueño de form JAMÁS
            # invoca: manda el submit. Aunque el destino exista y case, el
            # command es un no-op silencioso para el usuario
            if _dst is not None:
                p.invoker_bad.append(
                    _t(lang, 'invoker_dead_submit_nota').format(t=_bt))
        elif _dst is None:
            p.invoker_bad.append(_t(lang, 'invoker_no_target_nota').format(ref=_ref[:20]))
        elif _cmd in ('show-modal', 'close') and _dst[0] != 'dialog':
            p.invoker_bad.append(
                _t(lang, 'invoker_bad_dialog_nota').format(cmd=_cmd, tag=_dst[0]))
        elif _cmd in ('show-popover', 'hide-popover', 'toggle-popover') \
                and not _dst[1]:
            p.invoker_bad.append(
                _t(lang, 'invoker_bad_popover_nota').format(cmd=_cmd, tag=_dst[0]))
    if p.invoker_bad:
        add_ej('medium', '4.1.2', 'invoker_command_bad', p.invoker_bad,
               n=p.invoker_bad.total, example=', '.join(p.invoker_bad[:4]))
    # select[autofocus] (3.2.1): solo los que llevan script de cambio de
    # contexto; el atributo solo no cambia nada y no es hallazgo
    if p.select_auto_focus:
        add_ej('medium', '3.2.1', 'select_auto_focus', p.select_auto_focus,
               n=p.select_auto_focus.total, example=', '.join(p.select_auto_focus[:4]),
               paths=p._finding_paths(p.select_auto_focus_elems))
    if p.select_auto_focus_input:
        add_ej('low', '3.2.2', 'select_auto_focus_input', p.select_auto_focus_input,
               n=p.select_auto_focus_input.total,
               example=', '.join(p.select_auto_focus_input[:4]),
               paths=p._finding_paths(p.select_auto_focus_input_elems))
    # contexto requerido por rol: se resuelve aquí porque el dueño por
    # aria-owns puede declararse después que el elemento que salva
    if p._unexpected_children:
        paths = p._finding_paths(p._unexpected_children.values())
        add('medium', '1.3.1', 'aria_owned_invalid', n=len(p._unexpected_children),
            paths=paths, det=', '.join(paths[:3]))
    role_contexts = {}
    orphans = 0
    for _a, _rv, context in p._role_ctx_pending:
        known = role_contexts.setdefault(_rv, {})
        if (p._context_satisfied(_rv, p._owned_by.get(_a.get('id')), known)
                or p._context_satisfied(_rv, context, known)):
            continue
        orphans += 1
        if len(p.role_orphans) < 5:
            p.role_orphans.append(f'role="{_rv}": {"/".join(_ROLE_PARENTS[_rv])}')
            p.role_orphan_elems.append(_a)
    # roles que un <script> inyecta en una raíz sombra: en el flat tree son hijos
    # del anfitrión, así que su contexto es el del elemento con ese id
    for _host, _roles in _shadow_injected_roles(p._scripts_text):
        _ctx, _host_attrs = p._ctx_of_id.get(_host, (None, None))
        if _ctx is None:
            continue     # anfitrión no estático (lo crea el script): no se sabe
        for _rv in _roles:
            known = role_contexts.setdefault(_rv, {})
            if p._context_satisfied(_rv, _ctx, known):
                continue
            orphans += 1
            if len(p.role_orphans) < 5:
                p.role_orphans.append(f'role="{_rv}" in shadow DOM of #{_host}')
                p.role_orphan_elems.append(_host_attrs)
    if orphans:
        add_ej('medium', '1.3.1', 'role_orphan', p.role_orphans,
               n=orphans, example=', '.join(p.role_orphans[:4]),
               paths=p._finding_paths(p.role_orphan_elems))
    # skips (F89): SOLO enlaces con vocabulario de salto (patrón 3e12e1) cuyo
    # destino no existe. Una nota al pie rota es otro aviso (y menor): el
    # mecanismo de bypass ROTO es lo que deja a quien navega atrapado en la
    # repetitive nav (2.4.1 medium). El navegador decodifica el fragmento
    # antes de buscar el id (#secci%C3%B3n llega a id="sección") y también
    # resuelve el destino clásico <a name="…"> (medido en Chromium 147).
    for _ref, _a in p._skip_hrefs:
        _target = unquote(_ref)
        if _target and _target not in p.ids and _target not in p._name_anchors:
            p.skip_broken.append(f'#{_ref[:24]}')
            p.skip_broken_elems.append(_a)
    if p.skip_broken:
        add_ej('medium', '2.4.1', 'skip_broken', p.skip_broken,
               n=p.skip_broken.total, example=', '.join(p.skip_broken[:4]),
               paths=p._finding_paths(p.skip_broken_elems))
    if p.headers_bad:
        examples = [f'headers="{token[:20]}"' for token, _ in p.headers_bad[:5]]
        add_ej('medium', '1.3.1', 'headers_attr_bad', examples,
               n=len(p.headers_bad), example=', '.join(examples[:4]),
               paths=p._finding_paths(cell for _, cell in p.headers_bad))

    # 1.4.12: decidir los candidatos con la hoja de estilos ya completa (el
    # <style> puede venir después del texto). Solo es fallo si el valor es más
    # estrecho que el mínimo de WCAG; lo que no se puede saber no se acusa
    if p._spacing_pending:
        _font_css = p._styles_text
        if re.search(r'font-size\s*:|(?<![\w-])font\s*:', _font_css, re.I):
            _font_rules, _font_unknown = _stylesheet_font_rules(_font_css)
        else:
            _font_rules, _font_unknown = [], False
        if p._icon_links:      # hoja externa: su font-size es inaccesible
            _font_unknown = True
        for _tag, _prop, _value, _chain, _fixed in p._spacing_pending:
            _font = _font_size_px(_chain, _font_rules, _font_unknown)
            if _fixed is not None and _font[0] \
                    and _fixed[0] * _TEXT_MIN_EM * _font[0] <= _fixed[1]:
                continue    # cabe en el ancho fijo: sin soft wrap break (ACT 78fd32)
            _ratio = _spacing_ratio(_prop, _value, _font)
            if _ratio is not None and _ratio + 1e-9 < _SPACING_MIN[_prop]:
                p.text_spacing_important.append(
                    f'{_tag}[{_prop}:{_value} !important]')

    if p.text_spacing_important:
        add_ej('medium', '1.4.12', 'text_spacing_important', p.text_spacing_important,
               n=p.text_spacing_important.total, example=', '.join(p.text_spacing_important[:4]))
    if p.tables and p.tables_with_th < p.tables:
        add('medium', '1.3.1', 'table_no_th', n=p.tables - p.tables_with_th,
            paths=p._finding_paths(p.tables_no_th_elems))
    if p.unassigned_headers:
        paths = p._finding_paths(p.unassigned_headers)
        add('medium', '1.3.1', 'table_header_unassigned', n=len(p.unassigned_headers),
            paths=paths, det=', '.join(paths[:3]))
    if p.tables_complex_unassoc_elems:
        _p_tcx = p._finding_paths(p.tables_complex_unassoc_elems)
        add_ej('low', '1.3.1', 'table_complex_no_assoc', _p_tcx,
               n=len(p.tables_complex_unassoc_elems), paths=_p_tcx,
               det=', '.join(_p_tcx[:3]))
    if p.blank_no_warning:
        add('low', '3.2.5', 'blank_no_warning', n=p.blank_no_warning,
            paths=p._finding_paths(p.blank_no_warning_elems))
    dups = {c: k for c, k in p.ids.items() if k > 1}
    harmful = {c: k for c, k in dups.items()
                  if c in p.ids_on_controls or c in p.ids_referenced}
    if harmful:
        add_ej('high', '4.1.2', 'dup_id_referenced',
               [f'"{c}" ×{k}' for c, k in list(harmful.items())],
               n=len(harmful))
    plain = sorted(set(dups) - set(harmful))
    if plain:
        add_ej('low', '4.1.2', 'dup_ids',
               [f'"{c}" ×{dups[c]}' for c in plain], n=len(plain))

    # --- v3.1: validez ARIA, autocomplete, enlaces, landmarks, accesskey ---
    broken_refs, broken_src = [], []
    for attr, refs, src in p.aria_lists:
        # una referencia viva basta (accname 2B salta las muertas; axe la da
        # por buena): la lista entera muerta es la que deja al elemento sin
        # la descripción o el nombre que prometía
        if all(ref not in p.ids for ref in refs):
            broken_refs.append(f'{attr}="#{" ".join(refs)}"')
            broken_src.append(src)
    if broken_refs:
        add_ej('high', '4.1.2', 'aria_ref_missing', broken_refs, n=len(broken_refs),
               example=', '.join(broken_refs[:4]), paths=p._finding_paths(broken_src))
    # relaciones: una lista de activedescendant debe resolver entera; de las
    # demás basta con que resuelva una referencia
    _link_refs = {}
    for attr, ref, src in p.aria_links:
        _link_refs.setdefault((id(src), attr), (src, attr, []))[2].append(ref)
    broken_links = []
    for src, attr, refs in _link_refs.values():
        _missing = sum(ref not in p.ids for ref in refs)
        if _missing == len(refs) or (attr == 'aria-activedescendant' and _missing):
            broken_links.append((f'{attr}="#{" ".join(refs)}"', src))
    if broken_links:
        add_ej('medium', '4.1.2', 'aria_relation_missing',
               [label for label, _ in broken_links], n=len(broken_links),
               example=', '.join(label for label, _ in broken_links[:4]),
               paths=p._finding_paths(src for _, src in broken_links))
    if p.aria_values:
        _labels = {'es': {'bool': 'true/false', 'int': 'entero', 'num': 'número', 'tokens': 'valores'},
                'en': {'bool': 'true/false', 'int': 'integer', 'num': 'number', 'tokens': 'one of'}}
        axes = [f"{v['attr']}=\"{v['val']}\" ({v['valid_tokens'] if v['type'] == 'tokens' else ('≥ %d' % v['min'] if v['type'] == 'min' else _labels[lang][v['type']])})"
                for v in p.aria_values]
        add_ej('medium', '4.1.2', 'aria_value_invalid', axes,
               n=len(p.aria_values), example=', '.join(axes[:4]),
               paths=p._finding_paths(p.aria_value_elems))
    if p.unknown_roles:
        # en orden de aparición: cada ejemplo es el elemento de su misma posición en paths
        _roles = list(dict.fromkeys(p.unknown_roles))
        add_ej('medium', '4.1.2', 'role_unknown', _roles, n=len(p.unknown_roles),
               example=', '.join(f'"{r}"' for r in _roles[:4]),
               paths=p._finding_paths(p.unknown_role_elems))
    # 4.1.2: nombre puesto a un elemento cuyo rol lo prohíbe
    for _key, _items in (('aria_name_prohibited', p.name_prohibited),
                         ('aria_name_prohibited_review', p.name_prohibited_review)):
        if _items:
            _examples = [_naming_example(_tag, _a) for _tag, _a in _items]
            add_ej('low' if _key.endswith('_review') else 'medium', '4.1.2', _key, _examples,
                   n=len(_items), example=', '.join(_examples[:4]),
                   paths=p._finding_paths(_a for _, _a in _items))
    if p.roles_without_state:
        add_ej('medium', '4.1.2', 'role_required_attr', p.roles_without_state,
               n=p.roles_without_state.total, example=', '.join(p.roles_without_state[:4]),
               paths=p._finding_paths(p.roles_without_state_elems))
    if p.unknown_aria_attrs:
        _unknown = list(dict.fromkeys(x.split('=')[0] for x in p.unknown_aria_attrs))
        add_ej('medium', '4.1.2', 'aria_attr_unknown', _unknown,
               n=p.unknown_aria_attrs.total, example=', '.join(_unknown[:4]),
               paths=p._finding_paths(p.unknown_aria_elems))
    if p.attr_not_permitted:
        add_ej('medium', '4.1.2', 'aria_attr_not_permitted', p.attr_not_permitted,
               n=p.attr_not_permitted.total, example=', '.join(p.attr_not_permitted[:4]),
               paths=p._finding_paths(p.attr_not_permitted_elems))
    if p.decorative_exposed:
        add_ej('medium', '1.1.1', 'decorative_exposed', p.decorative_exposed,
               n=p.decorative_exposed.total, example=', '.join(p.decorative_exposed[:4]),
               paths=p._finding_paths(p.decorative_exposed_elems))
    if p.presentational_focusable:
        add_ej('medium', '4.1.2', 'presentational_children_focusable', p.presentational_focusable,
               n=p.presentational_focusable.total, example=', '.join(p.presentational_focusable[:4]),
               paths=p._finding_paths(p.presentational_focusable_elems))
    if p.missing_autocomplete:
        add_ej('medium', '1.3.5', 'autocomplete', p.missing_autocomplete,
               n=len(p.missing_autocomplete), example=', '.join(p.missing_autocomplete[:4]),
               paths=p._finding_paths(p.autocomplete_elems))
    if p.autocomplete_invalid:
        add_ej('medium', '1.3.5', 'autocomplete_invalid', p.autocomplete_invalid,
               paths=p._finding_paths(p.autocomplete_invalid_elems),
               n=len(p.autocomplete_invalid), example=', '.join(p.autocomplete_invalid[:4]))
    if p.autocomplete_mismatch:
        add_ej('medium', '1.3.5', 'autocomplete_mismatch', p.autocomplete_mismatch,
               n=len(p.autocomplete_mismatch), example=', '.join(p.autocomplete_mismatch[:4]))
    if p.media_autoplay:
        add('medium', '1.4.2', 'video_autoplay', n=p.media_autoplay,
            paths=p._finding_paths(p.media_autoplay_elems))
        findings[-1]['requires_media_review'] = True
    # 2.5.3, veredicto POST-parse (4ª pasada): el nombre EFECTIVO por
    # precedencia accname — labelledby (ids resueltos, unidos en orden) GANA
    # a aria-label. El nombre del propio contenido cumple trivialmente.
    def _lin_words(txt):
        txt = re.sub(r'\([^)]*\)', ' ', txt)
        return [w for w in re.sub(r'[^\w\s]|_', '', txt.lower()).split() if w]
    _icon_font = bool(re.search(
        r"font-family\s*:[^;}]*?(Material[+ ]Icons|Font Awesome|glyphicon|icomoon|feather)"
        r"|@font-face[^}]*?(Material[+ ]Icons|Font Awesome|glyphicon|icomoon|feather)",
        getattr(p, '_styles_text', ''), re.I)) or bool(re.search(
        r'fonts\.googleapis\.com/icon|/material-icons|font-?awesome|/icomoon',
        ' '.join(getattr(p, '_icon_links', [])), re.I))
    label_mismatch_count = 0
    label_mismatches = []
    label_mismatch_elements = []
    for _vis, _al, _lb_ids, _a in p.label_in_name_raw:
        _lb_txt = ' '.join((p._id_texts.get(i, '') or '').strip()
                           for i in _lb_ids if (p._id_texts.get(i, '') or '').strip())
        _name_eff = _lb_txt or _al
        _vp, _np2 = _lin_words(_vis), _lin_words(_name_eff)
        if not (_vp and _np2):
            continue
        if len(_vp) == 1 and len(_vp[0]) <= 2 and _vp[0].isalpha():
            continue    # letra-símbolo única (X, emoji): texto no verbal
        # fuente-icono: SOLO controles de token único (ligadura); un botón de
        # texto con dos palabras JAMÁS es un glifo (4ª pasada)
        if _icon_font and len(_vp) == 1:
            continue
        # RODAJA CONTIGUA EXACTA: «discover it» no cabe en «discover italy»
        if ' ' + ' '.join(_vp) + ' ' not in ' ' + ' '.join(_np2) + ' ':
            label_mismatch_count += 1
            if len(label_mismatches) < 5:
                label_mismatches.append((_vis[:40], _name_eff[:60]))
                label_mismatch_elements.append(_a)
    if label_mismatches:
        _ln = label_mismatches[0]
        add_ej('medium', '2.5.3', 'label_in_name',
               [f'«{t}» vs name «{al}»' for t, al in label_mismatches],
               n=label_mismatch_count, example=f'{_ln[0]} ≠ {_ln[1]}',
               paths=p._finding_paths(label_mismatch_elements))
    if p.lang_parts_invalid:
        # count = elementos con lang inválido; examples = formas distintas (tag + atributo)
        add_ej('medium', '3.1.2', 'element_lang_invalid', p.lang_parts_invalid,
               n=max(len(p.lang_parts_elems), len(p.lang_parts_invalid)),
               example=', '.join(p.lang_parts_invalid[:4]),
               paths=p._finding_paths(p.lang_parts_elems))
    if p.down_events:
        add_ej('medium', '2.5.2', 'down_event', p.down_events,
               n=len(p.down_events), example=', '.join(p.down_events[:4]))
    # forms deep-dive
    if p.placeholder_only:
        add_ej('high', '3.3.2', 'placeholder_only', p.placeholder_only,
               n=len(p.placeholder_only), example=', '.join(p.placeholder_only[:3]),
               paths=p._finding_paths(p.placeholder_only_elems))
    if p.required_no_indication:
        add_ej('low', '3.3.2', 'required_no_indication', p.required_no_indication,
               n=len(p.required_no_indication), example=', '.join(p.required_no_indication[:3]))
    if p.missing_fieldsets:
        add('medium', '1.3.1', 'fieldset_missing', n=p.missing_fieldsets)
    if p.vague_labels:
        add_ej('low', '2.4.6', 'label_vague', p.vague_labels,
               n=len(p.vague_labels), example=', '.join(p.vague_labels[:3]))
    if p.financial_no_confirm:
        add('medium', '3.3.4', 'financial_no_confirm', n=p.financial_no_confirm)
    if p.vague_headings:
        add_ej('low', '2.4.6', 'heading_quality', p.vague_headings,
               n=len(p.vague_headings), example=', '.join(p.vague_headings[:3]))
    if p.char_shortcuts:
        add_ej('low', '2.1.4', 'char_shortcut', p.char_shortcuts,
               n=p.char_shortcuts.total, example=', '.join(p.char_shortcuts[:3]))
    if p.drag_handlers:
        add_ej('low', '2.5.7', 'drag_no_alt', p.drag_handlers,
               n=len(p.drag_handlers), example=', '.join(p.drag_handlers[:3]))
    # 4.1.3: señal de REVISIÓN y solo con evidencia fuerte de interactividad
    # propia (handlers de arrastre/clicks huérfanos/atajos) — un <script>
    # cualquiera (analytics, JSON-LD) o un campo sin label NO crean mensajes
    # de estado: 4.1.3 solo aplica cuando EXISTEN mensajes que anunciar
    dynamic = bool(p.stray_clicks or p.char_shortcuts or p.drag_handlers)
    if dynamic and p.status_regions == 0:
        add('low', '4.1.3', 'no_status_regions')
    if p.live_hidden:
        _p_lh = p._finding_paths(p.live_hidden_elems)
        add_ej('low', '4.1.3', 'live_region_hidden', p.live_hidden,
               n=p.live_hidden.total, paths=_p_lh)
    if p.paste_blocks:
        add_ej('medium', '3.3.8', 'paste_block', p.paste_blocks,
               n=p.paste_blocks.total, paths=p._finding_paths(p.paste_block_elems))
    p.audio_no_tr_elems = [
        attrs for attrs in p.audio_no_tr_elems
        if not any(p._id_texts.get(ref) for ref in (attrs.get('aria-describedby') or '').split())
    ]
    p.audio_no_tr = ['audio[src=%s]' % (attrs.get('src') or '')[:40]
                     for attrs in p.audio_no_tr_elems[:6]]
    if p.audio_no_tr:
        add_ej('low', '1.2.1', 'audio_no_transcript', p.audio_no_tr,
               n=len(p.audio_no_tr_elems), paths=p._finding_paths(p.audio_no_tr_elems))
    # 2.3.3 (AAA): View Transitions sin anulación de movimiento. La API no
    # respeta prefers-reduced-motion por diseño: el override lo pone el CSS
    # (o el JS) de la página; sin él, cada navegación anima al que pidió calma
    _vt_css = 'view-transition-name' in p._styles_text or '::view-transition' in p._styles_text
    _vt_js = 'startViewTransition' in p._scripts_text
    _vt_guard = 'prefers-reduced-motion' in (p._styles_text + ' ' + p._scripts_text)
    if (_vt_css or _vt_js) and not _vt_guard:
        add('low', '2.3.3', 'view_transitions_motion',
            where=('CSS' if _vt_css else 'script'))
    if p.images_of_text:
        _ej_img = [_t(lang, 'images_of_text_ej_nota').format(n=k) for k in p.images_of_text]
        add_ej('low', '1.4.5', 'images_of_text', _ej_img,
               n=len(p.images_of_text), ej2='')
    if p.captchas:
        add_ej('medium', '3.3.8', 'captcha', p.captchas,
               n=len(p.captchas), example=', '.join(p.captchas[:2]))
    # v3.12: partial signals on previously manual-only criteria
    if p.mobiles:
        add_ej('medium', '2.2.2', 'motion_moving', p.mobiles,
               n=len(p.mobiles), example=', '.join(p.mobiles[:3]))
    if p.gestures:
        add_ej('low', '2.5.1', 'gesture_no_click', p.gestures,
               n=len(p.gestures), example=', '.join(p.gestures[:3]))
    if p.focus_blur:
        add_ej('high', '2.1.1', 'onfocus_blur', p.focus_blur,
               n=len(p.focus_blur),
               paths=p._finding_paths(p.focus_blur_elems))
    if p.motions:
        add_ej('low', '2.5.4', 'motion_actuation', p.motions,
               n=len(p.motions), example=', '.join(p.motions[:3]))
    # 1.3.4 (ACT b33eff): html o body girado 90° en una orientación respecto a
    # la otra por un @media que prueba orientation — se decide con la hoja
    # completa (el <style> puede venir después del cuerpo)
    if p._root_attrs and re.search(r'orientation\s*:', p._styles_text, re.I):
        try:
            _locks = _orientation_css_locks(p._styles_text, p._root_attrs)
        except Exception:  # noqa: BLE001 — una hoja hostil jamás tira la auditoría
            _locks = []
        for _tag, _example in _locks:
            p.orientation_locks.append(_example)
            p.orientation_lock_elems.append(p._root_attrs[_tag])
    if p.orientation_locks:
        add_ej('low', '1.3.4', 'orientation_lock', p.orientation_locks,
               n=len(p.orientation_locks), example=', '.join(p.orientation_locks[:2]),
               paths=p._finding_paths(p.orientation_lock_elems))

    # Joya 5 (oro-extra 3): forced-colors estático, de la guía de doce
    # comprobaciones de alto contraste de Firefox. Un token que dentro de la
    # consulta sigue apuntando a un color propio (hex, rgb(), degradado) no
    # se adapta al modo forzado: revisión, no fallo — el hecho que falta es
    # si el user agent real lo termina imponiendo. Las consultas escritas
    # con valor ((forced-colors: active)) y los efectos que dependen de
    # mezcla (sombra, filtro, transparencia) van de advisory sin tocar
    # puntuación, como role_authoring_review. Solo <style> embebido: la
    # hoja externa no se ve aquí.
    _fc_hard, _fc_queries, _fc_blend = [], set(), []
    try:
        for _scope, _decl, _prelude in _forced_colors_css(p._styles_text):
            if re.search(r'forced-colors\s*:\s*\w', _prelude):
                _fc_queries.add(_prelude)
            if _FORCED_COLOR_PROPS.match(_decl) and _FORCED_NONSYSTEM.search(_decl):
                _fc_hard.append('%s {%s}' % (_scope[:40], _decl[:60]))
            elif _FORCED_BLEND_EFFECTS.match(_decl):
                _fc_blend.append('%s {%s}' % (_scope[:40], _decl[:60]))
    except Exception:  # noqa: BLE001 — una hoja hostil jamás tira la auditoría
        pass
    if _fc_hard:
        add_ej('low', '1.4.11', 'forced_colors_hardcoded', _fc_hard[:5],
               n=len(_fc_hard), example=_fc_hard[0][:100])

    # Joya 4 (oro-extra 3): Flutter web difiere su árbol de accesibilidad —
    # sin activar el botón invisible «Enable accessibility» no existe el
    # nodo flt-semantics y una auditoría del HTML servido mide una página
    # sin semántica. Marcadores servidos sin flt-semantics: revisión.
    _flt = getattr(p, '_flt_tokens', None) or set()
    if _flt and 'flt-semantics' not in _flt:
        add('medium', '4.1.2', 'flutter_semantics_deferred', n=1,
            marks=', '.join(sorted(_flt)[:4]))
    if p.videos and p.videos_no_desc_elems:
        add('low', '1.2.3', 'audio_desc_missing', n=len(p.videos_no_desc_elems),
            paths=p._finding_paths(p.videos_no_desc_elems))
    if p.sensory:
        add('low', '1.3.3', 'sensory_text', example='; '.join(p.sensory[:2])[:70])
    lm_dups = [f'{lm} ×{t[1]}' for lm, t in p.landmarks.items()
               if t[1] > 1 and t[0] == t[1]]
    if lm_dups:
        add('low', '1.3.1', 'landmark_dup', n=len(lm_dups), example=', '.join(lm_dups[:4]))
    def _link_context(path):
        segments = path.split('>')
        for i in range(len(segments) - 2, -1, -1):
            if segments[i].partition(':')[0] in ('p', 'li', 'td', 'th'):
                return {'path': path, 'context_path': '>'.join(segments[:i + 1])}
        return {'path': path, 'context_path': None}

    # 5effbb (propuesto): los genéricos se separan por CONTEXTO programático
    # resuelto (lista/contenedor de bloque/celda+cabeceras/aria-describedby).
    # Sin contexto → hallazgo generic_link (candidato failed de la regla);
    # con contexto → PREGUNTA de revisión link_purpose_context: el texto
    # genérico («Más información») con contexto puede pasar y acusarlo es
    # un falso positivo — la descripción la decide quien revisa.
    _no_context_links, _with_context_links = [], []
    for _rec in p.generic_link_context:
        _attrs, _key, _owner_id, _owner_tag, _headers_ids, _describedby = _rec
        _ctx_text = ''
        if _describedby:
            _ctx_text = ' '.join(
                p._el_text_by_id.get(_ref, '') for _ref in _describedby).strip()
        if not _ctx_text and _owner_id is not None:
            # cabecera ASOCIADA a esta celda dentro de SU tabla (headers=
            # explícito o columna+fila en tablas sencillas), resuelta al
            # cerrar cada tabla: nunca se toma prestada la cabecera de otra
            _ctx_text = p._cell_headers.get(_owner_id, (None, ''))[1]
            if not _ctx_text:
                _ctx_text = p._el_text_by_obj.get(_owner_id, '')
        (_with_context_links if _ctx_text else _no_context_links).append((_rec, _ctx_text))
    p.generic_link_with_context = _with_context_links
    # el umbral viejo (>=2 genéricos) era un guard de ruido para el
    # comportamiento plano; con el split por contexto ya no hace falta:
    # un genérico SIN contexto es el caso failed de 5effbb seá uno o diez
    if _no_context_links:
        gen = [f'«{k}»' for k in p._generic_names][:4]
        _no_context_elems = [_rec[0] for _rec, _ in _no_context_links]
        paths = p._finding_paths(_no_context_elems)
        add('low', '2.4.4', 'generic_link', n=len(_no_context_links),
            example=', '.join(gen), paths=paths)
        findings[-1]['link_contexts'] = [[_link_context(path)] for path in paths]

    # One representative per name keeps paths aligned with the regression budget.
    # Retain the first distinct destination even after many repeated links.
    first_links = {}
    conflicts = {}
    for attrs, href, text, content in p._pending_links:
        lb, al, title = _name_sources(attrs)
        name = lb or al
        if not name:
            parts = []
            for part in content:
                if isinstance(part, str):
                    parts.append(part)
                else:
                    ref, label, tip = _name_sources(part)
                    native_alt = p.image_alt(part)
                    alt = native_alt.strip() if native_alt is not None else tip
                    alternative = ref or label or alt
                    if alternative:
                        parts.append(' ' + alternative + ' ')
            name = ''.join(parts).strip() or text
        key = ' '.join((name or title).lower().split())
        if key:
            first_href, first = first_links.setdefault(key, (href, attrs))
            if first_href != href:
                conflicts.setdefault(key, (first, attrs))
    if conflicts:
        pairs = [conflicts[key] for key in first_links if key in conflicts][:MAX_PATHS]
        add('low', '2.4.4', 'same_name_links', n=len(conflicts),
            paths=p._finding_paths(pair[0] for pair in pairs))
        findings[-1]['link_contexts'] = [
            [_link_context(path) for path in p._finding_paths(pair)] for pair in pairs]
    ak_dups = [f'"{k}" ×{v}' for k, v in p.accesskeys.items() if v > 1]
    if ak_dups:
        add('low', '2.1.1', 'accesskey_dup', n=len(ak_dups), example=', '.join(ak_dups[:4]))
    if p.labels_for_dups:
        add('low', '3.3.2', 'multi_label', n=len(p.labels_for_dups))

    # E2 (análisis integral v5.88.1): controles sin nombre dentro de estados
    # inicialmente ocultos. No entran en `findings` ni en el score — no son un
    # fallo presente —, pero se conservan como problema POTENCIAL con su
    # estado de exposición para que abrir el diálogo/desplegable se pueda
    # planificar antes de que la barrera llegue al usuario.
    potential_groups = {}
    for _kind, _attrs, _state in p.controls_pending:
        potential_groups.setdefault((_state, _kind), []).append(_attrs)
    potential_findings = []
    for (_state, _kind), _elems in potential_groups.items():
        _tag = 'button' if _kind.startswith('input:') else _kind
        _n = len(_elems)
        potential_findings.append({
            'severity': 'high',
            'criterion': _crit(lang, '4.1.2'),
            'signal': 'ctrl_name',
            'potential': True,
            'initial_state': _state,
            'count': _n,
            'issue': _t(lang, 'ctrl_name', n=_n).format(n=_n, tag=_tag),
            'remediation': _t(lang, 'ctrl_name_rem'),
            'paths': p._finding_paths(_elems)[:MAX_PATHS],
        })

    severity_order = {'high': 0, 'medium': 1, 'low': 2}
    findings.sort(key=lambda h: severity_order[h['severity']])
    summary = {s: sum(1 for h in findings if h['severity'] == s)
               for s in ('high', 'medium', 'low')}
    page_lang = (p.lang or '').split('-')[0].lower() if getattr(p, 'lang', None) else ''
    reading = _reading_level(' '.join(p._visible_text),
                             page_lang if page_lang in ('es', 'en') else lang)

    import hashlib as _hl
    # oráculo semiautomático: lo que exige juzgar el contenido sale como
    # pregunta, aparte de los hallazgos (no entra en la nota ni en summary)
    questions, questions_cut, headings_cut = _oracle_questions(p, lang, _name_sources)
    res = {
        'mode': 'static',
        'url': url,
        # procedencia de la medición: sin versión identificada no hay
        # reproducción posible (doctrina de la rectificación). El pase
        # estático no depende de navegador: solo motor y versión.
        'engine': 'achander',
        'engine_version': _ENGINE_VERSION,
        'source_sha256': _hl.sha256(html_text.encode('utf-8', 'replace')).hexdigest(),
        'reading_level': reading,
        'score': compute_score(findings),
        'score_note': _t(lang, 'score_note'),
        'not_measured': _not_measured(lang),
        'elements_scanned': p.elements,
        'control_coverage': {
            'examined': p.controls_examined,
            'affected': sum(len(v) for v in p.controls_by_kind.values()),
            'pending': len(p.controls_pending),
        },
        'summary': summary,
        'findings': findings,
        'questions': questions,
        'limits': _t(lang, 'limits'),
    }
    if p.mixed_role_count:
        res['role_authoring_review'] = {
            'reason': 'abstract_role_in_fallback_list',
            'count': p.mixed_role_count,
            'samples': [{'path': p.element_path(attrs), 'effective_role': role[:80],
                         'abstract_roles': abstract}
                        for attrs, role, abstract in p.mixed_role_samples],
        }
    if _fc_queries or _fc_blend:
        # advisory: sin puntuación, sin criterio — higiene de autoría bajo
        # forced-colors (la guía HCM de Firefox: consulta booleana y efectos
        # que dependen de mezcla no sobreviven al modo forzado)
        res['forced_colors_advisory'] = {
            'reason': 'forced_colors_checklist',
            'count': len(_fc_queries) + len(_fc_blend),
            'queries_with_value': sorted(_fc_queries)[:5],
            'blend_effects': _fc_blend[:5],
        }
    if invisible_names:
        res['name_review'] = {
            'reason': 'format_characters_only',
            'count': len(invisible_names),
            'paths': p._finding_paths(invisible_names)[:MAX_PATHS],
        }
    if potential_findings:
        res['potential_findings'] = potential_findings
    # Candidate budgets are genuine coverage gaps, unlike sampled examples.
    omitted = {'label_in_name': p.label_in_name_seen - len(p.label_in_name_raw),
               'aria_name_prohibited': p._name_proh_omitted}
    if any(omitted.values()):
        res['coverage_truncated'] = True
        res['omitted_candidates'] = {k: v for k, v in omitted.items() if v}
    if review_context:
        res['review_excerpt'] = ' '.join(p._review_excerpt)
        res['review_context'] = {'language': p.lang or '', 'images': p._review_details}
    if len(p.redundant_fields) > MAX_REDUNDANT_QUESTIONS:
        res['redundant_questions_truncated'] = len(p.redundant_fields) - MAX_REDUNDANT_QUESTIONS
    if headings_cut:
        res['heading_questions_truncated'] = headings_cut
    if questions_cut:
        # tope de preguntas por imagen alcanzado: se dice, nunca se calla
        res['questions_truncated'] = questions_cut
    # rasgos de aplicabilidad (evidencia positiva para a11yscope): cuentan
    # lo que el parser VIO, no lo que dejó de señalar. Va SIEMPRE (vacío es
    # evidencia: el parser corrió y no vio ninguno) — un informe sin bloque
    # es un informe viejo y a11yscope no propone nada sobre él.
    res['features'] = dict(sorted(p.features.items()))
    # --standard en301549: cláusula EN por hallazgo + bloque del estándar
    if standard == 'en301549':
        from . import a11yen301549 as _enstd
        _tgt = target or _enstd.target_for_mode('static')
        res['standard'] = _enstd.standard_block(_tgt, lang)
        for h in findings:
            _cl = _enstd.clause_for(h['criterion'].split(' ')[0], _tgt)
            if _cl:
                h['clause'] = _cl
    elif standard == 'rgaa':
        from . import a11yrgaa as _rg
        res['standard'] = _rg.standard_block(lang)
        for h in findings:
            _rgaa = _rg.rgaa_for_sc(h['criterion'].split(' ')[0])
            if _rgaa:
                h['rgaa'] = _rgaa
    # overlays detectados: dato del informe (diligencia de compra), nunca un
    # hallazgo — no hay criterio WCAG que anclar y el score no se toca
    overlays, _seen = [], set()
    for _src in p._script_srcs:
        _low = _src.lower()
        for _vendor, _pats in _OVERLAY_WIDGETS:
            if _vendor not in _seen and any(_p in _low for _p in _pats):
                _seen.add(_vendor)
                overlays.append({'vendor': _vendor, 'evidence': _src[:180]})
    if overlays:
        res['overlay_widgets'] = overlays
        res['overlay_widgets_note'] = _t(lang, 'overlay_widgets_note')

    # enlace a la declaración de accesibilidad: requisito LEGAL europeo
    # (Directiva 2016/2102 art. 7 y RD 1112/2018) que nuestras auditorías de
    # conformidad deben poder verificar, pero NINGÚN criterio WCAG lo dicta —
    # sale como dato de informe (presente con su href / ausente), jamás
    # hallazgo. Vocabulario es/en/pt/fr/de/nl/sv/fi/da en ambos órdenes.
    _stmt = re.compile(
        r'toegankelijkheidsverklaring|tillg[aä]nglighetsredog[oö]relse|'
        r'saavutettavuusseloste|'
        r'(declaraci[oó]n|statement|erkl[aä]rung|declara[cç][aã]o|verklaring|'
        r'redog[oö]relse|seloste|erkl[eæ]ring)[^a-z0-9]{0,4}'
        r'(?:(?:de|da|do|di|della|du|of|zur|zum)\s+)?[^a-z0-9]{0,4}'
        r'(accesibilidad|accessibility|barrierefreiheit|acessibilidade|'
        r'accesibilidade|toegankelijkheid|tillg[aä]nglighet|saavutettavuus|'
        r'dostupnost)|'
        r'(accesibilidad|accessibility|barrierefreiheit|acessibilidade|'
        r'accesibilidade|toegankelijkheid|tillg[aä]nglighet|saavutettavuus)'
        r'[^a-z0-9]{0,4}(?:(?:de|da|do|di|della|du|of|zur|zum)\s+)?[^a-z0-9]{0,4}'
        r'(declaraci[oó]n|statement|erkl[aä]rung|declara[cç][aã]o|verklaring|'
        r'redog[oö]relse|seloste|erkl[eæ]ring)', re.I)
    _stmt_links = []
    for _tag, _a, _txt, _imgs, _hidden in p.controls_raw:
        if len(_stmt_links) >= 3:
            break
        _href = (_a.get('href') or '').strip()
        _img_alts = ' '.join((p.image_alt(ia) or '') for ia in (_imgs or []))
        _full = ' '.join(x for x in (_txt, _img_alts) if x).strip()
        if _href and not _hidden and _stmt.search(_full or ''):
            _stmt_links.append({'text': _full[:60], 'href': _href[:120]})
    res['accessibility_statement'] = {'found': bool(_stmt_links),
                                      'links': _stmt_links}
    if not _stmt_links:
        res['accessibility_statement_note'] = _t(lang, 'statement_note')
    return res


class _FetchError(ValueError):
    """Error de descarga CON CLAVE de catálogo (es/en): el mensaje visible
    viaja por locales, no hardcodeado — invariante bilingüe del repo."""
    def __init__(self, key, **fmt):
        super().__init__(key)
        self.key, self.fmt = key, fmt

    def message(self, lang):
        return _t(lang, self.key).format(**self.fmt)


# ── redirect policy hook ───────────────────────────────────────────────────
# urlopen follows 3xx (up to 10 hops) to ANY host without asking: every hop
# is a NEW destination nobody validated. DEFAULT: every redirect hop is
# resolved and rejected if it lands on a private network (loopback, RFC1918,
# link-local incl. cloud metadata 169.254.169.254…) — the classic SSRF pivot
# (public URL → internal hop). The URL the USER typed is explicit intent and
# is never blocked; only implicit hops are. Callers can inject their own
# validator (callable(url) -> bool) or pass True to allow everything.
validate_redirect = None   # inyectable: callable(url) -> bool


def _forbid_private():
    """El interruptor de operador A11Y_FORBID_PRIVATE_ORIGIN — UNA sola
    semántica para todo el motor (P2-1, auditoría 24-dic segunda): activo
    con cualquier valor no vacío salvo '0'; vacío, ausente o '0' lo
    desactivan. Antes cada módulo lo leía a su manera (truthy en _fetch,
    == '1' en verify_record_live, nada en a11yvalidate) y la matriz daba
    falsos sentimientos de seguridad."""
    current = os.environ.get('A11Y_FORBID_PRIVATE_ORIGIN')
    return bool(current) and current != '0'


def _redirect_to_private(url):
    """True si la URL resuelve a una IP no pública (fail-closed)."""
    import ipaddress
    import socket
    from urllib.parse import urlsplit
    try:
        host = urlsplit(url).hostname or ''
        infos = socket.getaddrinfo(host, None)
        if not infos:
            return True
    except (OSError, ValueError):
        return True   # no resuelve: cerrar, no seguir
    for _fam, _ty, _pr, _ad, sa in infos:
        try:
            ip = ipaddress.ip_address(sa[0])
        except ValueError:
            return True
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved \
                or ip.is_multicast or ip.is_unspecified:
            return True
        # M-15 (auditoría 24-dic): CGNAT (100.64.0.0/10, RFC 6598) no es
        # private/reserved en Python y pasaba el filtro. Fail-closed: todo
        # lo que no sea GLOBAL se bloquea.
        if not ip.is_global:
            return True
    return False


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Explicit operator policy applies at each HTTP redirect, including
        # same-host redirects. A custom validator may further restrict it.
        strict = _forbid_private()
        if strict and _redirect_to_private(newurl):
            raise _FetchError('err_redirect_blocked', url=newurl[:96])
        _guard = validate_redirect
        if _guard is None and strict:
            _guard = True  # already checked above
        if _guard is None:
            # saltos que MANTIENEN el host que el usuario escribió conservan
            # su intent explícito (dev en localhost: /app→/app/, http→https):
            # solo los saltos a OTRO destino pasan el filtro de red privada
            from urllib.parse import urlsplit as _us
            try:
                _same = (_us(newurl).netloc.lower() == (req.host or '').lower())
            except Exception:  # noqa: BLE001
                _same = False
            def _guard(_u):  # noqa: E731 salió del lambda (ruff)
                return _same or not _redirect_to_private(_u)
        if _guard is not True and not _guard(newurl):
            raise _FetchError('err_redirect_blocked', url=newurl[:96])
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_CheckedRedirect)


def _certifi_context():
    """ssl context over certifi's CA bundle, or None when certifi is not
    installed. Import-guarded: certifi is an optional aid, never a
    dependency (same policy as Pillow)."""
    try:
        import certifi  # noqa: PLC0415 — optional, import on TLS failure only
    except ImportError:
        return None
    ctx = ssl.create_default_context(cafile=certifi.where())
    return ctx


def _certifi_opener(ctx):
    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ctx), _CheckedRedirect)


def _fetch(url, timeout=30, truncate_at=None, accept_ct=(), _meta=None, *, require_complete=False):
    scheme = url.split(':', 1)[0].lower() if ':' in url else ''
    if scheme not in ('http', 'https'):
        # política única para TODAS las rutas de descarga (audit_url la
        # comprobaba; audit_site y el crawl pasaban por aquí sin frontera)
        return {'error': f'scheme not allowed: {scheme or url[:24]!r} (http/https only)'}
    if _forbid_private():
        # OPT-IN de servidor (F11, revisión 2026-12-23): la URL inicial del
        # usuario es intención explícita y por defecto NUNCA se bloquea; quien
        # corre el motor tras prompts no confiables (MCP público) puede cerrar
        # también la ventana del origen con esta variable
        if _redirect_to_private(url):
            raise _FetchError('err_origin_blocked', url=url[:96])
    req = urllib.request.Request(url, headers={
        # M-16: la versión del UA sigue al paquete (decía 3.2 con el motor
        # en 5.82: procedencia fosilizada)
        'User-Agent': f'Mozilla/5.0 (compatible; a11y-toolkit/{_ENGINE_VERSION}; WCAG audit)',
        'Accept': 'text/html,application/xhtml+xml',
        'Accept-Encoding': 'gzip',
    })
    try:
        response = _OPENER.open(req, timeout=timeout)
    except urllib.error.HTTPError as error:
        # 404 y compañía: el estado viaja ESTRUCTURADO, no solo dentro del
        # texto (F11) — el consumidor programático lee http_status
        raise _FetchError('err_http_status', status=error.code) from error
    except urllib.error.URLError as error:
        if not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise
        # Python without a usable trust store (uv-managed or python.org
        # builds on macOS). certifi is an OPTIONAL aid, exactly like Pillow:
        # when it happens to be installed in the same environment, ONE retry
        # with its CA bundle runs; the engine itself never requires it
        # (zero dependencies stand). A second TLS failure keeps the honest
        # error — never a loop.
        ctx = _certifi_context()
        if ctx is None:
            raise _FetchError('err_tls_certificate',
                              detail=str(error.reason)) from error
        try:
            response = _certifi_opener(ctx).open(req, timeout=timeout)
        except urllib.error.URLError:
            raise _FetchError('err_tls_certificate',
                              detail=str(error.reason)) from error
    with response as r:
        # verdad de navegación (4ª pasada): seguir una redirección en
        # silencio hacía puntuar 100 la pantalla de acceso BAJO la URL pedida
        if _meta is not None:
            _meta['final_url'] = r.geturl()
            _meta['status'] = getattr(r, 'status', None)
        ceiling = truncate_at or MAX_HTML
        complete = truncate_at is None or require_complete
        # TOTAL-CLOCK reading: the socket timeout is per-operation and a server
        # dribbling one byte per operation reset it forever. Read in chunks
        # with a global deadline. A full audit requires a complete response.
        import time
        read_deadline = time.monotonic() + max(timeout, 5)
        try:
            r.fp.raw._sock.settimeout(min(timeout, 5))
        except (AttributeError, OSError):
            pass
        data = b''
        while len(data) < ceiling + 1:
            if time.monotonic() >= read_deadline:
                if complete:
                    # Cuerpo COMPLETO que tardó ≠ cuerpo truncado: si los bytes
                    # recibidos cuadran con Content-Length (length llega a 0) o
                    # el flujo terminó bien, se acepta; solo lo incompleto es error
                    length = getattr(r, 'length', None)
                    try:
                        finished = length == 0 if length is not None else r.read(1) == b''
                    except Exception:  # noqa: BLE001 — estancado a medio cuerpo
                        finished = False
                    if not finished:
                        raise _FetchError('err_incomplete_html')
                break
            chunk = r.read(min(65536, ceiling + 1 - len(data)))
            if not chunk:
                break
            data += chunk
        if complete:
            if len(data) > ceiling:
                raise _FetchError('err_too_big', mb=ceiling // 1000000)
            if getattr(r, 'length', 0):
                raise _FetchError('err_incomplete_html')
        if (r.headers.get('Content-Encoding') or '').lower() == 'gzip' or data[:2] == b'\x1f\x8b':
            import gzip
            from io import BytesIO
            try:
                with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
                    data = stream.read(ceiling + 1)
            except EOFError as err:
                raise _FetchError('err_incomplete_html') from err
            if complete and len(data) > ceiling:
                raise _FetchError('err_too_big', mb=ceiling // 1000000)
        if truncate_at is not None:
            data = data[:ceiling]
        ctype = (r.headers.get('Content-Type') or '').lower()
        base = ctype.split(';')[0].strip()
        extra_ok = any(base == p or base.startswith(p + '/') for p in accept_ct)
        if ctype and not extra_ok and 'html' not in ctype and 'xml' not in ctype and base:
            raise _FetchError('err_not_html', ct=base)
        # the HEADER charset wins over body sniffing (HTTP has priority over
        # <meta>): a server declaring iso-8859-1 without a meta tag otherwise
        # produces U+FFFD inside findings
        charset = None
        m_ct = re.search(r'charset=["\']?([\w-]+)', (r.headers.get('Content-Type') or '').lower(), re.I)
        if m_ct:
            charset = m_ct.group(1)
        if not charset:
            m = re.search(rb'charset=["\']?([\w-]+)', data[:2048])
            if m:
                charset = m.group(1).decode('ascii', 'ignore')
        try:
            return data.decode(charset or 'utf-8', 'replace')
        except LookupError:
            return data.decode('utf-8', 'replace')


_T_SCHEME = {
    'es': 'solo se auditan URLs http/https; para HTML local usa --file / el argumento html',
    'en': 'only http/https URLs can be audited; for local HTML use --file / the html argument',
}


def audit_url(url, timeout=30, lang='en', standard=None, target=None):
    if url.split(':')[0].lower() not in ('http', 'https'):
        return {'error': _T_SCHEME.get(lang, _T_SCHEME['es'])}
    _meta = {}
    try:
        html_text = _fetch(url, timeout=timeout, _meta=_meta)
    except _FetchError as e:
        # F11: el estado HTTP viaja estructurado además del texto localizado
        out = {'error': e.message(lang)}
        if e.key == 'err_http_status':
            out['http_status'] = e.fmt.get('status')
        return out
    except ValueError as e:
        return {'error': str(e)}
    except Exception as e:  # noqa: BLE001
        return {'error': _t(lang, 'fetch_error').format(e=e)}
    # verdad de navegación (4ª pasada): el informe lleva la URL FINAL (la
    # página que de verdad se miró), la PEDIDA y el estado HTTP
    final_url = _meta.get('final_url') or url
    res = audit_html(html_text, final_url.split('#')[0], lang=lang, _http_status=_meta.get('status'),
                     standard=standard, target=target)
    if final_url.split('#')[0] != url.split('#')[0]:
        res['requested_url'] = url
        res['redirect_note'] = (
            'la URL pedida redirigió: el informe es de la página FINAL'
            if lang == 'es' else
            'the requested URL redirected: this report is for the FINAL page')
    if _meta.get('status'):
        res['http_status'] = _meta['status']
    return res


_CHALLENGE_TITLE = re.compile(
    r"^(just a moment|attention required|are you a robot|making sure you're not a bot|access denied)"
    r"(?:[.?!… ]*|[ ]*[|–-].*)$", re.I)
_CHALLENGE_TEXT = re.compile(
    r'verifying you are human|checking your browser|enable javascript and cookies', re.I)
_CHALLENGE_COMPONENT = re.compile(
    r'/cdn-cgi/challenge-platform/|errors\.edgesuite\.net', re.I)
_CHALLENGE_ID = re.compile(r'cf-chl-|px-captcha$', re.I)


def _blocked_page(html_text, parser, status, url, lang):
    """Require corroboration. A title, repeated words or an HTTP code alone are insufficient."""
    component = parser._challenge_component
    challenge = parser._challenge_text
    if not (component or challenge):
        return None
    title = parser._titles_in_order[0] if parser._titles_in_order else ''
    heading = _CHALLENGE_TITLE.fullmatch(' '.join(title.split()))
    denied = status in (403, 406, 429, 503)
    if not ((heading and (component or challenge)) or
            (component and (denied or challenge)) or (denied and challenge)):
        return None
    import hashlib
    markers = [m.group(0).lower() for m in (component, challenge) if m]
    if heading:
        markers.append(heading.group(1).lower())
    markers.sort()
    note = _t(lang, 'waf_blocked_note')
    return {'mode': 'static', 'url': url, 'engine': 'achander', 'engine_version': _ENGINE_VERSION,
            'source_sha256': hashlib.sha256(html_text.encode('utf-8', 'replace')).hexdigest(),
            'measurement_status': 'unmeasured', 'error_code': 'waf_blocked', 'error': note,
            'waf_blocked': {'markers': markers, 'http_status': status}, 'waf_blocked_note': note}


_LOC = re.compile(r'<loc>\s*([^<\s]+)\s*</loc>', re.I)
_SITEMAP_MAX = 200


def _discovered_url(value, source, invalid, *, relative):
    """Parse one candidate without dropping other links, or its trailing slash."""
    from urllib.parse import urljoin
    try:
        url = (urljoin(source, value) if relative else value).split('#', 1)[0]
        parts = urlsplit(url)
        if parts.scheme in ('http', 'https'):
            if not parts.hostname:
                raise ValueError('missing host')
            _ = parts.port  # force validation before queueing
        return url, parts
    except ValueError:
        if invalid is not None:
            invalid[source] = invalid.get(source, 0) + 1
        return None, None


def _urls_sitemap(url, timeout=30, invalid=None):
    """Same-domain page URLs from /sitemap.xml (and nested sitemap indexes,
    one level). Zero dependencies, bounded."""
    from urllib.parse import urlsplit, urljoin
    host = urlsplit(url).netloc
    seen, pages = set(), []
    queue = [urljoin(url, '/sitemap.xml')]
    while queue and len(pages) < _SITEMAP_MAX:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        try:
            data = _fetch(sm, timeout=timeout, truncate_at=2_000_000)
        except Exception:  # noqa: BLE001
            continue
        if not data.lstrip().startswith('<'):
            continue
        for loc in _LOC.findall(data)[:_SITEMAP_MAX]:
            clean, parts = _discovered_url(loc, sm, invalid, relative=False)
            if not parts or parts.scheme not in ('http', 'https') or parts.netloc != host:
                continue
            if clean.endswith('.xml'):                     # nested sitemap
                if len(queue) < 8:
                    queue.append(clean)
                continue
            if _DO_NOT_TRACK.search(parts.path):
                continue
            if clean not in pages:
                pages.append(clean)
    return pages


_HREF = re.compile(r'<a\s[^>]*?href=["\']([^"\']+)["\']', re.I)
_DO_NOT_TRACK = re.compile(r'\.(pdf|jpg|jpeg|png|gif|webp|svg|zip|mp3|mp4|docx?|xlsx?|pptx?|xml|json|rss)(\?|$)', re.I)


def _internal_links(html_text, base_url, origin, invalid=None):
    host = urlsplit(origin).netloc
    out = []
    for href in _HREF.findall(html_text):
        if href.startswith(('#', 'mailto:', 'tel:', 'javascript:')):
            continue
        absolute, parts = _discovered_url(href.strip(), base_url, invalid, relative=True)
        if not parts or parts.scheme not in ('http', 'https') or parts.netloc != host:
            continue
        if _DO_NOT_TRACK.search(parts.path):
            continue
        out.append(absolute)
    return out


def _nav_mechanisms(parsers):
    """Páginas agrupadas por mecanismo de navegación repetido (unión de
    conjuntos): dos páginas con <nav> son del MISMO mecanismo cuando sus
    nav_hrefs solapan al menos la mitad del menor de los dos conjuntos, y la
    relación es transitiva (A~B y B~C → un grupo). En un sitio multilingüe el
    menú en español y el menú en inglés son DOS mecanismos («/servicios» ≠
    «/en/services») aunque compartan el cambio de idioma. Devuelve los grupos
    de dos páginas o más; las páginas sin <nav> no entran."""
    pages = [p for p in parsers if getattr(p, 'nav_hrefs', None)]
    unique = [set(p.nav_hrefs) for p in pages]
    parent = list(range(len(pages)))

    def _root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]     # path halving
            i = parent[i]
        return i

    for i in range(len(pages)):
        for j in range(i + 1, len(pages)):
            # 2·|A∩B| ≥ min(|A|,|B|)  ⇔  solape ≥ 50 % del menor, en enteros
            if 2 * len(unique[i] & unique[j]) >= min(len(unique[i]), len(unique[j])):
                parent[_root(i)] = _root(j)
    groups = {}
    for i, page in enumerate(pages):
        groups.setdefault(_root(i), []).append(page)
    return [g for g in groups.values() if len(g) >= 2]


def evaluate_site(parsers, lang='en'):
    """Site-level criteria over the crawled parsers: 3.2.3/3.2.4 consistency,
    2.4.5 multiple ways. Pure function so tests need no network."""
    out = []

    def _reordered(pages, attr):
        """Pares de páginas cuyos enlaces COMPARTIDOS (attr, en orden) van en
        otro orden relativo; con menos de dos compartidos no hay orden que
        juzgar. Un enlace insertado sin mover a los demás no cuenta."""
        pairs = 0
        seqs = [list(getattr(p, attr)) for p in pages]
        for i in range(len(seqs)):
            for j in range(i + 1, len(seqs)):
                shared = set(seqs[i]) & set(seqs[j])
                if len(shared) < 2:
                    continue
                if [h for h in seqs[i] if h in shared] != [h for h in seqs[j] if h in shared]:
                    pairs += 1
        return pairs

    # 3.2.3 y 3.2.6 se juzgan DENTRO de cada mecanismo de navegación (con
    # menos de tres páginas en la muestra no se emiten)
    groups = _nav_mechanisms(parsers)
    if len(parsers) >= 3:
        # 3.2.3 evalúa el ORDEN RELATIVO de la navegación repetida (4ª
        # pasada): comparar conjuntos dejaba pasar dos enlaces intercambiados
        # y disparaba ante un enlace contextual INSERTADO sin mover a los
        # demás. Se juzga la secuencia de los enlaces COMPARTIDOS por par
        seqs = [list(p.nav_hrefs) for p in parsers if p.nav_hrefs]
        if len(seqs) >= 3:
            # ... y SOLO entre páginas del mismo mecanismo: cruzar el menú en
            # español con el menú en inglés acusaba el cambio de idioma, que
            # va en otra posición en cada uno
            reordered_pairs = 0
            compared = 0
            for group in groups:
                compared += len(group)
                reordered_pairs += _reordered(group, 'nav_hrefs')
            if reordered_pairs:
                out.append(_with_fix_prompt(lang, {'severity': 'medium', 'criterion': _crit(lang, '3.2.3'),
                            'signal': 'nav_inconsistent',
                            'issue': _t(lang, 'nav_inconsistent').format(
                                example=_t(lang, 'nav_inconsistent_example_nota').format(
                                    pairs=reordered_pairs, pages=compared)),
                            'remediation': _t(lang, 'nav_inconsistent_rem')}))
    # 3.2.6 Consistent Help (A, new in 2.2): el ORDEN relativo de los enlaces
    # de ayuda repetidos, dentro de cada mecanismo. Comparar CONJUNTOS acusaba
    # un enlace de ayuda insertado sin mover los demás y dejaba pasar dos
    # intercambiados — al revés de la letra del criterio («the same order
    # relative to other page content»)
    help_pairs = 0
    help_pages = 0
    for group in groups:
        with_help = [p for p in group if p.help_hrefs]
        help_pages += len(with_help)
        help_pairs += _reordered(with_help, 'help_hrefs')
    if len(parsers) >= 3 and help_pairs:
        out.append(_with_fix_prompt(lang, {'severity': 'medium', 'criterion': _crit(lang, '3.2.6'),
                    'signal': 'help_inconsistent',
                    'issue': _t(lang, 'help_inconsistent').format(
                        example=_t(lang, 'help_inconsistent_example_nota').format(
                            pairs=help_pairs, pages=help_pages)),
                    'remediation': _t(lang, 'help_inconsistent_rem')}))
    # 2.4.5 exige múltiples formas de encontrar PÁGINAS: con una muestra de
    # una sola página no hay proceso multi-página que reclamarlo (FP en
    # sitios de una página — la excepción del propio criterio)
    # 2.4.5 (4ª pasada): un índice/TOC o enlaces relacionados SON vías; sin
    # buscador NI sitemap en una muestra pequeña, la evidencia es PARCIAL —
    # la reseña baja a low y lo declara
    _has_way = any(p.has_search or p.has_sitemap for p in parsers)
    _has_index_way = any(getattr(p, 'has_index', False) for p in parsers)
    if len(parsers) >= 2 and not _has_way and not _has_index_way:
        entry = {'criterion': _crit(lang, '2.4.5'),
                 'signal': 'no_multiple_ways',
                 'issue': _t(lang, 'no_multiple_ways'),
                 'remediation': _t(lang, 'no_multiple_ways_rem')}
        entry['severity'] = 'medium' if len(parsers) >= 4 else 'low'
        entry['issue'] = entry['issue'] + ' ' + _t(lang, 'no_multiple_ways_partial_nota')
        out.append(entry)
    return out


def audit_site(url, max_pages=5, timeout=30, lang='en', from_sitemap=True,
               budget=None):
    """Audita la URL y hasta max_pages-1 páginas más del mismo dominio
    (descubrimiento por enlaces). Igual de cero-dependencias que el resto."""
    max_pages = max(1, min(20, int(max_pages)))
    import time
    deadline = (time.monotonic() + budget) if budget else None
    # (7ª pasada) la PRIMERA página también contra su URL FINAL: /deep2 que
    # redirige a /deep reportaba bajo /deep2 y sus enlaces relativos se
    # resolvían contra la ruta PEDIDA — el camino equivocado
    _m0 = {}
    try:
        html_text = _fetch(url, timeout=timeout, _meta=_m0)
    except _FetchError as e:
        return {'error': e.message(lang)}
    except ValueError as e:
        return {'error': str(e)}
    except Exception as e:  # noqa: BLE001
        return {'error': _t(lang, 'fetch_error').format(e=e)}
    # la barra final se CONSERVA: es la que dice que /docs/ es un directorio
    # y hace que href="intro" resuelva a /docs/intro (quitarla antes de
    # resolver visitaba rutas equivocadas — revisión externa 11-dic).
    entry_final = (_m0.get('final_url') or url).split('#')[0]
    # el parser jamás tira el crawl entero: una página hostil → informe de
    # error de ESA página y se sigue con la cola
    def _parse_page(html_txt, page_url):
        pg = _Auditor()
        try:
            pg.feed(html_txt)
            pg.close()
        except Exception as e:  # noqa: BLE001
            return pg, {'url': page_url, 'error': _t(lang, 'err_unparseable').format(e=str(e)[:120])}
        return pg, None
    p0, p0_err = _parse_page(html_text, entry_final)
    if p0_err:
        return p0_err
    initial = audit_html(html_text, entry_final, lang=lang, _http_status=_m0.get('status'))
    if initial.get('error'):
        return dict(initial, url=entry_final)
    reports = [initial]
    parsers = [p0]
    page_errors = []
    budget_exhausted = False
    attempted = {page_identity(url)}
    measured = {page_identity(entry_final)}
    invalid = {}
    # discovery: sitemap first (WCAG-EM's enumeration), links as fallback
    urls_sm = _urls_sitemap(url, timeout=timeout, invalid=invalid) if from_sitemap else []
    queue = urls_sm.copy() or _internal_links(html_text, entry_final, url, invalid)
    # Las URLs FALLIDAS no gastan el presupuesto de páginas (con cupo de 5
    # solo se medían tres y se despreciaba una buena): el cupo lo consumen las
    # medidas. Para que un sitemap de enlaces muertos no corretee sin fin, los
    # fallos tienen su propio techo — y el informe lo dice
    failed_cap = 2 * max_pages
    failed_pages_capped = False
    while queue and len(reports) < max_pages:
        if deadline is not None and time.monotonic() >= deadline:
            budget_exhausted = True
            break
        if len(page_errors) >= failed_cap:
            failed_pages_capped = True
            break
        next = queue.pop(0)
        key = page_identity(next)
        if key in attempted or key in measured:
            continue
        attempted.add(key)
        _m = {}
        try:
            html_pg = _fetch(next, timeout=timeout, _meta=_m)
        except _FetchError as err:
            page_errors.append({'url': next, 'error': err.message(lang)})
            continue
        except Exception as err:  # noqa: BLE001
            page_errors.append({'url': next, 'error': _t(lang, 'fetch_error').format(e=err)})
            continue
        # enlaces y reporte contra la URL FINAL (4ª pasada: tras una
        # redirección, resolver contra la PEDIDA visitaba rutas equivocadas)
        next_final = (_m.get('final_url') or next).split('#')[0]
        final_key = page_identity(next_final)
        if final_key in measured:
            continue        # la redirección aterrizó en una ya auditada
        pg, pg_err = _parse_page(html_pg, next_final)
        if pg_err is not None:
            page_errors.append(pg_err)
            continue
        report = audit_html(html_pg, next_final, lang=lang, _http_status=_m.get('status'))
        if report.get('error'):
            page_errors.append(dict(report, url=next_final))
            continue
        reports.append(report)
        parsers.append(pg)
        measured.add(final_key)
        if len(reports) < max_pages and not urls_sm:
            for new in _internal_links(html_pg, next_final, url, invalid):
                key = page_identity(new)
                if key not in attempted and key not in measured:
                    queue.append(new)
    # Discovery errors do not consume the fetch failure allowance.
    page_errors.extend({'url': source, 'error': _t(lang, 'err_invalid_links', n=n).format(n=n)}
                       for source, n in invalid.items())
    site_findings = evaluate_site(parsers, lang=lang)
    for h in site_findings:
        for inf in reports[:1]:
            inf.setdefault('findings', []).append(h)
            inf['score'] = compute_score(inf['findings'])
            # el summary también: un score recalculado con summary viejo miente
            inf['summary'] = {s: sum(1 for f2 in inf['findings'] if f2['severity'] == s)
                              for s in ('high', 'medium', 'low')}
    scores = [pg['score'] for pg in reports if 'score' in pg]
    findings_by_signal = {}
    for pg in reports:
        for h in pg.get('findings', []):
            findings_by_signal[h['signal']] = findings_by_signal.get(h['signal'], 0) + 1
    return {
        'url': url,
        'mode': 'site',
        'budget_exhausted': budget_exhausted,
        'page_errors': page_errors,
        'failed_pages_capped': failed_pages_capped,
        'not_measured': _not_measured(lang),
        'discovery': 'sitemap' if urls_sm else 'links',
        'pages': len(reports),
        'mean_score': round(sum(scores) / len(scores)) if scores else None,
        'worst_score': min(scores) if scores else None,
        'recurring_signals': sorted(findings_by_signal, key=findings_by_signal.get, reverse=True)[:8],
        'reports': reports,
        'limits': _t(lang, 'limits'),
    }


# extensiones que no son HTML auditable pero sí "web tocado" — se listan, no se audita
_WEB_TOUCHED = {'.css', '.js', '.jsx', '.ts', '.tsx', '.vue', '.svelte', '.astro',
                '.php', '.erb', '.twig', '.liquid', '.hbs', '.ejs', '.md', '.svg'}
_AUDITABLE = {'.html', '.htm'}

# A-02/M-18: un fragmento NO es un documento. Plantillas y componentes
# auditados con --file corren en modo fragmento: señales de elemento sí,
# señales de documento (idioma, título, bypass, encabezados, meta refresh)
# fuera, nota y summary recalculados sobre lo que queda. a11ygate importa
# AMBAS constantes: una sola fuente de verdad para la doctrina.
FRAGMENT_EXTENSIONS = ('.jsx', '.tsx', '.vue', '.svelte', '.astro', '.ejs',
                       '.hbs', '.mustache', '.erb', '.twig', '.liquid',
                       '.jinja', '.jinja2', '.php')
FRAGMENT_DOC_SIGNALS = frozenset((
    'lang_missing', 'lang_invalid', 'lang_region_invalid', 'title_missing',
    'no_bypass', 'no_headings', 'no_h1', 'multi_h1', 'h1_not_first',
    'meta_refresh'))


def _audit_file(path, url, **options):
    """Keep the text digest compatible and identify the original bytes separately."""
    import hashlib
    with open(path, 'rb') as stream:
        raw = stream.read(4 * MAX_HTML + 1)
    try:
        text = raw.decode('utf-8')
        lossy = False
    except UnicodeDecodeError:
        text = raw.decode('utf-8', 'replace')
        lossy = True
    report = audit_html(text[:MAX_HTML + 1], url, **options)
    if 'error' not in report:
        report['source_bytes_sha256'] = hashlib.sha256(raw).hexdigest()
        report['source_encoding'] = 'utf-8'
        report['decoding_loss'] = lossy
        if lossy:
            report['incomplete'] = True
    return report


def audit_changed(base='HEAD', lang='en', cwd='.'):
    """Audit ONLY what changed since `base` — the CI gate.

    HEAD (default) covers staged+unstaged work; a ref like origin/main covers
    a branch (three-dot diff). HTML files are audited; other web-touched files
    are listed as not auditable (the honest boundary: without the build there
    is no HTML to audit). Deleted files are skipped.
    """
    import subprocess
    spec = ['git', 'diff', '--name-only', '-z', '--diff-filter=d',
            base if base == 'HEAD' else f'{base}...HEAD']
    try:
        out = subprocess.run(spec, cwd=cwd, capture_output=True, timeout=30)
    except FileNotFoundError:
        return {'error': 'git not available'}
    if out.returncode != 0:
        detail = os.fsdecode(out.stderr).strip()[:200]
        return {'error': f'git diff failed: {detail}'}
    # los NUEVOS sin trackear no salen en git diff — entran también:
    # una página recién creada no puede escaparse del gate local
    untracked = subprocess.run(['git', 'ls-files', '-z', '--others', '--exclude-standard'],
                               cwd=cwd, capture_output=True, timeout=30)
    if untracked.returncode != 0:
        detail = os.fsdecode(untracked.stderr).strip()[:200]
        return {'error': f'git ls-files failed: {detail}'}
    changed = [os.fsdecode(path) for path in dict.fromkeys((out.stdout + untracked.stdout).split(b'\0'))
               if path]
    auditables, web_touched = [], []
    for f in changed:
        ext = os.path.splitext(f)[1].lower()
        if ext in _AUDITABLE:
            auditables.append(f)
        elif ext in _WEB_TOUCHED:
            web_touched.append(f)

    reports = []
    for f in auditables:
        filepath = os.path.join(cwd, f)
        if not os.path.exists(filepath):
            continue  # renombrado/eliminado entre el diff y ahora
        report = _audit_file(filepath, f, lang=lang)
        if report.get('error'):
            return report
        reports.append(report)

    findings = [h for r in reports for h in r.get('findings', [])]
    scores = [r['score'] for r in reports if r.get('score') is not None]
    blocking = sum(1 for h in findings if h['severity'] in ('high', 'medium'))
    return {
        'mode': 'changed', 'base': base, 'lang': lang,
        'files': {'changed': len(changed), 'audited': len(reports),
                  'web_touched_not_auditable': sorted(web_touched)},
        'reports': reports,
        'score': round(sum(scores) / len(scores)) if scores else None,
        'worst_score': min(scores) if scores else None,
        'summary': {sev: sum(1 for h in findings if h['severity'] == sev)
                    for sev in ('high', 'medium', 'low')},
        'blocking': blocking,
        'note': ('exit code 2 = high/medium findings in changed files (CI gate; '
                 'untracked new files included); web-touched non-HTML files are '
                 'listed, not audited — audit the built/deployed output for those.'
                 if lang == 'en' else
                 'código de salida 2 = hallazgos high/medium en lo tocado (gate CI; '
                 'los nuevos sin trackear también entran); los ficheros web no-HTML '
                 'se listan sin auditar — audita la salida compilada/desplegada '
                 'para esos.'),
    }


def _apply_standard(res, standard, target, lang):
    """ Enriquecimiento post-hoc EN 301 549 / RGAA (site crawl, --changed):
    añade bloque standard y cláusula/issue RGAA por hallazgo. standard=None →
    res intacto. Antes solo EN: con --standard rgaa y --pages>1 (o --changed)
    el estándar se descartaba EN SILENCIO."""
    if not isinstance(res, dict) or 'error' in res:
        return res
    if standard == 'en301549':
        from . import a11yen301549 as _enstd
        _tgt = target or _enstd.target_for_mode(res.get('mode', 'static'))
        res['standard'] = _enstd.standard_block(_tgt, lang)
        for _pg in res.get('reports', [res]):
            for h in _pg.get('findings', []):
                _cl = _enstd.clause_for(h.get('criterion'), _tgt)
                if _cl:
                    h['clause'] = _cl
    elif standard == 'rgaa':
        from . import a11yrgaa as _rg
        res['standard'] = _rg.standard_block(lang)
        for _pg in res.get('reports', [res]):
            for h in _pg.get('findings', []):
                _rgaa = _rg.rgaa_for_sc((h.get('criterion') or '').split(' ')[0])
                if _rgaa:
                    h['rgaa'] = _rgaa
    return res


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--url')
    g.add_argument('--file')
    ap.add_argument('--strict-encoding', action='store_true',
                    help='exit 1 for lossy UTF-8 input in --file or --changed')
    g.add_argument('--changed', action='store_true',
                   help='audit ONLY files changed since --base (default HEAD) — CI gate')
    ap.add_argument('--base', default='HEAD',
                    help='git ref for --changed (default HEAD; e.g. origin/main)')
    ap.add_argument('--lang', default='en', choices=['en', 'es', 'pt-BR'])
    ap.add_argument('--pages', type=int, default=1,
                    help='crawl ligero mismo dominio (1 = solo la página)')
    ap.add_argument('--no-sitemap', action='store_true',
                    help='descubre por enlaces, sin leer el sitemap')
    ap.add_argument('--standard', choices=['en301549', 'rgaa'], default=None,
                    help='añade a cada hallazgo su cláusula EN 301 549 V4.1.1 '
                         '(9.x web por defecto)')
    ap.add_argument('--target', choices=['web', 'documents', 'software'],
                    default=None, help='target EN: web=9.x, documents=10.x, '
                    'software=11.x (default: según el modo)')
    a = ap.parse_args(argv)
    if a.strict_encoding and a.url:
        ap.error('--strict-encoding requires --file or --changed')
    if a.changed:
        res = audit_changed(base=a.base, lang=a.lang)
        if 'error' in res:
            print(json.dumps(res))
            return 1
        res = _apply_standard(res, a.standard, a.target, a.lang)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        if a.strict_encoding and any(r.get('decoding_loss') for r in res.get('reports', [])):
            return 1
        return 2 if res.get('blocking') else 0
    if a.url:
        try:
            res = (audit_site(a.url, max_pages=a.pages, lang=a.lang,
                              from_sitemap=not a.no_sitemap)
                   if a.pages > 1 else audit_url(a.url, lang=a.lang,
                                                 standard=a.standard,
                                                 target=a.target))
        except Exception as e:  # noqa: BLE001
            print(json.dumps({'error': _t(a.lang, 'fetch_error').format(e=e)}))
            return 1
    else:
        try:
            res = _audit_file(a.file, a.file, lang=a.lang,
                              standard=a.standard, target=a.target)
        except OSError as e:
            print(json.dumps({'error': f'could not read {a.file}: {e}'}))
            return 1
        # M-18: plantillas y componentes por --file corren en modo FRAGMENTO
        # (la doctrina A-02 del gate de escritura). El informe lo DECLARA
        # (mode: 'fragment') y la nota/summary se recalculan sobre lo que
        # queda — nunca un score stale del documento fantasma.
        if 'error' not in res \
                and os.path.splitext(a.file)[1].lower() in FRAGMENT_EXTENSIONS:
            kept = [h for h in (res.get('findings') or [])
                    if h.get('signal') not in FRAGMENT_DOC_SIGNALS]
            res['findings'] = kept
            res['score'] = compute_score(kept)
            res['summary'] = {s: sum(1 for h in kept if h['severity'] == s)
                             for s in ('high', 'medium', 'low')}
            res['mode'] = 'fragment'
    # site/changed no pasan por audit_html: enriquecer post-hoc para que
    # --standard nunca se descarte en silencio en NINGUNA ruta del CLI
    res = _apply_standard(res, a.standard, a.target, a.lang)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    # fallo de ejecución (error en el informe) ≠ hallazgo de accesibilidad:
    # la revisión externa cazó audit --url devolviendo 1 pero --file (y los
    # mains de a11ydom) devolviendo 0 CON error — un verde falso para cualquier
    # script que encauce por el código de salida
    if a.strict_encoding and res.get('decoding_loss'):
        return 1
    return 1 if isinstance(res, dict) and res.get('error') else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
