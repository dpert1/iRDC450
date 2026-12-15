"""
Build NE450_RDC_Both.svg (card artwork plus clickable prc- hotspots) from the RDC LaTeX source.

    python3 tools/build_card.py "path/to/NE450 Reference Data Card.tex"

Needs pdflatex, pdftocairo and pdftoppm (poppler), and Python with numpy, pillow and pdfplumber.
Optional: svgo (npm i -g svgo) to minify the result; ids are kept.

What it does:
  1. Compiles the .tex as written (nothing in it is changed).
  2. Finds each numbered equation on the rendered pages and draws an invisible box over it.
     Equations listed in SPLIT get one box per formula (prc-N-1, prc-N-2, ...), split at the
     \\quad / \\qquad / \\;\\; spacing between formulas; all others get one box (prc-N).
  3. Stacks page 1 and page 2 (without its repeated header) into one SVG.
It prints the hotspot ids; equations.json needs one entry per id (see README).
"""
import json, os, re, shutil, subprocess, sys, tempfile
import numpy as np
import pdfplumber
from PIL import Image

Image.MAX_IMAGE_PIXELS = None

# Which formulas on a line get their own hotspot. Unlisted equations get one hotspot for the whole line.
# A list of groups of formula indices; "each" means every formula gets its own.
SPLIT = {2: 'each', 5: 'each', 7: 'each', 8: 'each', 12: 'each', 14: 'each', 17: 'each', 19: 'each',
         22: 'each', 28: 'each', 29: 'each', 37: 'each', 40: 'each', 41: 'each', 43: 'each', 45: 'each',
         46: 'each', 26: [[0], [1, 2]], 27: [[0], [1, 2]]}   # 26/27: the trailing [ft] stays with the 2nd formula

SEP = r'(\\qquad|\\quad(?![a-zA-Z])|\\;\\;)'
DPI = 600
S = DPI / 72
GAP_PT = 7.0                       # blank space between formulas (\quad = 10 pt); gaps inside a formula are smaller
X0, WIDTH = 14, 584                # horizontal crop of the letter page, in points
TOP = {1: 34, 2: 64}               # page 1 keeps its title; page 2 starts below the repeated header rule
PAD = 1.5                          # hotspot padding around the ink, in points
COLUMNS = [(18, 303.5), (308.5, 594)]
NUM_RIGHT = [301.02, 594]          # right edge of the equation numbers in each column


def groups(n, nparts):
    g = SPLIT.get(n)
    if g == 'each':
        return [[i] for i in range(nparts)]
    return g or [list(range(nparts))]


def runs(mask):
    out, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def segments(cols, gap):
    """Runs of ink columns, merging across blank gaps narrower than gap pixels."""
    segs = []
    for a, b in runs(cols):
        if segs and a - segs[-1][1] <= gap:
            segs[-1] = (segs[-1][0], b)
        else:
            segs.append((a, b))
    return segs


def locate(pdf_path, img_paths, eq_bodies):
    hot = []
    with pdfplumber.open(pdf_path) as pdf:
        for pi, page in enumerate(pdf.pages):
            img = np.array(Image.open(img_paths[pi])) < 128
            for c in page.chars:      # blank section/subsection headings
                if 'CMBX12' in c['fontname']:
                    img[int((c['top'] - 1) * S):int((c['bottom'] + 1) * S), int((c['x0'] - 1) * S):int((c['x1'] + 1) * S)] = False
            img[:, int(304 * S):int(308 * S)] = False   # column rule
            img[:int(70 * S), :] = False                # page header
            nums = []
            for xb in NUM_RIGHT:
                line = {}
                for c in sorted((c for c in page.chars if 'CMR10' in c['fontname'] and xb - 30 < c['x0'] < xb + 1),
                                key=lambda c: (round(c['top'], 1), c['x0'])):
                    line.setdefault(round(c['top'], 1), []).append(c)
                for cl in line.values():
                    m = re.search(r'\((\d+)\)$', ''.join(c['text'] for c in cl))
                    if m and abs(cl[-1]['x1'] - xb) < 1.5:
                        g = cl[-len(m.group(0)):]
                        nums.append({'n': int(m.group(1)), 'x0': g[0]['x0'], 'x1': g[-1]['x1'],
                                     'top': min(c['top'] for c in g), 'bottom': max(c['bottom'] for c in g)})
            for w in nums:           # blank the equation numbers themselves
                img[int((w['top'] - 1) * S):int((w['bottom'] + 1) * S), int((w['x0'] - 1) * S):int((w['x1'] + 1) * S)] = False
            for ci, (xa, xb) in enumerate(COLUMNS):
                axes = {w['n']: (w['top'] + w['bottom']) / 2 for w in nums if xa < w['x0'] < xb}
                if not axes:
                    continue
                sub = img[:, int(xa * S):int(xb * S)]
                rows = {n: [] for n in axes}
                for r0, r1 in runs(sub.any(axis=1)):          # give each band of ink to the nearest equation number
                    c = (r0 + r1) / 2 / S
                    n = min(axes, key=lambda k: abs(axes[k] - c))
                    if abs(axes[n] - c) < 16:
                        rows[n].append((r0, r1))
                for n, rr in sorted(rows.items()):
                    y0, y1 = min(r[0] for r in rr), max(r[1] for r in rr)
                    band = sub[y0:y1]
                    segs = segments(band.any(axis=0), GAP_PT * S)
                    nparts = len(re.split(SEP, eq_bodies[n - 1])[0::2])
                    gs = groups(n, nparts)
                    if len(gs) > 1 and len(segs) != nparts:
                        sys.exit('Equation %d: found %d formulas on the card but %d in the source; check SPLIT' % (n, len(segs), nparts))
                    for gi, g in enumerate(gs):
                        ss = segs if len(gs) == 1 else [segs[i] for i in g]
                        xs0, xs1 = min(s[0] for s in ss), max(s[1] for s in ss)
                        yy = np.where(band[:, xs0:xs1].any(axis=1))[0]
                        hot.append({'id': 'prc-%d' % n if len(gs) == 1 else 'prc-%d-%d' % (n, gi + 1),
                                    'page': pi + 1, 'column': 'left' if ci == 0 else 'right',
                                    'x0': xa + xs0 / S, 'x1': xa + xs1 / S, 'y0': (y0 + yy[0]) / S, 'y1': (y0 + yy[-1] + 1) / S})
    return hot


def page_svg(path, prefix):
    s = open(path).read()
    s = s[s.index('>', s.index('<svg')) + 1:s.rindex('</svg>')]
    s = re.sub(r'id="([^"]+)"', lambda m: 'id="%s%s"' % (prefix, m.group(1)), s)
    s = re.sub(r'(xlink:href|href)="#([^"]+)"', lambda m: '%s="#%s%s"' % (m.group(1), prefix, m.group(2)), s)
    return re.sub(r'url\(#([^)]+)\)', lambda m: 'url(#%s%s)' % (prefix, m.group(1)), s)


def main(tex, out='NE450_RDC_Both.svg'):
    tmp = tempfile.mkdtemp()
    shutil.copy(tex, os.path.join(tmp, 'rdc.tex'))
    run = lambda *a: subprocess.run(a, cwd=tmp, check=True, stdout=subprocess.DEVNULL)
    run('pdflatex', '-interaction=nonstopmode', 'rdc.tex')
    run('pdftoppm', '-r', str(DPI), '-gray', 'rdc.pdf', 'hi')
    bodies = [m.group(1) for m in re.finditer(r'\\begin\{equation\}(.*?)\\end\{equation\}', open(tex).read(), re.S)]
    pages = sorted(f for f in os.listdir(tmp) if f.startswith('hi-'))
    hot = locate(os.path.join(tmp, 'rdc.pdf'), [os.path.join(tmp, f) for f in pages], bodies)

    # bottom of the ink on each page
    bottom = {}
    for i, f in enumerate(pages, 1):
        rows = np.where((np.array(Image.open(os.path.join(tmp, f))) < 128).any(axis=1))[0]
        bottom[i] = rows[-1] / S + 4
    parts, offs, oy = [], {}, 0
    for i in (1, 2):
        run('pdftocairo', '-svg', '-f', str(i), '-l', str(i), 'rdc.pdf', 'p%d.svg' % i)
        h = bottom[i] - TOP[i]
        parts.append('<svg id="%s" x="0" y="%.2f" width="%d" height="%.2f" viewBox="%d %.2f %d %.2f" overflow="hidden">%s</svg>'
                     % ('Front' if i == 1 else 'Back', oy, WIDTH, h, X0, TOP[i], WIDTH, h, page_svg(os.path.join(tmp, 'p%d.svg' % i), 'p%d-' % i)))
        offs[i] = oy
        oy += h
    rects = ''.join('<rect id="%s" x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="%.2f"/>' % (
        o['id'], o['x0'] - X0 - PAD, o['y0'] - TOP[o['page']] + offs[o['page']] - PAD,
        o['x1'] - o['x0'] + 2 * PAD, o['y1'] - o['y0'] + 2 * PAD, min((o['y1'] - o['y0'] + 2 * PAD) / 2, 4)) for o in hot)
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="768" height="%.2f" viewBox="0 0 %d %.2f">'
           '<rect width="%d" height="%.2f" fill="#fff"/>%s<g id="hotspots" fill="none" stroke="none">%s</g></svg>'
           % (768 * oy / WIDTH, WIDTH, oy, WIDTH, oy, ''.join(parts), rects))
    open(out, 'w').write(svg)
    if shutil.which('svgo'):
        cfg = os.path.join(tmp, 'svgo.config.mjs')
        open(cfg, 'w').write("export default { multipass: true, floatPrecision: 2, plugins: [{ name: 'preset-default', params: "
                             "{ overrides: { cleanupIds: false, removeHiddenElems: false, collapseGroups: false } } }] };")
        subprocess.run(['svgo', '--config', cfg, out, '-o', out], check=True, stdout=subprocess.DEVNULL)
    print('%d hotspots written to %s:' % (len(hot), out))
    print(' '.join('%s(%s)' % (o['id'], o['column']) for o in hot))
    shutil.rmtree(tmp)


if __name__ == '__main__':
    main(*sys.argv[1:])
