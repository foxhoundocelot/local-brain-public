"""Hub-side wiring tests (Claude, Dec 8): Tools/review_queue.py <-> Tools/gemini_bridge/bridge.py round trip. No network."""
import os, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path[:0] = [os.path.join(TOOLS, 'gemini_bridge'), TOOLS]
import bridge         # noqa: E402
import review_queue   # noqa: E402


class Wiring(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = self.tmp.name
        os.environ['LOCALAI_ROOT'] = self.root
        os.environ.pop('LB_REVIEW_QUEUE', None); os.environ.pop('GB_PORT', None)
        cfg = bridge.load_config(self.root)
        self.state = bridge.BridgeState(cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_round_trip(self):
        big = ''.join('line %d of the diff\n' % i for i in range(3000))
        iid = review_queue.enqueue('code_review', 'Review x', 'Please review', files={'diff.patch': big}, root=self.root)
        items = self.state.inbox_list('pending').items
        self.assertEqual([i.id for i in items], [iid])
        env = self.state.inbox_read(iid)
        self.assertEqual(env.item['files'][0]['name'], 'diff.patch')
        got, off = '', 0
        while off is not None:
            page = self.state.inbox_read(iid, file='diff.patch', offset=off)
            got += page.text; off = page.next_offset
        self.assertEqual(got, big)
        r = self.state.reply_submit(iid, 'NO-GO', 'two blockers', findings=[bridge.Finding(severity='blocker', file='a.py', line=3, text='x')], patch='--- a\n+++ b\n')
        self.assertEqual(r.rev, 1)
        rs = review_queue.replies(iid, root=self.root)
        self.assertEqual(rs[0]['verdict'], 'NO-GO'); self.assertEqual(rs[0]['patch_file'], 'r1.patch')
        self.assertEqual([i.id for i in self.state.inbox_list('answered').items], [iid])
        self.assertEqual(self.state.inbox_list('pending').items, [])
        review_queue.archive(iid, root=self.root)
        self.assertEqual([i.id for i in self.state.inbox_list('done').items], [iid])
        with self.assertRaises(ValueError):          # replies only to pending items
            self.state.reply_submit(iid, 'GO', 'late')
        self.assertEqual(self.state.inbox_read(iid, file='diff.patch').location, None)  # still readable from done

    def test_add_staged_and_video(self):
        st = os.path.join(self.root, 'Staged', 'feat-x'); os.makedirs(os.path.join(st, 'files'))
        open(os.path.join(st, 'REVIEW-BRIEF.md'), 'w').write('brief')
        open(os.path.join(st, 'feat-x.patch'), 'w').write('diff')
        open(os.path.join(st, 'files', 'big.py'), 'w').write('not picked')
        iid = review_queue.add_staged(st, root=self.root)
        names = sorted(f['name'] for f in self.state.inbox_read(iid).item['files'])
        self.assertEqual(names, ['REVIEW-BRIEF.md', 'feat-x.patch'])
        clip = os.path.join(self.root, 'clip.mp4'); open(clip, 'wb').write(b'\0' * 10)
        vid = review_queue.enqueue_video_check(clip, 'UNSURE', 'props float?', root=self.root)
        with self.assertRaises(ValueError):          # the video itself is never served
            self.state.inbox_read(vid, file='clip.mp4')
        self.assertEqual(self.state.inbox_read(vid, file='local_notes.txt').text, 'props float?')

    def test_brainstem_rule(self):
        os.makedirs(os.path.join(self.root, 'Staged', 'brainstem'))
        open(os.path.join(self.root, 'Staged', 'brainstem', 'REVIEW-REPLY.md'), 'w').write('ok')
        self.assertEqual(self.state.docs('read', path='Staged/brainstem/REVIEW-REPLY.md').text, 'ok')
        with self.assertRaises(ValueError):
            bridge.safe_path(self.root, 'Brainstem/brainstem.py')


if __name__ == '__main__':
    unittest.main()
