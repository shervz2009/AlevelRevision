#!/usr/bin/env python3
"""Builds lib/dark.css, the dark mode for Study, from the style sheet in index.html.

Run it again after changing the CSS in index.html:   python3 tools/build-dark-css.py

How it works: every rule in index.html that sets a colour gets a copy under html[data-dark], with that colour moved to
its dark-mode equivalent (light surfaces become dark ones, dark text becomes light, saturated accent colours stay
recognisable, shadows stay shadows). Pages, diagrams and the writing pad stay white like paper. The hand-written
fixes at the end (MANUAL) are added after the generated rules. No packages needed, just Python 3.
"""
import re, os, sys, colorsys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'index.html')
OUT = os.path.join(ROOT, 'lib', 'dark.css')

NAMED = {'white': (255, 255, 255), 'black': (0, 0, 0), '#fff': (255, 255, 255)}
# variables that must keep their colour: an accent and the text drawn on it are a pair
KEEP_VARS = {'--acc', '--acc-mid', '--acc-ink', '--grad', '--g1', '--g2', '--pc'}
SHADOW_PROPS = ('box-shadow', 'text-shadow', '--shadow', '--lift', '--pop', '--ring')
# things that are paper: question pages, photos, diagrams and the writing pad stay white
PAPER = ('canvas.pad', '.qcrop', '.diag', 'figure.graph', '.mfig', '.pages img', '.thumbs img', '.thumbs figure', 'canvas.wet', '.lkp', '.sw .dots', '.pc', '.pw i', '.cdot')

COLOUR_PROP = re.compile(r'^(--|color$|background|border|outline|box-shadow|text-shadow|fill$|stroke$|caret-color|text-decoration|accent-color|column-rule|filter$|-webkit-text-fill-color)')
SKIP_PROP = re.compile(r'radius|width$|style$|collapse|spacing|background-(size|position|repeat|attachment|clip|origin|blend)|image-(slice|width|outset|repeat|source)')
DARK_ORDER = True
COLOR_RE = re.compile(r'#[0-9a-fA-F]{8}\b|#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{4}\b|#[0-9a-fA-F]{3}\b|rgba?\([^)]*\)|hsla?\([^)]*\)|\b(?:white|black)\b')


def parse_color(t):
    t = t.strip().lower()
    if t in NAMED:
        r, g, b = NAMED[t]; return r, g, b, 1.0
    if t.startswith('#'):
        h = t[1:]
        if len(h) in (3, 4):
            h = ''.join(c * 2 for c in h)
        a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a
    m = re.match(r'(rgba?|hsla?)\(([^)]*)\)', t)
    if not m:
        return None
    parts = [p for p in re.split(r'[\s,/]+', m.group(2).strip()) if p]
    if len(parts) < 3:
        return None
    def num(p, scale):
        return float(p[:-1]) * scale / 100 if p.endswith('%') else float(p)
    try:
        a = num(parts[3], 1) if len(parts) > 3 else 1.0
        if m.group(1).startswith('rgb'):
            return num(parts[0], 255), num(parts[1], 255), num(parts[2], 255), a
        h = float(re.sub(r'deg$', '', parts[0])) / 360
        s = num(parts[1], 1); l = num(parts[2], 1)
        if s > 1: s /= 100
        if l > 1: l /= 100
        r, g, b = colorsys.hls_to_rgb(h % 1, l, s)
        return r * 255, g * 255, b * 255, a
    except ValueError:
        return None


def fmt(r, g, b, a):
    r, g, b = (max(0, min(255, round(v))) for v in (r, g, b))
    if a >= 0.999:
        return '#%02x%02x%02x' % (r, g, b)
    return 'rgba(%d,%d,%d,%s)' % (r, g, b, ('%.3f' % a).rstrip('0').rstrip('.'))


def dark(c, role):
    r, g, b, a = c
    h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    if role == 'shadow':
        return fmt(255, 255, 255, min(.06, a * .08)) if l > .7 else fmt(0, 0, 0, min(.7, a * 1.7 + .05))
    accent = s > .45 and .3 <= l <= .72
    if accent:
        l2 = min(.72, l + .07)
        if role == 'text':
            l2 = max(l2, .62)
    elif l >= .995:
        l2 = .14
        if s < .05:
            h, s = 220 / 360, .28
    elif l >= .94:
        l2 = .088 + (.995 - l) * .75
    elif l >= .8:
        l2 = .2 + (.94 - l) * .6
    elif l > .2:
        l2 = 1 - l
        if role == 'text':
            l2 = max(l2, .7)
    else:
        l2 = .93 - l * .6
    if l2 < .3:
        s = s * .5
    elif l2 > .72:
        s = s * .75
    r2, g2, b2 = colorsys.hls_to_rgb(h, l2, s)
    return fmt(r2 * 255, g2 * 255, b2 * 255, a)


def role_of(prop):
    p = prop.strip().lower()
    if p.startswith(SHADOW_PROPS) or p == 'filter':
        return 'shadow'
    if p in ('color', 'caret-color', '-webkit-text-fill-color') or p.endswith('-text') or p in ('--ink', '--mut', '--dim', '--badt', '--okt', '--blue2'):
        return 'text'
    return 'surface'


def transform_value(prop, val):
    out, pos, changed = [], 0, False
    # leave url(...) alone
    for m in re.finditer(r'url\((?:[^()"\']|"[^"]*"|\'[^\']*\')*\)', val):
        seg = val[pos:m.start()]
        seg2, ch = transform_seg(prop, seg)
        out.append(seg2); out.append(m.group(0)); pos = m.end(); changed |= ch
    seg2, ch = transform_seg(prop, val[pos:])
    out.append(seg2); changed |= ch
    return ''.join(out), changed


def transform_seg(prop, seg):
    changed = False
    role = role_of(prop)
    def rep(m):
        nonlocal changed
        c = parse_color(m.group(0))
        if c is None:
            return m.group(0)
        changed = True
        return dark(c, role)
    return COLOR_RE.sub(rep, seg), changed


def split_decls(body):
    out, cur, depth, quote = [], '', 0, None
    for ch in body:
        if quote:
            cur += ch
            if ch == quote: quote = None
            continue
        if ch in '"\'':
            quote = ch; cur += ch; continue
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ';' and depth == 0:
            out.append(cur); cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def match_brace(s, i):
    depth, quote = 0, None
    while i < len(s):
        ch = s[i]
        if quote:
            if ch == quote: quote = None
        elif ch in '"\'':
            quote = ch
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError('unbalanced braces')


def scope_selector(sel):
    """The dark copy of a selector has exactly the same specificity (the added part is inside :where), and dark.css
    loads after the main style sheet, so each copy overrides its original and the cascade between rules is unchanged."""
    sel = sel.strip()
    m = re.match(r'^(html|:root)((?:\[[^\]]*\]|:not\([^)]*\))*)(.*)$', sel, re.S)
    if m:
        return m.group(1) + m.group(2) + ':where([data-dark])' + m.group(3)
    return ':where(html[data-dark]) ' + sel


def split_selectors(prelude):
    out, cur, depth = [], '', 0
    for ch in prelude:
        if ch in '([':
            depth += 1
        elif ch in ')]':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur); cur = ''
        else:
            cur += ch
    out.append(cur)
    return [x.strip() for x in out if x.strip()]


def process(css):
    out, i = [], 0
    while i < len(css):
        j = css.find('{', i)
        if j < 0:
            break
        prelude = css[i:j].strip()
        k = match_brace(css, j)
        body = css[j + 1:k]
        i = k + 1
        if prelude.startswith('@'):
            low = prelude.lower()
            if low.startswith(('@media', '@supports', '@layer', '@container')):
                inner = process(body)
                if inner:
                    out.append(prelude + '{' + inner + '}')
            continue
        sels = split_selectors(prelude)
        if any(p in s for s in sels for p in PAPER):
            continue
        decls, any_colour = [], False
        for d in split_decls(body):
            if ':' not in d:
                continue
            prop, val = d.split(':', 1)
            prop = prop.strip()
            if not COLOUR_PROP.match(prop) or SKIP_PROP.search(prop):
                continue
            # colour-free declarations are copied as they are, so the order of the cascade is kept in dark mode
            v2, ch = (val, False) if prop in KEEP_VARS else transform_value(prop, val)
            any_colour |= ch
            decls.append(prop + ':' + v2.strip())
        if decls and any_colour or decls and DARK_ORDER:
            out.append(','.join(scope_selector(s) for s in sels) + '{' + ';'.join(decls) + '}')
    return '\n'.join(out)


MANUAL = r'''
/* ---- hand-written: the base accent, paper-white things, and inline colours ---- */
html[data-dark]{color-scheme:dark}
html:where([data-dark])[data-look=g]{--acc:#6d86f7;--acc-mid:#6d86f7;--acc-ink:#0b1020;--grad:#6d86f7}
html[data-dark] body{background-color:#0d121b}
html[data-dark] :is(.qcrop,.pages img,.thumbs img,img.diag,figure.graph,.mfig svg){background:#fbfbf8!important;color:#13203b}
html[data-dark] img.diag{border-radius:12px}
html[data-dark] figure.graph{border-color:#2a3446}
html[data-dark] canvas.pad{background-color:#fdfdfb;border-color:#3a4558;background-image:linear-gradient(#e9edf3 1px,transparent 1px),linear-gradient(90deg,#e9edf3 1px,transparent 1px)}
html[data-dark] svg.ring circle:first-child{stroke:#253045!important}
html[data-dark] .meter{background:#1f2838}
html[data-dark] .top{background:rgba(13,18,27,.88)!important}
html[data-dark] .pomo[data-m=focus][data-run]{background:#3a1715;color:#ffb4ad;border-color:#9c3b33}
html[data-dark] .pomo[data-m=break]{background:#10291e;color:#8ee0b5;border-color:#2b7a55}
html[data-dark] .flagb[aria-pressed=true]{background:#3a2a0c;border-color:#a8741f;color:#ffd08a}
html[data-dark] .streak{background:#3a2210;color:#ffb27a;border-color:#7a4a20}
html[data-dark] .sw[aria-pressed=true],html[data-dark] .fp[aria-pressed=true]{border-color:#e6e9ef}
html[data-dark] .fp[aria-pressed=true] .tick{background:#e6e9ef;border-color:#e6e9ef;color:#0d121b}
html[data-dark] .switch::after{background:#e6e9ef}
html[data-dark] .lk{background:#161c28;color:#e6e9ef}
html[data-dark] [style*="background:#fff4e0"]{background:#3a2a0c!important;color:#ffd08a!important}
html[data-dark] ::selection{background:#34406a}
html[data-dark] input::placeholder,html[data-dark] textarea::placeholder{color:#7d889c}
'''


def main():
    html = open(SRC, encoding='utf-8').read()
    m = re.search(r'<style>([\s\S]*?)</style>', html)
    if not m:
        sys.exit('No <style> block found in index.html')
    css = re.sub(r'/\*[\s\S]*?\*/', '', m.group(1))
    gen = process(css)
    head = '/* Study: dark mode. Generated by tools/build-dark-css.py from the style sheet in index.html; edit that script\n   (its MANUAL block) rather than this file. Every rule only applies when <html> has data-dark. */\n'
    open(OUT, 'w', encoding='utf-8').write(head + gen + '\n' + MANUAL.strip() + '\n')
    print('wrote', os.path.relpath(OUT, ROOT), len(gen) // 1024, 'KB of generated rules')


if __name__ == '__main__':
    main()
