"""kc_video_auto.py - Dec 8 2026. Runs the KC video checker with the AI router choosing who looks at the stills.

    python kc_video_auto.py <recording folder> [any kc_video_check.py option] [--allow-gpu] [--no-agy]

Same as `kc_video_check.py <folder> --vision gemma`, except each sheet of stills goes to ai_router.ask('vision-stills'):
the free Gemma 4 key first, then the video eye on the P40 (only with --allow-gpu, and only when the Callosum board shows the
card free), then a local vision server (KC_VISION_URL), then agy. When one is out, low, down or says 'too many requests',
the next sheet goes to the next one, and the run carries on. Each answer in the raw file ends with '-- answered by <lane>'.
The router paces Gemma by itself, so the 5 s gap is off unless you give --gap.
kc_video_check.py and kc_vision.py are used as they are (nothing in them is changed).
"""
import collections, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ai_router  # noqa: E402

KC_DIR = os.environ.get('KC_VIDEO_DIR') or os.path.join(ai_router.ROOT, 'Tools', 'Unity', 'Helpers', 'KCVideo')
TALLY = collections.Counter()


def routed_ask_sheet(allow_gpu, exclude):
    import kc_vision

    def ask_sheet(backend, sheet_path, step, scripted=False, url=None, timeout=600):
        step_txt = ('%g second' % step) + ('' if step == 1 else 's')
        prompt = kc_vision.SHEET_PROMPT.format(n=6, step=step_txt, scripted=kc_vision.SCRIPTED if scripted else '')
        try:
            r = ai_router.ask('vision-stills', prompt, images=[sheet_path], allow_gpu=allow_gpu, timeout=timeout, exclude=exclude,
                              say=lambda m: print('   (router) ' + m))
        except ai_router.NoLane as e:
            TALLY['nobody'] += 1
            return '', str(e)[:400]
        TALLY[r['lane_name']] += 1
        return r['text'].strip() + '\n-- answered by %s' % r['lane_name'], None
    return ask_sheet


def main(argv):
    allow_gpu = '--allow-gpu' in argv
    exclude = ('agy',) if '--no-agy' in argv else ()
    args = [x for x in argv if x not in ('--allow-gpu', '--no-agy')]
    if '-h' in args or '--help' in args or not args:
        print(__doc__); return 0
    if '--vision' in args:
        v = args[args.index('--vision') + 1] if args.index('--vision') + 1 < len(args) else ''
        if v not in ('agy', 'gemma', 'local'):
            print('kc_video_auto: --vision needs agy, gemma or local (or leave it out to let the router choose).'); return 2
        if v != 'gemma':
            print('kc_video_auto: --vision %s given, so the router is not used (plain kc_video_check run).' % v)
            sys.path.insert(0, KC_DIR)
            import kc_video_check
            sys.argv = [os.path.join(KC_DIR, 'kc_video_check.py')] + args
            return kc_video_check.main()
    else:
        args += ['--vision', 'gemma']
    if '--gap' not in args: args += ['--gap', '0']
    if not os.path.isfile(os.path.join(KC_DIR, 'kc_video_check.py')):
        print('Could not find kc_video_check.py in %s (set KC_VIDEO_DIR).' % KC_DIR); return 2
    sys.path.insert(0, KC_DIR)
    import kc_vision, kc_video_check
    kc_vision.ask_sheet = routed_ask_sheet(allow_gpu, exclude)
    sys.argv = [os.path.join(KC_DIR, 'kc_video_check.py')] + args
    rc = kc_video_check.main()
    if TALLY:
        print('Sheets answered by: ' + ', '.join('%s %d' % kv for kv in TALLY.most_common()))
    try: ai_router.write_status(quiet=True, no_agy=True)
    except Exception: pass
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
