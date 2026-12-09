# 90f_lanes_ui.py - "Cluster work" card on the Neurons page (Nov 23, code chat; handoff task C): the runner lanes (one per PC, plus
# the free lane for quick reads) and the Blender script job queue (89s_blendjobs.py). Read-only: it only shows what is going on.
# Page script ui\x_lanes.js polls GET /api/x/lanes every 3 s while the Neurons page is open.

def lanes_ui_state():
    r = {'runner': runner_state(), 'blendjobs': None, 'gpus': None, 'at': now()}
    try: r['gpus'] = gpuslots_state()                    # 89zz_gpuslots.py: one row per card
    except Exception as e: r['gpus'] = {'error': str(e)[:200]}
    try: r['blendjobs'] = sj_state()
    except Exception as e: r['blendjobs'] = {'error': str(e)[:200]}
    return r


ext_route('GET', '/api/x/lanes', lambda h, q: lanes_ui_state())
ext_route('GET', '/x/lanes.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_lanes.js')))
ext_page_script('/x/lanes.js')
