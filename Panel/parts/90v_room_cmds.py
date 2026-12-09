# ----------------------------------------------------------------------------- Board Room commands (Dec 4, modular-core)
# The room's doorway, generic: any seat (or the owner) writes a command ALONE on its own line, the room runs it for everyone, then
# the seat that asked gets one more turn to look (an AI-to-AI turn: it counts toward the hop cap). Up to ROOM_CMD_MAX per answer.
# The commands come from add-ons and plugins, never from this part: the playtest doorway (PULL / LIST, game-playtest add-on)
# registers here, and a plugin uses api.room_command(verb, fn, ...) (85_portable.py, Plugin API 2).
#   room_command_add('VERB', fn, help='VERB <what>: ...', parse=None, by='')
#       fn(R, arg) -> list of picture names in the room's attachments folder (may be []), and/or it writes its own room lines
#       with room_cmd_say(R, text, files, doc). A ValueError's text goes into the room as the answer.
#       parse(arg) -> the arg to run, or None when the line is not this command after all (e.g. PULL needs SHOTS / NOTES / ...)
#   room_cmd_help_add(fn)   fn(R, seat) -> text added to what the seats are told (for a command set with its own wording)
#   room_auto_notes(R)      -> files to fetch before the seats answer each owner message (the game-playtest add-on fills it in)
# The rest of the room (90s) calls room_pull_cmds / room_pull_help / room_pull_run / room_pull_from_seat: the names stay as they
# were when the doorway lived in 90w_room_pull.py.
ROOM_CMDS = {}
ROOM_CMD_HELP = []
ROOM_CMD_MAX = 3
ROOM_CMD_RE = re.compile(r'^[ \t>*`_-]*([A-Z][A-Z0-9_]{1,19})(?:[ \t:]+(.*?))?[ \t*`_]*$', re.M)


def room_command_add(verb, fn, help='', parse=None, by=''):
    v = str(verb or '').strip().upper()
    if not re.match(r'^[A-Z][A-Z0-9_]{1,19}$', v): raise ValueError('a room command is one upper-case word (2 to 20 letters)')
    if v in ROOM_CMDS and ROOM_CMDS[v].get('by') != by: raise ValueError('the room command %s is taken (by %s)' % (v, ROOM_CMDS[v].get('by') or 'Local-Brain'))
    ROOM_CMDS[v] = {'fn': fn, 'help': str(help or '')[:600], 'parse': parse, 'by': by}


def room_command_drop(by):
    for v in [v for v, c in ROOM_CMDS.items() if c.get('by') == by]: ROOM_CMDS.pop(v, None)


def room_cmd_help_add(fn):
    if fn not in ROOM_CMD_HELP: ROOM_CMD_HELP.append(fn)


def room_cmd_say(R, text, files=None, doc='pull'):
    """a command's answer: a room line every seat is sent (doc), with its pictures (files)"""
    return room_add(R, 'room', text, files=files, doc=doc)


def room_pull_cmds(text):
    """[(verb, arg)] from the lines of a message that are a registered command, at most ROOM_CMD_MAX, no repeats"""
    out = []
    if not ROOM_CMDS: return out
    for m in ROOM_CMD_RE.finditer(str(text or '')):
        c = ROOM_CMDS.get(m.group(1))
        if not c: continue
        arg = (m.group(2) or '').strip().strip('"\'`')
        if c.get('parse'):
            try: arg = c['parse'](arg)
            except Exception: arg = None
            if arg is None: continue
        if (m.group(1), arg) not in out: out.append((m.group(1), arg))
    return out[:ROOM_CMD_MAX]


def room_pull_help(R, seat):
    """the commands as the seats are told them"""
    t = ''
    for fn in ROOM_CMD_HELP:
        try: t += fn(R, seat) or ''
        except Exception as e: plog('room command help: %r' % e)
    own = [c['help'] for c in ROOM_CMDS.values() if c.get('help')]
    if own:
        t += (' Room commands: write one ALONE on its own line and the room runs it for everyone, then you get one more turn to look: '
              + ' | '.join(own) + '. At most %d per answer.' % ROOM_CMD_MAX)
    return t


def room_auto_notes(R): return []


def room_cmd_auto(R, path):
    """fetch one auto-notes file into the room (the add-on that fills room_auto_notes fills this in too)"""
    raise ValueError('no add-on reads auto notes here')


def room_cmd_one(R, verb, arg):
    c = ROOM_CMDS.get(verb)
    if not c: raise ValueError('unknown command')
    return list(c['fn'](R, arg) or [])


def room_pull_run(R, epoch, job):
    """a '#pull' turn in the room's worker: run the commands, have the pictures described, then give the asking seat its turn"""
    job = job if isinstance(job, dict) else {}
    by = job.get('by'); files = []
    for p in job.get('auto') or []:
        if epoch != R['epoch']: return
        try: room_cmd_auto(R, p)
        except Exception as e: room_cmd_say(R, 'Auto notes: %s could not be read (%s).' % (p, str(e)[:160]))
    for cmd in job.get('cmds') or []:
        if epoch != R['epoch']: return
        verb, arg = cmd[0], cmd[-1]
        try: files += room_cmd_one(R, verb, arg)
        except Exception as e: room_cmd_say(R, '%s %s: %s' % (verb, arg, str(e)[:240]))
    if files and epoch == R['epoch']:
        room_see(R, epoch, files[:2])
        if len(files) > 2: room_cmd_say(R, '%d more pictures were not described (one takes about a minute): ask a seat that sees about them.' % (len(files) - 2))
    with ROOM_LOCK:
        if by and epoch == R['epoch'] and not R['paused']: room_queue(R, [by], ai_from='#pull')


def room_pull_from_seat(R, seat, text):
    """after a seat's answer: its command lines run; it gets one more turn to look, counted like an AI-to-AI turn"""
    cmds = room_pull_cmds(text)
    if not cmds: return
    with ROOM_LOCK:
        follow = seat
        if R['cap'] == 0:
            follow = None; room_note(R, '%s ran room commands; AI-to-AI turns are off (hop cap 0), so it does not get a turn to look.' % ROOM_SEATS[seat]['name'])
        elif R['hops'] + 1 > R['cap']:
            follow = None; R['paused'], R['why'] = True, 'hop cap'
            if seat not in R['held']: R['held'].append(seat)
            room_note(R, 'Paused: the cap of %d AI-to-AI turns is reached. %s will look at what it pulled when you press Continue.' % (R['cap'], ROOM_SEATS[seat]['name']))
        else: R['hops'] += 1
        room_queue(R, ['#pull'], ai_from={'by': follow, 'cmds': cmds})


# ----- presets from add-ons and plugins (api.room_preset): a preset may only name seats that exist
def room_preset_add(pid, spec, by=''):
    pid = re.sub(r'[^a-z0-9_-]', '', str(pid or '').lower())[:30]
    if not pid: raise ValueError('a preset needs an id (a-z, 0-9, - or _)')
    if pid in ROOM_PRESETS and ROOM_PRESETS[pid].get('by', '') != by: raise ValueError('the preset %s is taken' % pid)
    s = dict(spec or {})
    if not str(s.get('name') or '').strip(): raise ValueError('a preset needs a name')
    bad = [x for x in (s.get('checked') or []) if x not in ROOM_SEATS]
    if bad: raise ValueError('no such seat: %s' % ', '.join(bad))
    s['checked'] = list(s.get('checked') or ['minerva'])
    s['cap'] = s.get('cap', 2) if s.get('cap', 2) in ROOM_CAPS else 2
    s['roles'] = {k: str(v)[:200] for k, v in (s.get('roles') or {}).items() if k in ROOM_SEATS}
    s['brief'] = str(s.get('brief') or '')[:600]; s['name'] = str(s['name'])[:60]; s['by'] = by
    ROOM_PRESETS[pid] = s
    return pid
