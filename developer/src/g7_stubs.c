/* g7_stubs.c - G7 build only (build.sh G7=1): stand-ins for native.c and pstyle.c, which are not ported to the G7.
 *
 * native.c runs NOVA calls in the camera's UI task by patching the firmware's UI message path, and pstyle.c edits the
 * firmware's Photo Style tables (used for the V-Log base under card LUTs). Both patch GX80 addresses, so the G7 build
 * leaves them out. Every stub reports "not available" in the way the callers already handle as a refusal; nothing here
 * touches firmware memory. Consequence on the G7: no camera-UI integration, and no Photo Style base under LUTs (the
 * 3D LUT itself is written into the image engine's register image as on the GX80).
 */
#include "plat.h"
#include "native.h"
#include "pstyle.h"

int ui_hook_enable(void) { return -1; }                                   /* callers treat < 0 as "UI hook refused" */
int ui_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3) { (void)fn; (void)a0; (void)a1; (void)a2; (void)a3; return -1; }

int pstyle_refresh(void) { return -1; }
int pstyle_rows_of_style(int base_style, int *rows, int max) { (void)base_style; (void)rows; (void)max; return 0; }
void pstyle_row_ptrs(int row, u32 out[4]) { (void)row; out[0] = out[1] = out[2] = out[3] = 0; }
int pstyle_install_curve(int row, const u8 rec[42], int which) { (void)row; (void)rec; (void)which; return -1; }
void pstyle_restore_all_rows(void) {}
int pstyle_row_is_rom(int row) { (void)row; return 1; }
void pstyle_restore_all_families(void) {}
const u8 *pstyle_rom_family(int f) { (void)f; return 0; }
