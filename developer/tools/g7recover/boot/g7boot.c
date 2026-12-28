/* g7boot.c - G7 NOVA bootstrap ("starter"). Loaded by the SD loader to 0x3c800 (a:\GX80LDR.BIN, at most 0x2800 bytes)
 * and called at load+9 during boot. Design: tools/g7recover/port/G7-BUILD-PLAN.md. NOT RUN ON A CAMERA YET.
 *
 * At the loader's call (boot context, must return quickly):
 *   1. put back every NOVA hook site that still branches into the veneer area (a previous NOVA instance survived a
 *      power-switch restart: RAM keeps the patches, its task and pool blocks are gone), then clear the veneers;
 *   2. create the boot task and return.
 * In the boot task (pool calls need a task context: pget_mpl checks it):
 *   2b. wait until the camera is on its live-view screen (UI app 1, memmode 0x1a: both confirmed live), at most 30 s:
 *      NOVA itself waits for that too, and the pools are then in the state measured on the camera;
 *   3. read the a:\NOVAG7.BIN header and check it (magic, sizes against the pool budgets);
 *   4. for pools 3 / 4 / 11: require the largest free block to keep a margin after NOVA's block (ref_mpl), then
 *      pget_mpl the block (+64 for 64-byte alignment);
 *   5. read the image into the main block, read + apply the relocation table, verify the checksum over image + table;
 *   6. zero the main BSS and both far blocks (they were BSS on the GX80); clean the D-cache, invalidate the I-cache;
 *   7. call NOVA's entry (it creates NOVA's task and returns).
 * Any failure: the blocks are given back, NOVA is not started, the camera stays stock. The outcome (step, reason,
 * block addresses) goes to a:\G7BOOT.LOG in every case (g7boot_st lives below 0x4c0000, where service-mode reads hang).
 */
#include "g7.h"
#include "g7_addr.h"

#define LOAD_BASE  0x3c800u
#define NOVA_PATH  "a:\\NOVAG7.BIN"
#define LOG_PATH   "a:\\G7BOOT.LOG"
#define READY_MS   30000u
#define HDR_SIZE   48u
#define FAR_V      0x40000000u
#define SCR_V      0x50000000u
#define MAIN_MAX   0x30000u
#define FAR_MAX    0x10000u
#define SCR_MAX    0xF000u
/* NEW load target (BOOTSTRAP-DEBUG.md): the firmware fs works only in the boot thread (g7boot_entry), not in a task,
 * so NOVA is loaded SYNCHRONOUSLY in g7boot_entry -- and into the confirmed-free program tail, NOT pool blocks (which
 * likely need the camera booted). main/far/scratch are laid out contiguously in the tail; the LUT_ONLY image (~278
 * KiB) fits the ~500 KiB tail with room to spare. The tail is in the program's executable region (code runs there). */
#define TAIL_BASE  0x7a3000u           /* loader/MEMMAP.md: program ends 0x7a2ef4; 0x7a2ef4..0x820000 is free (0xFF) */
#define TAIL_END   0x820000u

typedef int (*ref_mpl_t)(int id, u32 *r3);        /* r3 = {wtskid, fmplsz (total free), fblksz (largest free block)} */
typedef int (*pget_mpl_t)(int id, u32 size, void **p);
typedef int (*rel_mpl_t)(int id, void *p);
#define REF_MPL  ((ref_mpl_t)(G7_REF_MPL | 1))
#define PGET_MPL ((pget_mpl_t)(G7_PGET_MPL | 1))
#define REL_MPL  ((rel_mpl_t)(G7_REL_MPL | 1))

/* status, readable over USB by address (map file): step reached, reason, block addresses, NOVA's entry return */
typedef struct { u32 magic, step, why, restored, main, far, scr, entry_ret, nrel, t_task, t_done; } g7boot_state;
volatile g7boot_state g7boot_st;
enum { ST_ENTRY = 1, ST_TASK, ST_HDR, ST_ALLOC, ST_IMAGE, ST_RELOC, ST_STARTED, ST_FAILED = 0x80 };

#ifdef G7BOOT_DIAG
static T_CTSK ck;                                       /* only the DIAG build still spawns a task */
static u32 bstack[0x800 / 4] __attribute__((aligned(8)));
#endif
static u32 chunk[256];                                  /* relocation table chunk (1 KiB) */
static fs_file f;

extern void g7b_store16x2(u32 addr, u32 h0, u32 h1);    /* g7boot_s.S */
extern void g7b_icache_all(void);

/* ---------------- hook sites (g7_addr.h): restore only what branches into our veneer area ---------------- */
typedef struct { u32 site; u8 orig[4]; } site_t;
static const site_t SITES[] = {
    { G7_IP_SITE,   G7_IP_ORIG },
    { G7_KEY_SITE,  { 0xff, 0xf7, 0x38, 0xfe } },       /* = G7_KEY_SITE_ORIG as bytes */
    { G7_SWAP_SITE, { 0x40, 0x4a, 0x70, 0xb5 } },
    { G7_VIS_SITE,  G7_VIS_ORIG },
    { G7_SRC_SITE0, G7_SRC_SITE0_ORIG },
    { G7_SRC_SITE1, G7_SRC_SITE1_ORIG },
};
static u32 branch_target(u32 at)                        /* Thumb-2 bl / b.w (T4) at `at`, or 0 */
{
    u32 h1 = *(volatile u16 *)at, h2 = *(volatile u16 *)(at + 2);
    if ((h1 & 0xf800) != 0xf000 || ((h2 & 0xd000) != 0xd000 && (h2 & 0xd000) != 0x9000)) return 0;   /* bl or b.w */
    u32 s = (h1 >> 10) & 1, j1 = (h2 >> 13) & 1, j2 = (h2 >> 11) & 1;
    u32 i1 = 1 - (j1 ^ s), i2 = 1 - (j2 ^ s);
    u32 off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3ff) << 12) | ((h2 & 0x7ff) << 1);
    if (s) off |= 0xfe000000u;
    return at + 4 + off;
}
static int restore_sites(void)
{
    int n = 0;
    for (u32 i = 0; i < sizeof SITES / sizeof SITES[0]; i++) {
        u32 a = SITES[i].site, t = branch_target(a);
        if (t < G7_VENEER_BASE || t >= G7_VENEER_BASE + 8u * G7_VENEER_N) continue;   /* stock bytes, or not ours */
        const u8 *o = SITES[i].orig;
        u32 st = irq_lock();
        g7b_store16x2(a, (u32)o[0] | (u32)o[1] << 8, (u32)o[2] | (u32)o[3] << 8);
        irq_restore(st);
        dcache_clean((void *)(a & ~0x3fu), 0x80);
        n++;
    }
    volatile u32 *v = (volatile u32 *)G7_VENEER_BASE;               /* the veneers: no site branches there now */
    for (u32 i = 0; i < 2u * G7_VENEER_N; i++) v[i] = 0;
    dcache_clean((void *)G7_VENEER_BASE, 8u * G7_VENEER_N);
    g7b_icache_all();
    return n;
}

/* ---------------- loading ---------------- */
static void fail(u32 why) { g7boot_st.why = why; g7boot_st.step |= ST_FAILED; }
static u32 rd(void *dst, u32 n)                         /* read exactly n bytes, in pieces */
{
    u32 got = 0;
    while (got < n) { u32 w = n - got > 0x8000u ? 0x8000u : n - got; int r = fs_read(&f, (u8 *)dst + got, w); if (r <= 0) break; got += (u32)r; }
    return got;
}
static void *grab(int pool, u32 size, u32 keep, void **raw)
{
    u32 r[3] = {0, 0, 0};
    *raw = 0;
    if (REF_MPL(pool, r) != 0 || r[2] < size + 64u + keep) return 0;   /* largest free block must keep the margin */
    if (PGET_MPL(pool, size + 64u, raw) != 0 || !*raw) { *raw = 0; return 0; }
    return (void *)(((u32)*raw + 63u) & ~63u);
}
static void zero(u32 a, u32 n) { for (u32 *p = (u32 *)a, *e = (u32 *)(a + n); p < e; p++) *p = 0; }

/* Load NOVAG7.BIN synchronously, in the boot-thread context (fs_read works here; it faults in a task). Lays main/
 * far/scratch out contiguously in the free program tail, relocates, verifies the checksum, and calls NOVA's entry
 * (which creates NOVA's own task and returns). Any failure returns cleanly: nothing ran, the camera boots stock. */
static void load_nova_sync(void)
{
    u32 h[12];
    if (fs_open(&f, NOVA_PATH, 2, 0)) return;                        /* no NOVAG7.BIN: boot stock */
    if (rd(h, HDR_SIZE) != HDR_SIZE || h[0] != 0x3137474eu || h[1] != HDR_SIZE) { fs_close(&f); return; }
    u32 fsz = h[2], msz = h[3], far = h[4], scr = h[5], nrel = h[6], entry = h[7], csum = h[10];
    if (h[8] != FAR_V || h[9] != SCR_V || (fsz & 3) || fsz > msz || msz > MAIN_MAX || far > FAR_MAX || scr > SCR_MAX ||
        entry >= fsz || nrel > fsz / 4) { fs_close(&f); return; }
    u32 m = TAIL_BASE;                                               /* main, then far, then scratch -- 64 B aligned */
    u32 fb = (m + msz + 63u) & ~63u;
    u32 sb = (fb + far + 63u) & ~63u;
    if (sb + scr > TAIL_END) { fs_close(&f); return; }               /* does not fit the tail */
    g7boot_st.main = m; g7boot_st.far = fb; g7boot_st.scr = sb; g7boot_st.nrel = nrel;
    if (rd((void *)m, fsz) != fsz) { fs_close(&f); return; }
    u32 sum = 0x4e4f5641u;
    for (u32 *p = (u32 *)m, *e = (u32 *)(m + fsz); p < e; p++) sum += *p;
    for (u32 done = 0; done < nrel; ) {
        u32 k = nrel - done > 256u ? 256u : nrel - done;
        if (rd(chunk, k * 4) != k * 4) { fs_close(&f); return; }
        for (u32 i = 0; i < k; i++) {
            u32 o = chunk[i]; sum += o;
            if (o > fsz - 4 || (o & 3)) { fs_close(&f); return; }
            u32 *w = (u32 *)(m + o), v = *w;
            if (v >= SCR_V) v = v - SCR_V + sb; else if (v >= FAR_V) v = v - FAR_V + fb; else v += m;
            *w = v;
        }
        done += k;
    }
    if (sum != csum) { fs_close(&f); return; }                       /* damaged file: never run it */
    fs_close(&f);
    zero(m + fsz, msz - fsz); zero(fb, far); zero(sb, scr);          /* BSS for each segment */
    dcache_clean((void *)m, msz); g7b_icache_all();
    g7boot_st.step = ST_STARTED;
    g7boot_st.entry_ret = (u32)((int (*)(void *))(m + entry))((void *)0x3f100);   /* NOVA entry: creates its task */
}

static char *hex8(char *p, u32 v) { for (int i = 28; i >= 0; i -= 4) { u32 d = (v >> i) & 15; *p++ = (char)(d < 10 ? '0' + d : 'a' + d - 10); } return p; }
static char *put(char *p, const char *s) { while (*s) *p++ = *s++; return p; }
static void write_log(void)                             /* one line, replaces the file; failures here are ignored */
{
    static char b[128]; char *p = b;
    p = put(p, "G7BOOT step="); p = hex8(p, g7boot_st.step); p = put(p, " why="); p = hex8(p, g7boot_st.why);
    p = put(p, " main="); p = hex8(p, g7boot_st.main); p = put(p, " far="); p = hex8(p, g7boot_st.far);
    p = put(p, " scr="); p = hex8(p, g7boot_st.scr); p = put(p, " nrel="); p = hex8(p, g7boot_st.nrel);
    p = put(p, " restored="); p = hex8(p, g7boot_st.restored); p = put(p, "\n");
    fs_file lf;
    if (fs_open(&lf, LOG_PATH, 1, 1)) return;
    fs_write(&lf, b, (u32)(p - b)); fs_close(&lf);
}
static int camera_ready(void) { return *(volatile u32 *)G7_UI_APP == 1 && *(volatile u32 *)G7_MEMMODE == G7_MEMMODE_LIVE; }

/* (The old task-based boot_task -- ready-wait + pool alloc + load + write_log -- was replaced by load_nova_sync(),
 * which runs synchronously in g7boot_entry: the firmware fs works only in the boot thread, not a task, and NOVA goes
 * in the program tail, not pools. See BOOTSTRAP-DEBUG.md. The pool helpers / camera_ready / write_log above are now
 * unused on the G7 and dropped by --gc-sections.) */

#ifdef G7BOOT_DIAG
/* Diagnostic bootstrap (DIAG=1): do nothing risky; write a:\G7BOOT.LOG after each step so the LAST line written says
 * how far it got. Each write_log overwrites the file. The step marks the furthest point reached before a reset:
 *   (no log)  -> crash before any write: acre_tsk / the task never ran, or fs_open/fs_write themselves fault
 *   step=a0   -> task ran and the FIRST fs write worked (task + fs_open/write/close OK) -- the big one
 *   step=a1   -> read G7_UI_APP (main=) and G7_MEMMODE (far=) without faulting
 *   step=a2   -> sys_ticks OK (scr=)
 *   step=a3   -> dly_tsk OK
 *   step=a4   -> fs_open on the real NOVA path returned (why= its rc; it may legitimately be "not found")
 *   step=a5   -> ref_mpl pool query OK (nrel= largest free block, restored= its rc)
 *   step=af   -> reached the end with nothing faulting
 */
static void mark(const char *name)   /* create an EMPTY marker file: fs_open(create)+fs_close works even in the task */
{
    fs_file m;
    if (fs_open(&m, name, 1, 1) == 0) fs_close(&m);
}
static volatile int g_syncrd;        /* result of the boot-thread fs_read test (set in g7boot_entry) */
static void try_sync_read(void)      /* runs in g7boot_entry == the loader's boot-thread context, where the loader's
                                      * own fs_read of GX80LDR.BIN succeeded. Tests whether fs_READ works HERE. */
{
    fs_file ff; u8 hdr[48];
    g_syncrd = -2;
    if (fs_open(&ff, NOVA_PATH, 2, 0)) return;                /* open failed */
    int r = fs_read(&ff, hdr, 48);                            /* THE TEST: a fault here resets the camera, no marker */
    fs_close(&ff);
    g_syncrd = (r != 48) ? 0 : ((hdr[0] == 0x4e && hdr[1] == 0x47 && hdr[2] == 0x37 && hdr[3] == 0x31) ? 2 : 1);
}
static void boot_task_diag(u32 exinf)
{
    (void)exinf;
    /* The boot-thread fs_read already ran (in g7boot_entry). Report its result as an EMPTY marker file whose NAME is
     * the result (fs_open-create works in the task, unlike fs_read/fs_write). If a marker appears, fs_READ works
     * synchronously in the boot thread -> load NOVA there, not in a task. If NO marker + the camera reset, fs_read
     * faults even in the boot thread. */
    dly_tsk(1500);
    const char *nm = g_syncrd == 2 ? "a:\\SR_MAGIC.TXT"       /* read 48 B, header magic 'NG71' OK -- the win */
                   : g_syncrd == 1 ? "a:\\SR_NOMAGIC.TXT"     /* read 48 B but wrong magic */
                   : g_syncrd == 0 ? "a:\\SR_READFAIL.TXT"    /* fs_read returned != 48 (no fault) */
                   :                 "a:\\SR_OPENFAIL.TXT";   /* fs_open failed */
    mark(nm);
    for (;;) dly_tsk(1000);
}
#endif

__attribute__((section(".text.entry"))) int g7boot_entry(void *status)
{
    (void)status;
    extern u32 __bss_start[], __bss_end[];
    for (u32 *p = __bss_start; p < __bss_end; p++) *p = 0;   /* BSS first, so globals set below survive */
    g7boot_st.magic = 0x544f4f42u; g7boot_st.step = ST_ENTRY;
#ifdef G7BOOT_DIAG
    try_sync_read();                                    /* boot-thread fs_read test (result in g_syncrd) */
    ck.tskatr = 2; ck.exinf = 0; ck.task = boot_task_diag; ck.itskpri = 150; ck.stksz = sizeof bstack; ck.stk = bstack;
    return acre_tsk(&ck);
#else
    /* All synchronous, in the boot thread (fs works here, not in a task): restore any prior NOVA hooks, then load NOVA
     * into the program tail and call its entry (which creates NOVA's own task). No bootstrap task, no pools. */
    g7boot_st.restored = (u32)restore_sites();
    load_nova_sync();
    return 0;
#endif
}
