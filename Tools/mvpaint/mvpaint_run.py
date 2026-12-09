# mvpaint_run.py (Nov 20, Claude) - step 2 of MV painting, runs in the MV-Adapter venv on the paint PC.
# MV-Adapter ig2mv (SDXL): 6 views of the model painted like the reference picture, drawn over the model's OWN shape
# (control.npy from h3d_mvmaps.py), so every view lines up with the mesh and with the other views.
#   python mvpaint_run.py <job_dir> [--gpu 1] [--steps 30] [--seed 42] [--text "..."]
# job_dir holds control.npy and ref.png (the concept / cut.png, object on white or with alpha); writes view_0..5.png
# and views.jpg (all six in a row). Models are read from D:\MVAdapter\models (sdxl, vae, mvadapter).
import argparse, os, sys, time
os.environ.setdefault('CUDA_DEVICE_ORDER', 'PCI_BUS_ID')   # card numbers = nvidia-smi's
os.environ.setdefault('PYTORCH_CUDA_ALLOC_CONF', 'expandable_segments:True')   # 8 GB cards: less fragmentation
import numpy as np
import torch
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'MV-Adapter'))
from diffusers import AutoencoderKL
from mvadapter.models.attention_processor import DecoupledMVRowColSelfAttnProcessor2_0
from mvadapter.pipelines.pipeline_mvadapter_i2mv_sdxl import MVAdapterI2MVSDXLPipeline
from mvadapter.schedulers.scheduling_shift_snr import ShiftSNRScheduler

M = os.path.join(HERE, 'models')

# Sequential offload (needed on 8 GB cards: SDXL + the adapter are ~7 GB in fp16) moves every module input to the GPU through
# accelerate's send_to_device, which REBUILDS dicts. MV-Adapter catches the reference image's features by writing into the
# empty dict it passes as cross_attention_kwargs["cache_hidden_states"]; a rebuilt copy left the original empty (KeyError
# 'down_blocks.1...processor'). Let empty dicts through as they are.
import accelerate.hooks as _ah
_orig_std = _ah.send_to_device
def _keep_empty(obj, *a, **k):
    if type(obj) is dict:                                  # plain dicts only (model outputs are dataclass-dicts: left to accelerate)
        if not obj: return obj
        sk = k.get('skip_keys') or ()
        if isinstance(sk, str): sk = (sk,)
        return {kk: (vv if kk in sk else _keep_empty(vv, *a, **k)) for kk, vv in obj.items()}
    if type(obj) in (list, tuple):
        return type(obj)(_keep_empty(v, *a, **k) for v in obj)
    return _orig_std(obj, *a, **k)
_ah.send_to_device = _keep_empty


def ref_rgba(path, holes=True):
    """the reference as RGBA: keeps its alpha, else BiRefNet's mask (ref_mask.png beside it, white = object), else keys out
    the white that touches the edge (our cut.png is on white) and, with holes, the closed white pockets inside loops"""
    im = Image.open(path).convert('RGBA'); a = np.array(im)
    if a[..., 3].min() < 250: return im
    mp = os.path.join(os.path.dirname(path), 'ref_mask.png')
    if os.path.isfile(mp):   # Nov 27: the white key still eats white parts touching the edge; the cut-out's own mask doesn't
        m = np.array(Image.open(mp).convert('L'))
        if m.shape == a.shape[:2] and (m > 127).sum() > 0.002 * m.size:
            a[..., 3] = np.where(m > 127, 255, 0).astype(np.uint8)
            print('mvpaint: ref edge from the cut-out mask (ref_mask.png)', flush=True)
            return Image.fromarray(a)
        print('mvpaint: ref_mask.png is empty or not the size of ref.png (%s vs %s) - white key used' % (m.shape, a.shape[:2]), flush=True)
    rgb = a[..., :3].astype(int); white = (rgb.min(-1) > 250)   # Nov 22: was 238 - it ate white/pale surfaces that touch the edge (the care station's
    # white body came through as ragged grey holes, which MV-Adapter then drew as checkered grey blotches on the front and right side)
    h, w = white.shape; bg = np.zeros_like(white); stack = [(0, x) for x in range(w)] + [(h - 1, x) for x in range(w)] + [(y, 0) for y in range(h)] + [(y, w - 1) for y in range(h)]
    while stack:                                            # flood fill from the border through white
        y, x = stack.pop()
        if 0 <= y < h and 0 <= x < w and white[y, x] and not bg[y, x]:
            bg[y, x] = True; stack += [(y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)]
    print('mvpaint: no usable ref_mask.png - the white touching the edge is keyed out', flush=True)
    if holes:
        # Dec 3 (dial-in step 2): the white INSIDE closed loops (a snake's coil, a mug handle, an arch) never touches the edge,
        # stayed in the reference as a white patch and got painted onto the top/bottom views. A closed white pocket is taken
        # as background only when it is flat paper white like the background itself (>= 90% of it at 254+), big enough not
        # to be an eye highlight (0.08% of the picture), small against the object (under 15% of it) and ringed by colour:
        # a white body or label is shaded, so it stays.
        pure = rgb.min(-1) >= 254; obj_n = int((~bg).sum()); seen = bg.copy(); cut = []; kept = 0; rr = max(3, int(round(0.006 * max(h, w))))
        if bg.any() and pure[bg].mean() >= 0.9:
            ys, xs = np.where(white & ~bg)
            for y0, x0 in zip(ys.tolist(), xs.tolist()):
                if seen[y0, x0]: continue
                comp = []; stack = [(y0, x0)]
                while stack:
                    y, x = stack.pop()
                    if 0 <= y < h and 0 <= x < w and white[y, x] and not seen[y, x]:
                        seen[y, x] = True; comp.append((y, x)); stack += [(y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)]
                if len(comp) < max(200, 0.0008 * h * w) or len(comp) > 0.15 * obj_n: continue
                cy, cx = np.array(comp).T
                if pure[cy, cx].mean() < 0.9: continue
                # a hole is ringed by the object's colour. White boards / tiles drawn with fine lines (a flat-drawn house's
                # siding) are ringed by more white / pale grey just past the line: those are surface, not holes.
                y0, y1, x0, x1 = max(cy.min() - rr, 0), min(cy.max() + rr + 1, h), max(cx.min() - rr, 0), min(cx.max() + rr + 1, w)
                sub = np.zeros((y1 - y0 + 2 * rr, x1 - x0 + 2 * rr), bool); sub[cy - y0 + rr, cx - x0 + rr] = True; dil = sub.copy()
                for ax in (0, 1):
                    acc = dil.copy()
                    for sft in range(1, rr + 1): acc |= np.roll(dil, sft, ax) | np.roll(dil, -sft, ax)
                    dil = acc
                ring = (dil & ~sub)[rr:-rr, rr:-rr]
                if ring.any() and (rgb.min(-1)[y0:y1, x0:x1][ring] > 215).mean() > 0.2: kept += 1; continue   # measured Dec 3: holes 0.05-0.15, siding 0.22-0.44
                bg[cy, cx] = True; cut.append(len(comp))
        if kept: print('mvpaint: %d white patch(es) between fine lines left in (drawn white surface, not holes)' % kept, flush=True)
        if cut: print('mvpaint: %d closed white pocket(s) inside the object keyed out too (%s px) - holes in loops/handles' % (len(cut), ', '.join(map(str, cut))), flush=True)
    a[..., 3] = np.where(bg, 0, 255).astype(np.uint8)
    return Image.fromarray(a)


def preprocess(image, size):
    """as MV-Adapter's own: crop to the object, longer side 90% of the frame, centred on 0.5 grey"""
    a = np.array(image); al = a[..., 3] > 0; ys, xs = np.where(al)
    y0, y1, x0, x1 = max(ys.min() - 1, 0), min(ys.max() + 1, a.shape[0]), max(xs.min() - 1, 0), min(xs.max() + 1, a.shape[1])
    c = a[y0:y1, x0:x1]; H, W = c.shape[:2]
    if H > W: W, H = int(W * size * 0.9 / H), int(size * 0.9)
    else: H, W = int(H * size * 0.9 / W), int(size * 0.9)
    c = np.array(Image.fromarray(c).resize((W, H), Image.LANCZOS))
    out = np.zeros((size, size, 4), np.uint8); sh, sw = (size - H) // 2, (size - W) // 2; out[sh:sh + H, sw:sw + W] = c
    f = out.astype(np.float32) / 255; rgb = f[..., :3] * f[..., 3:] + (1 - f[..., 3:]) * 0.5
    return Image.fromarray((rgb * 255).clip(0, 255).astype(np.uint8))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('--gpu', type=int, default=1); ap.add_argument('--steps', type=int, default=30)
    ap.add_argument('--seed', type=int, default=42); ap.add_argument('--guidance', type=float, default=3.0)
    ap.add_argument('--text', default='high quality, clean stylized 3D cartoon game character, smooth bright colours, flat even lighting')
    ap.add_argument('--neg', default='watermark, ugly, deformed, noisy, blurry, low contrast, photorealistic, harsh shadows, specular highlights')
    ap.add_argument('--offload', default='model', choices=['none', 'model', 'sequential'])
    ap.add_argument('--res', type=int, default=0)
    ap.add_argument('--refscale', type=float, default=0.85)   # Nov 20 b: 1.0 leaked front motifs onto the back/top
    ap.add_argument('--holes', default='auto', choices=['auto', 'off'])   # Dec 3: off = keep closed white pockets in the reference
    a = ap.parse_args()
    # Nov 22 v2 (test profile, from the other AI's paint advice): a --text starting with "v2:" switches to
    #   Animagine XL 3.1 as the SDXL base (anime/cel shading prior; D:\\MVAdapter\\models\\animagine), flat-colour prompts,
    #   guidance 4.2 if left at 3, and a light bilateral pass on the views (flattens SDXL's soft shading into colour blocks).
    #   Anything else = v1 exactly as before (the auto loop sends no text).
    # Nov 22 round 1 result: Animagine drew Amphora's back dark teal with blurry green sides and a face on the top view (it
    # weakens MV-Adapter's view consistency), so it is now only behind "v2a:". "v2:" = the SDXL base, v1 prompts and
    # guidance, plus the per-view reference strength below.
    _t = a.text.strip().lower()
    V2 = _t.startswith('v2:') or _t.startswith('v2a:')
    V2A = _t.startswith('v2a:')
    if V2 and not V2A:
        a.text = a.text.strip()[3:].strip() or ap.get_default('text')
    base = None
    if V2A:
        a.text = a.text.strip()[1:]
        rest = a.text.strip()[3:].strip()
        a.text = rest or 'flat color, cel shaded, anime style game asset, unlit diffuse albedo, clean color blocks, crisp edges, plain smooth back'
        a.neg = ('photorealistic, realistic, 3d render, harsh shadows, specular highlights, glossy, reflections, ambient occlusion, '
                 'faded, washed out, low saturation, grey, noisy, blurry, watermark, text, emblem on back, extra logo, face on back')
        if abs(a.guidance - 3.0) < 1e-6: a.guidance = 4.2
        base = os.path.join(M, 'animagine')
        if not os.path.isfile(os.path.join(base, 'DOWNLOAD_OK.txt')):
            print('mvpaint: v2 asked but Animagine is not downloaded - using the SDXL base', flush=True); base = None
    t0 = time.time(); dev = 'cuda:%d' % a.gpu; dt = torch.float16
    ctl = np.load(os.path.join(a.job, 'control.npy')).astype(np.float32); n, res = ctl.shape[0], ctl.shape[1]
    if a.res and a.res != res:
        import torch.nn.functional as F
        ctl = F.interpolate(torch.from_numpy(ctl).permute(0, 3, 1, 2), size=(a.res, a.res), mode='nearest').permute(0, 2, 3, 1).numpy(); res = a.res
    vae = AutoencoderKL.from_pretrained(os.path.join(M, 'vae'), torch_dtype=dt)
    if V2 and base:
        pipe = MVAdapterI2MVSDXLPipeline.from_pretrained(base, vae=vae, torch_dtype=dt)
        print('mvpaint: v2 - Animagine XL 3.1 base, guidance %g, ref %g' % (a.guidance, a.refscale), flush=True)
    else:
        pipe = MVAdapterI2MVSDXLPipeline.from_pretrained(os.path.join(M, 'sdxl'), vae=vae, variant='fp16', torch_dtype=dt)
    pipe.scheduler = ShiftSNRScheduler.from_scheduler(pipe.scheduler, shift_mode='interpolated', shift_scale=8.0)
    if V2 and n == 6:
        # v2: per-view reference strength. The reference picture is fed into all 6 views equally, so flat backs/sides copy
        # the front's high-contrast details (the care station's dark screen showed up as checkered blotches on its right side,
        # Amphora's chevron on its back). Views: front, right, back, left, top, bottom.
        PV = [1.0, 0.8, 0.6, 0.8, 0.75, 0.5]
        _orig_call = DecoupledMVRowColSelfAttnProcessor2_0.__call__
        import functools
        # wraps(): diffusers drops every cross_attention_kwarg that isn't in the processor's __call__ signature, and a bare
        # (*args, **kw) wrapper made it drop num_views/ref_scale/... (einops error in round 2's first try)
        @functools.wraps(_orig_call)
        def _pv_call(self, attn, hidden_states, *args, **kw):
            rs = kw.get('ref_scale')
            if rs is not None and not torch.is_tensor(rs) and hidden_states.shape[0] % 6 == 0:
                b = hidden_states.shape[0]
                kw['ref_scale'] = (torch.tensor(PV, device=hidden_states.device, dtype=hidden_states.dtype) * float(rs)).repeat(b // 6).view(b, 1, 1)
            return _orig_call(self, attn, hidden_states, *args, **kw)
        DecoupledMVRowColSelfAttnProcessor2_0.__call__ = _pv_call
        print('mvpaint: v2 - per-view reference strength %s' % PV, flush=True)
    pipe.init_custom_adapter(num_views=n, self_attn_processor=DecoupledMVRowColSelfAttnProcessor2_0)
    pipe.load_custom_adapter(os.path.join(M, 'mvadapter'), weight_name='mvadapter_ig2mv_sdxl.safetensors')
    pipe.to(dtype=dt); pipe.cond_encoder.to(device=dev, dtype=dt)
    if a.offload == 'model': pipe.enable_model_cpu_offload(gpu_id=a.gpu)
    elif a.offload == 'sequential': pipe.enable_sequential_cpu_offload(gpu_id=a.gpu)
    else: pipe.to(dev)
    pipe.enable_vae_slicing(); pipe.enable_vae_tiling()
    # 8 GB cards (2060 Super / 5060): the feed-forward layers of 12 latents at once were the peak (OOM by ~300 MB);
    # running them in chunks trades a little speed for a lot of memory
    nchunk = 0
    for mod in pipe.unet.modules():
        if hasattr(mod, 'set_chunk_feed_forward'): mod.set_chunk_feed_forward(16, 1); nchunk += 1   # 16 tokens at a time (token counts at 640-768 px divide by 16)
    print('mvpaint: feed-forward chunking on %d blocks' % nchunk, flush=True)
    control = torch.from_numpy(ctl).permute(0, 3, 1, 2).to(dev, dt)
    cut = ref_rgba(os.path.join(a.job, 'ref.png'), holes=a.holes != 'off')
    try:   # Dec 3 (dial-in step 1): warn when the concept is flat 2D ink art (check_concept.py travels in the pack beside this file)
        sys.path.insert(0, a.job); import check_concept
        cc = check_concept.measure(cut, mask=np.array(cut)[..., 3] > 127)
        print('mvpaint: concept check: %s (%s)' % (cc['verdict'], cc['why']), flush=True)
        if check_concept.warning(cc): print('mvpaint: WARNING ' + check_concept.warning(cc), flush=True)
    except Exception as e: print('mvpaint: no concept check (%s)' % e, flush=True)
    ref = preprocess(cut, res); ref.save(os.path.join(a.job, 'ref_in.png'))
    print('mvpaint: loaded in %.0f s, drawing %d views at %d px on %s' % (time.time() - t0, n, res, torch.cuda.get_device_name(a.gpu)), flush=True)
    t1 = time.time()
    prog = os.path.join(a.job, 'progress.txt'); calls = [0]
    with open(prog, 'w') as f: f.write('loaded %.0f s, %d steps\n' % (t1 - t0, a.steps))
    def tick(mod, args):
        calls[0] += 1
        with open(prog, 'a') as f: f.write('unet call %d at %.0f s\n' % (calls[0], time.time() - t1))
    pipe.unet.register_forward_pre_hook(tick)
    imgs = pipe(a.text, height=res, width=res, num_inference_steps=a.steps, guidance_scale=a.guidance, num_images_per_prompt=n,
                control_image=control, control_conditioning_scale=1.0, reference_image=ref, reference_conditioning_scale=a.refscale,
                negative_prompt=a.neg, generator=torch.Generator(device='cpu').manual_seed(a.seed)).images
    if V2A:
        try:
            import cv2
            imgs = [Image.fromarray(cv2.bilateralFilter(np.array(im.convert('RGB')), 7, 35, 35)) for im in imgs]
            print('mvpaint: v2 - bilateral flat-colour pass on the views', flush=True)
        except Exception as e: print('mvpaint: v2 - no bilateral pass (%s)' % e, flush=True)
    for i, im in enumerate(imgs): im.save(os.path.join(a.job, 'view_%d.png' % i))
    row = Image.new('RGB', (res * n, res)); [row.paste(im, (i * res, 0)) for i, im in enumerate(imgs)]; row.save(os.path.join(a.job, 'views.jpg'), quality=88)
    print('mvpaint: done in %.0f s (%.0f s drawing), peak GPU memory %.1f GB' % (time.time() - t0, time.time() - t1, torch.cuda.max_memory_allocated(a.gpu) / 1e9), flush=True)


if __name__ == '__main__':
    main()
