/* Read-back for the key-in pages: the browser speaks each byte (and its
   address) so someone at the front panel can check what they keyed in
   without looking back and forth between the screen and the machine.

   Hex is spoken digit by digit as words, never as text: speech engines
   read "F8" or "0A" as numbers, words or nothing at all.  B, C, D and E
   sound alike over a small speaker, so letters can be phonetic instead. */
(function (root) {
  'use strict';
  const DIGIT = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'];
  const LETTER = {
    // A and F as bare capitals: engines read "ay" as "aye" and spell "eff"
    // out as E, F, F, but say a lone capital letter by its name.
    plain: { A: 'A', B: 'bee', C: 'see', D: 'dee', E: 'ee', F: 'F' },
    phonetic: { A: 'alfa', B: 'bravo', C: 'charlie', D: 'delta', E: 'echo', F: 'foxtrot' },
  };
  const hex = (n, w) => n.toString(16).toUpperCase().padStart(w, '0');

  /* Commas make the engine pause a little between digits, which is what
     keeps "one, F" from running together. */
  function words(h, phonetic) {
    const L = LETTER[phonetic ? 'phonetic' : 'plain'];
    return Array.from(h, c => /\d/.test(c) ? DIGIT[+c] : L[c]).join(', ');
  }

  /* What to say for one byte, as separate utterances so the player can put
     a short pause between address and value.  The address is always said
     when asked for, and otherwise only where the listener can't infer it:
     the first byte read and any jump to a new place.  o.width is its digits:
     2 when the whole program is below 0100, since the leading zeros then
     tell the listener nothing. */
  function phrases(addr, byte, o = {}) {
    const out = [];
    if (o.address || o.jump) out.push(`address, ${words(hex(addr, o.width || 4), o.phonetic)}`);
    out.push(words(hex(byte, 2), o.phonetic));
    return out;
  }

  /* Speaks item after item until told to stop or the items run out.
     synth is window.speechSynthesis (or a fake); Utter its utterance class.
     Some engines never fire 'end' for an utterance (Chrome drops it if the
     tab is in the background), so each wait also times out. */
  class Reader {
    constructor(synth, Utter) { this.synth = synth; this.Utter = Utter; this.on = false; this.wakers = new Set(); }
    static supported() { return typeof speechSynthesis !== 'undefined' && typeof SpeechSynthesisUtterance !== 'undefined'; }

    pause(ms) {
      return new Promise(res => {
        const done = () => { clearTimeout(t); this.wakers.delete(done); res(); };
        const t = setTimeout(done, ms);
        this.wakers.add(done);
      });
    }
    speak(text, rate) {
      return new Promise(res => {
        const u = new this.Utter(text);
        u.rate = rate;
        const done = () => { clearTimeout(t); this.wakers.delete(done); res(); };
        const t = setTimeout(done, 1500 + 400 * text.split(',').length / rate);
        u.onend = u.onerror = done;
        this.wakers.add(done);
        this.u = u;            // a reference, or some engines collect it and never call onend
        this.synth.speak(u);
      });
    }

    /* o: {current() -> [phrases] | null, advance() -> bool, gapMs, partMs, rate} */
    async play(o) {
      this.stop();
      const run = this.run = {};
      this.on = true;
      const live = () => this.run === run && this.on;
      while (live()) {
        const parts = o.current();
        if (!parts) break;
        for (let i = 0; i < parts.length && live(); i++) {
          if (i) await this.pause(o.partMs);
          if (live()) await this.speak(parts[i], o.rate || 1);
        }
        if (live()) await this.pause(o.gapMs);
        if (!live() || !o.advance()) break;
      }
      if (this.run === run) this.on = false;
    }
    stop() {
      this.on = false;
      this.synth.cancel();
      for (const w of [...this.wakers]) w();
    }
  }

  const api = { words, phrases, Reader };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Readback = api;
})(this);
