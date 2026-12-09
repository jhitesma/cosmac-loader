// Tests for site/readback.js with a fake speech engine.
//   node tests/site_readback_test.js
'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const R = require(path.join(__dirname, '..', 'site', 'readback.js'));

class Utter { constructor(text) { this.text = text; } }
class FakeSynth {
  constructor(opt = {}) { this.said = []; this.silent = opt.silent; }
  speak(u) { this.said.push(u.text); if (!this.silent) setTimeout(() => u.onend(), 1); }
  cancel() { this.cancelled = (this.cancelled || 0) + 1; }
}

const tests = [];
const test = (name, fn) => tests.push([name, fn]);

test('hex is spoken digit by digit, letters plain or phonetic', () => {
  assert.equal(R.words('F8'), 'F, eight');
  assert.equal(R.words('0A'), 'zero, A');
  assert.equal(R.words('BD', true), 'bravo, delta');
  assert.equal(R.words('7F00'), 'seven, F, zero, zero');
});

test('address only when asked, or at a jump', () => {
  assert.deepEqual(R.phrases(0x001A, 0xC4, { address: true }), ['address, zero, zero, one, A', 'see, four']);
  assert.deepEqual(R.phrases(0x001A, 0xC4, {}), ['see, four']);
  assert.deepEqual(R.phrases(0x7F00, 0x00, { jump: true, phonetic: true }), ['address, seven, foxtrot, zero, zero', 'zero, zero']);
  assert.deepEqual(R.phrases(0x12, 0xF8, { address: true, width: 2 }), ['address, one, two', 'F, eight']);
});

test('play reads every item in order, then stops', async () => {
  const s = new FakeSynth(), rd = new R.Reader(s, Utter);
  const items = [['a', 'b'], ['c'], ['d']];
  let i = 0;
  await rd.play({ current: () => items[i] || null, advance: () => ++i < items.length, gapMs: 1, partMs: 1 });
  assert.deepEqual(s.said, ['a', 'b', 'c', 'd']);
  assert.equal(rd.on, false);
});

test('stop ends play at once, even mid-pause', async () => {
  const s = new FakeSynth(), rd = new R.Reader(s, Utter);
  let i = 0;
  const p = rd.play({ current: () => ['x'], advance: () => { i++; return true; }, gapMs: 60000, partMs: 1 });
  await new Promise(r => setTimeout(r, 20));
  rd.stop();
  await p;
  assert.deepEqual(s.said, ['x']);
  assert.equal(i, 0, 'stopped before moving on');
});

test('an engine that never says it finished does not hang the reader', async () => {
  const s = new FakeSynth({ silent: true }), rd = new R.Reader(s, Utter);
  let i = 0;
  const t0 = Date.now();
  await rd.play({ current: () => ['x'], advance: () => ++i < 2, gapMs: 1, partMs: 1, rate: 100 });
  assert.equal(s.said.length, 2);
  assert.ok(Date.now() - t0 < 5000);
});

(async () => {
  let failed = 0;
  for (const [name, fn] of tests) {
    try { await fn(); console.log(`ok   ${name}`); }
    catch (e) { failed++; console.log(`FAIL ${name}\n${e.stack}`); }
  }
  process.exit(failed ? 1 : 0);
})();
