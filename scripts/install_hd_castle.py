"""Build and install the optional HD castle entrance from assets/artwork/1.jpg."""
import hashlib
from io import BytesIO
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from urllib.request import urlopen
import zipfile

from PIL import Image

from project_paths import ARTWORK, BUILD, CACHE, GAME, RENDERER


SOURCE_URL = "https://codeload.github.com/FunkyFr3sh/cnc-ddraw/zip/refs/tags/v7.1.0.0"
SOURCE_HASH = "a4f638383364e3bc1e4682b1d549a1f5400fa0cc312ee216d1b42555b1c814eb"  # pragma: allowlist secret
BOOK_HASH = "adfa5eb443dfed6f71d3a6c58ba69f982b46a09da6ad78e4c01bc8403a657c5f"  # pragma: allowlist secret


def patch_source(path, replacements):
    text = path.read_text(encoding="utf-8")
    for old, new in replacements:
        if text.count(old) != 1:
            raise ValueError(f"The upstream source has changed: {path.name}")
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")


def patch_renderer(source):
    renderer = source / "src/render_ogl.c"
    replacements = (
        ('#include "config.h"', '#include "config.h"\n#include "castle_hd_pointer.h"'),
        (
            "static void ogl_render();",
            """void castle_hd_init(void);
BOOL castle_hd_matches(const IDirectDrawSurfaceImpl *surface);
void castle_hd_draw(GLuint surface_texture, GLuint palette_texture, GLuint vao, int x, int y,
                    int width, int height, int canvas_width);
void castle_hd_release(void);

static void ogl_render();""",
        ),
        (
            "    DWORD timeout = g_config.minfps > 0 ? g_ddraw.minfps_tick_len : INFINITE;",
            """    if (g_oglu_got_version3 && g_ogl.main_vao)
        castle_hd_init();

    DWORD timeout = g_config.minfps > 0 ? g_ddraw.minfps_tick_len : INFINITE;""",
        ),
        (
            "        BOOL scale_changed = FALSE;",
            """        BOOL scale_changed = FALSE;
        BOOL castle_background = FALSE;""",
        ),
        (
            "            if (g_config.lock_surfaces)\n                LeaveCriticalSection(&g_ddraw.primary->cs);",
            """            castle_background = castle_hd_matches(g_ddraw.primary);
            if (g_config.lock_surfaces)
                LeaveCriticalSection(&g_ddraw.primary->cs);""",
        ),
        (
            "        if (g_ddraw.bnet_active)\n            glClear(GL_COLOR_BUFFER_BIT);",
            """        if (castle_background && !g_ddraw.child_window_exists)
        {
            castle_hd_draw(g_ogl.surface_tex_ids[tex_index], g_ogl.palette_tex_ids[pal_index],
                           g_ogl.main_vao,
                           g_ddraw.render.viewport.x,
                           g_ddraw.render.viewport.y + g_ddraw.render.opengl_y_align,
                           g_ddraw.render.viewport.width, g_ddraw.render.viewport.height,
                           g_ddraw.render.width);
            glUseProgram(g_ogl.main_program);
        }
        else
        {
            castle_hd_update_pointer(0);
        }

        if (g_ddraw.bnet_active)
            glClear(GL_COLOR_BUFFER_BIT);""",
        ),
        (
            "static BOOL ogl_release_resources()\n{",
            """static BOOL ogl_release_resources()
{
    castle_hd_release();""",
        ),
    )
    patch_source(renderer, replacements)
    shutil.copy2(RENDERER / "castle/castle_hd.c", source / "src/castle_hd.c")
    shutil.copy2(RENDERER / "castle/castle_hd_pointer.h", source / "inc/castle_hd_pointer.h")


def patch_mouse(source):
    include = ('#include "config.h"', '#include "config.h"\n#include "castle_hd_pointer.h"')
    patch_source(source / "src/mouse.c", (
        include,
        (
            "        real_MapWindowPoints(g_ddraw.hwnd, HWND_DESKTOP, (LPPOINT)&rc, 2);\n"
            "        real_ClipCursor(&rc);",
            "        castle_hd_clip_cursor(&rc);",
        ),
        (
            "        g_mouse_locked = TRUE;",
            """        g_mouse_locked = TRUE;
        if (castle_hd_uses_software_cursor())
            real_SetCursor(NULL);""",
        ),
    ))
    patch_source(source / "src/winapi_hooks.c", (
        ('#include "mouse.h"', '#include "mouse.h"\n#include "castle_hd_pointer.h"'),
        (
            "            real_MapWindowPoints(g_ddraw.hwnd, HWND_DESKTOP, (LPPOINT)&dst_rc, 2);\n\n"
            "            return real_ClipCursor(&dst_rc);",
            "            return castle_hd_clip_cursor(&dst_rc);",
        ),
        (
            "    return real_SetCursor(hCursor);",
            "    return real_SetCursor(castle_hd_uses_software_cursor() ? NULL : hCursor);",
        ),
        (
            "        switch (LOWORD(lpMsg->message))",
            """        if (lpMsg->message >= WM_LBUTTONDOWN && lpMsg->message <= WM_XBUTTONDBLCLK &&
            castle_hd_pointer_in_margin(NULL))
        {
            lpMsg->message = WM_NULL;
            return;
        }

        switch (LOWORD(lpMsg->message))""",
        ),
    ))
    patch_source(source / "src/wndproc.c", (
        include,
        (
            "    case WM_SETCURSOR:\n    {",
            """    case WM_SETCURSOR:
    {
        if (hWnd == g_ddraw.hwnd && LOWORD(lParam) == HTCLIENT &&
            castle_hd_uses_software_cursor())
        {
            real_SetCursor(NULL);
            return TRUE;
        }""",
        ),
        (
            "    static BOOL in_size_move = FALSE;",
            """    if (hWnd == g_ddraw.hwnd && uMsg >= WM_LBUTTONDOWN && uMsg <= WM_XBUTTONDBLCLK &&
        castle_hd_pointer_in_margin(NULL))
        return 0;

    if (hWnd == g_ddraw.hwnd && uMsg == WM_MOUSEMOVE &&
        castle_hd_pointer_in_margin(NULL))
        ReleaseSemaphore(g_ddraw.render.sem, 1, NULL);

    static BOOL in_size_move = FALSE;""",
        ),
    ))


def build_wrapper(staging):
    archive = CACHE / "cnc-ddraw-source-7.1.0.0.zip"
    if not archive.is_file():
        CACHE.mkdir(parents=True, exist_ok=True)
        with urlopen(SOURCE_URL, timeout=30) as response:
            archive.write_bytes(response.read())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SOURCE_HASH:
        raise ValueError(f"Invalid cnc-ddraw source archive: {archive}")

    with zipfile.ZipFile(archive) as package:
        package.extractall(staging)
    source = staging / "cnc-ddraw-7.1.0.0"
    patch_renderer(source)
    patch_mouse(source)

    tools = CACHE / "toolchain/w64devkit/bin"
    env = os.environ.copy()
    env["PATH"] = str(tools) + os.pathsep + env["PATH"]
    make = shutil.which("make", path=env["PATH"])
    compiler = shutil.which("i686-w64-mingw32-gcc", path=env["PATH"])
    if not make or not compiler:
        raise ValueError("Install an x86 MinGW toolchain with make, or extract w64devkit x86 under work/cache/toolchain.")
    subprocess.run([make, "-j4", "COMMIT=7.1.0.0", "BRANCH=Magicland-HD"], cwd=source, env=env, check=True)
    return source / "ddraw.dll"


def castle_master():
    art = ARTWORK / "1.jpg"
    return art if art.is_file() else ARTWORK.with_name("artwork_manual") / "1.jpg"


def prepare_book(game, hd):
    flic = (game / "menugfx/BOOK_OFF.FLC").read_bytes()
    if hashlib.sha256(flic).hexdigest() != BOOK_HASH:
        print("Using the disc book artwork for this edition.", flush=True)
        return
    # The disc FLC includes an animator prefix and nonzero reserved bytes.
    # Pillow can decode the first frame after removing the prefix in memory.
    header = bytearray(flic[:128])
    frame_offset, = struct.unpack_from("<I", header, 80)
    header[20:22] = bytes(2)
    header[42:80] = bytes(38)
    header[88:] = bytes(40)
    with Image.open(BytesIO(header + flic[frame_offset:])) as frame:
        # Only the flat parchment is eligible for a surface treatment.
        mask = frame.convert("RGB").convert("RGBA")
        paper = (255, 235, 223)
        alpha = bytes(255 if pixel == paper else 0 for pixel in mask.convert("RGB").getdata())
        mask.putalpha(Image.frombytes("L", mask.size, alpha))
        mask.save(hd / "BookPaper.png")


def prepare_art(game, staging):
    with Image.open(castle_master()) as image:
        # Preserve the centered 4:3 doorway alignment and include the widescreen margins.
        width, height = image.size
        if (width, height) != (2752, 1536):
            raise ValueError("Expected the aligned 2752 by 1536 castle entrance image.")
        image.crop((11, 0, 2741, 1536)).convert("RGB").save(staging / "CastleEntranceWide.png")

    with Image.open(game / "FS6MENU/BACKD.PCX") as reference:
        if reference.mode != "P" or reference.size != (640, 480):
            raise ValueError("Expected the game's 640 by 480 indexed castle background.")
        palette = bytes(reference.getpalette())
        if len(palette) != 768:
            raise ValueError("Expected a 256-colour reference palette.")
        (staging / "CastleEntrance.idx").write_bytes(reference.tobytes() + palette)
    prepare_book(game, staging)


def install_hd(game, staging):
    prepare_art(game, staging)
    bundled = RENDERER / "ddraw.dll"
    if bundled.is_file():
        expected = bundled.with_suffix(".sha256").read_text(encoding="ascii").strip()
        if hashlib.sha256(bundled.read_bytes()).hexdigest() != expected:
            raise ValueError("The bundled HD renderer is damaged. Extract the patcher again.")
        wrapper = staging / bundled.name
        shutil.copy2(bundled, wrapper)
    else:
        wrapper = build_wrapper(staging)
    hd = game / "HD"
    hd.mkdir(exist_ok=True)
    wrapper.replace(game / "ddraw.dll")
    for name in ("CastleEntranceWide.png", "CastleEntrance.idx", "BookPaper.png"):
        prepared = staging / name
        if prepared.is_file():
            prepared.replace(hd / name)
        else:
            (hd / name).unlink(missing_ok=True)


def main():
    if not (GAME / "Magic.exe").is_file():
        raise ValueError("Build the Windows 11 game before installing the HD castle.")
    with tempfile.TemporaryDirectory(prefix="hd-castle-", dir=BUILD) as folder:
        install_hd(GAME, Path(folder))
    print("HD castle installed. Open Magic.exe or Play Magicland.cmd.")


if __name__ == "__main__":
    main()
