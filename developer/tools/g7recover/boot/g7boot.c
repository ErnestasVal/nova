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
/* pool budgets (loader/MEMMAP.md live minimum free: pool 3 276.7 KiB, pool 4 121.8 KiB, pool 11 80.9 KiB) */
#define MAIN_MAX   0x30000u
#define FAR_MAX    0x10000u
#define SCR_MAX    0xF000u
#define KEEP3      0x10000u            /* free bytes each pool must keep after NOVA's block (largest free block) */
#define KEEP4      0x8000u
#define KEEP11     0x4000u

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

static T_CTSK ck;
static u32 bstack[0x800 / 4] __attribute__((aligned(8)));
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

static void boot_task(u32 exinf)
{
    (void)exinf;
    void *r3 = 0, *r4 = 0, *r11 = 0;
    u32 h[12];
    g7boot_st.step = ST_TASK; g7boot_st.t_task = sys_ticks();
    u32 t0 = sys_ticks(), stable = 0;
    while (stable < 10) {                                   /* 1 s on the live-view screen */
        stable = camera_ready() ? stable + 1 : 0;
        if (sys_ticks() - t0 > READY_MS) { fail(9); goto log; }
        dly_tsk(100);
    }
    if (fs_open(&f, NOVA_PATH, 2, 0)) { fail(1); goto log; }
    g7boot_st.step = ST_HDR;
    if (rd(h, HDR_SIZE) != HDR_SIZE || h[0] != 0x3137474eu || h[1] != HDR_SIZE) { fail(2); goto close; }
    u32 fsz = h[2], msz = h[3], far = h[4], scr = h[5], nrel = h[6], entry = h[7], csum = h[10];
    if (h[8] != FAR_V || h[9] != SCR_V || fsz & 3 || fsz > msz || msz > MAIN_MAX || far > FAR_MAX || scr > SCR_MAX ||
        entry >= fsz || nrel > fsz / 4) { fail(3); goto close; }
    g7boot_st.step = ST_ALLOC; g7boot_st.nrel = nrel;
    u32 m = (u32)grab(3, msz, KEEP3, &r3), fb = (u32)grab(4, far, KEEP4, &r4), sb = (u32)grab(11, scr, KEEP11, &r11);
    g7boot_st.main = m; g7boot_st.far = fb; g7boot_st.scr = sb;
    if (!m || !fb || !sb) { fail(4); goto release; }
    g7boot_st.step = ST_IMAGE;
    if (rd((void *)m, fsz) != fsz) { fail(5); goto release; }
    u32 sum = 0x4e4f5641u;
    for (u32 *p = (u32 *)m, *e = (u32 *)(m + fsz); p < e; p++) sum += *p;
    g7boot_st.step = ST_RELOC;
    for (u32 done = 0; done < nrel; ) {
        u32 k = nrel - done > 256u ? 256u : nrel - done;
        if (rd(chunk, k * 4) != k * 4) { fail(6); goto release; }
        for (u32 i = 0; i < k; i++) {
            u32 o = chunk[i]; sum += o;
            if (o > fsz - 4 || (o & 3)) { fail(7); goto release; }
            u32 *w = (u32 *)(m + o), v = *w;
            if (v >= SCR_V) v = v - SCR_V + sb; else if (v >= FAR_V) v = v - FAR_V + fb; else v += m;
            *w = v;
        }
        done += k;
    }
    if (sum != csum) { fail(8); goto release; }          /* a damaged file: never run it */
    fs_close(&f);
    zero(m + fsz, msz - fsz); zero(fb, far); zero(sb, scr);
    dcache_clean((void *)m, msz); g7b_icache_all();
    g7boot_st.step = ST_STARTED;
    write_log();                                            /* before NOVA runs: its own card log is NOVA.RUN */
    g7boot_st.entry_ret = (u32)((int (*)(void *))(m + entry))((void *)0x3f100);   /* NOVA's entry: creates its task */
    g7boot_st.t_done = sys_ticks();
    goto idle;
release:
    if (r3) REL_MPL(3, r3);
    if (r4) REL_MPL(4, r4);
    if (r11) REL_MPL(11, r11);
close:
    fs_close(&f);
log:
    write_log();
idle:
    for (;;) dly_tsk(1000);
}

__attribute__((section(".text.entry"))) int g7boot_entry(void *status)
{
    (void)status;
    extern u32 __bss_start[], __bss_end[];
    u32 restored = (u32)restore_sites();                /* before anything else: no site may branch into stale code */
    for (u32 *p = __bss_start; p < __bss_end; p++) *p = 0;
    g7boot_st.magic = 0x544f4f42u; g7boot_st.step = ST_ENTRY; g7boot_st.restored = restored;
    ck.tskatr = 2; ck.exinf = 0; ck.task = boot_task; ck.itskpri = 150; ck.stksz = sizeof bstack; ck.stk = bstack;
    return acre_tsk(&ck);
}
