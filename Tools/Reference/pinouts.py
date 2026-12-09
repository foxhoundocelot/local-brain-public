# Pinouts library for Local-Brain: board pin maps and module pins, so the offline AI can help code a board AND wire it.
# Downloads (shallow, only the board folders) five open sources into D:\LocalAI-Data\Pinouts\src and writes one plain .md
# page per board / module into C:\LocalAI\Library\Pinouts:
#   CircuitPython   ~650 boards (Adafruit, Waveshare, Pimoroni, Seeed, Raspberry Pi, Espressif...): board pin names -> chip pins,
#                   default I2C / SPI / UART pins, chip, maker                                     (MIT)
#   Arduino-ESP32   ~420 ESP32 boards (many Waveshare): pin numbers, default SDA/SCL/SPI/UART, LED, and the board file's own
#                   notes and ASCII pinout drawings                                                (LGPL)
#   Arduino-Pico    ~150 RP2040 / RP2350 boards (Waveshare, Pimoroni, Adafruit...), same as above (LGPL)
#   Pinout.xyz      ~250 Raspberry Pi HATs / pHATs: which header pins each one uses, I2C addresses, plus the 40-pin header
#                   itself with notes per pin                                                      (CC BY-SA 4.0)
#   Fritzing parts  stock Fritzing (~1,100 after dropping plain connectors, headers, jumpers and passives) + Adafruit's
#                   (~940 breakouts: BME680, SHT31, VL53L0X, INA219...) + SparkFun's (~310 products): every pin and what
#                   it is (CC BY-SA)
#   Drivers         Adafruit CircuitPython bundle (~500 sensor / display / motor drivers): the chip, its default I2C
#                   address(es), product links and the ready example code (MIT)
# A chat uses one library, so boards and modules share this one; it must stay under the panel's 5,000 files per library.
# Run with Get-Pinouts.bat. Running it again pulls the newest boards and rewrites only pages that changed.
import os, re, subprocess, sys, xml.etree.ElementTree as ET, html

SRC = r'D:\LocalAI-Data\Pinouts\src'
OUT = r'C:\LocalAI\Library\Pinouts'
REPOS = {
    'circuitpython': ('https://github.com/adafruit/circuitpython',
                      ['/ports/*/boards/*/pins.c', '/ports/*/boards/*/mpconfigboard.h', '/ports/*/boards/*/mpconfigboard.mk']),
    'arduino-esp32': ('https://github.com/espressif/arduino-esp32', ['/variants/**', '/boards.txt']),
    'arduino-pico': ('https://github.com/earlephilhower/arduino-pico', ['/variants/**', '/boards.txt']),
    'pinout-xyz': ('https://github.com/pinout-xyz/Pinout.xyz', ['/src/en/overlay/**', '/src/en/pin/**']),
    'fritzing-parts': ('https://github.com/fritzing/fritzing-parts', ['/core/*.fzp']),
    'adafruit-fritzing': ('https://github.com/adafruit/Fritzing-Library', ['/parts/*.fzpz']),
    'sparkfun-fritzing': ('https://github.com/sparkfun/Fritzing_Parts', ['/products/*.fzpz']),
}
BUNDLE_API = 'https://api.github.com/repos/adafruit/Adafruit_CircuitPython_Bundle/releases/latest'
# stock Fritzing parts that are not modules: they only crowd the library (family or title)
GENERIC = re.compile(r'pin header|header|connector|jumper|inductor|\bcap\b|capacitor|resistor|battery holder|\bdiode|switch|'
                     r'push ?button|molex|hirose|ctb0|\bwire\b|crystal|resonator|fuse|terminal|socket|test ?point|fiducial|'
                     r'mounting|standoff|\blogo\b|\bframe\b|breadboard|stripboard|perfboard|power plug|\bjack\b|ferrite|'
                     r'potentiometer|trimmer|thermistor|varistor|solder|\bpad\b|\bvia\b|hole', re.I)
PI_HEADER = {1: '3V3 power', 2: '5V power', 3: 'GPIO2 (I2C1 SDA)', 4: '5V power', 5: 'GPIO3 (I2C1 SCL)', 6: 'Ground',
             7: 'GPIO4 (GPCLK0)', 8: 'GPIO14 (UART TX)', 9: 'Ground', 10: 'GPIO15 (UART RX)', 11: 'GPIO17', 12: 'GPIO18 (PCM CLK / PWM0)',
             13: 'GPIO27', 14: 'Ground', 15: 'GPIO22', 16: 'GPIO23', 17: '3V3 power', 18: 'GPIO24', 19: 'GPIO10 (SPI0 MOSI)',
             20: 'Ground', 21: 'GPIO9 (SPI0 MISO)', 22: 'GPIO25', 23: 'GPIO11 (SPI0 SCLK)', 24: 'GPIO8 (SPI0 CE0)', 25: 'Ground',
             26: 'GPIO7 (SPI0 CE1)', 27: 'GPIO0 (ID EEPROM SDA)', 28: 'GPIO1 (ID EEPROM SCL)', 29: 'GPIO5', 30: 'Ground', 31: 'GPIO6',
             32: 'GPIO12 (PWM0)', 33: 'GPIO13 (PWM1)', 34: 'Ground', 35: 'GPIO19 (PCM FS / SPI1 MISO)', 36: 'GPIO16',
             37: 'GPIO26', 38: 'GPIO20 (PCM DIN / SPI1 MOSI)', 39: 'Ground', 40: 'GPIO21 (PCM DOUT / SPI1 SCLK)'}

def say(*a): print(*a, flush=True)
def git(*a, cwd=None):
    r = subprocess.run(['git'] + list(a), cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode: raise RuntimeError((r.stderr or r.stdout).strip()[-300:])
    return r.stdout
def fetch():
    os.makedirs(SRC, exist_ok=True); bad = 0
    for name, (url, pats) in REPOS.items():
        d = os.path.join(SRC, name)
        try:
            if not os.path.isdir(os.path.join(d, '.git')):
                say('  downloading %s ...' % name)
                git('clone', '-q', '--depth', '1', '--filter=blob:none', '--sparse', url, d)
            else:
                say('  updating %s ...' % name)
                git('fetch', '-q', '--depth', '1', 'origin', cwd=d); git('reset', '-q', '--hard', 'FETCH_HEAD', cwd=d)
            git('sparse-checkout', 'set', '--no-cone', *pats, cwd=d)
        except Exception as e:
            bad += 1; say('  !! %s: %s' % (name, e))
            if not os.path.isdir(d): continue
    return bad

def safe(name): return (re.sub(r'[^A-Za-z0-9 ,()_.+-]', '_', name).strip(' .') or 'untitled')[:110]
WROTE = {'n': 0, 'changed': 0}
USED = set()          # file names already written this run (Windows ignores case, so compare lower-case)
def save(sub, name, text):
    d = os.path.join(OUT, sub); os.makedirs(d, exist_ok=True)
    base = safe(name); p = os.path.join(d, base + '.md'); k = 2
    while p.lower() in USED: p = os.path.join(d, '%s %d.md' % (base, k)); k += 1
    USED.add(p.lower())
    WROTE['n'] += 1
    # the panel's word search keeps "ESP32-S3-Zero" as one word: spell the name out so "ESP32 S3 Zero" finds it too
    parts = [w for w in re.split(r'[\s_\-()/.,+]+', name) if w]
    joined = ['-'.join(parts[i:j]) for i in range(len(parts)) for j in range(i + 2, min(len(parts), i + 4) + 1)]
    words = ' '.join(dict.fromkeys(parts + joined))     # ESP32 S3 Zero ESP32-S3 S3-Zero ESP32-S3-Zero ...
    first, _, rest = text.partition('\n')
    text = first + '\n\nName words: ' + words + rest
    if os.path.isfile(p):
        with open(p, encoding='utf-8', errors='replace') as f:
            if f.read() == text: return
    with open(p, 'w', encoding='utf-8', newline='\n') as f: f.write(text)
    WROTE['changed'] += 1
def read(p):
    with open(p, encoding='utf-8', errors='replace') as f: return f.read()
def natkey(s): return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]
def table(rows, head):
    out = ['| %s |' % ' | '.join(head), '|' + '---|' * len(head)]
    out += ['| %s |' % ' | '.join(str(c).replace('|', '/') for c in r) for r in rows]
    return '\n'.join(out)

# ---------------- CircuitPython ----------------
def circuitpython():
    base = os.path.join(SRC, 'circuitpython', 'ports'); n = 0
    for port in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        bdir = os.path.join(base, port, 'boards')
        if not os.path.isdir(bdir): continue
        for b in sorted(os.listdir(bdir)):
            pc = os.path.join(bdir, b, 'pins.c')
            if not os.path.isfile(pc): continue
            pins = {}
            for name, pin in re.findall(r'MP_QSTR_(\w+)\)\s*,\s*MP_ROM_PTR\(\s*&pin_(\w+)\s*\)', read(pc)):
                pins.setdefault(pin, [])
                if name not in pins[pin]: pins[pin].append(name)
            if not pins: continue
            h = read(os.path.join(bdir, b, 'mpconfigboard.h')) if os.path.isfile(os.path.join(bdir, b, 'mpconfigboard.h')) else ''
            mk = read(os.path.join(bdir, b, 'mpconfigboard.mk')) if os.path.isfile(os.path.join(bdir, b, 'mpconfigboard.mk')) else ''
            title = (re.search(r'MICROPY_HW_BOARD_NAME\s+"([^"]+)"', h) or [None, b])[1]
            mcu = (re.search(r'MICROPY_HW_MCU_NAME\s+"([^"]+)"', h) or [None, ''])[1]
            maker = (re.search(r'USB_MANUFACTURER\s*=\s*"?([^"\n]+)"?', mk) or [None, ''])[1].strip()
            chip = (re.search(r'CHIP_VARIANT\s*=\s*(\S+)', mk) or [None, ''])[1]
            buses = []
            for what, keys in (('I2C', ('SCL', 'SDA')), ('SPI', ('SCK', 'MOSI', 'MISO')), ('UART', ('TX', 'RX'))):
                got = ['%s=%s' % (k, m.group(1)) for k in keys for m in [re.search(r'DEFAULT_%s_BUS_%s\s*\(&pin_(\w+)\)' % (what, k), h)] if m]
                if got: buses.append('- board.%s(): %s' % (what, ', '.join(got)))
            for k in ('MICROPY_HW_NEOPIXEL', 'MICROPY_HW_LED_STATUS', 'MICROPY_HW_APA102_MOSI'):
                m = re.search(k + r'\s*\(&pin_(\w+)\)', h)
                if m: buses.append('- %s: %s' % (k.replace('MICROPY_HW_', '').replace('_', ' ').lower(), m.group(1)))
            rows = [(pin, ', '.join(names)) for pin, names in sorted(pins.items(), key=lambda kv: natkey(kv[0]))]
            text = ('# %s - pinout (CircuitPython)\n\nBoard id: %s (CircuitPython port %s)\nMaker: %s\nChip: %s\n'
                    'Source: CircuitPython ports/%s/boards/%s/pins.c (MIT)\n\n'
                    % (title, b, port, maker or 'not stated', ' '.join(x for x in (mcu, chip) if x) or port, port, b))
            if buses: text += '## Default buses and on-board parts\n\n' + '\n'.join(buses) + '\n\n'
            text += '## Pins (chip pin -> names printed on / used for the board)\n\n' + table(rows, ['Chip pin', 'Board names']) + '\n'
            save('CircuitPython', '%s (%s)' % (title, b), text); n += 1
    say('  CircuitPython: %d boards' % n)

# ---------------- Arduino cores ----------------
def board_names(boards_txt):
    names, variant = {}, {}
    for line in read(boards_txt).splitlines() if os.path.isfile(boards_txt) else []:
        m = re.match(r'^([\w.-]+?)\.name=(.+)$', line)
        if m: names[m.group(1)] = m.group(2).strip(); continue
        m = re.match(r'^([\w.-]+?)\.build\.variant=(.+)$', line)
        if m: variant.setdefault(m.group(2).strip(), []).append(m.group(1))
    return {v: sorted({names.get(i, i) for i in ids}) for v, ids in variant.items()}
def arduino(core, label, lic):
    root = os.path.join(SRC, core); vdir = os.path.join(root, 'variants'); n = 0
    names = board_names(os.path.join(root, 'boards.txt'))
    for v in sorted(os.listdir(vdir)) if os.path.isdir(vdir) else []:
        ph = os.path.join(vdir, v, 'pins_arduino.h')
        if not os.path.isfile(ph): continue
        src = read(ph)
        num = {}
        for name, val in re.findall(r'static\s+const\s+uint8_t\s+(\w+)\s*=\s*\(?\s*(\d+)\s*u?\s*\)?\s*;', src):
            num.setdefault(int(val), []).append(name)
        for name, val in re.findall(r'^\s*#\s*define\s+(\w+)\s+\(?\s*(\d+)\s*u?\s*\)?\s*(?://.*)?$', src, re.M):
            if re.search(r'COUNT|NUM|SIZE|FREQ|BAUD|WIDTH|HEIGHT|BRIGHT|_h$|ORDER|ROTATION|SPEED|RATE|BITS|LEN', name): continue
            num.setdefault(int(val), [])
            if name not in num[int(val)]: num[int(val)].append(name)
        if not num: continue
        notes = '\n'.join(re.findall(r'/\*.*?\*/', src, re.S)[:3])
        lead = [l[2:].rstrip() for l in src.splitlines()[:40] if l.strip().startswith('//') and len(l.strip()) > 3]
        notes = (notes + '\n' + '\n'.join(lead)).strip()
        title = ', '.join(names.get(v, [])) or v
        rows = [('GPIO%d' % g, ', '.join(nm)) for g, nm in sorted(num.items())]
        text = ('# %s - pinout (%s)\n\nVariant: %s\nSource: %s variants/%s/pins_arduino.h (%s)\n'
                'Names are the Arduino constants (use them in code, e.g. digitalWrite(LED_BUILTIN, HIGH)); numbers are GPIOs.\n\n'
                % (title, label, v, label, v, lic))
        text += '## Pins (GPIO -> Arduino names)\n\n' + table(rows, ['GPIO', 'Arduino names']) + '\n'
        if notes: text += '\n## Notes and drawing from the board file\n\n```\n' + notes[:6000] + '\n```\n'
        save(label, '%s (%s)' % (title[:80], v), text); n += 1
    say('  %s: %d boards' % (label, n))

# ---------------- Raspberry Pi header + HATs ----------------
def pinout_xyz():
    import yaml
    base = os.path.join(SRC, 'pinout-xyz', 'src', 'en')
    pindir = os.path.join(base, 'pin')
    notes = {}
    for f in os.listdir(pindir) if os.path.isdir(pindir) else []:
        m = re.match(r'pin-(\d+)', f)
        if m: notes[int(m.group(1))] = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', read(os.path.join(pindir, f))).strip()
    text = ('# Raspberry Pi 40-pin GPIO header - pinout\n\nApplies to every Pi with the 40-pin header (B+, 2, 3, 4, 5, Zero, 400).\n'
            'Physical pin 1 is the square pad, next to the corner. Odd pins on the inside row, even on the edge row.\n'
            'All GPIO are 3.3 V logic: never put 5 V on a GPIO pin.\nSource: Pinout.xyz (CC BY-SA 4.0)\n\n'
            + table([(p, PI_HEADER[p]) for p in range(1, 41)], ['Physical pin', 'Use']) + '\n')
    for p in sorted(notes):
        if notes[p]: text += '\n## Pin %d: %s\n\n%s\n' % (p, PI_HEADER.get(p, ''), notes[p])
    save('Raspberry-Pi', 'Raspberry Pi 40-pin GPIO header', text)
    odir = os.path.join(base, 'overlay'); n = 0
    for f in sorted(os.listdir(odir)) if os.path.isdir(odir) else []:
        if not f.endswith('.md'): continue
        raw = read(os.path.join(odir, f))
        m = re.search(r'<!--\s*---(.*?)-->', raw, re.S)
        if not m: continue
        try: meta = yaml.safe_load(m.group(1)) or {}
        except Exception: continue
        if not isinstance(meta, dict) or not meta.get('name'): continue
        body = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', raw[m.end():]).strip()
        rows = []
        for k, v in sorted((meta.get('pin') or {}).items(), key=lambda kv: int(str(kv[0])) if str(kv[0]).isdigit() else 99):
            v = v if isinstance(v, dict) else {}
            pn = int(k) if str(k).isdigit() else None
            rows.append((k, PI_HEADER.get(pn, ''), v.get('name', ''), v.get('mode', ''), v.get('description', '')))
        lst = lambda key: ', '.join(str(x) for x in (meta.get(key) or {}))
        i2c = meta.get('i2c') or {}
        i2c_txt = ', '.join('%s (%s)' % (a, (d or {}).get('name', '') if isinstance(d, dict) else '') for a, d in i2c.items()) if isinstance(i2c, dict) else str(i2c)
        text = ('# %s - Raspberry Pi add-on pinout\n\nMaker: %s\nType: %s %s\nAbout: %s\nLink: %s\nSource: Pinout.xyz overlay %s (CC BY-SA 4.0)\n\n'
                % (meta.get('name'), meta.get('manufacturer', ''), meta.get('formfactor', ''), meta.get('type', ''),
                   meta.get('description', ''), meta.get('url', ''), f))
        if i2c_txt: text += 'I2C addresses: %s\n' % i2c_txt
        if lst('power'): text += 'Power pins used: %s\n' % lst('power')
        if lst('ground'): text += 'Ground pins used: %s\n' % lst('ground')
        if rows: text += '\n## Header pins it uses\n\n' + table(rows, ['Physical pin', 'Pi pin', 'Name', 'Mode', 'What']) + '\n'
        if body: text += '\n## About\n\n' + body[:5000] + '\n'
        save('Raspberry-Pi', str(meta.get('name')), text); n += 1
    say('  Pinout.xyz: header + %d add-on boards' % n)

# ---------------- Fritzing parts ----------------
def fritzing_page(sub, label, lic, fname, raw):
    try: root = ET.fromstring(raw)
    except Exception: return False
    title = (root.findtext('title') or fname).strip()
    cons = []
    for c in root.iter('connector'):
        nm = (c.get('name') or '').strip(); desc = ' '.join((c.findtext('description') or '').split())
        cons.append((nm, '' if desc == nm else desc))
    seen = {}
    for c in cons: seen[c] = seen.get(c, 0) + 1                      # a pin broken out on both edges is listed once, "x2"
    cons = [(nm + (' (x%d)' % k if k > 1 else ''), d) for (nm, d), k in seen.items()]
    if len(cons) < 2: return False
    props = {(p.get('name') or '').lower(): (p.text or '').strip() for p in root.iter('property') if (p.text or '').strip()}
    if label == 'Fritzing' and (GENERIC.search(props.get('family', '')) or GENERIC.search(title)): return False
    desc = html.unescape(re.sub(r'<[^>]+>', ' ', root.findtext('description') or ''))
    desc = re.sub(r'[ \t]+', ' ', desc).strip()
    tags = [t.text.strip() for t in root.iter('tag') if t.text and t.text.strip()]
    text = ('# %s - pins (%s part)\n\n%sTags: %s\nLink: %s\nSource: %s %s (%s)\n\n'
            % (title, label, ''.join('%s: %s\n' % kv for kv in props.items()), ', '.join(tags),
               (root.findtext('url') or '').strip(), label, fname, lic))
    if desc: text += desc[:3000] + '\n\n'
    text += '## Pins (%d)\n\n' % len(cons) + table(cons, ['Pin', 'What it is']) + '\n'
    save(sub, '%s (%s)' % (title[:80], re.sub(r'\.fzpz?$', '', fname)[:25]), text)
    return True

def fritzing():
    d = os.path.join(SRC, 'fritzing-parts', 'core'); n = 0
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.endswith('.fzp') and fritzing_page('Parts-and-modules', 'Fritzing', 'CC BY-SA 3.0', f, read(os.path.join(d, f)).encode('utf-8')): n += 1
    say('  Fritzing: %d parts and modules (plain connectors, headers and passives left out)' % n)

def fritzing_zips(repo, folder, label, lic):
    import zipfile
    d = os.path.join(SRC, repo, folder); n = 0
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not f.endswith('.fzpz'): continue
        try:
            with zipfile.ZipFile(os.path.join(d, f)) as z:
                fzp = [m for m in z.namelist() if m.lower().endswith('.fzp')]
                if fzp and fritzing_page('Parts-and-modules', label, lic, f, z.read(fzp[0])): n += 1
        except (zipfile.BadZipFile, OSError, KeyError): continue
    say('  %s: %d parts and modules' % (label, n))

def bundle_zip():
    """the newest Adafruit CircuitPython bundle (.py sources + examples, ~15 MB); keeps one copy"""
    import json, urllib.request
    d = os.path.join(SRC, 'adafruit-bundle'); os.makedirs(d, exist_ok=True)
    have = sorted(f for f in os.listdir(d) if f.endswith('.zip'))
    try:
        rel = json.loads(urllib.request.urlopen(urllib.request.Request(BUNDLE_API, headers={'User-Agent': 'LocalLibraryBuilder/1.0'}), timeout=60).read())
        asset = next(a for a in rel['assets'] if re.search(r'-py-\d+\.zip$', a['name']))
        dst = os.path.join(d, asset['name'])
        if not os.path.isfile(dst):
            say('  downloading %s ...' % asset['name'])
            data = urllib.request.urlopen(urllib.request.Request(asset['browser_download_url'], headers={'User-Agent': 'LocalLibraryBuilder/1.0'}), timeout=300).read()
            with open(dst + '.part', 'wb') as fh: fh.write(data)
            os.replace(dst + '.part', dst)
            for old in have:
                if old != asset['name']: os.remove(os.path.join(d, old))
        return dst
    except Exception as e:
        if have: say('  (could not check for a newer driver bundle: %s - using %s)' % (str(e)[:60], have[-1])); return os.path.join(d, have[-1])
        raise

def i2c_addresses(src):
    """a driver's default I2C address(es): the address= / addr= default first (hex or decimal), else an I2C_ADDR / DEFAULT_ADDR
    constant; only valid 7-bit addresses (0x08-0x77), so register numbers are left out"""
    def ok(vals): return sorted({'0x%02x' % v for v in vals if 0x08 <= v <= 0x77})
    num = lambda t: int(t, 16) if t.lower().startswith('0x') else int(t)
    got = ok(num(t) for t in re.findall(r'\b(?:address|addr|i2c_address|i2c_addr|device_address)\s*(?::\s*int)?\s*=\s*(0x[0-9a-fA-F]{1,2}|\d{1,3})\b', src))
    if not got:
        got = ok(num(t) for t in re.findall(r'(?i)\b_?[A-Z0-9_]*(?:I2C_?ADDR(?:ESS)?|DEFAULT_?(?:I2C_?)?ADDR(?:ESS)?)\w*\s*=\s*(?:const\(\s*)?(0x[0-9a-fA-F]{2})\b', src))
    return got

def drivers(zip_path):
    import zipfile
    n = 0
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        examples = [m for m in names if '/examples/' in m and m.endswith('.py')]
        mods = {}
        for m in names:
            mm = re.search(r'/lib/(adafruit_[a-z0-9_]+)(?:\.py|/__init__\.py|/[a-z0-9_]+\.py)$', m)
            if mm: mods.setdefault(mm.group(1), []).append(m)
        for mod, files in sorted(mods.items()):
            main = next((f for f in files if f.endswith('/' + mod + '.py') or f.endswith('/' + mod + '/__init__.py')), files[0])
            src = '\n'.join(z.read(f).decode('utf-8', 'replace') for f in files[:6])
            doc = re.match(r'\s*(?:#[^\n]*\n\s*)*(?:\"\"\"|\'\'\')(.*?)(?:\"\"\"|\'\'\')', z.read(main).decode('utf-8', 'replace'), re.S)
            doc = doc.group(1).strip() if doc else ''
            doc = re.sub(r'`([^<`]+?)\s*<([^>]+)>`_*', r'\1 (\2)', doc)
            if not doc and 'i2c' not in src.lower(): continue
            addrs = i2c_addresses(src)
            bus = [b for b in ('I2C', 'SPI', 'UART', 'PWM', 'OneWire') if re.search(r'\b%s' % b, src, re.I)]
            short = mod.replace('adafruit_', '')
            ex = sorted((e for e in examples if re.search(r'/%s_[^/]*\.py$' % re.escape(short), e)), key=lambda e: ('simpletest' not in e, len(e)))
            text = ('# %s - driver (Adafruit CircuitPython)\n\nModule: %s\nTalks over: %s\nDefault I2C address(es) in the driver: %s\n'
                    'Source: Adafruit CircuitPython bundle (%s, MIT). Adafruit also has an Arduino library for most of these.\n\n'
                    % (short.upper().replace('_', ' '), mod, ', '.join(bus) or 'see code', ', '.join(addrs) or 'none found',
                       os.path.basename(zip_path)))
            if doc: text += '## About\n\n' + doc[:2500] + '\n\n'
            if ex:
                text += '## Example code (%s)\n\n```python\n%s\n```\n' % (os.path.basename(ex[0]), z.read(ex[0]).decode('utf-8', 'replace')[:4000])
            save('Drivers', 'Driver - %s' % short, text); n += 1
    say('  Adafruit drivers: %d' % n)

def main():
    out = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else None
    global OUT
    if out: OUT = out
    bad = 0
    if '--no-download' not in sys.argv:
        say('Downloading the board sources (only the board folders)...'); bad += fetch()
    say('Writing pinout pages to %s ...' % OUT)
    steps = [('CircuitPython', circuitpython), ('Arduino-ESP32', lambda: arduino('arduino-esp32', 'Arduino-ESP32', 'LGPL')),
             ('Arduino-Pico', lambda: arduino('arduino-pico', 'Arduino-Pico', 'LGPL')), ('Pinout.xyz', pinout_xyz),
             ('Fritzing', fritzing),
             ('Adafruit parts', lambda: fritzing_zips('adafruit-fritzing', 'parts', 'Adafruit', 'CC BY-SA')),
             ('SparkFun parts', lambda: fritzing_zips('sparkfun-fritzing', 'products', 'SparkFun', 'CC BY-SA')),
             ('Adafruit drivers', lambda: drivers(bundle_zip()))]
    for name, fn in steps:
        try: fn()
        except Exception as e: bad += 1; say('  !! %s: %s' % (name, e))
    # pages from earlier runs that this run did not write (a part renamed or dropped by the filter) are taken away,
    # so the library never creeps past the panel's 5,000 files
    gone = 0
    for base, _, files in (os.walk(OUT) if not bad else []):     # only after a run with no problems
        for f in files:
            p = os.path.join(base, f)
            if f.endswith('.md') and p.lower() not in USED: os.remove(p); gone += 1
    say('\n%d pages (%d new or changed, %d old ones taken away).' % (WROTE['n'], WROTE['changed'], gone))
    if WROTE['n'] > 4800: say('  !! %d pages: close to the 5,000 files a library can hold - split the library.' % WROTE['n'])
    say('Done.' if not bad else 'Finished with %d problem(s) (see !! above). Run it again to retry.' % bad)
    return 1 if bad else 0

if __name__ == '__main__': sys.exit(main())
