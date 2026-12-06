#ifndef CASTLE_HD_POINTER_H
#define CASTLE_HD_POINTER_H

#include <windows.h>

BOOL castle_hd_clip_cursor(const RECT *legacy_bounds);
BOOL castle_hd_get_pointer(int padding, POINT *position);
BOOL castle_hd_pointer_in_margin(POINT *client_position);
BOOL castle_hd_uses_software_cursor(void);
void castle_hd_update_pointer(int padding);
BOOL castle_hd_read_cursor(const char *path, unsigned sprite, unsigned width, unsigned height, BYTE *pixels);
void music_wide_clear_pointer(void);
int music_wide_mouse_x(int x);

#endif
