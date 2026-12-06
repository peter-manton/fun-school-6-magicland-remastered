"""Drive a local Magicland install on an interactive Windows desktop."""

import argparse
from pathlib import Path
import subprocess
import sys
import time

from PIL import ImageGrab


ACTIVITIES = {
    "English": ("Language/Language.exe", (173, 360)),
    "Art": ("Art/Art.exe", (385, 260)),
    "Maths": ("Maths/WEB.exe", (175, 156)),
    "Music": ("Music/music.exe", (440, 156)),
    "Physics": ("Physics/PHYSICS.exe", (250, 260)),
}


def wait_for(description, condition, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = condition()
        if result:
            return result
        time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for {description}")


def is_book(image):
    # These reference points are away from the labels and cursor in the
    # centered 640-by-480 scene. The lower-right bottle contains the pink X.
    for point in ((128, 85), (270, 105), (467, 302)):
        red, green, blue = image.getpixel(point)
        if not (red > 190 and green > 165 and blue > 145 and 0 <= red - green <= 45):
            return False
    return any(r > 170 and b > 170 and g + 35 < min(r, b)
               for r, g, b in (image.getpixel((x, y)) for x in range(476, 495) for y in range(379, 396)))


class Desktop:
    def __init__(self):
        import ctypes
        import win32api
        import win32con
        import win32gui
        import win32process

        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        self.user32 = ctypes.windll.user32
        self.api = win32api
        self.con = win32con
        self.gui = win32gui
        self.process = win32process

    def windows(self, executable_names):
        windows = {}

        def inspect(hwnd, _):
            if not self.gui.IsWindowVisible(hwnd):
                return
            _, pid = self.process.GetWindowThreadProcessId(hwnd)
            try:
                handle = self.api.OpenProcess(0x0410, False, pid)
                try:
                    path = Path(self.process.GetModuleFileNameEx(handle, 0))
                finally:
                    handle.Close()
            except self.api.error:
                return
            if path.name.lower() in executable_names:
                windows[hwnd] = path

        self.gui.EnumWindows(inspect, None)
        return windows

    def bounds(self, hwnd):
        _, _, width, height = self.gui.GetClientRect(hwnd)
        x, y = self.gui.ClientToScreen(hwnd, (0, 0))
        return x, y, x + width, y + height

    def viewport(self, hwnd):
        left, top, right, bottom = self.bounds(hwnd)
        width = right - left
        height = bottom - top
        view_width = min(width, height * 4 // 3)
        view_height = min(height, width * 3 // 4)
        x = left + (width - view_width) // 2
        y = top + (height - view_height) // 2
        return x, y, x + view_width, y + view_height

    def scene(self, hwnd):
        if self.gui.GetForegroundWindow() != hwnd:
            return None
        return ImageGrab.grab(bbox=self.viewport(hwnd), all_screens=True).convert("RGB").resize((640, 480))

    def foreground(self, hwnd):
        current = self.gui.GetForegroundWindow()
        if current == hwnd:
            return
        thread, _ = self.process.GetWindowThreadProcessId(current) if current else (0, 0)
        mine = self.api.GetCurrentThreadId()
        attached = bool(thread and self.user32.AttachThreadInput(mine, thread, True))
        try:
            self.gui.SetForegroundWindow(hwnd)
        finally:
            if attached:
                self.user32.AttachThreadInput(mine, thread, False)
        wait_for("the expected game window to receive focus", lambda: self.gui.GetForegroundWindow() == hwnd, 3)

    def click(self, hwnd, point, *, screen=False):
        self.foreground(hwnd)
        x, y = point
        if not screen:
            left, top, right, bottom = self.viewport(hwnd)
            x, y = left + x * (right - left) // 640, top + y * (bottom - top) // 480
        self.api.SetCursorPos((x, y))
        time.sleep(0.15)
        if screen and self.api.GetCursorPos() != (x, y):
            raise RuntimeError(f"The pointer could not reach the castle margin at screen x={x}")
        self.api.mouse_event(self.con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.06)
        self.api.mouse_event(self.con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    def toggle_fullscreen(self, hwnd):
        self.foreground(hwnd)
        alt, enter = self.con.VK_MENU, self.con.VK_RETURN
        self.api.keybd_event(alt, 0, 0, 0)
        self.api.keybd_event(enter, 0, 0, 0)
        self.api.keybd_event(enter, 0, self.con.KEYEVENTF_KEYUP, 0)
        self.api.keybd_event(alt, 0, self.con.KEYEVENTF_KEYUP, 0)

    def close_games(self, paths):
        names = {path.name.lower() for path in paths}
        targets = {}
        for hwnd, path in self.windows(names).items():
            if path not in paths:
                continue
            _, pid = self.process.GetWindowThreadProcessId(hwnd)
            try:
                targets[pid] = self.api.OpenProcess(self.con.SYNCHRONIZE | self.con.PROCESS_TERMINATE, False, pid)
                self.gui.PostMessage(hwnd, self.con.WM_CLOSE, 0, 0)
            except self.api.error:
                continue
        if not targets:
            return
        import win32event

        try:
            for handle in targets.values():
                if win32event.WaitForSingleObject(handle, 1500) == win32event.WAIT_TIMEOUT:
                    self.api.TerminateProcess(handle, 1)
                    win32event.WaitForSingleObject(handle, 1500)
        finally:
            for handle in targets.values():
                handle.Close()


def run_case(desktop, game, case, activity=None):
    magic = game / "Magic.exe"
    paths = {magic, *(game / path for path, _ in ACTIVITIES.values())}
    names = {path.name.lower() for path in paths}
    if desktop.windows(names):
        raise RuntimeError("Close existing Magicland windows before running a gameplay case")
    launcher = game.parent.parent / "Play Magicland.cmd"
    if case == "launcher" and (game.name != "Magicland-Win11" or game.parent.name != "build"
                               or not launcher.is_file()):
        raise RuntimeError("The launcher case needs build/Magicland-Win11 under an extracted patcher or checkout")
    command = ["cmd.exe", "/d", "/c", launcher.name] if case == "launcher" else [str(magic)]
    diagnostic = game.parent / "gameplay-failures" / f"{activity or case}.png"
    diagnostic.unlink(missing_ok=True)
    process = subprocess.Popen(command, cwd=launcher.parent if case == "launcher" else game)
    try:
        def window(path):
            if process.poll() is not None:
                raise RuntimeError(f"Launch process exited with code {process.returncode:#010x}")
            return next((hwnd for hwnd, actual in desktop.windows({path.name.lower()}).items()
                         if actual == path), None)

        hwnd = wait_for("the Magicland window", lambda: window(magic))
        desktop.foreground(hwnd)

        def book():
            window(magic)
            image = desktop.scene(hwnd)
            return image is not None and is_book(image)

        if case != "direct":
            time.sleep(2)
            desktop.click(hwnd, (320, 240))
        # The complete intro and book opening take about 62 seconds.
        wait_for("the castle book", book, 80 if case == "direct" else 14)
        time.sleep(0.5)
        if activity:
            path, point = ACTIVITIES[activity]
            desktop.click(hwnd, point)
            child = wait_for(f"{activity} to open from the book", lambda: window(game / path), 15)
            deadline = time.monotonic() + 10
            painted = False
            while time.monotonic() < deadline:
                if window(game / path) != child:
                    raise RuntimeError(f"{activity} closed shortly after launch")
                image = desktop.scene(child)
                if image is not None:
                    painted |= any(high - low > 30 for low, high in image.resize((16, 12)).getextrema())
                time.sleep(0.3)
            if not painted:
                raise RuntimeError(f"{activity} opened without rendering a visible scene")
        elif case == "launcher":
            bounds = desktop.bounds(hwnd)
            view = desktop.viewport(hwnd)
            if view[0] - bounds[0] > 8:
                for x in (bounds[0] + 3, bounds[2] - 4):
                    desktop.click(hwnd, (x, (bounds[1] + bounds[3]) // 2), screen=True)
                    time.sleep(0.5)
                    if not book():
                        raise RuntimeError("A click outside the play area changed the castle book")
            else:
                print("SKIP castle margin clicks: the game window has no side margins", flush=True)
            desktop.toggle_fullscreen(hwnd)
            wait_for("Alt+Enter to change the game window", lambda: desktop.bounds(hwnd) != bounds)
            wait_for("the book to render again after Alt+Enter", book)
            desktop.toggle_fullscreen(hwnd)
            wait_for("Alt+Enter to restore the original bounds", lambda: desktop.bounds(hwnd) == bounds)
            wait_for("the book to render after restoring fullscreen", book)
        if not activity:
            time.sleep(0.5)
            desktop.click(hwnd, (488, 388))
            if process.wait(timeout=8) != 0:
                raise RuntimeError(f"The castle quit bottle returned exit code {process.returncode}")
    except Exception:
        try:
            hwnd = desktop.gui.GetForegroundWindow()
            if desktop.windows(names).get(hwnd) in paths:
                diagnostic.parent.mkdir(parents=True, exist_ok=True)
                ImageGrab.grab(bbox=desktop.bounds(hwnd), all_screens=True).save(diagnostic)
                print(f"Failure screenshot: {diagnostic}", file=sys.stderr)
        except (OSError, desktop.api.error):
            pass
        raise
    finally:
        desktop.close_games(paths)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--case", action="append", choices=("direct", "launcher", *ACTIVITIES),
                        help="Run only this case. Repeat to select multiple cases.")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Gameplay checks require an interactive Windows desktop")
    game = args.game.resolve()
    if not (game / "Magic.exe").is_file():
        parser.error(f"No Magic.exe at {game}")
    try:
        desktop = Desktop()
    except ImportError:
        parser.error("Install pywin32 to run the local gameplay checks")
    failed = []
    for name in args.case or ("direct", "launcher", *ACTIVITIES):
        print(f"Running gameplay case: {name}", flush=True)
        try:
            run_case(desktop, game, name, name if name in ACTIVITIES else None)
        except (RuntimeError, OSError, desktop.api.error, subprocess.SubprocessError) as error:
            print(f"FAIL {name}: {error}", file=sys.stderr)
            failed.append(name)
        else:
            print(f"PASS {name}", flush=True)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
