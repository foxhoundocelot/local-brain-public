// t_chat_tidy.js - tidy rules for chat answers in Panel/ui/f_artifacts.js (Nov 25): [Checked]/[Saved] lines out of the words,
// HTML written into an answer -> plain words (or an artifact when "Make artifacts" is on), code blocks never touched.
// Run: node C:\LocalAI\Tools\tests\stack-fixes\t_chat_tidy.js
const fs = require('fs'), path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', '..', '..', 'Panel', 'ui', 'f_artifacts.js'), 'utf8');
const a = src.indexOf('  const KEEP = '), b = src.indexOf('  // the steps arrow:');
const tidy = new Function(src.slice(a, b) + '\nreturn tidyText;')();
let ok = 0, bad = 0; const check = (n, c) => { if (c) ok++; else { bad++; console.log('FAIL ' + n); } };
const F = '`' + '`' + '`';
// 1. a normal answer with a tool list at the end
let r = tidy('The P40 is idle at 36 C.\n\n[Checked: cluster_status, services_status]', false);
check('checked removed', r.text === 'The P40 is idle at 36 C.' && r.checked.join('|') === 'cluster_status|services_status');
// 2. saved-to-memory line at the start
r = tidy('[Saved to memory: likes short answers]\n\nOK.', false);
check('saved removed', r.text === 'OK.' && r.saved === 'likes short answers');
// 3. stray HTML in the words -> plain text
r = tidy('Status:\n<div class="section"><h2>Status</h2><div class="detail"><span>Running</span> &bull; Shoulder &amp; arm</div></div>\nRobot is a robot.', false);
check('html stripped', !/<div|<span|<h2/.test(r.text) && /Status/.test(r.text) && /Running/.test(r.text) && /Shoulder & arm/.test(r.text) && /Robot is a robot\./.test(r.text));
// 4. a whole page written straight in, artifacts ON -> artifact block
const page = '<!DOCTYPE html>\n<html><head><title>Cluster Board</title><style>body{}</style></head><body><h1>Hi</h1></body></html>';
r = tidy('Here you go:\n' + page + '\nDone.', true);
check('page -> artifact', r.text.includes(F + 'artifact kind=page title="Cluster Board"') && r.text.includes('<h1>Hi</h1>') && /Done\.$/.test(r.text));
// 5. same page, artifacts OFF -> plain words, no CSS
r = tidy('Here you go:\n' + page + '\nDone.', false);
check('page -> text', !/<|body\{\}/.test(r.text) && /Hi/.test(r.text));
// 6. HTML inside a code block is left alone
let code = 'Use this:\n' + F + 'html\n<div class="x"><p>hi</p></div>\n' + F;
r = tidy(code, false);
check('code untouched', r.text === code && !r.changed);
// 7. an artifact block stays exactly, only the tool list goes
const art = F + 'artifact kind=page title="Board"\n<html><body><div>x</div><p>y</p></body></html>\n' + F;
r = tidy(art + '\n\nA board of the cluster.\n\n[Checked: usage_today]', true);
check('artifact kept', r.text === art + '\n\nA board of the cluster.' && r.checked[0] === 'usage_today');
// 8. <artifact> tag style is kept for the artifact finder
const tag = '<artifact title="T">\n<div><p>a</p></div>\n</artifact>';
r = tidy('x\n' + tag, true);
check('artifact tag kept', r.text === 'x\n' + tag);
// 9. one lone "<" or a single tag is not HTML
r = tidy('If temp < 80 C it is fine. Press <b>Load</b>.', false);
check('lone tag kept', r.text === 'If temp < 80 C it is fine. Press <b>Load</b>.' && !r.changed);
// 10. the real saved answer (cluster overview, Nov 25 18:24): artifact + tool list
const real = fs.readFileSync(path.join(__dirname, 'chat_tidy_sample.txt'), 'utf8');
r = tidy(real, true);
check('real: tool list gone', !/\[Checked:/.test(r.text) && r.checked.length === 4);
check('real: artifact intact', r.text.startsWith(F + 'artifact kind=page') && r.text.includes('</html>\n' + F));
console.log(ok + ' of ' + (ok + bad) + ' checks passed');
process.exit(bad ? 1 : 0);
