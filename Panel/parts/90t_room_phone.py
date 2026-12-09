# 90t_room_phone.py - the AI Room on the phone (Dec 3 2026, phone app 2.7.6: the Room tab).
# Two phone ops over the normal encrypted phone link, on top of parts\90s_room.py (nothing in the room itself changes):
#   room     {"room", "after"}                     read: new lines, seats, who is answering, pause state, room names
#   room_do  {"action": "say" | "seats" | "pause" | "continue", "room", "text" / "checked"}
# Rules for the phone:
#   - a paired phone is the owner's, so its lines are the owner's (from OWNER_ID), exactly as typed on the hub
#   - paid / plan seats (Claude, Gemini through agy, a paid OpenRouter model) answer a phone only when the hub allows paid
#     answers for phones (the same switch as the phone chat's "Paid": remote_paid + Hybrid mode). Otherwise naming one, or
#     @all with one ticked, is refused before anything is written, and the phone cannot tick one.
#   - room_do is a change op: a look-only phone away from home can read the room but not post
#   - no new rooms, hop cap or Library box from the phone (hub page only)
ROOM_PHONE_LINES = 60                 # lines sent for a first read (after = 0); later reads send only the new ones
ROOM_PHONE_TEXT = 6000                # characters of one line sent to the phone


def phone_room_paid_ok(): return bool(CFG.get('remote_paid')) and hybrid()


def phone_room_view(R, after=0):
    v = room_view(R, after)
    return {'room': v['room'], 'rooms': v['rooms'], 'last': v['last'],
            'lines': [{'id': x['id'], 'ts': x.get('ts', ''), 'from': x.get('from', ''), 'to': x.get('to') or [],
                       'name': ROOM_SEATS[x['from']]['name'] if x.get('from') in ROOM_SEATS else '',
                       'text': str(x.get('text', ''))[:ROOM_PHONE_TEXT]} for x in v['lines'][-ROOM_PHONE_LINES:]],
            'seats': [{k: s.get(k) for k in ('id', 'name', 'paid', 'plan', 'checked', 'on', 'why')} for s in v['seats']],
            'paused': v['paused'], 'why': v['why'], 'held': [ROOM_SEATS[s]['name'] for s in v['held'] if s in ROOM_SEATS],
            'busy': ROOM_SEATS[v['busy']]['name'] if v['busy'] in ROOM_SEATS else '', 'waiting': v['waiting'],
            'plain_to': v['plain_to'], 'paid_ok': phone_room_paid_ok()}


def phone_room_do(a):
    act = a.get('action')
    R = room_get(a.get('room'))
    if act == 'say':
        text = str(a.get('text') or '').strip()
        if not text: return {'error': 'Write something first.'}
        if not phone_room_paid_ok():
            named, everyone = room_mentions(text)
            with ROOM_LOCK: aimed = list(R['checked']) if everyone else named
            paid = [ROOM_SEATS[s]['name'] for s in aimed if s in ROOM_SEATS and room_paid(s)]
            if paid: return {'error': '%s %s a paid seat and paid answers are off for phones (hub: Hybrid mode, and Neurons > Remote door > allow paid). Name a free seat.'
                                      % (' and '.join(paid), 'is' if len(paid) == 1 else 'are')}
        room_say(R, text)
    elif act == 'seats':
        want = [s for s in ROOM_ORDER if s in (a.get('checked') or [])]
        with ROOM_LOCK:
            if not phone_room_paid_ok(): want = [s for s in want if not room_paid(s) or s in R['checked']]   # a phone may not newly tick a paid seat
            R['checked'] = want
        room_save_meta(R)
    elif act == 'pause':
        room_stop(R, 'you'); room_note(R, 'Paused by you (phone). Waiting turns were dropped.')
    elif act == 'continue':
        with ROOM_LOCK:
            held = list(R['held']); R['paused'], R['why'], R['held'], R['hops'] = False, '', [], 0
            if held: room_queue(R, held, ai_from='continue')
    else: return {'error': 'say, seats, pause or continue'}
    try: after = int(a.get('after') or 0)
    except (TypeError, ValueError): after = 0
    return phone_room_view(R, after)


_phone_op_before_room = phone_op
def phone_op(did, op, a):
    if op == 'room':
        try: after = int(a.get('after') or 0)
        except (TypeError, ValueError): after = 0
        try: return phone_room_view(room_get(a.get('room')), after)
        except Exception as e: return {'error': str(e)[:200]}
    if op == 'room_do':
        try: return phone_room_do(a)
        except Exception as e: return {'error': str(e)[:200]}
    return _phone_op_before_room(did, op, a)


PHONE_CHANGES = tuple(PHONE_CHANGES) + ('room_do',)
