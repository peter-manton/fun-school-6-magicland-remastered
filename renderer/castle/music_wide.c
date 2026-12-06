/* Extend the two Music backgrounds around the original playable viewport. */
#include <stdio.h>
#include <string.h>
#include <windows.h>

#include "castle_hd_pointer.h"
#include "config.h"
#include "dd.h"
#include "ddsurface.h"
#include "hook.h"
#include "opengl_utils.h"

enum { WIDTH = 640, HEIGHT = 480, SIDE_WIDTH = 107 };

static BYTE reference[WIDTH * HEIGHT];
enum { CURSOR_WIDTH = 32, HAND_HEIGHT = 31, BOOK_HEIGHT = 23, CURSOR_Y_OFFSET = 5, BOOK_SPRITE = 10 };
static BYTE hand_indices[CURSOR_WIDTH * HAND_HEIGHT], book_indices[CURSOR_WIDTH * BOOK_HEIGHT];
static GLuint program, sides, hand, book, seam_cursor;
static POINT seam_origin;
static volatile LONG pointer_active;
static GLint side_range, cursor_scale;
static PFNGLBLENDFUNCPROC blend_func;
static PFNGLDISABLEPROC disable;

static GLuint upload_cursor(const BYTE *indices, unsigned height)
{
    GLuint texture;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, CURSOR_WIDTH, height, 0, GL_RED, GL_UNSIGNED_BYTE, indices);
    return texture;
}

void music_wide_init(void)
{
    char path[MAX_PATH];
    int length = snprintf(path, sizeof(path), "%sHD\\MusicWide.idx", g_config.dll_path);
    if (length < 0 || length >= sizeof(path))
        return;

    FILE *file = fopen(path, "rb");
    if (!file)
        return;
    static BYTE pixels[2 * SIDE_WIDTH * HEIGHT];
    BOOL valid = fread(reference, 1, sizeof(reference), file) == sizeof(reference) &&
                 fread(pixels, 1, sizeof(pixels), file) == sizeof(pixels);
    fclose(file);
    if (!valid)
        return;

    length = snprintf(path, sizeof(path), "%sCURSORS.MSD", g_config.dll_path);
    BOOL cursor_path_valid = length >= 0 && length < sizeof(path);
    BOOL have_hand = cursor_path_valid && castle_hd_read_cursor(path, 0, CURSOR_WIDTH, HAND_HEIGHT, hand_indices);
    BOOL have_book = cursor_path_valid && castle_hd_read_cursor(path, BOOK_SPRITE, CURSOR_WIDTH, BOOK_HEIGHT, book_indices);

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
        "uniform sampler2D sideIndices, livePalette, handIndices;\n"
        "uniform vec4 sideRange;\n"
        "uniform vec2 cursorScale;\n"
        "out vec4 color;\n"
        "vec3 sampleColor(ivec2 p) {\n"
        "  int index = int(round(255.0 * texelFetch(sideIndices,p,0).r));\n"
        "  return texelFetch(livePalette,ivec2(index,0),0).rgb;\n"
        "}\n"
        "vec4 handPixel(ivec2 p) {\n"
        "  if (any(lessThan(p,ivec2(0))) || any(greaterThanEqual(p,textureSize(handIndices,0))))\n"
        "    return vec4(0);\n"
        "  int index = int(round(255.0 * texelFetch(handIndices,p,0).r));\n"
        "  if (index == 0) return vec4(0);\n"
        "  return vec4(texelFetch(livePalette,ivec2(index,0),0).rgb,1);\n"
        "}\n"
        "vec4 upscaleCursor(vec2 p, vec2 scale);\n"
        "void main() {\n"
        "  if (sideRange.z < 0.0) {\n"
        "    if (any(lessThan(gl_FragCoord.xy,sideRange.xy))) discard;\n"
        "    color = upscaleCursor(uv * vec2(textureSize(handIndices,0)),cursorScale);\n"
        "    return;\n"
        "  }\n"
        "  float row = mix(sideRange.z,sideRange.w,uv.y);\n"
        "  float top = sideRange.z;\n"
        "  vec2 p = clamp(vec2(mix(sideRange.x,sideRange.y,uv.x), row) - 0.5,\n"
        "                 vec2(0,top), vec2(106,top+479));\n"
        "  ivec2 lo = ivec2(p);\n"
        "  ivec2 hi = min(lo+1,ivec2(106,int(top)+479));\n"
        "  vec2 f = fract(p);\n"
        "  vec3 a = mix(sampleColor(lo),sampleColor(ivec2(hi.x,lo.y)),f.x);\n"
        "  vec3 b = mix(sampleColor(ivec2(lo.x,hi.y)),sampleColor(hi),f.x);\n"
        "  color = vec4(mix(a,b,f.y),1);\n"
        "}\n";
    const char fallback[] =
        "vec4 upscaleCursor(vec2 p, vec2 scale) {\n"
        "  p -= 0.5;\n"
        "  ivec2 lo = ivec2(floor(p));\n"
        "  vec2 f = smoothstep(vec2(0.2),vec2(0.8),fract(p));\n"
        "  vec4 a = mix(handPixel(lo),handPixel(lo+ivec2(1,0)),f.x);\n"
        "  vec4 b = mix(handPixel(lo+ivec2(0,1)),handPixel(lo+ivec2(1)),f.x);\n"
        "  return mix(a,b,f.y);\n"
        "}\n";
    static char source[32768];
    memcpy(source, fragment, sizeof(fragment));
    size_t header_size = sizeof(fragment) - 1;
    length = snprintf(path, sizeof(path), "%sHD\\MusicCursor.glsl", g_config.dll_path);
    file = length >= 0 && length < sizeof(path) ? fopen(path, "rb") : NULL;
    BOOL core = wglCreateContextAttribsARB != NULL;
    if (file)
    {
        size_t read = fread(source + header_size, 1, sizeof(source) - header_size - 1, file);
        source[header_size + read] = 0;
        if (read && feof(file) && !ferror(file))
            program = oglu_build_program(vertex, source, core);
        fclose(file);
    }
    if (!program)
    {
        memcpy(source + header_size, fallback, sizeof(fallback));
        program = oglu_build_program(vertex, source, core);
    }
    if (!program)
        return;

    glActiveTexture(GL_TEXTURE0);
    glGenTextures(1, &sides);
    glBindTexture(GL_TEXTURE_2D, sides);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, SIDE_WIDTH, 2 * HEIGHT, 0,
                 GL_RED, GL_UNSIGNED_BYTE, pixels);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    blend_func = (PFNGLBLENDFUNCPROC)real_GetProcAddress(g_oglu_hmodule, "glBlendFunc");
    disable = (PFNGLDISABLEPROC)real_GetProcAddress(g_oglu_hmodule, "glDisable");
    if (have_hand && blend_func && disable)
    {
        hand = upload_cursor(hand_indices, HAND_HEIGHT);
        if (have_book)
            book = upload_cursor(book_indices, BOOK_HEIGHT);
    }
    glBindTexture(GL_TEXTURE_2D, 0);
    glUseProgram(program);
    glUniform1i(glGetUniformLocation(program, "sideIndices"), 0);
    glUniform1i(glGetUniformLocation(program, "livePalette"), 1);
    glUniform1i(glGetUniformLocation(program, "handIndices"), 2);
    side_range = glGetUniformLocation(program, "sideRange");
    cursor_scale = glGetUniformLocation(program, "cursorScale");
    glUseProgram(0);
}

static unsigned match_cursor(const IDirectDrawSurfaceImpl *surface, const BYTE *sprite,
                             int height, int x, int y)
{
    const BYTE *pixels = surface->surface;
    unsigned matched = 0, compared = 0;
    for (int row = 0; row < height && y + row < HEIGHT; ++row)
    {
        for (int column = 0; column < CURSOR_WIDTH && x + column < WIDTH; ++column)
        {
            BYTE index = sprite[row * CURSOR_WIDTH + column];
            if (index)
            {
                ++compared;
                matched += index == pixels[(y + row) * surface->pitch + x + column];
            }
        }
    }
    return matched * 4 >= compared * 3 ? matched : 0;
}

static GLuint cursor_at_seam(const IDirectDrawSurfaceImpl *surface)
{
    POINT pointer;
    int x = g_ddraw.render.viewport.x;
    int width = g_ddraw.render.viewport.width;
    int height = g_ddraw.render.viewport.height;
    if (!hand || width <= 0 || height <= 0 || !castle_hd_get_pointer(1, &pointer) ||
        pointer.x < x || pointer.x >= x + width)
        return 0;

    int logical_x = min(MulDiv(pointer.x - x, WIDTH, width), WIDTH - 1);
    if (logical_x + CURSOR_WIDTH < WIDTH)
        return 0;

    /* Find the visible part of the native cursor. The game can round its
       mouse position differently or be one source pixel behind the renderer. */
    int y = MulDiv(pointer.y - g_ddraw.render.viewport.y, HEIGHT, height);
    y = max(0, min(y, HEIGHT - 1) - CURSOR_Y_OFFSET);
    GLuint cursor = 0;
    unsigned best = 0;
    for (int sample_y = max(0, y - 1); sample_y <= y + 1; ++sample_y)
    {
        for (int sample_x = logical_x - 1; sample_x <= min(logical_x + 1, WIDTH - 1); ++sample_x)
        {
            unsigned hand_match = match_cursor(surface, hand_indices, HAND_HEIGHT, sample_x, sample_y);
            unsigned book_match = book ? match_cursor(surface, book_indices, BOOK_HEIGHT, sample_x, sample_y) : 0;
            unsigned score = max(hand_match, book_match);
            if (score > best)
            {
                best = score;
                cursor = book_match > hand_match ? book : hand;
                seam_origin = (POINT){sample_x, sample_y};
            }
        }
    }
    return cursor;
}

BOOL music_wide_matches(const IDirectDrawSurfaceImpl *surface)
{
    if (!program || surface->bpp != 8 || surface->width != WIDTH ||
        surface->height != HEIGHT || !surface->palette || !surface->surface ||
        surface->pitch < WIDTH)
        return FALSE;

    /* The intro, puzzle animations and help screens use different artwork.
       Sample the exposed parchment and stone, clear of the shelves and tiles. */
    const BYTE *pixels = surface->surface;
    unsigned left = 0, right = 0, samples = 0;
    for (unsigned y = 12; y < HEIGHT; y += 24)
    {
        left += pixels[y * surface->pitch + 7] == reference[y * WIDTH + 7];
        right += pixels[y * surface->pitch + 633] == reference[y * WIDTH + 633];
        ++samples;
    }
    BOOL matches = left * 5 >= samples * 4 && right * 5 >= samples * 4;
    seam_cursor = matches ? cursor_at_seam(surface) : 0;
    return matches;
}

void music_wide_clear_pointer(void)
{
    InterlockedExchange(&pointer_active, FALSE);
}

int music_wide_mouse_x(int x)
{
    /* The original sprite extends to the right of its logical X position.
       Park it at the last column while the renderer draws the hand in a margin. */
    return InterlockedCompareExchange(&pointer_active, 0, 0) && castle_hd_pointer_in_margin(NULL)
        ? WIDTH - 1 : x;
}

void music_wide_draw(GLuint palette_texture, GLuint vao, GLuint main_program)
{
    int x = g_ddraw.render.viewport.x;
    int y = g_ddraw.render.viewport.y + g_ddraw.render.opengl_y_align;
    int width = g_ddraw.render.viewport.width;
    int height = g_ddraw.render.viewport.height;
    int limit = (2 * height + 8) / 9;
    int left = min(x, limit);
    int right = min(g_ddraw.render.width - x - width, limit);
    if (left <= 0 || right <= 0 || g_ddraw.upscale_hack_active)
    {
        music_wide_clear_pointer();
        castle_hd_update_pointer(0);
        return;
    }

    InterlockedExchange(&pointer_active, hand != 0);
    castle_hd_update_pointer(hand ? min(left, right) : 0);
    glUseProgram(program);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, sides);
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, palette_texture);
    glBindVertexArray(vao);
    glViewport(x - left, y, left, height);
    GLfloat source_left = min((GLfloat)left * HEIGHT / height, SIDE_WIDTH);
    glUniform4f(side_range, SIDE_WIDTH - source_left, SIDE_WIDTH, 0.0f, HEIGHT);
    glDrawElements(GL_TRIANGLES, 6, GL_UNSIGNED_SHORT, 0);
    glViewport(x + width, y, right, height);
    GLfloat source_right = min((GLfloat)right * HEIGHT / height, SIDE_WIDTH);
    glUniform4f(side_range, 0.0f, source_right, HEIGHT, 2 * HEIGHT);
    glDrawElements(GL_TRIANGLES, 6, GL_UNSIGNED_SHORT, 0);

    POINT pointer;
    if (hand && castle_hd_get_pointer(min(left, right), &pointer))
    {
        int boundary = x + width;
        BOOL in_margin = pointer.x < x || pointer.x >= boundary;
        GLuint cursor = in_margin ? hand : seam_cursor;
        int sprite_height = cursor == book && book ? BOOK_HEIGHT : HAND_HEIGHT;
        int hand_width = MulDiv(CURSOR_WIDTH, width, WIDTH);
        int hand_height = MulDiv(sprite_height, height, HEIGHT);
        int hand_x = min(pointer.x, boundary + right - hand_width);
        int logical_y = MulDiv(pointer.y - g_ddraw.render.viewport.y, HEIGHT, height);
        logical_y = min(logical_y, HEIGHT - 1);
        int hand_top = MulDiv(max(0, logical_y - CURSOR_Y_OFFSET), height, HEIGHT);
        if (!in_margin)
        {
            hand_x = x + MulDiv(seam_origin.x, width, WIDTH);
            hand_top = MulDiv(seam_origin.y, height, HEIGHT);
        }

        if (in_margin)
        {
            /* The inner edge of the stone strip copies the last game column.
               Cover the parked sprite without drawing over tiles. */
            int edge_width = (width + WIDTH - 1) / WIDTH;
            glViewport(boundary - edge_width, y, edge_width, height);
            glUniform4f(side_range, 0.5f, 0.5f, HEIGHT, 2 * HEIGHT);
            glDrawElements(GL_TRIANGLES, 6, GL_UNSIGNED_SHORT, 0);
        }

        if (cursor && (in_margin || hand_x + hand_width > boundary))
        {
            /* With the hotspot still in the game, draw only the part the
               game clipped off. Let the original xBRZ pass draw the rest. */
            glActiveTexture(GL_TEXTURE2);
            glBindTexture(GL_TEXTURE_2D, cursor);
            glViewport(hand_x, y + height - hand_top - hand_height, hand_width, hand_height);
            glUniform4f(side_range, in_margin ? x - left : boundary, y, -1.0f, 0.0f);
            GLfloat scale[2] = {(GLfloat)hand_width / CURSOR_WIDTH, (GLfloat)hand_height / sprite_height};
            glUniform2fv(cursor_scale, 1, scale);
            glEnable(GL_BLEND);
            blend_func(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
            glDrawElements(GL_TRIANGLES, 6, GL_UNSIGNED_SHORT, 0);
            disable(GL_BLEND);
            blend_func(GL_ONE, GL_ZERO);
            glBindTexture(GL_TEXTURE_2D, 0);
            glActiveTexture(GL_TEXTURE1);
        }
    }
    glBindVertexArray(0);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, 0);
    glViewport(x, y, width, height);
    glUseProgram(main_program);
}

void music_wide_release(void)
{
    music_wide_clear_pointer();
    if (program)
    {
        glDeleteTextures(1, &sides);
        glDeleteTextures(1, &hand);
        glDeleteTextures(1, &book);
        hand = book = seam_cursor = 0;
        glDeleteProgram(program);
        program = 0;
    }
}
