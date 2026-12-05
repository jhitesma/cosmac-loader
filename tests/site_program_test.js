// Unit tests for site/program.js (the key-in page's readers).
// Run by tests/test_site.py when Node is installed: node tests/site_program_test.js
'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const P = require(path.join(__dirname, '..', 'site', 'program.js'));

const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const flat = r => r.segs.map(g => [g.addr, g.bytes]);

test('bytes, spaced or run together, at the start address', () => {
  assert.deepEqual(flat(P.parseText('F8 7F b3\nF88F', 0x10)), [[0x10, [0xF8, 0x7F, 0xB3, 0xF8, 0x8F]]]);
  assert.deepEqual(flat(P.parseText('0xF8, $7F, 0Ah', 0)), [[0, [0xF8, 0x7F, 0x0A]]]);
});

test('a lone 4-digit group is bytes, not an address', () => {
  assert.deepEqual(flat(P.parseText('F87F', 0)), [[0, [0xF8, 0x7F]]]);
});

test('comments are ignored', () => {
  const r = P.parseText('F8 01 ; LDI 1\n// note\nA5 # x', 0);
  assert.deepEqual(r.errors, ['line 3: "#" is not hex bytes', 'line 3: "x" is not hex bytes']);
  assert.deepEqual(flat(P.parseText('F8 01 ; LDI 1\n// note\nA5', 0)), [[0, [0xF8, 0x01, 0xA5]]]);
});

test('addresses start new segments; contiguous ones join', () => {
  const r = P.parseText('0000: 7B 7A\n0002: 30 00\n0100: C4', 0);
  assert.deepEqual(r.errors, []);
  assert.deepEqual(flat(r), [[0, [0x7B, 0x7A, 0x30, 0x00]], [0x100, [0xC4]]]);
});

test('keyin output, hex and switch forms', () => {
  const hex = '  0000  F8 7F B3 F8 8F A3 F8 71\n  0008  A4 F8';
  assert.deepEqual(flat(P.parseText(hex, 0)), [[0, [0xF8, 0x7F, 0xB3, 0xF8, 0x8F, 0xA3, 0xF8, 0x71, 0xA4, 0xF8]]]);
  const sw = '  0000  F8  1111 1000\n  0001  00  0000 0000\n  0002  B3  1011 0011';
  const r = P.parseText(sw, 0);
  assert.deepEqual(r.errors, []);
  assert.deepEqual(flat(r), [[0, [0xF8, 0x00, 0xB3]]]);
  assert.match(P.parseText('  0000  F8  1111 1001', 0).errors[0], /does not match its switches/);
});

test('bad tokens, odd digits, overlap and running past FFFF are reported', () => {
  assert.match(P.parseText('F8 7', 0).errors[0], /"7" is not hex bytes/);
  assert.match(P.parseText('LDI 01', 0).errors[0], /"LDI"/);
  assert.match(P.parseText('0000: 01 02\n0001: 03', 0).errors[0], /0001 is given twice/);
  assert.match(P.parseText('FFFF: 01 02', 0).errors[0], /past FFFF/);
});

test('Intel HEX, with checksum, extended address and EOF', () => {
  const ok = ':03000000F87FB3D3\n:020100007B7A08\n:00000001FF\n:0100000099FF';
  const r = P.parseText(ok, 0);
  assert.deepEqual(r.errors, []);
  assert.deepEqual(flat(r), [[0, [0xF8, 0x7F, 0xB3]], [0x100, [0x7B, 0x7A]]]);
  assert.match(P.parseIhex(':03000000F87FB3D4').errors[0], /bad checksum/);
  assert.match(P.parseIhex(':0400000001\n').errors[0], /line 1/);
  assert.match(P.parseIhex(':020000040001F9\n:0100000001FE').errors[0], /past FFFF/);
});

test('rom.json loads at 0000 up to the last non-FF byte', () => {
  assert.deepEqual(flat(P.parseRomJson('{"rom":[1,255,2,255,255]}')), [[0, [1, 255, 2]]]);
  assert.deepEqual(P.parseRomJson('{"rom":[255,255]}').segs, []);
  assert.match(P.parseRomJson('').errors[0], /not valid JSON/);
  assert.match(P.parseRomJson('{"x":1}').errors[0], /no "rom"/);
});

test('files by extension', () => {
  const enc = s => new TextEncoder().encode(s);
  assert.deepEqual(flat(P.parseFile('a.bin', new Uint8Array([1, 2]), 0x8000)), [[0x8000, [1, 2]]]);
  assert.deepEqual(flat(P.parseFile('a.HEX', enc(':0100100001EE\n'), 0)), [[0x10, [1]]]);
  assert.deepEqual(flat(P.parseFile('rom.json', enc('{"rom":[7,255]}'), 0x100)), [[0, [7]]]);
  assert.deepEqual(flat(P.parseFile('k.txt', enc('0100: AA'), 0)), [[0x100, [0xAA]]]);
  assert.match(P.parseFile('big.bin', new Uint8Array(3), 0xFFFE).errors[0], /past FFFF/);
});

test('sum8', () => {
  assert.equal(P.sum8([{ addr: 0, bytes: [0xF0, 0x20] }, { addr: 9, bytes: [1] }]), 0x11);
});

let failed = 0;
for (const [name, fn] of tests) {
  try { fn(); console.log(`ok   ${name}`); }
  catch (e) { failed++; console.log(`FAIL ${name}\n${e.message}`); }
}
// Optional: node site_program_test.js FILE prints the segments, for test_site.py
if (process.argv[2]) {
  const fs = require('node:fs');
  const f = process.argv[2];
  console.log('SEGS ' + JSON.stringify(P.parseFile(f, new Uint8Array(fs.readFileSync(f)), 0)));
}
process.exit(failed ? 1 : 0);
