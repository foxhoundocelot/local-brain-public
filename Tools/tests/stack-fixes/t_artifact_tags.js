// t_artifact_tags.js - the chat page's artifact finder (Panel/ui/f_artifacts.js) accepts ```artifact blocks AND <artifact> tags.
// Run: node C:\LocalAI\Tools\tests\stack-fixes\t_artifact_tags.js
const fs = require('fs'), path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', '..', '..', 'Panel', 'ui', 'f_artifacts.js'), 'utf8');
const a = src.indexOf('  const BLOCK = '), b = src.indexOf('  async function processMsg');
const findArts = new Function(src.slice(a, b) + '\nreturn findArts;')();
let ok = 0, bad = 0;
function check(name, cond) { if (cond) { ok++; } else { bad++; console.log('FAIL ' + name); } }
const F = '`' + '`' + '`';
// 1. the normal fence
let r = findArts('Here:\n' + F + 'artifact kind=page title="Board"\n<h1>x</h1>\n' + F + '\nDone.');
check('fence found', r.length === 1 && r[0].style === 'fence' && r[0].content === '<h1>x</h1>');
// 2. tag style, like the Robot answer
let txt = 'Status:\n<artifact title="Robot status">\n<html><body><div>Running</div></body></html>\n</artifact>\nRobot is a robot.';
r = findArts(txt);
check('tag found', r.length === 1 && r[0].style === 'tag');
check('tag kind guessed page', / kind=page/.test(r[0].head));
check('tag title kept', /title="Robot status"/.test(r[0].head));
check('tag content', r[0].content === '<html><body><div>Running</div></body></html>');
check('words after kept', txt.slice(r[0].at + r[0].all.length).trim() === 'Robot is a robot.');
// 3. tag inside a ```html fence: the fence goes too
txt = 'A:\n' + F + 'html\n<artifact type="text/html" title="T">\n<p>hi</p>\n</artifact>\n' + F + '\nB';
r = findArts(txt);
check('fenced tag swallows fence', r.length === 1 && txt.slice(0, r[0].at) === 'A:\n' && txt.slice(r[0].at + r[0].all.length) === '\nB');
// 4. kind given in the tag wins; markdown guessed as doc
r = findArts('<artifact kind=sheet title="S">\na,b\n1,2\n</artifact>');
check('kind kept', r.length === 1 && / kind=sheet/.test(' ' + r[0].head) && !/kind=page/.test(r[0].head));
r = findArts('<artifact title="Notes">\n# Plan\n- one\n</artifact>');
check('markdown -> doc', / kind=doc/.test(r[0].head));
// 5. both styles in one answer, in order
r = findArts('<artifact title="One">\n<b>1</b>\n</artifact>\nand\n' + F + 'artifact kind=doc title="Two"\n# 2\n' + F);
check('both, in order', r.length === 2 && r[0].style === 'tag' && r[1].style === 'fence');
// 6. plain text that only mentions artifacts: nothing
check('no false hit', findArts('Turn on Make artifacts to get a page.').length === 0);
console.log(ok + ' of ' + (ok + bad) + ' checks passed');
process.exit(bad ? 1 : 0);
