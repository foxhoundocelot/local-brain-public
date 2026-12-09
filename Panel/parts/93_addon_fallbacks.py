# ----------------------------------------------------------------------------- what the core needs from add-ons, when they are off (Dec 4, modular-core)
# The owner's pipelines moved out of Panel\parts into built-in add-ons (Panel\plugins\<id>\parts, loaded by 94_addons.py). A few
# core parts still ask them something; these answers are what the core gets when the add-on is off. An add-on that is on loads
# after this part and replaces them with the real ones (same names).
# game-playtest (90w_room_pull.py): the Eyes seat and the size of pulled files in a seat's prompt
PULL_DOC_MAX, PULL_DOC_ONLINE = 12000, 4000      # characters of a command's file line sent to a local seat / an online seat
def room_eyes_state(): return False, 'Eyes comes with the game-playtest add-on (Plugins page).'
def room_eyes_node(): return None                # no Eyes PC: room_see uses this PC's own vision checker
def room_eyes_describe(p, question): raise RuntimeError('Eyes comes with the game-playtest add-on.')
def room_eyes_call(msgs, max_tokens=700): raise RuntimeError('Eyes comes with the game-playtest add-on.')
def room_eyes_prompt(R): return []
# 3d-asset-pipeline (89t_shape3d.py, 89z_triposg.py): the early-start of 3D jobs on a free card (89zz_gpuslots.py) finds none
def s3d_jobs_txt(): return {}
def tsg_is_prop(name): return False
