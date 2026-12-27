/* g7_fwid.h -- is this camera running the G7 firmware NOVA was built for?  (G7 fw 2.2)
 *
 * Mirrors developer/src/fwid.h (the GX80 version check). At start-up nova_entry reads a few program
 * words that are distinctive to this firmware and refuses to install anything when they do not match
 * (wrong camera, or a G7 firmware version NOVA was not built for) -- NOVA patches fixed addresses, so
 * running on the wrong image would be unsafe.
 *
 * The sites are BL (bl.w) instructions: their encoded word embeds a PC-relative offset to the callee,
 * so if the callee sits at a different address in another firmware the word differs. Picked at four
 * spread, far-call sites in the main program code (present in RAM at run time, program base 0x20000).
 *
 * CAVEAT: only G7 fw 2.2 was available when these were captured, so they are verified to identify
 * *this* image but not proven to DIFFER on another G7 version (unlike the GX80 fwid.h, which was
 * cross-checked against v1.2 and v1.3). When another G7 firmware is available, re-capture these words
 * on it and keep only the sites whose words differ -- exactly as tools/port13 did for the GX80.
 * THIS FILE IS FIRMWARE-SPECIFIC (unlike the GX80 fwid.h, which is version-independent).
 */
#pragma once
#ifndef NOVA_FW
#define NOVA_FW 22            /* G7 firmware 2.2 */
#endif

#define FWID_N 4
/* RAM addresses of the four bl.w sites (program base 0x20000). */
static const unsigned int FWID_ADDR[FWID_N] = { 0x000a0024u, 0x000c804au, 0x000f0046u, 0x00111224u };
/* The bl.w words at those sites on G7 fw 2.2 (hw1 | hw2<<16). */
static const unsigned int FWID_G7[FWID_N]   = { 0xfd7cf78cu, 0xf8cbf0b0u, 0xfae3f00du, 0xffd9f013u };
/* for reference: these call bl 0x2cb20(chg_pri) / 0x1781e4 / 0xfd610 / 0x1251da */

/* 22 (G7 fw 2.2) or 0 (unknown firmware -> stay inert, like the GX80 NB_WRONGFW path). */
static inline int fwid_detect(void)
{
    int m = 1;
    for (int i = 0; i < FWID_N; i++) {
        unsigned int w = *(volatile const unsigned short *)FWID_ADDR[i]
                       | ((unsigned int)*(volatile const unsigned short *)(FWID_ADDR[i] + 2) << 16);
        m &= (w == FWID_G7[i]);
    }
    return m ? 22 : 0;
}
