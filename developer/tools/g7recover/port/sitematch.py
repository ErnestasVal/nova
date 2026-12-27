"""Context matcher (masked bytes around a GX80 v1.3 address) -> unique G7 site. Calibrated: 3/6 known pairs; pair with fmap.py."""
import capstone, sys
R=__import__('os').path.abspath(__import__('os').path.join(__import__('os').path.dirname(__file__), '../../../..'))+'/'
IMG={('gx','prog'):(open(R+'decrypted_v13/program.plaintext.bin','rb').read(),0x20000),
     ('gx','pb1'):(open(R+'decrypted_v13/postboot1.plaintext.bin','rb').read(),0x920000),
     ('g7','prog'):(open(R+'decrypted_g7/program.plaintext.bin','rb').read(),0x20000),
     ('g7','pb1'):(open(R+'decrypted_g7/postboot1.plaintext.bin','rb').read(),0x820000)}
md=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_THUMB)
def region(a): return 'pb1' if 0x920000<=a<0xd20000 else 'prog'
def mask_for(code,addr):
    m=bytearray(len(code))  # 1 = must match
    off=0
    for i in md.disasm(code,addr):
        o=i.address-addr; n=i.size; keep=1
        if i.mnemonic in ('bl','blx','b.w') or (i.mnemonic.startswith('b') and n==4): keep=0
        if '[pc' in i.op_str or i.mnemonic in ('adr','adr.w'): keep=0
        if i.mnemonic in ('movw','movt'): keep=0
        for k in range(n): m[o+k]=keep
    return m
def match(a,before=32,after=32):
    gx,gb=IMG[('gx',region(a))]; g7,g7b=IMG[('g7',region(a))]
    a&=~1
    # start window at an instruction boundary: walk back from a-before until disasm reaches a exactly
    for st in range(a-before,a-before+8,2):
        code=gx[st-gb:a+after-gb]
        ends=[i.address for i in md.disasm(code,st)]
        if a in ends: break
    code=gx[st-gb:a+after-gb]; m=mask_for(code,st)
    # longest kept run as seed
    best=(0,0); i=0
    while i<len(m):
        if m[i]:
            j=i
            while j<len(m) and m[j]: j+=1
            if j-i>best[1]-best[0]: best=(i,j)
            i=j
        else: i+=1
    seed=code[best[0]:best[1]]
    hits=[]; p=g7.find(seed)
    while p!=-1:
        cand=p-best[0]
        if cand>=0 and all((not m[k]) or g7[cand+k]==code[k] for k in range(len(code))): hits.append(cand+g7b+(a-st))
        p=g7.find(seed,p+1)
    return hits, sum(m), len(code)
if __name__=='__main__':
    for x in sys.argv[1:]:
        a=int(x,0); h,k,n=match(a,4,28)   # calibrated window (see M1M2-FEASIBILITY.md)
        print(f'{a:#09x} -> {[hex(v) for v in h]}  ({k}/{n} bytes compared)')
