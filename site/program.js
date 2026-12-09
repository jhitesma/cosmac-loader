/* Program readers for the key-in page: the same inputs cosmac-load takes
   (Intel HEX, raw binary, cosmac-color-life rom.json), plus hex typed by hand.
   Every reader returns {segs: [{addr, bytes}], errors: [string]}.
   Loaded by site/index.html as a plain script, and by tests under Node. */
(function (root) {
  'use strict';
  const h4 = n => n.toString(16).toUpperCase().padStart(4, '0');

  /* Sort, join neighbours, and refuse an address given twice. */
  function merge(pieces, errors) {
    const list = pieces.filter(p => p.bytes.length).sort((a, b) => a.addr - b.addr);
    const segs = [];
    for (const p of list) {
      const last = segs[segs.length - 1];
      const end = last ? last.addr + last.bytes.length : -1;
      if (last && p.addr < end) {
        errors.push(`address ${h4(p.addr)} is given twice`);
        continue;
      }
      if (last && p.addr === end) last.bytes = last.bytes.concat(p.bytes);
      else segs.push({ addr: p.addr, bytes: p.bytes.slice() });
    }
    return segs;
  }

  function fits(addr, n, where, errors) {
    if (addr + n > 0x10000) { errors.push(`${where}: runs past FFFF`); return false; }
    return true;
  }

  function parseIhex(text) {
    const errors = [], pieces = [];
    let base = 0;
    const lines = text.split(/\r?\n/);
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i].trim(), where = `line ${i + 1}`;
      if (!line) continue;
      if (line[0] !== ':' || !/^:([0-9A-Fa-f]{2})+$/.test(line)) {
        errors.push(`${where}: not an Intel HEX record`); continue;
      }
      const raw = line.slice(1).match(/../g).map(x => parseInt(x, 16));
      if (raw.length < 5) { errors.push(`${where}: short record`); continue; }
      if (raw.reduce((s, b) => s + b, 0) & 0xFF) { errors.push(`${where}: bad checksum`); continue; }
      const count = raw[0], addr = (raw[1] << 8) | raw[2], type = raw[3];
      const data = raw.slice(4, 4 + count);
      if (raw.length !== count + 5) { errors.push(`${where}: length does not match its count`); continue; }
      if (type === 0) {
        if (fits(base + addr, count, where, errors)) pieces.push({ addr: base + addr, bytes: data });
      } else if (type === 1) break;
      else if (type === 2) base = ((data[0] << 8) | data[1]) << 4;
      else if (type === 4) base = ((data[0] << 8) | data[1]) * 0x10000;
      /* 03 and 05 (start address) are ignored, as in the tool: Run at says where to start */
    }
    return { segs: merge(pieces, errors), errors };
  }

  /* Hex typed or pasted by hand.  Bytes are pairs of hex digits, separated or
     run together ("F8 7F", "F87F", "0xF8, $7F").  A line may start with a
     4-digit address and a colon, or with an address and two spaces as
     `cosmac-load keyin` prints; the switch patterns it prints are checked.
     Text after ; or // is a comment. */
  function parseText(text, start) {
    const t = text.replace(/^﻿/, '');
    if (/^\s*:/.test(t)) return parseIhex(t);
    const errors = [], pieces = [];
    let pc = start || 0, cur = null;
    const lines = t.split(/\r?\n/);
    for (let i = 0; i < lines.length; i++) {
      const where = `line ${i + 1}`;
      let line = lines[i].replace(/(;|\/\/).*$/, '').trim();
      if (!line) continue;
      const am = line.match(/^(?:\$|0x)?([0-9A-Fa-f]{4})(?:\s*:\s*|\s{2,}|\t\s*)/);
      if (am) {
        const a = parseInt(am[1], 16);
        if (a !== pc || !cur) { cur = { addr: a, bytes: [] }; pieces.push(cur); }
        pc = a;
        line = line.slice(am[0].length).trim();
        const sw = line.match(/^([0-9A-Fa-f]{2})\s+([01]{4})\s?([01]{4})$/);
        if (sw) {
          const b = parseInt(sw[1], 16);
          if (b !== parseInt(sw[2] + sw[3], 2)) errors.push(`${where}: ${sw[1].toUpperCase()} does not match its switches ${sw[2]} ${sw[3]}`);
          line = sw[1];
        }
      }
      if (!cur) { cur = { addr: pc, bytes: [] }; pieces.push(cur); }
      for (let tok of line.split(/[\s,]+/)) {
        if (!tok) continue;
        tok = tok.replace(/^(0x|\$)/i, '').replace(/h$/i, '');
        if (!/^[0-9A-Fa-f]+$/.test(tok) || tok.length % 2) {
          errors.push(`${where}: "${tok}" is not hex bytes`); continue;
        }
        for (const x of tok.match(/../g)) {
          if (pc > 0xFFFF) { errors.push(`${where}: runs past FFFF`); break; }
          cur.bytes.push(parseInt(x, 16)); pc++;
        }
      }
    }
    return { segs: merge(pieces, errors), errors };
  }

  /* rom.json from cosmac-color-life: loads from 0000 up to the last non-FF byte,
     since the ROM is padded to 2 KB with FF and the padding would only cost wire time. */
  function parseRomJson(text) {
    let rom;
    try { rom = JSON.parse(text).rom; } catch (e) { return { segs: [], errors: ['not valid JSON'] }; }
    if (!Array.isArray(rom) || rom.some(b => !Number.isInteger(b) || b < 0 || b > 255)) {
      return { segs: [], errors: ['no "rom" list of bytes in this JSON'] };
    }
    let top = rom.length;
    while (top && rom[top - 1] === 0xFF) top--;
    return { segs: top ? [{ addr: 0, bytes: rom.slice(0, top) }] : [], errors: [] };
  }

  function parseBin(bytes, start) {
    const errors = [];
    const arr = Array.from(bytes);
    if (!fits(start, arr.length, 'file', errors)) return { segs: [], errors };
    return { segs: arr.length ? [{ addr: start, bytes: arr }] : [], errors };
  }

  /* A file by name: .hex/.ihx/.ihex, .json, text (.txt, .asm, .lst) or binary. */
  function parseFile(name, bytes, start) {
    const ext = (name.match(/\.[^.]+$/) || [''])[0].toLowerCase();
    const text = () => new TextDecoder().decode(bytes);
    if (['.hex', '.ihx', '.ihex'].includes(ext)) return parseIhex(text());
    if (ext === '.json') return parseRomJson(text());
    if (['.txt', '.text'].includes(ext)) return parseText(text(), start);
    return parseBin(bytes, start);
  }

  const sum8 = segs => segs.reduce((s, g) => g.bytes.reduce((t, b) => t + b, s), 0) & 0xFF;

  const api = { parseText, parseIhex, parseRomJson, parseBin, parseFile, sum8 };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Program = api;
})(this);
