# ----------------------------------------------------------------------------- side paint v2 (Nov 17, Claude - playtest / humans-faces chat)
# Why: side_paint (45_night_backups_review.py, left as it was) gives the views model a clay render of the finished shape plus the
# front picture and asks it to paint the clay. On the anteater (sp-anteater-1, Nov 17 07:36-08:01) the 4-step model ignored the
# clay both times and simply redrew the front picture, so nothing could be applied. v2:
#   - the picture STARTS from the clay render (denoise below 1), so the outline, pose and camera cannot move;
#   - each view is described by what the clay really shows: for a job drawn from a side profile ("side" in Jobs.txt) the
#     clay "left/right" views are the creature's face and its rear, not its sides;
#   - the clay camera matches h3d_texmesh exactly (h3d_sideref v2 gets the front picture);
#   - it runs on a Neuron with Qwen-Image-Edit (1-2 min a view) and only falls back to the P40 here (~10 min).
# Runner task (Claude-Tasks\in\<name>.json):
#   {"tool": "side_paint2", "name": "anteater", "faces": "left", "apply": false}
#     keys     views to paint (default left, right)
#     faces    jobs drawn from a side profile: which edge of cut.png the creature's FACE points to ("left" / "right")
#     views    {"left": "...", ...} your own words for "seen from ___" (overrides faces)
#     denoise  how far the paint may move from the clay (default 0.72; lower = closer to the clay, greyer)
#     steps    sampler steps (default 6), seed, note (added to the prompt), local (true = the P40 here, not a Neuron)
#     apply    copies <key>_paint.png in as the job's <key>.png and clears its build so the queue rebuilds it within a minute
# Files: Queue\State\<name>\local_try\clay_<key>.png, <key>_paint.png, clay_view.txt (which sides the camera used).
SP2_WORDS = {'left': "its LEFT side: a straight side profile, it faces the LEFT edge of the picture",
             'right': "its RIGHT side: a straight side profile, it faces the RIGHT edge of the picture",
             'back': 'directly BEHIND: its back faces the camera and its face is hidden, so do not draw a face',
             'front': 'directly in FRONT: it looks straight at the camera'}
SP2_REAR = 'directly BEHIND: we see its back, its rear and the back of its head; its face is hidden, so do not draw any face or eyes'
SP2_FACE = 'directly in FRONT, face-on: its face looks straight at the camera'
SP2_PROMPT = ('Picture 1 is a grey clay model of the creature in Picture 2, seen from %s. Paint the clay model in Picture 1 with the '
              'colours, markings, materials and smooth 3D cartoon render style of Picture 2. Keep the exact shape, outline, pose, size, '
              'position and camera angle of Picture 1: do not turn it, do not redraw it, do not add, remove or move any part. '
              'Nothing stays grey. Plain pure white background, no floor, no shadow, no text. %s')
SP2_CLEAR = ('build.done', 'build.claim', 'buildjob.json', 'remote.built', 'remote.log', 'build.failed', 'claude_review.json',
             'claude_review.tries', 'claude_review.failed', 'mesh_check.json', 'needs_review.txt', 'approved.txt',
             'fails.txt', 'engine_tries.txt', 'node_fails.json', 'pictries.txt', 'mv.fails')      # Nov 22 (audit K6)


def sp2_wf(clay, ref, seed, prefix, prompt, denoise, steps, unet, lora):
    """Qwen-Image-Edit with two pictures: 1 = the clay render (also the starting latent), 2 = the front picture (colours)"""
    wf = {
     "1": {"class_type": "UNETLoader", "inputs": {"unet_name": unet, "weight_dtype": "default"}},
     "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": lora, "strength_model": 1.0}},
     "3": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["2", 0], "shift": 3.1}},
     "4": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
     "5": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
     "6": {"class_type": "LoadImage", "inputs": {"image": clay}},
     "13": {"class_type": "LoadImage", "inputs": {"image": ref}},
     "7": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["4", 0], "prompt": prompt, "vae": ["5", 0], "image1": ["6", 0], "image2": ["13", 0]}},
     "8": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["4", 0], "prompt": "", "vae": ["5", 0], "image1": ["6", 0], "image2": ["13", 0]}},
     "9": {"class_type": "VAEEncode", "inputs": {"pixels": ["6", 0], "vae": ["5", 0]}},
     "10": {"class_type": "KSampler", "inputs": {"model": ["3", 0], "positive": ["7", 0], "negative": ["8", 0], "latent_image": ["9", 0],
                                                 "seed": int(seed), "steps": int(steps), "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple",
                                                 "denoise": float(denoise)}},
     "11": {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["5", 0]}},
     "12": {"class_type": "SaveImage", "inputs": {"images": ["11", 0], "filename_prefix": prefix}}}
    return wf


def sp2_node(wf, images, out, label, say, timeout=20 * 60):
    """like node_edit (75_studio_inventory_files.py) but sends our own workflow and both pictures; None when no Neuron could"""
    for nid, nname in edit_nodes():
        jid = 'edit-%s-%d' % (re.sub(r'[^\w-]', '', label)[:40], int(time.time() * 1000) % 10 ** 9)
        ev = threading.Event()
        with PIC_LOCK:
            if nid in PIC_NODE: continue
            EDIT_WAIT[jid] = {'nid': nid, 'out': out, 'ev': ev, 'err': '', 'secs': None}
            PIC_NODE[nid] = {'job': jid, 'name': label, 'node': nname, 'at': time.time(), 'edit': True}
        try:
            node_cmd(nid, 'draw_picture', {'job': jid, 'name': re.sub(r'[^\w-]', '', label)[:60], 'workflow': wf, 'images': images})
            say('%s is painting %s' % (nname, label))
            t0 = time.time()
            while not ev.wait(5):
                live = NODES.get(nid)
                if time.time() - t0 > timeout: raise RuntimeError('no picture after %d min' % (timeout // 60))
                if not node_online(live) and time.time() - (live or {}).get('t', 0) > 120: raise RuntimeError('went offline')
            w = EDIT_WAIT.get(jid) or {}
            if w.get('err'): raise RuntimeError(w['err'])
            PIC_STATS['done'] += 1; PIC_STATS['last'] = '%s by %s (side paint 2)' % (label, nname)
            return nname
        except Exception as e:
            PIC_STATS['failed'] += 1; PIC_STATS['error'] = '%s: %s' % (label, str(e)[:200])
            say('%s could not: %s' % (nname, str(e)[:200]))
        finally:
            with PIC_LOCK:
                EDIT_WAIT.pop(jid, None)
                if (PIC_NODE.get(nid) or {}).get('job') == jid: PIC_NODE.pop(nid, None)
    return None


def side_paint2(req):
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(req.get('name') or ''))
    d = J(QUEUE, 'State', name); outd = J(d, 'local_try')
    if not name or not os.path.isdir(d): raise RuntimeError('No queue job called %s.' % name)
    keys = [k for k in (req.get('keys') or ('left', 'right')) if k in SP2_WORDS]
    if not keys: raise RuntimeError('No views asked for (left, right, back or front).')
    shape, front = J(d, 'clean.glb'), J(d, 'cut.png')
    if not os.path.isfile(shape): raise RuntimeError('%s has no 3D shape yet (clean.glb).' % name)
    if not os.path.isfile(front): raise RuntimeError('No front picture (cut.png) for %s yet.' % name)
    job = next((j for j in queue_jobs() if j['name'] == name), {}) or {}
    views = {k: str(v)[:300] for k, v in (req.get('views') or {}).items() if k in SP2_WORDS}
    faces = str(req.get('faces') or '').lower()
    if faces in ('left', 'right'):
        rear, face = ('left', 'right') if faces == 'left' else ('right', 'left')     # the clay "left" camera sits on cut.png's right-hand side
        views.setdefault(rear, SP2_REAR); views.setdefault(face, SP2_FACE)
    elif job.get('view') == 'side' and any(k in ('left', 'right') and k not in views for k in keys):
        raise RuntimeError('%s was drawn from a side profile: its clay "left/right" are its face and its rear. Say which edge of cut.png '
                           'its face points to ("faces": "left" or "right") or give "views".' % name)
    denoise = min(0.95, max(0.3, float(req.get('denoise') or 0.72))); steps = min(20, max(2, int(req.get('steps') or 6)))
    note = str(req.get('note') or '')[:600]; seed = int(req.get('seed') or 5151)
    log = []
    def say(m): log.append('%s  %s' % (now(), m)); plog('side paint 2 %s: %s' % (name, m))
    os.makedirs(outd, exist_ok=True)
    blender = find_blender()
    if not blender: raise RuntimeError('Blender was not found.')
    code, out = run_logged([blender, '-b', '--factory-startup', '--python-exit-code', '1', '--python', J(TOOLS, 'h3d_sideref.py'), '--',
                            shape, J(outd, 'clay'), ','.join(keys), '1024', front], TOOLS, 1800)
    clays = {k: J(outd, 'clay_%s.png' % k) for k in keys}
    if code != 0 or not all(os.path.isfile(f) for f in clays.values()):
        raise RuntimeError('Blender could not render the shape: %s' % out[-600:])
    how = next((l[len('h3d_sideref: '):] for l in out.splitlines() if l.startswith('h3d_sideref: h3d_texmesh') or l.startswith('h3d_sideref: fixed')), '')
    say('clay rendered (%s)' % how)
    with open(front, 'rb') as f: ref_b64 = base64.b64encode(f.read()).decode('ascii')
    made = []; t00 = time.time()
    pack = {f['what']: f['name'] for f in VIEW_PACK}
    for i, k in enumerate(keys):
        prompt = (SP2_PROMPT % (views.get(k) or SP2_WORDS[k], note)).strip()
        dst = J(outd, k + '_paint.png'); label = '%s_%s_sp2' % (name, k); t0 = time.time(); who = None
        clay_in, ref_in = 'lb_sp2_%s_%s.png' % (name, k), 'lb_sp2_%s_front.png' % name
        if not req.get('local'):
            with open(clays[k], 'rb') as f: clay_b64 = base64.b64encode(f.read()).decode('ascii')
            wf = sp2_wf(clay_in, ref_in, seed + i, 'neuron/%s' % label, prompt, denoise, steps, EDIT_MODEL, EDIT_LORA)
            who = sp2_node(wf, {clay_in: clay_b64, ref_in: ref_b64}, dst, label, say)
        if not who:                                  # no Neuron free (or asked for the P40): the views model on this PC
            if not viewpack_state()['ready']: raise RuntimeError('No Neuron could paint it and the views pack is not installed here.')
            need_p40('side paint 2 for %s' % name)
            for _ in range(90):
                if port_open(8188): break
                time.sleep(2)
            else: raise RuntimeError('ComfyUI did not come up within 3 minutes.')
            os.makedirs(J(COMFY_DIR, 'input'), exist_ok=True)
            shutil.copyfile(clays[k], J(COMFY_DIR, 'input', clay_in)); shutil.copyfile(front, J(COMFY_DIR, 'input', ref_in))
            wf = sp2_wf(clay_in, ref_in, seed + i, 'paint2/%s' % label, prompt, denoise, steps,
                        pack['the picture-editing model'], pack['the 4-step speed-up'])
            f = comfy_wait(comfy_submit(wf), 45, want=''); shutil.copyfile(f, dst); who = 'this PC (P40)'
        usage_add('local', 'pictures')
        made.append({'file': k + '_paint.png', 'clay': 'clay_%s.png' % k, 'by': who, 'minutes': round((time.time() - t0) / 60, 1),
                     'view': views.get(k) or SP2_WORDS[k]})
        say('%s painted by %s in %.1f min' % (k, who, (time.time() - t0) / 60))
    res = {'folder': outd, 'made': made, 'camera': how, 'denoise': denoise, 'steps': steps, 'minutes': round((time.time() - t00) / 60, 1),
           'applied': False, 'log': log}
    if req.get('apply'):
        old = J(d, 'old', time.strftime('%Y%m%d-%H%M%S') + '-sidepaint2'); os.makedirs(old, exist_ok=True)
        for k in keys:
            if os.path.isfile(J(d, k + '.png')): shutil.move(J(d, k + '.png'), J(old, k + '.png'))
            shutil.copyfile(J(outd, k + '_paint.png'), J(d, k + '.png'))
        # every build marker goes, claims included: a JSON build.claim left behind makes Run-Queue wait silently (notes 09:25)
        moved = [fn for fn in SP2_CLEAR if os.path.isfile(J(d, fn))]
        for fn in moved: shutil.move(J(d, fn), J(old, fn))
        say('applied %s; moved %s to %s; the queue rebuilds it on its next pass' % (', '.join(keys), ', '.join(moved) or 'nothing', old))
        res.update(applied=True, old=old)
    return res


ext_runner_tool('side_paint2', side_paint2)
