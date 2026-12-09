# site_words.py - block E1 helper (run once while building, not shipped to users): replaces one cluster's names inside the
# string literals of the panel parts with placeholders that _sn() fills in from site.json at run time, and wraps each changed
# string (with any strings joined to it) in _sn(...). Comments are left alone.
#   python site_words.py <part.py> [...]
import io, re, sys, tokenize

RULES = [
    (r'\bthe Dell T5610\b', '⟨THEHUB⟩'), (r'\bThe Dell\b', 'The ⟨HUB⟩'),
    (r'\bthe Dell\b(?![-\w.])', '⟨THEHUB⟩'), (r'(?<![-\w])Dell T5610\b', '⟨HUB⟩'),
    (r'(?<![-\w\\])Dell\b(?![-\w.])', '⟨HUB⟩'),
    (r'\bthe Z440\b', '⟨THESTORE⟩'), (r'\bThe Z440\b', 'The ⟨STORE⟩'), (r'(?<![-\w])Z440\b(?![-\w.])', '⟨STORE⟩'),
    (r'\bOwner\b', '⟨OWNER⟩'), (r'\bOwner\b', '⟨ACCOUNT⟩'),
]
CARD_RULES = [                 # E2: the hub's cards by role
    (r'\bboth Teslas\b', 'both cards'), (r'\bTesla switch\b', 'Chat AI card switch'), (r'\bthe Teslas\b', 'the cards'),
    (r'\bTesla P40\b', '\u27e8PIC\u27e9'), (r'\bTesla M40\b', '\u27e8CHAT\u27e9'), (r'\bGTX 1660( SUPER)?\b', '\u27e8SMALL\u27e9'),
    (r'\bthe P40\b', 'the \u27e8PIC\u27e9'), (r'\bthe M40\b', 'the \u27e8CHAT\u27e9'), (r'\bthe 1660\b', 'the \u27e8SMALL\u27e9'),
    (r'\u27e9 P40\b', '\u27e9 \u27e8PIC\u27e9'), (r'\(1660\)', '(\u27e8SMALL\u27e9)'), (r'\bon the 1660\b', 'on the \u27e8SMALL\u27e9'),
]
RULES = RULES + CARD_RULES
KEEP = {"'Dell'", "'dell'", '"Dell"', "'P40'", "'M40'", "'1660'", "'both'", '"P40"', '"M40"'}


def convert(src):
    toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    lines = src.splitlines(keepends=True)
    offs = [0]
    for l in lines: offs.append(offs[-1] + len(l))
    pos = lambda rc: offs[rc[0] - 1] + rc[1]
    groups, i = [], 0
    SKIP = (tokenize.NL, tokenize.COMMENT, tokenize.NEWLINE)
    FS, FE = getattr(tokenize, 'FSTRING_START', -1), getattr(tokenize, 'FSTRING_END', -2)
    while i < len(toks):
        t = toks[i]
        if t.type == tokenize.STRING or t.type == FS:
            start = pos(t.start); end = None; j = i; last = i
            while j < len(toks):
                tj = toks[j]
                if tj.type == tokenize.STRING: end = pos(tj.end); last = j; j += 1; continue
                if tj.type == FS:
                    depth = 0
                    while j < len(toks):
                        if toks[j].type == FS: depth += 1
                        elif toks[j].type == FE:
                            depth -= 1
                            if depth == 0: break
                        j += 1
                    end = pos(toks[j].end); last = j; j += 1; continue
                if tj.type == tokenize.NL or tj.type == tokenize.COMMENT:
                    k = j
                    while k < len(toks) and toks[k].type in (tokenize.NL, tokenize.COMMENT): k += 1
                    if k < len(toks) and toks[k].type in (tokenize.STRING, FS): j = k; continue
                break
            groups.append((start, end))
            i = last + 1
        else: i += 1
    out, prev, n = [], 0, 0
    for a, b in groups:
        text = src[a:b]
        if text.strip() in KEEP or re.match(r'(?i)^[rf]*b', text.lstrip()): continue
        new = text
        for pat, rep in RULES: new = re.sub(pat, rep, new)
        if new == text: continue
        # a docstring stays a plain string (it is only read by people)
        before = src[:a].rstrip()
        if before.endswith(':') and re.search(r'\b(def|class)\b[^\n]*:$', before.splitlines()[-1] if before else ''):
            continue
        out.append(src[prev:a]); out.append('_sn(' + new + ')'); prev = b; n += 1
    out.append(src[prev:])
    return ''.join(out), n


if __name__ == '__main__':
    for f in sys.argv[1:]:
        s = open(f, encoding='utf-8').read()
        new, n = convert(s)
        compile(new, f, 'exec')
        open(f, 'w', encoding='utf-8', newline='').write(new)
        print('%-40s %d strings' % (f, n))
