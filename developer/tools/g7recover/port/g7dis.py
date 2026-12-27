"""G7 program disassembly helpers (RAM base 0x20000). ARM + Thumb via capstone."""
import capstone
BASE = 0x20000
_PROG = None
def prog():
    global _PROG
    if _PROG is None:
        import os
        here = os.path.dirname(os.path.abspath(__file__))
        # repo-root/decrypted_g7/program.plaintext.bin
        root = here
        while root != "/" and not os.path.exists(os.path.join(root, "decrypted_g7")):
            root = os.path.dirname(root)
        _PROG = open(os.path.join(root, "decrypted_g7", "program.plaintext.bin"), "rb").read()
    return _PROG
def at(ram):          # file offset for a RAM address
    return ram - BASE
def md(thumb):
    m = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB if thumb else capstone.CS_MODE_ARM)
    m.detail = False
    return m
def dis(ram, n=16, thumb=False):
    p = prog(); off = at(ram & ~1); code = p[off:off + n*4]
    out = []
    for i in m_iter(code, ram & ~1, thumb):
        out.append(i)
        if len(out) >= n: break
    return out
def m_iter(code, addr, thumb):
    return md(thumb).disasm(code, addr)
def show(ram, n=20, thumb=False):
    for i in dis(ram, n, thumb):
        print(f"  {i.address:#010x}: {i.mnemonic:8s} {i.op_str}")
