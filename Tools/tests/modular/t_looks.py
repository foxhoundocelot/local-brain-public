# t_looks.py - modular-core phase 7 (Dec 4 2026): the plain looks. h_shell.js knows "dark" / "light" (classes, stylesheet, the
# switch at the bottom of the page list); the page gets window.LB_LOOK_DEFAULT: Plain dark on an install that saved a style, '' on
# a hub from before the styles (keeps the new look), site.json ui.look wins; h_plain.css only colours / fonts / flattens shapes.
import os, sys, json, re
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name, extra)
UI = os.path.join(HERE, '..', '..', '..', 'Panel', 'ui')
js = open(os.path.join(UI, 'h_shell.js'), encoding='utf-8').read()
css = open(os.path.join(UI, 'h_plain.css'), encoding='utf-8').read()
check('h_shell knows dark and light', "'dark', 'light'" in js and "lb-plain-' + plain" in js and '/ui/h_plain.css' in js)
check('switch names', "dark: 'Plain dark'" in js and "light: 'Plain white'" in js)
check('the install default is read', 'window.LB_LOOK_DEFAULT' in js)
check('both palettes', 'html.lb-shell.lb-plain-dark{' in css and 'html.lb-shell.lb-plain-light{' in css)
rules = re.findall(r'\{([^}]*)\}', re.sub(r'/\*.*?\*/', '', css, flags=re.S))
moved = [r for r in rules if re.search(r'(^|;)\s*(position|top|left|right|bottom|grid-template|width|height|margin|order)\s*:', r)
         and 'flex:0 0 6px' not in r]
check('no layout moves in h_plain.css (colours, fonts, shape flattening only)', not moved, moved[:3])
def page(prep=None):
    ns = load(prepare=prep)
    return ns['ext_page'](b'<html><head></head><body>x</body></html>').decode()
def site(d):
    def p(root): json.dump(d, open(os.path.join(root, 'Panel', 'site.json'), 'w'))
    return p
check('a hub from before the styles: no default (the new look as before)', 'LB_LOOK_DEFAULT=""' in page())
check('a new install (style saved): Plain dark', 'LB_LOOK_DEFAULT="dark"' in page(site({'install': {'profile': 'solo'}})))
check('site.json ui.look wins', 'LB_LOOK_DEFAULT="light"' in page(site({'install': {'profile': 'home'}, 'ui': {'look': 'light'}})))
check('a bad ui.look is ignored', 'LB_LOOK_DEFAULT=""' in page(site({'ui': {'look': '"><script>'}})))
check('in <head>, before the page scripts', page().index('LB_LOOK_DEFAULT') < page().index('</head>'))
print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
