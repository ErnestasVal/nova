"""Map a GX80 v1.3 code address (entry or mid-function) to the G7 via its enclosing function's fingerprint."""
import sys, capstone
import os; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import match_gx80 as M
R=__import__('os').path.abspath(__import__('os').path.join(__import__('os').path.dirname(__file__), '../../../..'))+'/'
IMG={('gx','prog'):(open(R+'decrypted_v13/program.plaintext.bin','rb').read(),0x20000),
     ('gx','pb1'):(open(R+'decrypted_v13/postboot1.plaintext.bin','rb').read(),0x920000),
     ('g7','prog'):(open(R+'decrypted_g7/program.plaintext.bin','rb').read(),0x20000),
     ('g7','pb1'):(open(R+'decrypted_g7/postboot1.plaintext.bin','rb').read(),0x820000)}
md=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_THUMB)
def region(a): return 'pb1' if 0x920000<=a<0xd20000 else 'prog'
def entries(img,base):
    out=[]; n=len(img); o=0
    while o<n-2:
        hw=img[o]|img[o+1]<<8
        if ((hw&0xFE00)==0xB400 and (hw&0x100)) or hw==0xE92D: out.append(o+base)
        o+=2
    return out
def fp(img,base,a,n=40): return M.norm_fingerprint(img[a-base:a-base+0x200],a,n)
_cache={}
def g7fps(reg):
    if reg not in _cache:
        img,base=IMG[('g7',reg)]
        lim=0x700000 if reg=='prog' else 1<<30
        _cache[reg]=[(e,fp(img,base,e)) for e in entries(img,base) if e<lim]
    return _cache[reg]
def gx_start(img,base,a,back=0x800):
    for x in range(a&~1,a-back,-2):
        o=x-base; hw=img[o]|img[o+1]<<8
        if ((hw&0xFE00)==0xB400 and (hw&0x100)) or hw==0xE92D: return x
    return None
def tok(img,base,a):
    for i in md.disasm(img[a-base:a-base+8],a):
        return M.norm_fingerprint(img[a-base:a-base+8],a,1)[0] if True else None
def map_addr(a):
    reg=region(a); img,base=IMG[('gx',reg)]; g7,g7b=IMG[('g7',reg)]
    a0=a&~1; f=gx_start(img,base,a0)
    if f is None: return None
    F=fp(img,base,f); sc=sorted(((M.score(F,c),e) for e,c in g7fps(reg)),reverse=True)[:2]
    (s1,e1),(s2,_)=sc
    site=e1+(a0-f)
    same = tok(img,base,a0)==tok(g7,g7b,site)
    return dict(gx_func=f, g7_func=e1, score=round(s1,2), second=round(s2,2), off=a0-f, g7_site=site|(a&1), same_insn=same, fplen=len(F))
if __name__=='__main__':
    for x in sys.argv[1:]:
        a=int(x,0); r=map_addr(a)
        if not r: print(f'{a:#09x}: no enclosing function'); continue
        ok='OK' if r['score']>=0.8*r['fplen'] and r['second']<0.5*r['fplen'] and r['same_insn'] else 'CHECK'
        print(f"{a:#09x} -> {r['g7_site']:#09x}  [{ok}] func {r['gx_func']:#x}->{r['g7_func']:#x} +{r['off']:#x} score {r['score']}/{r['fplen']} (2nd {r['second']}) insn_same={r['same_insn']}")
