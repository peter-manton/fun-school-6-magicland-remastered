/* Castle entrance background for the Magicland OpenGL wrapper. */
#include <stdio.h>
#include <stdlib.h>
#include <windows.h>

#include "castle_hd_pointer.h"
#include "config.h"
#include "dd.h"
#include "ddsurface.h"
#include "hook.h"
#include "lodepng.h"
#include "mouse.h"
#include "opengl_utils.h"

enum { WIDTH = 640, HEIGHT = 480, PALETTE_SIZE = 256 * 3 };
enum { CURSOR_WIDTH = 32, CURSOR_HEIGHT = 31, FIRST_SPRITE_OFFSET = 10, SPRITE_HEADER_SIZE = 26 };
static BYTE original[WIDTH * HEIGHT];
static BYTE palette[PALETTE_SIZE];
static GLuint program;
static GLuint background_reference, widescreen_art, cursor_sprite, book_paper;
static GLint legacy_fraction, image_fraction, margin_cursor;
static unsigned art_width;
static BOOL attempted;
static volatile LONG mouse_padding;

BOOL castle_hd_clip_cursor(const RECT *legacy_bounds)
{
    RECT bounds = *legacy_bounds;
    int padding = InterlockedCompareExchange(&mouse_padding, 0, 0);
    if (bounds.left == g_ddraw.mouse.x_adjust &&
        bounds.right == bounds.left + g_ddraw.render.viewport.width)
    {
        bounds.left -= padding;
        bounds.right += padding;
    }
    real_MapWindowPoints(g_ddraw.hwnd, HWND_DESKTOP, (LPPOINT)&bounds, 2);
    return real_ClipCursor(&bounds);
}

BOOL castle_hd_uses_software_cursor(void)
{
    return g_mouse_locked && InterlockedCompareExchange(&mouse_padding, 0, 0) > 0;
}

void castle_hd_update_pointer(int padding)
{
    if (InterlockedExchange(&mouse_padding, padding) != padding &&
        g_mouse_locked && g_ddraw.hwnd == real_GetForegroundWindow())
    {
        castle_hd_clip_cursor(&g_ddraw.mouse.rc);
        PostMessageA(g_ddraw.hwnd, WM_SETCURSOR, (WPARAM)g_ddraw.hwnd,
                     MAKELPARAM(HTCLIENT, WM_MOUSEMOVE));
    }
}

static BOOL castle_hd_get_pointer(int padding, POINT *position)
{
    if (!padding || !g_mouse_locked || !real_GetCursorPos(position) ||
        !real_ScreenToClient(g_ddraw.hwnd, position))
        return FALSE;

    int left = g_ddraw.render.viewport.x;
    int top = g_ddraw.render.viewport.y;
    return position->x >= left - padding &&
           position->x < left + g_ddraw.render.viewport.width + padding &&
           position->y >= top &&
           position->y < top + g_ddraw.render.viewport.height;
}

BOOL castle_hd_pointer_in_margin(POINT *client_position)
{
    int padding = InterlockedCompareExchange(&mouse_padding, 0, 0);
    POINT pt;
    if (!castle_hd_get_pointer(padding, &pt))
        return FALSE;
    int left = g_ddraw.render.viewport.x;
    if (pt.x >= left && pt.x < left + g_ddraw.render.viewport.width)
        return FALSE;
    if (client_position)
        *client_position = pt;
    return TRUE;
}

static BOOL read_reference(const char *path)
{
    FILE *file = fopen(path, "rb");
    if (!file)
        return FALSE;
    BOOL valid = fread(original, 1, sizeof(original), file) == sizeof(original) &&
                 fread(palette, 1, sizeof(palette), file) == sizeof(palette);
    fclose(file);
    return valid;
}

static BOOL read_cursor(const char *path, BYTE *pixels)
{
    /* Magic.exe reads sprite 0's pixels at record offset 26. The record
       length also includes two trailing bytes after the pixel rows. */
    FILE *file = fopen(path, "rb");
    if (!file)
        return FALSE;
    BYTE header[SPRITE_HEADER_SIZE];
    BOOL valid = fseek(file, FIRST_SPRITE_OFFSET, SEEK_SET) == 0 &&
                 fread(header, 1, sizeof(header), file) == sizeof(header) &&
                 header[8] == CURSOR_WIDTH && header[9] == 0 &&
                 header[10] == CURSOR_HEIGHT && header[11] == 0 &&
                 fread(pixels, 1, CURSOR_WIDTH * CURSOR_HEIGHT, file) == CURSOR_WIDTH * CURSOR_HEIGHT;
    fclose(file);
    return valid;
}

static void upload(GLuint texture, GLint format, unsigned width, unsigned height,
                   GLenum pixels_format, const BYTE *pixels, GLint filter)
{
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glTexImage2D(GL_TEXTURE_2D, 0, format, width, height, 0,
                 pixels_format, GL_UNSIGNED_BYTE, pixels);
}

static void load_book_paper(void)
{
    char path[MAX_PATH];
    int length = snprintf(path, sizeof(path), "%sHD\\BookPaper.png", g_config.dll_path);
    if (length < 0 || length >= sizeof(path))
        return;
    BYTE *pixels = NULL;
    unsigned width = 0, height = 0;
    if (!lodepng_decode32_file(&pixels, &width, &height, path) && width == WIDTH && height == HEIGHT)
    {
        glGenTextures(1, &book_paper);
        upload(book_paper, GL_RGBA8, width, height, GL_RGBA, pixels, GL_NEAREST);
    }
    free(pixels);
}

void castle_hd_init(void)
{
    if (attempted)
        return;
    attempted = TRUE;
    char path[MAX_PATH];
    int length = snprintf(path, sizeof(path), "%sHD\\CastleEntrance.idx", g_config.dll_path);
    if (length < 0 || length >= sizeof(path) || !read_reference(path))
        return;
    BYTE hand[CURSOR_WIDTH * CURSOR_HEIGHT];
    length = snprintf(path, sizeof(path), "%sFS6MENU\\GFX\\CURSORS.MSD", g_config.dll_path);
    if (length < 0 || length >= sizeof(path) || !read_cursor(path, hand))
        return;
    length = snprintf(path, sizeof(path), "%sHD\\CastleEntranceWide.png", g_config.dll_path);
    if (length < 0 || length >= sizeof(path))
        return;

    BYTE *art = NULL;
    unsigned width = 0, height = 0;
    if (lodepng_decode32_file(&art, &width, &height, path))
    {
        free(art);
        return;
    }

    char vertex[] =
        "#version 130\n"
        "out vec2 uv;\n"
        "void main() {\n"
        "  vec2 pos[4] = vec2[4](vec2(0,0),vec2(1,0),vec2(1,1),vec2(0,1));\n"
        "  uv = pos[gl_VertexID];\n"
        "  gl_Position = vec4(uv.x * 2.0 - 1.0, 1.0 - uv.y * 2.0, 0, 1);\n"
        "}\n";
    char fragment[] =
        "#version 130\n"
        "in vec2 uv;\n"
        "uniform sampler2D liveIndices, originalIndices, art, cursorSprite, livePalette, bookPaper;\n"
        "uniform bool hasBookPaper;\n"
        "uniform float legacyFraction, imageFraction;\n"
        "uniform vec2 marginCursor;\n"
        "out vec4 color;\n"
        "bool paperMatches(ivec2 p) {\n"
        "  vec4 base = texelFetch(bookPaper,p,0);\n"
        "  if (base.a < 0.5) return false;\n"
        "  int index = int(round(255.0*texelFetch(liveIndices,p,0).r));\n"
        "  vec3 live = texelFetch(livePalette,ivec2(index,0),0).rgb;\n"
        "  return all(lessThan(abs(live-base.rgb),vec3(0.005)));\n"
        "}\n"
        "void main() {\n"
        "  vec2 cursorPixel = floor((uv - marginCursor) * vec2(640.0/legacyFraction,480.0));\n"
        "  if (all(greaterThanEqual(cursorPixel,vec2(0))) && all(lessThan(cursorPixel,vec2(32,31)))) {\n"
        "    int index = int(round(255.0*texelFetch(cursorSprite,ivec2(cursorPixel),0).r));\n"
        "    if (index != 0) {\n"
        "      color = vec4(texelFetch(livePalette,ivec2(index,0),0).rgb,1.0);\n"
        "      return;\n"
        "    }\n"
        "  }\n"
        "  float legacyX = 0.5 + (uv.x - 0.5) / legacyFraction;\n"
        "  if (legacyX >= 0.0 && legacyX < 1.0) {\n"
        "    ivec2 p = ivec2(clamp(vec2(legacyX,uv.y) * vec2(640,480),vec2(0),vec2(639,479)));\n"
        "    bool hideLogicalCursor = abs(uv.y-marginCursor.y)*480.0 < 32.0 &&\n"
        "        ((marginCursor.x < 0.5 && p.x < 32) || (marginCursor.x > 0.5 && p.x >= 608));\n"
        "    if (!hideLogicalCursor && abs(texelFetch(liveIndices,p,0).r - texelFetch(originalIndices,p,0).r) > 0.001) {\n"
        "      if (!hasBookPaper || !paperMatches(p) || !paperMatches(p+ivec2(-1,0)) ||\n"
        "          !paperMatches(p+ivec2(1,0)) || !paperMatches(p+ivec2(0,-1)) ||\n"
        "          !paperMatches(p+ivec2(0,1))) discard;\n"
        "      float shade = 0.024 * (1.0-smoothstep(0.02,0.24,abs(legacyX-0.5)));\n"
        "      float grain = fract(sin(dot(floor(gl_FragCoord.xy),vec2(12.9898,78.233)))*43758.5453)-0.5;\n"
        "      vec3 paper = texelFetch(bookPaper,p,0).rgb;\n"
        "      color = vec4(paper - shade*vec3(0.7,1.0,1.4) + grain*0.013,1.0);\n"
        "      return;\n"
        "    }\n"
        "  }\n"
        "  color = texture(art, vec2(0.5 + (uv.x - 0.5) * imageFraction, uv.y));\n"
        "}\n";
    program = oglu_build_program(vertex, fragment, wglCreateContextAttribsARB != NULL);
    if (program)
    {
        glActiveTexture(GL_TEXTURE0);
        glGenTextures(1, &background_reference);
        upload(background_reference, GL_R8, WIDTH, HEIGHT, GL_RED, original, GL_NEAREST);
        glGenTextures(1, &widescreen_art);
        upload(widescreen_art, GL_RGBA8, width, height, GL_RGBA, art, GL_LINEAR);
        glGenTextures(1, &cursor_sprite);
        upload(cursor_sprite, GL_R8, CURSOR_WIDTH, CURSOR_HEIGHT, GL_RED, hand, GL_NEAREST);
        load_book_paper();
        glBindTexture(GL_TEXTURE_2D, 0);
        glUseProgram(program);
        glUniform1i(glGetUniformLocation(program, "liveIndices"), 0);
        glUniform1i(glGetUniformLocation(program, "originalIndices"), 1);
        glUniform1i(glGetUniformLocation(program, "art"), 2);
        glUniform1i(glGetUniformLocation(program, "cursorSprite"), 3);
        glUniform1i(glGetUniformLocation(program, "livePalette"), 4);
        glUniform1i(glGetUniformLocation(program, "bookPaper"), 5);
        glUniform1i(glGetUniformLocation(program, "hasBookPaper"), book_paper != 0);
        legacy_fraction = glGetUniformLocation(program, "legacyFraction");
        image_fraction = glGetUniformLocation(program, "imageFraction");
        margin_cursor = glGetUniformLocation(program, "marginCursor");
        art_width = width;
        glUseProgram(0);
    }
    free(art);
}

BOOL castle_hd_matches(const IDirectDrawSurfaceImpl *surface)
{
    if (!program || surface->bpp != 8 || surface->width != WIDTH ||
        surface->height != HEIGHT || !surface->palette || !surface->surface ||
        surface->pitch < WIDTH)
        return FALSE;

    /* Sample the exposed background around the book as well as the full scene. */
    unsigned matches = 0, samples = 0;
    const BYTE *pixels = surface->surface;
    for (unsigned y = 12; y < HEIGHT - 12; y += 24)
    {
        for (unsigned x = 12; x < WIDTH - 12; x += 24)
        {
            if (x >= 100 && x < 570 && y >= 54 && y < 446)
                continue;
            ++samples;
            BYTE index = original[y * WIDTH + x];
            if (pixels[y * surface->pitch + x] != index)
                continue;
            const RGBQUAD *live = &surface->palette->data_rgb[index];
            const BYTE *base = &palette[3 * index];
            if (abs(live->rgbRed - base[0]) <= 6 &&
                abs(live->rgbGreen - base[1]) <= 6 &&
                abs(live->rgbBlue - base[2]) <= 6)
                ++matches;
        }
    }
    return matches * 100 >= samples * 92;
}

void castle_hd_draw(GLuint surface_texture, GLuint palette_texture, GLuint vao, int x, int y,
                    int width, int height, int canvas_width)
{
    /* Extend the background symmetrically around the original 4:3 viewport. */
    int widescreen_width = (height * 16 + 4) / 9;
    int padding = min(min(x, canvas_width - x - width), (widescreen_width - width) / 2);
    padding = max(0, padding);
    int scene_width = width + 2 * padding;
    castle_hd_update_pointer(padding);
    glViewport(x - padding, y, scene_width, height);
    glUseProgram(program);
    POINT pointer;
    /* The sprite extends to the right of the hotspot, so it can reach the
       side art while the hotspot is still in the legacy viewport. */
    int hand_width = (CURSOR_WIDTH * width + WIDTH - 1) / WIDTH;
    if (castle_hd_get_pointer(padding, &pointer) &&
        (pointer.x < x || pointer.x >= x + width - hand_width))
    {
        int hand_height = (CURSOR_HEIGHT * height + HEIGHT - 1) / HEIGHT;
        int cursor_x = min(pointer.x - x + padding, scene_width - hand_width);
        int cursor_y = min(pointer.y - g_ddraw.render.viewport.y, height - hand_height);
        GLfloat position[2] = {
            (GLfloat)cursor_x / scene_width,
            (GLfloat)cursor_y / height
        };
        glUniform2fv(margin_cursor, 1, position);
    }
    else
    {
        glUniform2fv(margin_cursor, 1, (GLfloat[]){-2.0f, -2.0f});
    }
    glUniform1f(legacy_fraction, (GLfloat)width / scene_width);
    glUniform1f(image_fraction, ((GLfloat)scene_width / width) * (2048.0f / art_width));
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, surface_texture);
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, background_reference);
    glActiveTexture(GL_TEXTURE2);
    glBindTexture(GL_TEXTURE_2D, widescreen_art);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, cursor_sprite);
    glActiveTexture(GL_TEXTURE4);
    glBindTexture(GL_TEXTURE_2D, palette_texture);
    glActiveTexture(GL_TEXTURE5);
    glBindTexture(GL_TEXTURE_2D, book_paper);
    glBindVertexArray(vao);
    glDrawElements(GL_TRIANGLES, 6, GL_UNSIGNED_SHORT, 0);
    glBindVertexArray(0);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE4);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE2);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE0);
    glViewport(x, y, width, height);
}

void castle_hd_release(void)
{
    castle_hd_update_pointer(0);
    if (program)
    {
        glDeleteTextures(1, &background_reference);
        glDeleteTextures(1, &widescreen_art);
        glDeleteTextures(1, &cursor_sprite);
        glDeleteTextures(1, &book_paper);
        book_paper = 0;
        glDeleteProgram(program);
        program = 0;
    }
    attempted = FALSE;
}
