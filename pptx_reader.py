"""Read a PowerPoint (.pptx) file straight from its XML and write Markdown.

to_markdown(path, flags) writes each slide in turn: a slide marker, the title as a
heading, then every shape from top to bottom and left to right (members of a group in
their own order), and the speaker notes. Text keeps its line breaks, bulleted and
numbered paragraphs become list items at their outline level, links keep their
addresses, tables keep merged cells as blank positions, charts are written as tables
of their stored data, pictures as picture lines with their alternative text, and
equations as LaTeX. Comments, SmartArt text, hidden slides and other extras are read
separately by office.powerpoint_extras.

Deck(path) gives the slides, shapes, positions, notes and relationships, for the extra
checks and the structured page records in office.py.
"""
import posixpath
import re
import zipfile
from xml.etree import ElementTree
from flagcodes import coded

import docx_reader
import folder_trees

A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
C = '{http://schemas.openxmlformats.org/drawingml/2006/chart}'
CX = '{http://schemas.microsoft.com/office/drawing/2014/chartex}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
MC = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'
A14 = '{http://schemas.microsoft.com/office/drawing/2010/main}'
PKG = '{http://schemas.openxmlformats.org/package/2006/relationships}'
P14 = '{http://schemas.microsoft.com/office/powerpoint/2010/main}'

TABLE = 'http://schemas.openxmlformats.org/drawingml/2006/table'
CHART = 'http://schemas.openxmlformats.org/drawingml/2006/chart'
CHARTEX = 'http://schemas.microsoft.com/office/drawing/2014/chartex'
OLE = 'http://schemas.openxmlformats.org/presentationml/2006/ole'
DIAGRAM = 'http://schemas.openxmlformats.org/drawingml/2006/diagram'
SHAPES = {P + 'sp': 'sp', P + 'grpSp': 'grpSp', P + 'graphicFrame': 'graphicFrame',
          P + 'cxnSp': 'cxnSp', P + 'pic': 'pic', P + 'contentPart': 'contentPart'}
BULLETS = (A + 'buNone', A + 'buChar', A + 'buAutoNum', A + 'buBlip')
# A layout placeholder takes its place and look from the master placeholder of this type.
MASTER_TYPE = {'body': 'body', 'chart': 'body', 'clipArt': 'body', 'ctrTitle': 'title', 'dgm': 'body',
               'dt': 'dt', 'ftr': 'ftr', 'media': 'body', 'obj': 'body', 'pic': 'body', 'sldNum': 'sldNum',
               'subTitle': 'body', 'tbl': 'body', 'title': 'title', 'hdr': 'hdr'}
NUMBER_KIND = {'alphaLc': 'lowerLetter', 'alphaUc': 'upperLetter', 'romanLc': 'lowerRoman', 'romanUc': 'upperRoman'}


# ----- Package parts

class Rel:
    def __init__(self, rid, kind, target, external):
        self.id, self.type, self.target, self.external = rid, kind, target, external

    def __repr__(self):
        return f'Rel({self.id}, {self.type.rsplit("/", 1)[-1]}, {self.target})'


class Package:
    """Parts of the zip file, read once each; a missing or broken part reads as None."""

    def __init__(self, z):
        self.z = z
        self.names = {name.lower(): name for name in z.namelist()}  # part names ignore case
        self._xml, self._rels = {}, {}

    def data(self, name):
        stored = self.names.get(name.lower())
        return None if stored is None else self.z.read(stored)

    def xml(self, name):
        if name not in self._xml:
            try:
                data = self.data(name)
                self._xml[name] = None if data is None else ElementTree.fromstring(data)
            except ElementTree.ParseError:
                self._xml[name] = None
        return self._xml[name]

    def rels(self, part):
        if part not in self._rels:
            folder, base = posixpath.split(part)
            root = self.xml(posixpath.join(folder, '_rels', base + '.rels'))
            found = {}
            for rel in (root if root is not None else []):
                target, external = rel.get('Target', ''), rel.get('TargetMode') == 'External'
                if not external:
                    target = posixpath.normpath(target.lstrip('/') if target.startswith('/')
                                                else posixpath.join(folder, target))
                found[rel.get('Id')] = Rel(rel.get('Id'), rel.get('Type', ''), target, external)
            self._rels[part] = found
        return self._rels[part]

    def related(self, part, kind):
        """Part name of the first relationship of this kind (the end of its type), or None."""
        return next((r.target for r in self.rels(part).values()
                     if not r.external and r.type.endswith('/' + kind)), None)


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ----- Shapes

class Shape:
    """One shape: a text shape, group, table, chart, picture, line, ink or other frame."""

    def __init__(self, element, owner):
        self.element, self.owner = element, owner
        self.tag = SHAPES[element.tag]
        props = next((c for c in element if c.tag.startswith(P + 'nv')), None)
        names = props.find(P + 'cNvPr') if props is not None else None
        self.id = _int(names.get('id')) if names is not None else None
        self.name = names.get('name', '') if names is not None else ''
        self.descr = names.get('descr', '') if names is not None else ''
        ph = props.find(f'{P}nvPr/{P}ph') if props is not None else None
        self.placeholder = None if ph is None else (ph.get('type', 'obj'), _int(ph.get('idx', '0')) or 0)
        self.children = shapes_in(element, owner) if self.tag == 'grpSp' else []
        self.uri = ''
        if self.tag == 'graphicFrame':
            data = element.find(f'{A}graphic/{A}graphicData')
            self.uri = data.get('uri', '') if data is not None else ''
        self.kind = self._kind(props)

    def _kind(self, props):
        tag = self.tag
        if tag == 'grpSp':
            return 'group'
        if tag == 'sp':
            spPr = self.element.find(P + 'spPr')
            box = props.find(P + 'cNvSpPr') if props is not None else None
            if self.placeholder:
                return 'placeholder'
            if spPr is not None and spPr.find(A + 'custGeom') is not None:
                return 'freeform'
            textbox = box is not None and box.get('txBox') in ('1', 'true')
            if spPr is not None and spPr.find(A + 'prstGeom') is not None and not textbox:
                return 'autoshape'
            return 'textbox' if textbox else 'other'
        if tag == 'graphicFrame':
            return {TABLE: 'table', CHART: 'chart', CHARTEX: 'chart', OLE: 'object', DIAGRAM: 'diagram'}.get(self.uri, 'frame')
        if tag == 'pic':
            media = props.find(P + 'nvPr') if props is not None else None
            if media is not None and any(c.tag in (A + 'videoFile', A + 'audioFile', A + 'quickTimeFile', A + 'wavAudioFile')
                                         for c in media):
                return 'media'
            if media is not None and any(e.tag.endswith('}media') for e in media.iter()):
                return 'media'
            return 'picture'
        return 'connector' if tag == 'cxnSp' else 'ink'

    @property
    def rels(self):
        return self.owner.rels

    @property
    def paragraphs(self):
        body = self.element.find(P + 'txBody')
        return body.findall(A + 'p') if body is not None else []

    @property
    def has_text(self):
        return self.tag == 'sp'

    @property
    def text(self):
        """Plain text, paragraphs on their own lines and line breaks as '\\x0b', like PowerPoint's clipboard."""
        return '\n'.join(plain(p) for p in self.paragraphs)

    @property
    def table(self):
        found = self.element.find(f'{A}graphic/{A}graphicData/{A}tbl')
        return found

    def xfrm(self):
        """Own (x, y, width, height) in EMU; a value not stored is None."""
        place = {'sp': P + 'spPr', 'pic': P + 'spPr', 'cxnSp': P + 'spPr', 'grpSp': P + 'grpSpPr',
                 'graphicFrame': None, 'contentPart': None}[self.tag]
        if self.tag == 'graphicFrame':
            xfrm = self.element.find(P + 'xfrm')
        elif self.tag == 'contentPart':
            xfrm = next((e for e in self.element.iter() if e.tag.endswith('}xfrm')), None)
        else:
            xfrm = self.element.find(f'{place}/{A}xfrm')
        off = xfrm.find(A + 'off') if xfrm is not None else None
        ext = xfrm.find(A + 'ext') if xfrm is not None else None
        return (_int(off.get('x')) if off is not None else None, _int(off.get('y')) if off is not None else None,
                _int(ext.get('cx')) if ext is not None else None, _int(ext.get('cy')) if ext is not None else None)

    def group_xfrm(self):
        """(off, ext, child off, child ext) pairs of a group, or None when one is missing."""
        xfrm = self.element.find(f'{P}grpSpPr/{A}xfrm')
        if xfrm is None:
            return None
        parts = [xfrm.find(A + tag) for tag in ('off', 'ext', 'chOff', 'chExt')]
        if any(part is None for part in parts):
            return None
        off, ext, child, extent = parts
        values = (_int(off.get('x')), _int(off.get('y')), _int(ext.get('cx')), _int(ext.get('cy')),
                  _int(child.get('x')), _int(child.get('y')), _int(extent.get('cx')), _int(extent.get('cy')))
        return None if None in values else values

    def position(self):
        """(x, y, width, height); a placeholder takes what it does not store from its layout and master."""
        own = list(self.xfrm())
        if self.placeholder and self.tag in ('sp', 'pic') and None in own and hasattr(self.owner, 'base'):
            for base in self.owner.base(self):
                found = base.xfrm()
                own = [mine if mine is not None else theirs for mine, theirs in zip(own, found)]
                if None not in own:
                    break
        return tuple(own)


def _readable(element):
    tag = SHAPES.get(element.tag)
    if tag in ('sp', 'grpSp', 'pic', 'cxnSp'):
        return True
    if tag == 'graphicFrame':
        data = element.find(f'{A}graphic/{A}graphicData')
        return data is not None and data.get('uri') in (TABLE, CHART, CHARTEX, OLE, DIAGRAM)
    return False


def shapes_in(container, owner):
    """Shapes in a shape tree or group, in stored order.

    Content kept for both new and old readers (mc:AlternateContent) is read once: the
    newer copy when code can read it, such as an equation or a newer chart, otherwise
    the older copy, such as the picture standing in for a 3D model or ink.
    """
    out = []
    for child in container:
        if child.tag in SHAPES:
            out.append(Shape(child, owner))
        elif child.tag == MC + 'AlternateContent':
            choices = child.findall(MC + 'Choice')
            fallback = child.find(MC + 'Fallback')
            branch = next((c for c in choices if any(_readable(e) for e in c)), None)
            if branch is None:
                branch = fallback if fallback is not None else (choices[0] if choices else [])
            out += shapes_in(branch, owner)
    return out


def walk(shapes):
    """Every shape, a group before its members."""
    for shape in shapes:
        yield shape
        yield from walk(shape.children)


# ----- Text

class Equation(str):
    '''LaTeX, which Markdown escaping must leave alone.'''


def _math(element, display):
    code = docx_reader.latex(element).strip()
    return Equation(f'$${code}$$' if display and code else f'${code}$' if code else '')


def plain(paragraph):
    """A paragraph's text as stored: runs, fields and equation characters, '\\x0b' for a line break."""
    out = []
    for child in paragraph:
        if child.tag in (A + 'r', A + 'fld'):
            out.append(child.findtext(A + 't') or '')
        elif child.tag == A + 'br':
            out.append('\x0b')
        elif child.tag == A14 + 'm' or child.tag == MC + 'AlternateContent':
            out.append(''.join(t.text or '' for t in child.iter(M + 't')))
    return ''.join(out)


def _segments(paragraph, rels):
    """(text, link address) pieces of a paragraph; a line break is '\\n', an equation LaTeX."""
    out = []

    def script(run, text):
        """The run's text, in <sub> or <sup> tags when it is set below or above the line."""
        props = run.find(A + 'rPr')
        baseline = '0' if props is None else props.get('baseline', '0')
        if baseline.rstrip('%') in ('0', '') or not text.strip():
            return text
        tag = 'sub' if baseline.startswith('-') else 'sup'
        return f'<{tag}>{text}</{tag}>'

    def link(run):
        click = run.find(f'{A}rPr/{A}hlinkClick')
        rel = rels.get(click.get(R + 'id')) if click is not None else None
        return rel.target if rel is not None and rel.external and rel.target else None

    def visit(elements):
        for child in elements:
            if child.tag in (A + 'r', A + 'fld'):
                out.append((script(child, child.findtext(A + 't') or ''), link(child)))
            elif child.tag == A + 'br':
                out.append(('\n', None))
            elif child.tag == A14 + 'm':
                for equation in child:
                    if equation.tag == M + 'oMathPara':
                        out.append((Equation(' '.join(_math(e, True) for e in equation.iter(M + 'oMath'))), None))
                    elif equation.tag == M + 'oMath':
                        out.append((_math(equation, False), None))
            elif child.tag == MC + 'AlternateContent':
                visit(child.findall(MC + 'Choice')[:1])
            elif child.tag == MC + 'Choice':
                visit(child)
    visit(paragraph)
    return out


def rich(paragraph, rels, escape=lambda s: s):
    """A paragraph as Markdown text: links as [text](address)."""
    out, pieces = [], _segments(paragraph, rels)
    index = 0
    while index < len(pieces):
        address = pieces[index][1]
        text = ''
        while index < len(pieces) and pieces[index][1] == address:
            piece = pieces[index][0]
            if isinstance(piece, Equation):  # only a table cell (which escapes) needs its bars changed
                text += docx_reader.math_bars(piece) if escape('|') != '|' else piece
            else:
                text += escape(piece)
            index += 1
        out.append(f'[{text}]({docx_reader.link_address(address).replace("|", "%7C")})' if address and text.strip() else text)
    return ''.join(out)


def _label(scheme, number):
    found = re.fullmatch(r'(arabic|alphaLc|alphaUc|romanLc|romanUc)(Period|ParenR|ParenBoth|Plain|Minus)', scheme or '')
    base, end = found.groups() if found else ('arabic', 'Period')
    text = docx_reader.number_text(number, NUMBER_KIND.get(base, 'decimal'))
    return {'ParenR': f'{text})', 'ParenBoth': f'({text})', 'Plain': text, 'Minus': f'- {text} -'}.get(end, f'{text}.')


# ----- Charts

def _number(value):
    """A stored chart value as Python wrote it before (12.0, 0.25); text that is not a number is kept."""
    try:
        return str(float(value))
    except (TypeError, ValueError):
        return value or ''


def _points(element, number=False):
    """{index: text} of the points under a data reference or literal, the first level only."""
    if element is None:
        return {}, 0
    level = element.find(f'.//{C}lvl')
    holder = level if level is not None else element
    points = {}
    for pt in holder.iter(C + 'pt'):
        index = _int(pt.get('idx'))
        if index is not None:
            text = pt.findtext(C + 'v')
            points[index] = _number(text) if number else (text or '')
    count = element.find(f'.//{C}ptCount')
    total = _int(count.get('val')) if count is not None else None
    return points, max(total or 0, max(points, default=-1) + 1)


def _category_labels(cat):
    """Category labels; for several levels each label is written outer / inner."""
    if cat is None:
        return {}, 0
    levels = cat.findall(f'.//{C}lvl')
    leaf, count = _points(cat)
    if len(levels) < 2:
        return leaf, count
    labels = {}
    for index in range(count):
        parts = []
        for level in reversed(levels[1:]):
            starts = sorted((_int(pt.get('idx')), pt.findtext(C + 'v') or '') for pt in level.iter(C + 'pt')
                            if _int(pt.get('idx')) is not None)
            parts.append(next((text for start, text in reversed(starts) if start <= index), ''))
        parts.append(leaf.get(index, ''))
        labels[index] = ' / '.join(part for part in parts if part)
    return labels, count


def _rich_text(element):
    if element is None:
        return None
    rich_body = element.find(f'.//{C}rich')
    if rich_body is not None:
        return '\n'.join(plain(p) for p in rich_body.iter(A + 'p'))
    value = element.find(f'.//{C}strCache/{C}pt/{C}v')
    if value is None:
        value = element.find(f'.//{C}v')
    return value.text or '' if value is not None else None


def _row(cells):
    return '| ' + ' | '.join(str(c).replace('|', '\\|') for c in cells) + ' |'


def _grid(rows):
    return '\n'.join([_row(rows[0]), '|' + '|'.join(['---'] * len(rows[0])) + '|'] + [_row(r) for r in rows[1:]])


def chart_markdown(package, part):
    """A chart as '### Chart: title' and a table of the values stored with it."""
    root = package.xml(part) if part else None
    if root is None:
        return '\n\n[unsupported chart]\n\n'
    if root.tag.startswith(CX):
        return _chartex_markdown(root)
    chart = root.find(C + 'chart')
    area = chart.find(C + 'plotArea') if chart is not None else None
    plots = [e for e in (area if area is not None else []) if e.tag.startswith(C) and e.tag.endswith('Chart')]
    if not plots:
        return '\n\n[unsupported chart]\n\n'
    order = lambda s: _int(s.find(C + 'order').get('val')) if s.find(C + 'order') is not None else 0
    def series_of(group):
        return [s for plot in group for s in sorted(plot.findall(C + 'ser'), key=lambda s: order(s) or 0)]

    def name_of(ser):
        return _rich_text(ser.find(C + 'tx')) or ''

    series = series_of(plots)
    title_element = chart.find(C + 'title')
    title = _rich_text(title_element.find(C + 'tx')) if title_element is not None else None
    if title_element is not None and title is None and len(series) == 1:
        title = name_of(series[0])  # a chart of one series shows its name as the title
    md = '\n\n### Chart' + (f': {title}' if title is not None else '') + '\n\n'

    # A combined chart can mix category plots with X/Y plots; each kind has its own table.
    xy = [p for p in plots if p.tag in (C + 'scatterChart', C + 'bubbleChart')]
    by_category = [p for p in plots if p not in xy]
    tables = []
    if by_category:
        group = series_of(by_category)
        cat = group[0].find(C + 'cat') if group else None
        labels, count = _category_labels(cat)
        values = [_points(s.find(C + 'val'), True) for s in group]
        count = max([count] + [n for _, n in values])
        rows = [['Category'] + [name_of(s) for s in group]]
        for index in range(count):
            label = labels.get(index, '' if cat is not None else str(index + 1))
            rows.append([label] + [points.get(index, '') for points, _ in values])
        tables.append(_grid(rows))
    if xy:
        bubble = any(p.tag == C + 'bubbleChart' for p in xy)
        rows = [['Series', 'X', 'Y'] + (['Size'] if bubble else [])]
        for ser in series_of(xy):
            xs, count_x = _points(ser.find(C + 'xVal'))
            ys, count_y = _points(ser.find(C + 'yVal'), True)
            sizes, _ = _points(ser.find(C + 'bubbleSize'), True)
            for index in range(max(count_x, count_y)):
                x = xs.get(index, str(index + 1) if ser.find(C + 'xVal') is None else '')
                rows.append([name_of(ser), _number(x) if x else x, ys.get(index, '')]
                            + ([sizes.get(index, '')] if bubble else []))
        tables.append(_grid(rows))
    md += '\n\n'.join(tables)
    axes = [_rich_text(axis.find(f'{C}title/{C}tx')) for axis in (area if area is not None else [])
            if axis.tag in (C + 'catAx', C + 'valAx', C + 'dateAx', C + 'serAx') and axis.find(C + 'title') is not None]
    axes = [a for a in axes if a]
    if axes:
        md += '\n\nAxis titles: ' + '; '.join(axes)
    return md + '\n'


def _chartex_markdown(root):
    """Newer chart types (waterfall, treemap, sunburst, histogram, box and whisker, funnel)."""
    title = root.find(f'{CX}chart/{CX}title')
    title_text = None
    if title is not None:
        value = title.find(f'.//{CX}txData/{CX}v')
        title_text = value.text or '' if value is not None else '\n'.join(plain(p) for p in title.iter(A + 'p')) or None
    data = {d.get('id'): d for d in root.iter(CX + 'data')}
    groups = {}
    for ser in root.iter(CX + 'series'):
        name = ser.findtext(f'{CX}tx/{CX}txData/{CX}v') or ''
        ref = ser.find(CX + 'dataId')
        if ref is not None and ref.get('val') in data:
            groups.setdefault(ref.get('val'), []).append(name)
    if not groups:
        return '\n\n[unsupported chart]\n\n'
    md = '\n\n### Chart' + (f': {title_text}' if title_text is not None else '') + '\n\n'
    tables = []
    for key, names in groups.items():
        source = data[key]
        cat = next((d for d in source if d.tag == CX + 'strDim'), None)
        levels = cat.findall(CX + 'lvl') if cat is not None else []
        value_dims = [d for d in source if d.tag == CX + 'numDim']

        def points(level):
            return {_int(pt.get('idx')): pt.text or '' for pt in level.iter(CX + 'pt') if _int(pt.get('idx')) is not None}

        level_points = [points(level) for level in levels]
        values = [points(dim.find(CX + 'lvl')) if dim.find(CX + 'lvl') is not None else {} for dim in value_dims]
        count = max([max(p, default=-1) + 1 for p in level_points + values] + [0])
        header = ['Category'] + [names[0] if len(value_dims) == 1 else f"{names[0]} ({dim.get('type', 'val')})"
                                 for dim in value_dims]
        rows = [header]
        for index in range(count):
            label = ' / '.join(p.get(index, '') for p in reversed(level_points) if p.get(index, ''))
            rows.append([label] + [_number(v.get(index)) if v.get(index) is not None else '' for v in values])
        tables.append(_grid(rows))
    return md + '\n\n'.join(tables) + '\n'


# ----- Slides

class Notes:
    def __init__(self, package, part):
        self.part, self.root = part, package.xml(part)
        self.rels = package.rels(part)
        tree = self.root.find(f'{P}cSld/{P}spTree') if self.root is not None else None
        self.shapes = shapes_in(tree, self) if tree is not None else []

    @property
    def body(self):
        """The notes text placeholder, or None."""
        return next((s for s in self.shapes if s.placeholder and s.placeholder[0] == 'body'), None)


class Slide:
    def __init__(self, deck, number, part):
        package = deck.package
        self.deck, self.number, self.part = deck, number, part
        self.root = package.xml(part)
        self.rels = package.rels(part)
        self.hidden = self.root.get('show') in ('0', 'false')
        self.layout = package.related(part, 'slideLayout')
        self.master = package.related(self.layout, 'slideMaster') if self.layout else None
        tree = self.root.find(f'{P}cSld/{P}spTree')
        self.shapes = shapes_in(tree, self) if tree is not None else []
        notes = package.related(part, 'notesSlide')
        self.notes = Notes(package, notes) if notes and package.xml(notes) is not None else None

    def _placeholders(self, part):
        root = self.deck.package.xml(part) if part else None
        tree = root.find(f'{P}cSld/{P}spTree') if root is not None else None
        return [s for s in (shapes_in(tree, self) if tree is not None else []) if s.placeholder]

    def base(self, shape):
        """The layout placeholder a slide placeholder comes from, then that one's master placeholder."""
        cache = self.deck.cache
        if self.layout not in cache:
            cache[self.layout] = self._placeholders(self.layout)
        if self.master not in cache:
            cache[self.master] = self._placeholders(self.master)
        found = []
        kind, idx = shape.placeholder
        layout = next((s for s in cache[self.layout] if s.placeholder[1] == idx), None)
        if layout is not None:
            found.append(layout)
            kind = layout.placeholder[0]
        base_kind = MASTER_TYPE.get(kind, 'body')
        master = next((s for s in cache[self.master] if s.placeholder[0] == base_kind), None)
        if master is not None:
            found.append(master)
        return found

    @property
    def title(self):
        """The title placeholder on the slide itself (a group's members are not searched)."""
        return next((s for s in self.shapes if s.placeholder and s.placeholder[0] in ('title', 'ctrTitle')),
                    next((s for s in self.shapes if s.placeholder and s.placeholder[1] == 0), None))

    def walk(self):
        return walk(self.shapes)

    @property
    def notes_text(self):
        body = self.notes.body if self.notes else None
        return body.text if body is not None else ''

    def level_styles(self, shape, level):
        """Paragraph styles for an outline level that apply to this shape, nearest first."""
        tag = f'{A}lvl{level + 1}pPr'
        out = [shape.element.find(f'{P}txBody/{A}lstStyle/{tag}')]
        if shape.placeholder:
            kind = shape.placeholder[0]
            for base in self.base(shape):
                out.append(base.element.find(f'{P}txBody/{A}lstStyle/{tag}'))
                kind = base.placeholder[0] if base is not None else kind
            master = self.deck.package.xml(self.master) if self.master else None
            style = ('titleStyle' if kind in ('title', 'ctrTitle') else
                     'otherStyle' if kind in ('dt', 'ftr', 'sldNum', 'hdr') else 'bodyStyle')
            if master is not None:
                out.append(master.find(f'{P}txStyles/{P}{style}/{tag}'))
        elif self.deck.default_style is not None:
            out.append(self.deck.default_style.find(tag))
        return [o for o in out if o is not None]

    def bullet(self, shape, paragraph):
        """('char',) or ('number', scheme, start) for a paragraph shown with a bullet or number, else None."""
        props = paragraph.find(A + 'pPr')
        level = min(max(_int(props.get('lvl')) or 0, 0), 8) if props is not None else 0
        for style in ([props] if props is not None else []) + self.level_styles(shape, level):
            mark = next((c for c in style if c.tag in BULLETS), None)
            if mark is None:
                continue
            if mark.tag == A + 'buNone':
                return level, None
            if mark.tag == A + 'buAutoNum':
                return level, ('number', mark.get('type', 'arabicPeriod'), _int(mark.get('startAt')) or 1)
            return level, ('char',)
        return level, None

    def text_markdown(self, shape):
        """A text shape as Markdown lines; bulleted and numbered paragraphs are list items."""
        lines, open_levels, counters = [], [], {}  # outline levels of the list items now open
        for paragraph in shape.paragraphs:
            text = rich(paragraph, shape.rels)
            level, mark = self.bullet(shape, paragraph) if text.strip() else (0, None)
            if mark is None:
                if text.strip():
                    open_levels = []
                    counters = {k: v for k, v in counters.items() if k < level}
                lines.append(text)
                continue
            for deeper in [k for k in counters if k > level]:
                del counters[deeper]
            if mark[0] == 'number':
                kind, number = counters.get(level, (None, 0))
                number = number + 1 if kind == mark[1] else mark[2]
                counters[level] = (mark[1], number)
                label = _label(mark[1], number)
            else:
                counters.pop(level, None)
                label = '-'
            while open_levels and open_levels[-1] > level:
                open_levels.pop()
            if not open_levels or open_levels[-1] < level:
                open_levels.append(level)
            depth = len(open_levels) - 1
            indent = ' ' * 4 * depth
            lines.append(indent + label + ' ' + text.replace('\n', '\n' + indent + ' ' * (len(label) + 1)))
        return '\n'.join(lines)


class Deck:
    """The slides of a .pptx file, in show order."""

    def __init__(self, path):
        self.zip = zipfile.ZipFile(path)
        self.package = package = Package(self.zip)
        self.cache = {}
        top = package.xml('_rels/.rels')
        main = next((rel.get('Target', '').lstrip('/') for rel in (top if top is not None else [])
                     if rel.get('Type', '').endswith('/officeDocument')), 'ppt/presentation.xml')
        presentation = package.xml(main)
        if presentation is None:
            raise ValueError('This PowerPoint file has no presentation part.')
        if presentation.tag != P + 'presentation':  # Strict Open XML uses other names; reading it would lose everything
            raise ValueError('This PowerPoint file uses a form this reader does not read (such as Strict Open XML).')
        self.default_style = presentation.find(P + 'defaultTextStyle')
        size = presentation.find(P + 'sldSz')
        extent = (_int(size.get('cx')), _int(size.get('cy'))) if size is not None else (None, None)
        self.size = extent if all(extent) else None  # slide width and height in EMU
        rels = package.rels(main)
        sections = {item.get('id'): section.get('name', '') for section in presentation.iter(P14 + 'section')
                    for item in section.iter(P14 + 'sldId')}
        self.slides, self.missing = [], []
        for item in presentation.iter(P + 'sldId'):
            rel = rels.get(item.get(R + 'id'))
            if rel is None or rel.external or package.xml(rel.target) is None:
                self.missing.append(item.get(R + 'id'))
                continue
            self.slides.append(Slide(self, len(self.slides) + 1, rel.target))
            self.slides[-1].section = sections.get(item.get('id'), '')

    def read(self, part):
        return self.package.data(part)

    def close(self):
        self.zip.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


# ----- Markdown

def _cell_text(cell, rels):
    """A table cell as one line: paragraphs joined by <br>, Markdown characters escaped."""
    escape = lambda s: s.replace('_', '\\_').replace('*', '\\*').replace('|', '\\|')
    body = cell.find(A + 'txBody')
    parts = [' '.join(rich(p, rels, escape).split()) for p in (body.findall(A + 'p') if body is not None else [])]
    while parts and not parts[-1]:
        parts.pop()
    while parts and not parts[0]:
        parts.pop(0)
    return '<br>'.join(parts)


def table_rows(shape):
    """A table's cells as plain text, row by row, as PowerPoint's clipboard gives them."""
    table = shape.table
    return [[('\n'.join(plain(p) for p in cell.iter(A + 'p'))) for cell in row.findall(A + 'tc')]
            for row in (table.findall(A + 'tr') if table is not None else [])]


def table_markdown(shape):
    """A table as a Markdown pipe table, the first row as its header; merged cells are reported."""
    table = shape.table
    rows, merged = [], False
    for row in table.findall(A + 'tr'):
        cells = []
        for cell in row.findall(A + 'tc'):
            merged |= (any((_int(cell.get(a)) or 1) > 1 for a in ('gridSpan', 'rowSpan'))
                       or any(cell.get(a) in ('1', 'true') for a in ('hMerge', 'vMerge')))
            cells.append(_cell_text(cell, shape.rels))
        rows.append(cells)
    width = max((len(r) for r in rows), default=0)
    if not width:
        return '', merged
    rows = [r + [''] * (width - len(r)) for r in rows]
    lines = ['| ' + ' | '.join(rows[0]) + ' |', '| ' + ' | '.join(['---'] * width) + ' |']
    return '\n'.join(lines + ['| ' + ' | '.join(r) + ' |' for r in rows[1:]]), merged


def picture_markdown(shape):
    alt = re.sub(r'\s+', ' ', re.sub(r'[\r\n\[\]]', ' ', shape.descr.strip() or shape.name)).strip()
    return f"\n![{alt}]({re.sub(r'[^0-9A-Za-z_]', '', shape.name) or 'picture'}.jpg)\n"


def _order(shapes, slide=None):
    """Top to bottom, then left to right; a shape with no stored place comes first."""
    def key(shape):
        x, y = (shape.position() if slide is not None else shape.xfrm())[:2]
        return (float('-inf') if y is None else y, float('-inf') if x is None else x)
    return sorted(shapes, key=key)


MONOSPACED = re.compile(r'consol|courier|mono(?!type)|menlo|monaco|source code|fira code|cascadia|inconsolata|\bhack\b', re.I)


# brackets, semicolons and colons as code places them: "the results (see below):" is prose
CODE_SIGNS = re.compile(r'[{}=]|\w[(\[]|[;{(\[]\s*$|<[/\w!]|^\s*[$>#] |^\s*[\[(].*[\])]\s*$'
                        r'|^(?:def|class|for|if|elif|else|while|try|except|with|switch|case)\b.*:\s*$')


def preformatted(shape):
    """A text box of code or a folder tree as a fenced block, its lines and spaces as typed; '' for other text.

    Unfenced, its indentation is lost when the Markdown is shown, and boxes set side by side run together.
    """
    paragraphs = shape.paragraphs
    texts = [plain(p).replace('\x0b', '\n').replace('\xa0', ' ') for p in paragraphs]
    lines = '\n'.join(texts).split('\n')
    levels = [min(max(_int(p.find(A + 'pPr').get('lvl')) or 0, 0), 8) if p.find(A + 'pPr') is not None else 0
              for p in paragraphs]
    set_in = '\n'.join('    ' * level + line for level, text in zip(levels, texts) for line in text.split('\n')).split('\n')
    if any(levels) and not folder_trees.is_tree(lines) and folder_trees.is_tree(set_in):
        lines = set_in  # a tree set out by list level rather than by typed spaces
    while lines and not lines[-1].strip():
        lines.pop()
    while lines and not lines[0].strip():
        lines.pop(0)
    if len(lines) < 2 or any(e.tag in (A + 'hlinkClick', A + 'fld') or e.tag.endswith('}oMath')
                             for p in paragraphs for e in p.iter()):
        return ''
    if not folder_trees.is_tree(lines):
        faces = []
        for p in paragraphs:
            default = p.find(f'{A}pPr/{A}defRPr/{A}latin')
            for run in p.findall(A + 'r'):
                if (run.findtext(A + 't') or '').strip():
                    face = run.find(f'{A}rPr/{A}latin')
                    face = face if face is not None else default
                    faces.append(face.get('typeface', '') if face is not None else '')
        # set in a code font throughout, and written like code: an indented line or a sign that prose seldom has
        if not faces or not all(map(MONOSPACED.search, faces)) or not any(
                line.startswith((' ', '\t')) and line.strip() or CODE_SIGNS.search(line) for line in lines):
            return ''
    return '\n'.join(['```', *(line.rstrip() for line in lines), '```'])


def slide_markdown(deck, slide, flags):
    title = slide.title
    out = []

    def visit(shape):
        if shape.kind in ('picture', 'media'):
            out.append(picture_markdown(shape))
        elif shape.kind == 'table' and shape.table is not None:
            text, merged = table_markdown(shape)
            out.append(text.strip() + '\n')
            if merged:
                flags.append({'where': f'Slide {slide.number}',
                              'reason': coded('table', 'merged table cells: covered positions are blank; check the table layout'),
                              'view': f'rendered page {slide.number}'})
        elif shape.kind == 'chart':
            ref = next((e for e in shape.element.iter() if e.get(R + 'id') and e.tag in (C + 'chart', CX + 'chart')), None)
            rel = shape.rels.get(ref.get(R + 'id')) if ref is not None else None
            out.append(chart_markdown(deck.package, rel.target if rel is not None and not rel.external else None))
        elif shape.tag == 'sp':
            code = preformatted(shape) if shape is not title else ''
            text = code or slide.text_markdown(shape)
            if code:
                out.append('\n' + code + '\n\n')
            elif shape is title:
                if text.strip():
                    out.append('# ' + text.lstrip() + '\n')
            else:
                out.append(text + '\n')
        for child in _order(shape.children):
            visit(child)

    for shape in _order(slide.shapes, slide):
        visit(shape)
    text = f'<!-- Slide number: {slide.number} -->\n' + ''.join(out)
    text = text.strip()
    if slide.notes and slide.notes.body is not None:
        body = slide.notes.body
        notes = '\n'.join(rich(p, body.rels) for p in body.paragraphs)
        if notes.strip():
            text = (text + '\n\n### Speaker notes:\n' + notes).strip()
    return text


def to_markdown(path, flags):
    """The whole deck as Markdown, one '<!-- Slide number: N -->' section per slide."""
    with Deck(path) as deck:
        if deck.missing:
            flags.append({'where': 'File', 'reason': coded('other', f'{len(deck.missing)} slide(s) listed in the file could not be '
                                                     'found or read'), 'view': 'rendered'})
        text = '\n\n'.join(slide_markdown(deck, slide, flags) for slide in deck.slides)
    # Trailing spaces go and runs of blank lines become one, as in the earlier converter.
    text = '\n'.join(line.rstrip() for line in re.split(r'\r?\n', text))
    return re.sub(r'\n{3,}', '\n\n', text)
