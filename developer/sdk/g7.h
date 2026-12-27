/* g7.h -- Lumix DMC-G7 firmware (fw 2.2) entry points and kernel API used by a NOVA port.
 *
 * Program image is linked/loaded at 0x00020000 (same as the GX80). Thumb unless noted. Addresses are
 * linked (RAM) addresses; the FW() macro sets bit 0 for Thumb BLX. Re-derived from the decrypted G7
 * program with Ghidra (developer/tools/g7recover/ghidra/); each entry's evidence is in that folder's
 * g7_symbols.tsv. STATUS: platform layer partially mapped -- caches/IRQ and the file API are done and
 * verified; the kernel group is still TODO (see bottom). Not yet a complete SDK.
 */
#pragma once
typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;
typedef struct { u8 raw[0x20]; } fs_file;                       /* file handle object (size per GX80; verify) */
#define FW(ret, name, addr, ...) static ret (* const name)(__VA_ARGS__) = (ret (*)(__VA_ARGS__))((addr) | 1)

/* ---- caches (ARM-mode leaf routines) -- CONFIRMED (CP15 scan + disassembly) ---- */
/* 0x40d714: irq-guarded loop of MCR p15,0,Rn,c7,c10,1 (DCCMVAC) over [addr, addr+len), 0x40 stride */
static void (* const dcache_clean)(void *addr, u32 len)  = (void (*)(void *, u32))0x40d714;
/* 0x40d828: MCR p15,0,r0,c7,c5,0 (ICIALLU) + c7,c5,6 (BPIALL), DSB/ISB/DMB; no args */
static void (* const icache_invalidate_all)(void)        = (void (*)(void))0x40d828;
/* 0x40d600: clean+invalidate by MVA (DCCIMVAC, c7,c14,1); NOVA may not need it */
static void (* const dcache_clean_invalidate)(void *addr, u32 len) = (void (*)(void *, u32))0x40d600;

/* ---- interrupt lock ----
 * The G7 firmware exposes only bare CPSID/CPSIE leaves (0x40d5e0 disable, 0x40d5f0 enable) that do not
 * return the previous state (unlike the GX80's irq_lock/irq_restore). NOVA inlines the state-preserving
 * form here instead of calling firmware (ARMv7-A; this header is NOVA's own). CONFIRMED primitives. */
static inline u32  irq_lock(void)      { u32 s; __asm__ volatile("mrs %0, cpsr\n\tcpsid i" : "=r"(s) :: "memory"); return s; }
static inline void irq_restore(u32 st) { __asm__ volatile("msr cpsr_c, %0" :: "r"(st) : "memory"); }

/* ---- filesystem (Thumb) -- CONFIRMED via Ghidra decompile + caller analysis (g7_symbols.tsv).
 * NOTE: the G7 file API is RICHER than the GX80's 4/3-arg wrappers. Signatures below are the observed
 * ones; a NOVA port adapts its callers (fw.c) to them, or adds thin wrappers. 0 = success for all.
 * The shared descriptor resolvers are FUN_002afa42 / FUN_0011b444 (not exported here). */

/* open: builds open flags from `access` (1->RD,2->WR,else RDWR) and `disp` (create/truncate: ->0x400/
 * 0x200/0x100); returns the handle via `out`. From caller 0x3abd50: fs_open(dev,&h,path,access,disp,flags). */
FW(int, fs_open,  0x2b0260, void *dev, fs_file **out, const char *path, int access, int disp, int flags);
/* read into `buf` (<=len), bytes read in *nread. From caller 0x3abd50 (loads 0x20/0x10 bytes, then parses). */
FW(int, fs_read,  0x2b04fa, fs_file *f, void *buf, u32 len, u32 *nread, int flush, const char *mode);
/* write `buf` (len bytes), bytes written in *nwritten. From caller 0x3ac300 (buffer filled before call). */
FW(int, fs_write, 0x2b05c0, fs_file *f, const void *buf, u32 len, u32 *nwritten, int flush, const char *mode);
/* close/release the handle (clears descriptor-table slots). One arg. */
FW(int, fs_close, 0x2b03ee, fs_file *f);
/* seek: whence==1 is SEEK_CUR (offset is negated); `mode`/`whence` select the base. */
FW(int, fs_seek,  0x2b06ec, fs_file *f, int offset, int whence, u32 mode);

/* aux file-API members (not needed by the core port, labelled for reference):
 *   0x2b08b8 path op (delete/unlink; seen in cleanup paths)   0x2b1118 path-flag op (chmod/mkdir?)
 *   0x2b121a / 0x2b1392 directory enumerate (opendir/readdir + closedir)
 *   0x2b1e3a path-prep helper (called before opens)           0x2b06ec..0x2b1e7e is the file module */

/* ---- kernel (uITRON-style service calls) (Thumb) -- CONFIRMED via Ghidra decompile.
 * Found by behaviour (no string anchors): uITRON error returns (E_ID 0xffffffee, E_PAR 0xffffffef,
 * E_CTX 0xffffffe7), the TCB layout (priority at +0x2c, state at +0xec, wait-timeout at +0x4c), and the
 * GX80->G7 address delta (~-0x2a0..-0x2f8) fixed by dly_tsk/sys_ticks. g7_symbols.tsv has the evidence. */
FW(u32, sys_ticks,   0x32348, void);                 /* reads the system tick counter under lock, returns it */
FW(int, dly_tsk,     0x2e244, u32 ms);               /* current task -> wait state, timeout = ms+1 ticks */
#define os_sleep_ms dly_tsk                           /* same call on the GX80 too */
FW(int, get_pri,     0x2e388, int tskid, int *pri);  /* reads TCB+0x2c into *pri; tskid 0 = self */
FW(int, chg_pri,     0x2cb20, int tskid, int pri);   /* sets priority (1..0x200) and re-sorts ready queue */

/* bonus kernel primitives found while mapping (not needed by NOVA's SDK, kept for reference):
 *   loc_cpu 0x29e90   wai_sem 0x30d4c   sig_sem 0x2f5ce   wup_tsk 0x2ca66   set_flg 0x2e56c
 *   clr_flg 0x2cca8   cre_sem 0x2d552   acre_sem 0x2c8e0  cre_mtx 0x2cd6e   cre_mpf 0x2d6e8
 *   internal: ctx-sense 0x3197c  loc 0x31a2c / unl 0x31ac0  current-TCB 0x30926 / 0x3094e(by id) */

/* T_CTSK (uITRON): pk[0]=attr pk[1]=exinf pk[2]=task pk[3]=itskpri pk[4]=stksz pk[5]=stk. Confirmed by
 * acre_tsk's validation (task!=0, stksz>=200, itskpri 1..0x1ff). */
typedef struct { u32 tskatr; u32 exinf; void (*task)(u32); u32 itskpri; u32 stksz; void *stk; } T_CTSK;

/* task create -- CONFIRMED: GX80 acre_tsk (0x2cc70) prologue byte-matches G7 0x2c978 (unique), and its
 * packet validation is T_CTSK; allocates an auto id, calls the task creator FUN_0002d600, returns id>0
 * or a negative uITRON error. cre_tsk (explicit id) is 0x2d6e8. */
FW(int, acre_tsk, 0x2c978, const T_CTSK *pk);

/* boot indicator / lamp -- CONFIRMED: GX80 indicator_set (0x243c2e) byte-matches G7 0x23ca96 (unique);
 * validates id<3 / state<6 and writes the LED hardware register 0x440. GX80 ABI is (r0=id, r1=state). */
FW(int, indicator_set, 0x23ca96, int id, int state);

/* ---- STILL TODO ---- fwid words (4 version-detect BL sites) and the SD-boot loader (sources not public). */
