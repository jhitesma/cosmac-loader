/* The send path of `cosmac-load send`, for the key-in page: place stage 2,
   fill in it and the bootstrap, build the records and timing, and drive the
   bridge firmware.  A port of cosmac_loader/core.py and link.py;
   tests/test_site.py checks it against them byte for byte.

   Serial ports are anything with open(baud), close(), write(bytes),
   read(n, ms), readLine(ms) and setSignals({...}): WebPort below wraps Web
   Serial, and the tests use a fake bridge. */
(function (root) {
  'use strict';
  const h4 = n => n.toString(16).toUpperCase().padStart(4, '0');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  class LoadError extends Error {}
  const fail = msg => { throw new LoadError(msg); };

  const SEL = { hi: v => v >> 8, lo: v => v & 0xFF, id: v => v };
  const fill = (tpl, vals) => Uint8Array.from(tpl, b => typeof b === 'number' ? b : (SEL[b[1]](vals[b[0]]) + b[2]) & 0xFF);

  function makeLoader(W) {
    /* A host profile with the CLI's overrides (--clock, --ram-top, --clock-ef, --data-ef). */
    function host(name, o = {}) {
      const p = W.hosts[name] || fail(`unknown host '${name}'`);
      const h = JSON.parse(JSON.stringify(p));
      if (o.clockHz) h.clock_hz = o.clockHz;
      if (o.ramTop != null) h.ram = [[0, o.ramTop]];
      if (o.clockEf) h.clock_ef = o.clockEf;
      if (o.dataEf) h.data_ef = o.dataEf;
      if (h.clock_ef === h.data_ef || ![h.clock_ef, h.data_ef].every(e => e >= 1 && e <= 4)) {
        fail('clock and data must be two different EF lines, 1-4');
      }
      const ef = t => efText(t, h.clock_ef, h.data_ef);
      h.wiring = (h.wiring || []).map(ef);
      h.notes = (h.notes || []).map(ef);
      // core.Host.keyin: the bootstrap's steps are the general ones, then it waits.
      h.keyin = [...h.load, ...h.enter, ...h.run, 'The bootstrap now waits for the Arduino.'];
      return h;
    }
    /* core.ef_text: the profile's wiring and notes name the lines in use. */
    const efText = (t, c, d) => t.replace(/@CLKPIN@/g, W.ef_pin[c]).replace(/@DATPIN@/g, W.ef_pin[d])
      .replace(/@CLK@/g, c).replace(/@DAT@/g, d);
    const ramTop = h => Math.max(...h.ram.map(r => r[1]));
    const inRam = (h, s, e) => h.ram.some(([a, b]) => a <= s && e <= b);
    const stage2Size = () => W.stage2.length;

    function stage2(h, org) {
      const n = stage2Size();
      if ((org >> 8) !== ((org + n - 1) >> 8)) fail(`stage 2 at ${h4(org)} would cross a page; pick another --stage2-at`);
      return fill(W.stage2, { ORG: org, CLK: h.clock_ef, DAT: h.data_ef });
    }
    const bootstrap = (h, dest, len) => fill(W.bootstrap, { DEST: dest, LEN: len, CLK: h.clock_ef, DAT: h.data_ef });
    const resident = org => Uint8Array.of(0xC0, org >> 8, org & 0xFF);

    function placeStage2(h, segs, at) {
      const size = stage2Size();
      if (at == null) at = ramTop(h) + 1 - size;
      if (at < W.boot_end) fail(`stage 2 (${size} bytes) at ${h4(at)} would overlap the bootstrap`);
      const end = at + size - 1;
      if (!inRam(h, at, end)) fail(`stage 2 at ${h4(at)}-${h4(end)} is not in ${h.name} RAM`);
      for (const { addr: a, bytes: d } of segs) {
        if (a <= end && at <= a + d.length - 1) {
          fail(`the program (${h4(a)}-${h4(a + d.length - 1)}) overlaps stage 2 at ${h4(at)}-${h4(end)}; ` +
               'use --stage2-at to move it or --ram-top if the host has more RAM');
        }
      }
      return at;
    }

    function checkProgram(h, segs) {
      for (const { addr: a, bytes: d } of segs) {
        if (!inRam(h, a, a + d.length - 1)) {
          fail(`${h4(a)}-${h4(a + d.length - 1)} is outside ${h.name} RAM ` +
               `(${h.ram.map(([s, e]) => `${h4(s)}-${h4(e)}`).join(', ')}); try --ram-top`);
        }
      }
    }

    function records(segs, run) {
      const out = [];
      for (const { addr, bytes } of segs) {
        for (let off = 0; off < bytes.length; off += 0xFFFF) {
          const chunk = bytes.slice(off, off + 0xFFFF), a = addr + off;
          out.push(1, a >> 8, a & 0xFF, chunk.length >> 8, chunk.length & 0xFF);
          for (const b of chunk) out.push(b);
          out.push(chunk.reduce((s, b) => s + b, 0) & 0xFF);
        }
      }
      if (run != null) out.push(2, run >> 8, run & 0xFF); else out.push(3);
      return Uint8Array.from(out);
    }

    function timing(h, scale = 1) {
      const instrUs = 16 * 1e6 / h.clock_hz;
      const f = n => Math.max(1, Math.ceil(n * instrUs * scale));
      const tm = { phase_us: f(W.instr.phase), gap_us: f(W.instr.gap), settle_us: f(W.instr.settle) };
      tm.byte_us = 16 * tm.phase_us + tm.gap_us;
      return tm;
    }

    /* Everything a load needs, as cli._prepare.  o: {host, segs, run, at,
       slow, clockHz, ramTop, clockEf, dataEf}. */
    function prepare(o) {
      const h = host(o.host, o);
      const segs = o.segs || [];
      if (!segs.length) fail('nothing to load');
      checkProgram(h, segs);
      const org = placeStage2(h, segs, o.at);
      const s2 = stage2(h, org);
      return { h, segs, org, s2, boot: bootstrap(h, org, s2.length), recs: records(segs, o.run),
               tm: timing(h, o.slow || 1), run: o.run, qWatchS: qWatchS(h) };
    }
    /* The bootstrap alone (no program yet), as `cosmac-load keyin`. */
    function keyin(o) {
      const h = host(o.host, o);
      const org = placeStage2(h, [], o.at);
      const s2 = stage2(h, org);
      return { h, org, s2, boot: bootstrap(h, org, s2.length) };
    }
    /* core.q_watch_s: sample Q across two blink toggles, or an error looks like success. */
    const qWatchS = h => Math.max(3, 2 * W.instr.blink * 16 / h.clock_hz);
    const estimateS = (tm, n2, nr) => ((n2 + nr) * tm.byte_us + tm.settle_us) / 1e6;

    /* A listing ([addr, bytes, source] rows) of loader/<which>.asm as it is
       assembled for this host and placement: bytes from the filled image,
       EF numbers put into the code but not into comments, whose @CLK@ and
       @DAT@ are the names the header explains. */
    function listing(which, h, image, base) {
      return W.listings[which].map(([off, n, raw]) => {
        const i = raw.indexOf(';'), code = i < 0 ? raw : raw.slice(0, i);
        // padEnd keeps the comments in their column after "@CLK@" shrinks to a digit.
        const src = i < 0 ? code.replace(/@CLK@/g, h.clock_ef).replace(/@DAT@/g, h.data_ef)
          : code.replace(/@CLK@/g, h.clock_ef).replace(/@DAT@/g, h.data_ef).padEnd(code.length) + raw.slice(i);
        if (off == null) return ['', '', src];
        const bs = Array.from(image.slice(off, off + n), b => b.toString(16).toUpperCase().padStart(2, '0'));
        return [h4(base + off), bs.join(' '), src];
      });
    }

    return { host, listing, qWatchS, stage2, bootstrap, resident, placeStage2, checkProgram, records, timing, prepare, keyin, estimateS, ramTop };
  }

  /* ---- the bridge firmware (docs/PROTOCOL.md section 4) ---- */
  class Bridge {
    constructor(port, W) { this.p = port; this.W = W; }

    /* Opening the port resets most Arduinos: wait, then identify. */
    async open(bootWaitMs = 2000) {
      await this.p.open(115200);
      await sleep(bootWaitMs);
      this.p.flushInput && this.p.flushInput();
      await this.p.write(Uint8Array.of(0x49));             // 'I'
      let line = '';
      try { line = await this.p.readLine(2000); } catch (e) { /* no answer */ }
      if (!line.startsWith('cosmac-loader')) {
        return { ok: false, line, msg: `no cosmac-loader firmware answered${line ? ` (got "${line.slice(0, 40)}")` : ''}` };
      }
      this.version = parseInt(line.split(/\s+/)[1], 10);
      if (this.version !== this.W.protocol) {
        return { ok: false, line, msg: `the firmware speaks protocol ${this.version}, this page ${this.W.protocol}: reflash it` };
      }
      return { ok: true, line };
    }
    async ok(ms) {
      const r = await this.p.read(1, ms);
      if (r[0] !== 0x4B) fail(`bridge did not acknowledge (got ${r[0] === 0x45 ? 'E' : '0x' + r[0].toString(16)})`);
    }
    async timing(tm) {
      if (tm.phase_us > 65535 || tm.gap_us > 65535) fail('timing too slow for the bridge (max 65535 us)');
      await this.p.write(Uint8Array.of(0x54, tm.phase_us & 0xFF, tm.phase_us >> 8, tm.gap_us & 0xFF, tm.gap_us >> 8));
      await this.ok(2000);
    }
    async waitMs(ms) {
      await this.p.write(Uint8Array.of(0x57, ms & 0xFF, ms >> 8));
      await this.ok(ms + 2000);
    }
    async send(data, tm, progress) {
      const C = this.W.chunk;
      for (let off = 0; off < data.length; off += C) {
        const chunk = data.slice(off, off + C);
        const msg = new Uint8Array(chunk.length + 2);
        msg[0] = 0x44; msg[1] = chunk.length; msg.set(chunk, 2);
        await this.p.write(msg);
        await this.ok(chunk.length * tm.byte_us / 1000 + 2000);
        if (progress) progress(off + chunk.length, data.length);
      }
    }
    async q() {
      await this.p.write(Uint8Array.of(0x51));
      return (await this.p.read(1, 2000))[0] === 0x31;
    }
    close() { return this.p.close(); }
  }

  /* After the bootstrap is keyed in and running: send stage 2 (unless
     resident) and the records, then read Q as cmd_send does.  say(kind, text)
     reports; progress(done, total, what). */
  async function sendLoad(br, prep, opt, say, progress) {
    const { s2, recs, tm, run } = prep;
    await br.timing(tm);
    const t0 = Date.now();
    if (!opt.resident) {
      await br.send(s2, tm, (d, t) => progress(d, t, 'stage 2'));
      await br.waitMs(Math.max(1, Math.ceil(tm.settle_us / 1000)));
    }
    const qWired = !(await br.q());   // Q is off while stage 2 runs; 1 means nothing is wired
    await br.send(recs, tm, (d, t) => progress(d, t, 'program'));
    say('info', `Sent in ${((Date.now() - t0) / 1000).toFixed(1)} s.`);
    if (run != null) {
      say('ok', `Stage 2 jumps to ${h4(run)} if every checksum matched (Q blinks instead if one did not).`);
      return 'run';
    }
    if (!qWired) { say('ok', 'Q on = every checksum matched (blinking = an error). Then RESET, RUN.'); return 'unknown'; }
    const poll = opt.pollMs ?? 250;
    await sleep(poll ? 200 : 0);
    const samples = [];
    for (let i = 0; i < Math.ceil(prep.qWatchS / 0.25); i++) { samples.push(await br.q()); await sleep(poll); }
    if (samples.every(Boolean)) { say('ok', 'Q is on: every checksum matched. RESET, then RUN.'); return 'ok'; }
    if (samples.some(Boolean)) { say('bad', 'Q is blinking: a checksum did not match. Check the wiring, or try Slow ×2.'); return 'checksum'; }
    say('bad', 'Q stayed off: the loader did not finish. Check the wiring and EF lines.');
    return 'stalled';
  }

  /* ---- Web Serial ---- */
  class WebPort {
    constructor(port) { this.port = port; this.buf = []; this.waiters = []; }
    static supported() { return typeof navigator !== 'undefined' && 'serial' in navigator; }
    static async request() { return new WebPort(await navigator.serial.requestPort()); }
    async open(baud) {
      await this.close();
      await this.port.open({ baudRate: baud, bufferSize: 4096 });
      this.writer = this.port.writable.getWriter();
      this.reader = this.port.readable.getReader();
      this.buf = [];
      this.pump = (async () => {
        try {
          for (;;) {
            const { value, done } = await this.reader.read();
            if (done) break;
            for (const b of value) this.buf.push(b);
            this.wake();
          }
        } catch (e) { /* closed or unplugged */ }
        this.closed = true; this.wake();
      })();
      this.closed = false;
    }
    wake() { const w = this.waiters; this.waiters = []; w.forEach(f => f()); }
    flushInput() { this.buf = []; }
    async write(bytes) { await this.writer.write(bytes); }
    async until(test, ms, what) {
      const end = Date.now() + ms;
      for (;;) {
        const r = test(); if (r !== undefined) return r;
        if (this.closed) fail('the serial port closed (unplugged?)');
        const left = end - Date.now();
        if (left <= 0) fail(`no answer from the board (${what})`);
        await new Promise(res => { const t = setTimeout(res, left); this.waiters.push(() => { clearTimeout(t); res(); }); });
      }
    }
    read(n, ms) { return this.until(() => this.buf.length >= n ? Uint8Array.from(this.buf.splice(0, n)) : undefined, ms, 'read'); }
    readLine(ms) {
      return this.until(() => {
        const i = this.buf.indexOf(10);
        if (i < 0) return undefined;
        return String.fromCharCode(...this.buf.splice(0, i + 1)).trim();
      }, ms, 'line');
    }
    setSignals(s) { return this.port.setSignals(s); }
    async close() {
      if (!this.reader) return;
      try { await this.reader.cancel(); } catch (e) {}
      try { this.reader.releaseLock(); } catch (e) {}
      try { this.writer.releaseLock(); } catch (e) {}
      try { await this.pump; } catch (e) {}
      try { await this.port.close(); } catch (e) {}
      this.reader = this.writer = null;
    }
  }

  const api = { makeLoader, Bridge, sendLoad, WebPort, LoadError, fill };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Loader = api;
})(this);
