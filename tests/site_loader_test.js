// Tests for site/loader.js and site/stk500.js against fake hardware: a fake
// bridge firmware (docs/PROTOCOL.md section 4) and a fake STK500v1 bootloader.
//   node tests/site_loader_test.js DATA.json             unit tests
//   node tests/site_loader_test.js DATA.json CASES.json  prints results for test_site.py
// DATA.json is cosmac_loader.site.web_data().
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const L = require(path.join(__dirname, '..', 'site', 'loader.js'));
const S = require(path.join(__dirname, '..', 'site', 'stk500.js'));
const P = require(path.join(__dirname, '..', 'site', 'program.js'));

const W = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const LD = L.makeLoader(W);

/* Byte queue shared by the fakes: read(n, ms) and readLine(ms) as WebPort. */
class FakePort {
  constructor() { this.out = []; this.isOpen = false; this.log = []; }
  async open(baud) { this.baud = baud; this.isOpen = true; this.out = []; this.onOpen && this.onOpen(); }
  async close() { this.isOpen = false; }
  flushInput() { this.out = []; }
  async setSignals(s) { this.log.push(['sig', s]); this.onSignals && this.onSignals(s); }
  async read(n, ms) {
    if (this.out.length < n) throw new L.LoadError(`no answer from the board (read ${n}, have ${this.out.length})`);
    return Uint8Array.from(this.out.splice(0, n));
  }
  async readLine(ms) {
    const i = this.out.indexOf(10);
    if (i < 0) throw new L.LoadError('no answer from the board (line)');
    return String.fromCharCode(...this.out.splice(0, i + 1)).trim();
  }
}

/* The bridge firmware: answers I/T/D/W/Q and records what went on the wire. */
class FakeBridge extends FakePort {
  constructor(opt = {}) { super(); this.wire = []; this.timings = []; this.waits = []; this.q = opt.q || (() => 0); this.ident = opt.ident ?? 'cosmac-loader 1'; this.nq = 0; }
  async write(b) {
    assert.ok(this.isOpen, 'write to a closed port');
    assert.equal(this.baud, 115200);
    const a = Array.from(b);
    const c = String.fromCharCode(a[0]);
    if (c === 'I') { if (this.ident) this.out.push(...Buffer.from(this.ident + '\r\n')); }
    else if (c === 'T') { assert.equal(a.length, 5); this.timings.push([a[1] | a[2] << 8, a[3] | a[4] << 8]); this.out.push(0x4B); }
    else if (c === 'D') { assert.ok(a[1] >= 1 && a[1] <= 64 && a.length === a[1] + 2, 'bad D'); this.wire.push(...a.slice(2)); this.out.push(0x4B); }
    else if (c === 'W') { this.waits.push(a[1] | a[2] << 8); this.out.push(0x4B); }
    else if (c === 'Q') { this.out.push(this.q(this.nq++, this.wire.length) ? 0x31 : 0x30); }
    else assert.fail(`unknown bridge command ${c}`);
  }
}

/* An ATmega328P bootloader: answers only after a DTR reset, at its own baud. */
class FakeBoot extends FakePort {
  constructor(opt = {}) { super(); this.baudNeeded = opt.baud || 115200; this.sig = opt.sig || [0x1E, 0x95, 0x0F]; this.flash = new Uint8Array(32768).fill(0xFF); this.inBoot = false; this.addr = 0; this.corrupt = opt.corrupt; }
  onSignals(s) { if (s.dataTerminalReady === false) this.wasLow = true; else if (this.wasLow && s.dataTerminalReady) this.inBoot = true; }
  async write(b) {
    const a = Array.from(b);
    if (!this.inBoot || this.baud !== this.baudNeeded) return;       // a running sketch, or garbage at the wrong speed
    assert.equal(a[a.length - 1], 0x20, 'every STK500 command ends with CRC_EOP');
    const ok = (...d) => this.out.push(0x14, ...d, 0x10);
    switch (a[0]) {
      case 0x30: case 0x50: case 0x51: ok(); if (a[0] === 0x51) this.inBoot = false; break;
      case 0x75: ok(...this.sig); break;
      case 0x55: this.addr = (a[1] | a[2] << 8) * 2; ok(); break;
      case 0x64: {
        const n = a[1] << 8 | a[2];
        assert.equal(a[3], 0x46); assert.equal(n, 128); assert.equal(this.addr % 128, 0);
        this.flash.set(a.slice(4, 4 + n), this.addr);
        if (this.corrupt === this.addr) this.flash[this.addr] ^= 1;
        ok(); break;
      }
      case 0x74: ok(...this.flash.slice(this.addr, this.addr + (a[1] << 8 | a[2]))); break;
      default: assert.fail(`unexpected STK500 command ${a[0].toString(16)}`);
    }
  }
}

const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const quiet = () => {};

test('bridge: identify, then a load puts stage 2 and the records on the wire', async () => {
  const br = new L.Bridge(new FakeBridge({ q: () => 0 }), W);
  assert.deepEqual(await br.open(0), { ok: true, line: 'cosmac-loader 1' });
  const prep = LD.prepare({ host: 'avi-elf-ii', segs: [{ addr: 0, bytes: [0x7B, 0x30, 0x00] }], run: 0 });
  assert.equal(await L.sendLoad(br, prep, { pollMs: 0 }, quiet, quiet), 'run');
  assert.deepEqual(br.p.wire, [...prep.s2, ...prep.recs]);
  assert.deepEqual(br.p.timings, [[prep.tm.phase_us, prep.tm.gap_us]]);
  assert.deepEqual(br.p.waits, [Math.ceil(prep.tm.settle_us / 1000)]);
});

test('bridge: resident skips stage 2', async () => {
  const br = new L.Bridge(new FakeBridge(), W); await br.open(0);
  const prep = LD.prepare({ host: 'pe-elf', segs: [{ addr: 0x10, bytes: [1, 2] }] });
  await L.sendLoad(br, prep, { resident: true, pollMs: 0 }, quiet, quiet);
  assert.deepEqual(br.p.wire, Array.from(prep.recs));
  assert.deepEqual(br.p.waits, []);
});

test('bridge: wrong firmware, old protocol, nothing at all', async () => {
  assert.match((await new L.Bridge(new FakeBridge({ ident: 'hello' }), W).open(0)).msg, /no cosmac-loader firmware/);
  assert.match((await new L.Bridge(new FakeBridge({ ident: 'cosmac-loader 0' }), W).open(0)).msg, /protocol 0, this page 1: reflash/);
  assert.match((await new L.Bridge(new FakeBridge({ ident: '' }), W).open(0)).msg, /no cosmac-loader firmware answered$/);
});

test('bridge: Q tells checksum results apart', async () => {
  const run = async q => {
    const br = new L.Bridge(new FakeBridge({ q }), W); await br.open(0);
    const prep = LD.prepare({ host: 'avi-elf-ii', segs: [{ addr: 0, bytes: [1] }] });
    const said = [];
    const r = await L.sendLoad(br, prep, { pollMs: 0 }, (k, t) => said.push(t), quiet);
    return [r, said.join(' ')];
  };
  // the first Q read (before the program) is 0 when Q is wired
  assert.deepEqual((await run(n => n > 0))[0], 'ok');
  assert.deepEqual((await run(n => n > 0 && n % 2))[0], 'checksum');
  assert.deepEqual((await run(() => 0))[0], 'stalled');
  assert.match((await run(() => 1))[1], /Q on = every checksum matched/);   // not wired: always 1
});

test('a slow clock watches Q long enough to see a blink', async () => {
  const prep = LD.prepare({ host: 'avi-elf-ii', segs: [{ addr: 0, bytes: [1] }], clockHz: 1000000 });
  assert.ok(prep.qWatchS > 2 * W.instr.blink * 16 / 1e6 - 0.01);
  // Q toggles every 3.15 s at 1 MHz: on for the first 13 samples (3.25 s), then off.
  const br = new L.Bridge(new FakeBridge({ q: n => n > 0 && n <= 13 }), W); await br.open(0);
  assert.equal(await L.sendLoad(br, prep, { pollMs: 0 }, quiet, quiet), 'checksum');
});

test('loader errors read like the CLI', () => {
  assert.throws(() => LD.prepare({ host: 'pe-elf', segs: [{ addr: 0x80, bytes: new Array(32).fill(0) }] }), /overlaps stage 2 at 008F-00FF/);
  assert.throws(() => LD.prepare({ host: 'pe-elf', segs: [{ addr: 0x200, bytes: [1] }] }), /0200-0200 is outside pe-elf RAM \(0000-00FF\); try --ram-top/);
  assert.throws(() => LD.prepare({ host: 'avi-elf-ii', segs: [] }), /nothing to load/);
  assert.throws(() => LD.keyin({ host: 'avi-elf-ii', clockEf: 3, dataEf: 3 }), /two different EF lines/);
});

test('listings take their bytes from the filled image and name the lines in use', () => {
  const k = LD.keyin({ host: 'avi-elf-ii', clockEf: 1, dataEf: 4 });
  const boot = LD.listing('bootstrap', k.h, k.boot, 0);
  assert.equal(boot.map(r => r[1].replace(/ /g, '')).join(''), Buffer.from(k.boot).toString('hex').toUpperCase());
  const s2 = LD.listing('stage2', k.h, k.s2, k.org);
  assert.equal(s2.find(r => r[1]).at(0), k.org.toString(16).toUpperCase().padStart(4, '0'));
  assert.match(boot.find(r => r[2].startsWith('BIT:'))[2], /^BIT:\s+B1 BIT$/);
  const dat = boot.find(r => /^\s+BN4 ZERO/.test(r[2]))[2];
  assert.equal(dat.indexOf(';'), W.listings.bootstrap.find(r => r[2].includes('BN@DAT@'))[2].indexOf(';'), 'comments stay in their column');
  assert.ok(boot.some(r => r[2].includes('@CLK@ EF line used as the clock')), 'header comments keep the names');
});

test('wiring follows the chosen lines', () => {
  const h = LD.host('avi-elf-ii', { clockEf: 1, dataEf: 3 });
  assert.ok(h.wiring.some(w => w.includes('pin 24 (/EF1)  clock')));
  assert.ok(h.notes.some(n => n.startsWith('/EF1 and /EF3 must be free')));
  assert.ok(W.hosts['avi-elf-ii'].wiring.some(w => w.includes('@CLK@')), 'the profile itself is untouched');
});

const fw = P.parseIhex(':100000000C9434000C943E000C943E000C943E0082\n:0200100011FFDE\n:00000001FF\n');

test('flash: image pads to whole pages', () => {
  assert.deepEqual(fw.errors, []);
  const img = S.image(fw.segs);
  assert.equal(img.length, 128);
  assert.equal(img[0x10], 0x11); assert.equal(img[0x12], 0xFF);
  assert.throws(() => S.image([{ addr: 0x7800, bytes: [1] }]), /at most/);
});

test('flash: writes and verifies through the bootloader', async () => {
  const big = { addr: 0, bytes: Array.from({ length: 700 }, (_, i) => (i * 7) & 0xFF) };
  const img = S.image([big]);
  for (const [board, baud] of [['uno', 115200], ['nano', 115200], ['nanoold', 57600]]) {
    const dev = new FakeBoot({ baud });
    await S.flash(dev, img, board);
    assert.deepEqual(dev.flash.slice(0, img.length), img);
    assert.equal(dev.isOpen, false);
    assert.deepEqual(dev.log.map(x => x[1].dataTerminalReady), [false, true]);
  }
});

test('flash: wrong bootloader speed, wrong chip, bad verify', async () => {
  const img = S.image(fw.segs);
  await assert.rejects(S.flash(new FakeBoot({ baud: 57600 }), img, 'nano'), /no bootloader answered at 115200 baud. Try "Nano \(old bootloader\)"/);
  await assert.rejects(S.flash(new FakeBoot({ sig: [0x1E, 0x95, 0x87] }), img, 'uno'), /signature 1e9587/);
  const dev = new FakeBoot({ corrupt: 0 });
  await assert.rejects(S.flash(dev, img, 'uno'), /verify failed at 0000/);
  assert.equal(dev.isOpen, false, 'the port is closed after a failure');
});

/* For test_site.py: run each case through prepare and a fake send. */
async function check(cases) {
  const out = [];
  for (const c of cases) {
    try {
      const segs = c.segs.map(([addr, hex]) => ({ addr, bytes: Array.from(Buffer.from(hex, 'hex')) }));
      const prep = LD.prepare({ ...c, segs });
      const br = new L.Bridge(new FakeBridge(), W); await br.open(0);
      await L.sendLoad(br, prep, { resident: c.resident, pollMs: 0 }, quiet, quiet);
      const hex = a => Buffer.from(a).toString('hex');
      out.push({ wiring: prep.h.wiring, notes: prep.h.notes, org: prep.org, s2: hex(prep.s2), boot: hex(prep.boot), recs: hex(prep.recs),
                 tm: [prep.tm.phase_us, prep.tm.gap_us, prep.tm.settle_us], wire: hex(br.p.wire),
                 timings: br.p.timings, waits: br.p.waits });
    } catch (e) {
      if (!(e instanceof L.LoadError)) throw e;
      out.push({ error: e.message });
    }
  }
  return out;
}

(async () => {
  if (process.argv[3]) {
    console.log(JSON.stringify(await check(JSON.parse(fs.readFileSync(process.argv[3], 'utf8')))));
    return;
  }
  let failed = 0;
  for (const [name, fn] of tests) {
    try { await fn(); console.log(`ok   ${name}`); }
    catch (e) { failed++; console.log(`FAIL ${name}\n${e.stack}`); }
  }
  process.exit(failed ? 1 : 0);
})();
