# video_check.py - the layered video check in one command: the local video eye watches a game test run's clips (free, on
# this PC), and only the clips it flags go on to the last checker.
#
#   python video_check.py C:\LocalAI\Claude-Tasks\kz44-video                       local only (last = none)
#   python video_check.py <folder> --last review-queue                              flagged clips -> Gemini's Review Queue
#   python video_check.py <folder> --last agy                                       flagged clips -> Gemini via Antigravity
#   python video_check.py <folder> --reuse --last review-queue                      no new local run: send what it flagged last time
#
# Uses the best local setup from the Dec 8 kz44 bench: the KC-tuned question plus a 2 fps look at the minimap corner
# (--no-hud turns that off). The last checker: --last, else LB_VIDEO_LAST, else Panel\video-eye.json {"last": ...}, else none.
# The report is the same as video_bench.py's (needs the folder's video\gemini_raw.txt for now).
# Dec 8 2026, video-eye branch.
import argparse, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import video_bench, video_eye, video_layers  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description='Layered video check: local video eye first, flagged clips on to a last checker.')
    ap.add_argument('folder')
    ap.add_argument('--last', choices=video_layers.LASTS, help='none (default), review-queue or agy')
    ap.add_argument('--model'); ap.add_argument('--only', nargs='*'); ap.add_argument('--max-clips', type=int, default=0)
    ap.add_argument('--prompt', choices=video_bench.PROMPTS, default='tuned')
    ap.add_argument('--no-hud', action='store_true', help='skip the extra look at the minimap corner')
    ap.add_argument('--hud-crop', default='', metavar='X,Y,W,H', help='minimap corner as fractions (default %s)'
                    % ','.join('%g' % t for t in video_eye.HUD_CROP))
    ap.add_argument('--reuse', action='store_true', help='no new local run: use the answers from the last one')
    a = ap.parse_args(argv)
    try:
        last, src = video_layers.last_setting(a.last)
        print('Last checker: %s (%s)' % (last, src), flush=True)
        outp, rep = video_bench.run(a.folder, a.model, a.max_clips, 1.0, a.reuse, a.only, a.prompt,
                                    None if a.no_hud else a.hud_crop, last)
        tail = rep.split('## Last checker', 1)
        print(('## Last checker' + tail[1].split('\nMatching rule', 1)[0]) if len(tail) > 1 else '')
        print('Full report: %s' % outp)
        return 0
    except (video_eye.EyeError, video_layers.LayerError) as e:
        print(str(e)); return 2


if __name__ == '__main__':
    sys.exit(main())
