/* Flash an ATmega328P Arduino (Uno; Nano with the new or old bootloader)
   from the browser: the STK500v1 protocol their bootloaders speak, as
   avrdude's "arduino" programmer does.  Reset by toggling DTR, sync, check
   the signature, write 128-byte pages, read them back, leave.
   The port is the same interface loader.js uses (open, write, read,
   setSignals, flushInput, close). */
(function (root) {
  'use strict';
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const INSYNC = 0x14, OK = 0x10, NOSYNC = 0x15, EOP = 0x20;
  const PAGE = 128;
  const MAX = 0x7800;                                    // below a 2 KB bootloader
  const SIGNATURES = { '1e950f': 'ATmega328P', '1e9514': 'ATmega328' };
  const BOARDS = {
    uno: { label: 'Uno', baud: 115200 },
    nano: { label: 'Nano', baud: 115200 },
    nanoold: { label: 'Nano (old bootloader)', baud: 57600 },
  };
  class FlashError extends Error {}
  const fail = m => { throw new FlashError(m); };

  /* Segments from an Intel HEX file -> one image from 0000, padded with FF to whole pages. */
  function image(segs) {
    if (!segs.length) fail('the firmware file is empty');
    const end = Math.max(...segs.map(s => s.addr + s.bytes.length));
    if (end > MAX) fail(`the firmware is ${end} bytes; at most ${MAX} fit beside the bootloader`);
    const img = new Uint8Array(Math.ceil(end / PAGE) * PAGE).fill(0xFF);
    for (const s of segs) img.set(s.bytes, s.addr);
    return img;
  }

  async function cmd(port, bytes, nData, ms = 500) {
    await port.write(Uint8Array.from([...bytes, EOP]));
    const r = await port.read(nData + 2, ms);
    if (r[0] === NOSYNC) fail('the bootloader lost sync');
    if (r[0] !== INSYNC || r[r.length - 1] !== OK) fail('the bootloader answered something unexpected');
    return r.slice(1, 1 + nData);
  }

  async function sync(port) {
    for (let i = 0; i < 10; i++) {
      port.flushInput();
      await port.write(Uint8Array.of(0x30, EOP));
      try {
        const r = await port.read(2, 200);
        if (r[0] === INSYNC && r[1] === OK) return true;
      } catch (e) { /* the bootloader may not be listening yet after the reset */ }
      await sleep(50);
    }
    return false;
  }

  /* Write img and read it back.  say(text) reports; progress(done, total, what). */
  async function flash(port, img, board, say = () => {}, progress = () => {}) {
    const b = BOARDS[board] || fail(`unknown board ${board}`);
    await port.open(b.baud);
    try {
      say(`Resetting the ${b.label} into its bootloader…`);
      await port.setSignals({ dataTerminalReady: false, requestToSend: false });
      await sleep(250);
      await port.setSignals({ dataTerminalReady: true, requestToSend: true });
      await sleep(50);
      if (!await sync(port)) {
        fail(`no bootloader answered at ${b.baud} baud. ` +
             (board === 'nanoold' ? 'Try "Nano" (new bootloader) or "Uno".' :
              board === 'nano' ? 'Try "Nano (old bootloader)".' : 'Is it an Uno or a Nano, and is the port right?'));
      }
      const sig = Array.from(await cmd(port, [0x75], 3), x => x.toString(16).padStart(2, '0')).join('');
      if (!SIGNATURES[sig]) fail(`this chip (signature ${sig}) is not an ATmega328P; the prebuilt firmware is for Uno and Nano`);
      say(`Found an ${SIGNATURES[sig]}. Writing ${img.length} bytes…`);
      await cmd(port, [0x50], 0);
      const n = img.length / PAGE;
      for (let p = 0; p < n; p++) {
        const a = (p * PAGE) >> 1;                         // STK500 counts flash in 16-bit words
        await cmd(port, [0x55, a & 0xFF, a >> 8], 0);
        await cmd(port, [0x64, 0, PAGE, 0x46, ...img.subarray(p * PAGE, (p + 1) * PAGE)], 0, 1000);
        progress(p + 1, 2 * n, 'writing');
      }
      for (let p = 0; p < n; p++) {
        const a = (p * PAGE) >> 1;
        await cmd(port, [0x55, a & 0xFF, a >> 8], 0);
        const got = await cmd(port, [0x74, 0, PAGE, 0x46], PAGE, 1000);
        for (let i = 0; i < PAGE; i++) {
          if (got[i] !== img[p * PAGE + i]) fail(`verify failed at ${(p * PAGE + i).toString(16).toUpperCase().padStart(4, '0')}`);
        }
        progress(n + p + 1, 2 * n, 'verifying');
      }
      await cmd(port, [0x51], 0);
      say('Written and verified.');
    } finally {
      await port.close();
    }
  }

  const api = { flash, image, BOARDS, FlashError, PAGE };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Stk500 = api;
})(this);
