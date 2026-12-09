# Copied Dec 8 2026 from another chat's tools into the Game test loop plug-in, unchanged below this header.
# comment_check.py <old_dir> <new_dir> : list added lines whose // comment holds code (a statement that slipped into a comment).
# Example: a line like "pos.x += push.x;" that slipped into a comment; the compiler cannot see it. Run before every build.
import sys, re, difflib, os
old, new = sys.argv[1], sys.argv[2]; hits = 0
for root, _, files in os.walk(new):
    for f in files:
        if not f.endswith(('.cs', '.shader')): continue
        np_ = os.path.join(root, f); op = os.path.join(old, os.path.relpath(np_, new))
        a = open(op, encoding='utf-8').read().splitlines() if os.path.exists(op) else []
        b = open(np_, encoding='utf-8').read().splitlines()
        for l in difflib.unified_diff(a, b, lineterm='', n=0):
            if not l.startswith('+') or l.startswith('+++'): continue
            i = l.find('//')
            if i < 0 or 'http' in l: continue
            c = l[i:]
            if re.search(r';\s*$', c) or re.search(r'[\w\]\)]\s*(\+=|-=|=)\s*[\w(].*;', c) or re.search(r'\b(if|for|foreach|return)\s*\(.*\)\s*.*;', c):
                hits += 1; print(os.path.relpath(np_, new) + ': ' + l[1:].strip()[:220])
print('%d suspect line(s)' % hits); sys.exit(1 if hits else 0)
