#!/usr/bin/env python3
"""Small two-pass CDP1802 assembler (from cosmac-color-life, tools/asm1802.py).
Syntax:  LABEL: MNEM operand ; comment
Directives: .org EXPR  .page  .db a,b,...  NAME = EXPR
Expressions: Python syntax with symbols, HIGH(x), LOW(x).
Short branches are checked for same-page targets."""
import sys, re, json

REG = {'IDL':None}
REGOPS = {'LDN':0x00,'INC':0x10,'DEC':0x20,'LDA':0x40,'STR':0x50,'GLO':0x80,'GHI':0x90,
          'PLO':0xA0,'PHI':0xB0,'SEP':0xD0,'SEX':0xE0}
IMPL = {'IDL':0x00,'IRX':0x60,'RET':0x70,'DIS':0x71,'LDXA':0x72,'STXD':0x73,'ADC':0x74,'SDB':0x75,
        'SHRC':0x76,'SMB':0x77,'SAV':0x78,'MARK':0x79,'REQ':0x7A,'SEQ':0x7B,'SHLC':0x7E,'NOP':0xC4,
        'LDX':0xF0,'OR':0xF1,'AND':0xF2,'XOR':0xF3,'ADD':0xF4,'SD':0xF5,'SHR':0xF6,'SM':0xF7,'SHL':0xFE,
        'SKP':0x38,'LSNQ':0xC5,'LSNZ':0xC6,'LSNF':0xC7,'LSKP':0xC8,'LSIE':0xCC,'LSQ':0xCD,'LSZ':0xCE,'LSDF':0xCF}
IMM = {'ADCI':0x7C,'SDBI':0x7D,'SMBI':0x7F,'LDI':0xF8,'ORI':0xF9,'ANI':0xFA,'XRI':0xFB,'ADI':0xFC,'SDI':0xFD,'SMI':0xFF}
SBR = {'BR':0x30,'BQ':0x31,'BZ':0x32,'BDF':0x33,'B1':0x34,'B2':0x35,'B3':0x36,'B4':0x37,'BNQ':0x39,
       'BNZ':0x3A,'BNF':0x3B,'BN1':0x3C,'BN2':0x3D,'BN3':0x3E,'BN4':0x3F}
LBR = {'LBR':0xC0,'LBQ':0xC1,'LBZ':0xC2,'LBDF':0xC3,'LBNQ':0xC9,'LBNZ':0xCA,'LBNF':0xCB}

def size(m):
    if m in REGOPS or m in IMPL: return 1
    if m in IMM or m in SBR: return 2
    if m in LBR: return 3
    if m in ('OUT','INP'): return 1
    raise ValueError('unknown mnemonic '+m)

def assemble(src):
    lines = src.split('\n')
    syms = {}
    env = {'HIGH':lambda x:(x>>8)&0xFF,'LOW':lambda x:x&0xFF}
    def ev(e):
        e = re.sub(r'\bR([0-9A-F])\b', lambda m:str(int(m.group(1),16)), e)
        e = re.sub(r'\$([0-9A-Fa-f]+)', lambda m:'0x'+m.group(1), e)
        return int(eval(e, {'__builtins__':{}}, {**env, **syms}))
    parsed = []
    for n, raw in enumerate(lines, 1):
        line = raw.split(';')[0].rstrip()
        if not line.strip(): parsed.append((n, raw, None, None, None)); continue
        m = re.match(r'^\s*([A-Za-z_]\w*)\s*=\s*(.+)$', line)
        if m: parsed.append((n, raw, 'EQU', m.group(1), m.group(2))); continue
        label = None
        m = re.match(r'^\s*([A-Za-z_]\w*):\s*(.*)$', line)
        if m: label, line = m.group(1), m.group(2)
        parts = line.strip().split(None, 1)
        mn = parts[0].upper() if parts else None
        op = parts[1].strip() if len(parts) > 1 else ''
        parsed.append((n, raw, mn, label, op))
    for pas in (1, 2):
        pc = 0; out = {}; listing = []
        for n, raw, mn, label, op in parsed:
            start = pc
            if mn == 'EQU':
                try: syms[label] = ev(op)
                except Exception:
                    if pas == 2: raise
                listing.append((None, [], raw)); continue
            if label: syms[label] = pc
            if mn is None: listing.append((None if not label else pc, [], raw)); continue
            bytes_ = []
            if mn == '.ORG': pc = ev(op); listing.append((None, [], raw)); continue
            if mn == '.PAGE': pc = (pc + 255) & ~255; listing.append((None, [], raw)); continue
            if mn == '.DB':
                for t in op.split(','):
                    bytes_.append(ev(t) & 0xFF if pas == 2 else 0)
            else:
                # pass 1 only needs sizes: unresolved forward references are 0
                def val(e):
                    if pas == 1:
                        try: return ev(e)
                        except Exception: return 0
                    return ev(e)
                if mn in REGOPS:
                    r = val(op)
                    if mn == 'LDN' and r == 0 and pas == 2: raise ValueError(f'line {n}: LDN R0 is IDL')
                    bytes_ = [REGOPS[mn] | (r & 15)]
                elif mn in IMPL: bytes_ = [IMPL[mn]]
                elif mn in IMM: bytes_ = [IMM[mn], val(op) & 0xFF]
                elif mn == 'OUT': bytes_ = [0x60 | val(op)]
                elif mn == 'INP': bytes_ = [0x68 | val(op)]
                elif mn in SBR:
                    t = val(op)
                    # the 1802 takes the page from the operand byte's address, so a
                    # branch in a page's last byte lands in the next page
                    if pas == 2 and ((pc + 1) >> 8) != (t >> 8):
                        raise ValueError(f'line {n}: short branch {mn} {op} from {pc:04X} to {t:04X} crosses page')
                    bytes_ = [SBR[mn], t & 0xFF]
                elif mn in LBR:
                    t = val(op); bytes_ = [LBR[mn], (t >> 8) & 0xFF, t & 0xFF]
                else: raise ValueError(f'line {n}: unknown {mn}')
            for i, b in enumerate(bytes_):
                if pas == 2:
                    if pc + i in out: raise ValueError(f'line {n}: overlap at {pc+i:04X}')
                    out[pc + i] = b
            listing.append((start, bytes_, raw))
            pc += len(bytes_)
    return out, syms, listing

if __name__ == '__main__':
    # Standalone use: asm1802.py SOURCE OUT.hex (same as `cosmac-load asm`)
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from cosmac_loader.cli import main
    sys.exit(main(['asm'] + sys.argv[1:]))
