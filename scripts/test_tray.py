"""End-to-end test of close-to-tray. Needs Windows with a desktop session.

Usage: python scripts/test_tray.py <directory containing chatterino.exe>

The application is copied and run in portable mode, so no real settings are
touched. Don't run this next to a Chatterino that's in use: all instances share
one queue for the browser extension.
"""

import ctypes
import json
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
# Otherwise, Windows scales the positions
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

WM_CLOSE = 0x0010
WM_CONTEXTMENU = 0x007B
QT_TRAY_MESSAGE = 0x8000 + 101  # MYWM_NOTIFYICON in qwindowssystemtrayicon.cpp
NIN_SELECT = 0x0400
SW_MAXIMIZE = 3

EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.PostMessageW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]


def text(func, hwnd):
    buffer = ctypes.create_unicode_buffer(256)
    func(wintypes.HWND(hwnd), buffer, 256)
    return buffer.value


def windows(pid):
    """All top-level windows of a process as (hwnd, visible, title, width)"""
    found = []

    def callback(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(
            wintypes.HWND(hwnd), ctypes.byref(owner))
        if owner.value == pid:
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            found.append((hwnd, bool(user32.IsWindowVisible(hwnd)),
                          text(user32.GetWindowTextW, hwnd),
                          rect.right - rect.left))
        return True

    user32.EnumWindows(EnumProc(callback), 0)
    return found


def wait_for(what, condition, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = condition()
        if result:
            print(f"  ok: {what}", flush=True)
            return result
        time.sleep(0.1)
    raise AssertionError(f"timed out: {what}")


def stays(what, condition, duration=2):
    end = time.monotonic() + duration
    while time.monotonic() < end:
        assert condition(), what
        time.sleep(0.1)
    print(f"  ok: {what}", flush=True)


class App:
    def __init__(self, directory, close_behavior=None, settings={}):
        self.directory = directory
        folder = directory / "Settings"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir()
        if close_behavior:
            settings = {**settings,
                        "behaviour": {"closeButtonBehavior": close_behavior}}
        if settings:
            (folder / "settings.json").write_text(json.dumps(settings))
        # The widths tell the windows apart
        layout = [
            {"type": "main", "x": 50, "y": 50, "width": 620, "height": 400,
             "tabs": []},
            {"type": "popup", "x": 100, "y": 100, "width": 420, "height": 300,
             "tabs": []},
        ]
        (folder / "window-layout.json").write_text(
            json.dumps({"windows": layout}))
        self.start()

    def start(self):
        self.process = self.launch()
        self.main = wait_for("main window opens", lambda: self.find(620))
        self.popup = wait_for("popup opens", lambda: self.find(420))
        time.sleep(2)  # let startup settle

    def launch(self):
        return subprocess.Popen([self.directory / "chatterino.exe"],
                                cwd=self.directory)

    def find(self, width):
        def fits(hwnd, actual):
            scale = user32.GetDpiForWindow(wintypes.HWND(hwnd)) / 96
            # Allow for borders and DPI rounding
            return abs(actual - width * scale) < 40 * scale

        return next((hwnd for hwnd, visible, _, w in windows(self.process.pid)
                     if visible and fits(hwnd, w)), None)

    def tray(self):
        """Qt's message window. It only exists while there's a tray icon."""
        return next((hwnd for hwnd, _, title, _ in windows(self.process.pid)
                     if title == "QTrayIconMessageWindow"), None)

    def menu(self):
        def is_menu(hwnd):
            name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(wintypes.HWND(hwnd), name, 256)
            return "Popup" in name.value

        return next((hwnd for hwnd, visible, _, _ in windows(self.process.pid)
                     if visible and is_menu(hwnd)), None)

    def running(self):
        return self.process.poll() is None

    def visible(self, hwnd):
        return bool(user32.IsWindowVisible(hwnd))

    def close(self, hwnd):
        assert user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)

    def close_to_tray(self):
        self.close(self.main)
        wait_for("main window hides", lambda: not self.visible(self.main))
        wait_for("tray icon appears", self.tray)

    def quit_from_tray(self):
        user32.PostMessageW(self.tray(), QT_TRAY_MESSAGE, (200 << 16) | 200,
                            WM_CONTEXTMENU)
        menu = wait_for("the tray icon's menu opens", self.menu)
        time.sleep(0.5)
        # Its last entry. Not with keys, those may go to another program.
        rect = wintypes.RECT()
        user32.GetWindowRect(wintypes.HWND(menu), ctypes.byref(rect))
        user32.SetCursorPos((rect.left + rect.right) // 2,
                            rect.bottom - (rect.bottom - rect.top) // 5)
        def look(when):
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            user32.WindowFromPoint.argtypes = [wintypes.POINT]
            user32.WindowFromPoint.restype = ctypes.c_void_p
            user32.GetForegroundWindow.restype = ctypes.c_void_p
            print("   ", when, "menu", menu, "now", self.menu(),
                  (rect.left, rect.top, rect.right, rect.bottom),
                  (point.x, point.y), "under", user32.WindowFromPoint(point),
                  "front", user32.GetForegroundWindow())

        for flag in (2, 4):
            time.sleep(0.2)
            look(flag)
            user32.mouse_event(flag, 0, 0, 0, 0)
        time.sleep(0.3)
        look("after")
        self.assert_exits()

    def assert_restored(self):
        wait_for("main window shows", lambda: self.visible(self.main))
        wait_for("tray icon disappears", lambda: not self.tray())
        assert self.running()

    def assert_exits(self):
        code = wait_for("application exits", lambda: (
            None if self.running() else (self.process.returncode,)))[0]
        assert code == 0, f"exit code {code}"


def test_default_quits(directory):
    app = App(directory)
    yield app
    app.close(app.main)
    app.assert_exits()


def test_tray(directory):
    app = App(directory, "minimizetotray")
    yield app
    assert not app.tray(), "tray icon must only be there while hidden"

    print(" click on the icon restores")
    app.close_to_tray()
    assert app.visible(app.popup), "popups stay open"
    user32.PostMessageW(app.tray(), QT_TRAY_MESSAGE, 0, NIN_SELECT)
    app.assert_restored()

    print(" starting the application again restores, still maximized")
    user32.ShowWindow(app.main, SW_MAXIMIZE)
    wait_for("window is maximized", lambda: user32.IsZoomed(app.main))
    app.close_to_tray()
    second = app.launch()
    app.assert_restored()
    wait_for("second process exits", lambda: second.poll() is not None)
    assert second.returncode == 0
    assert user32.IsZoomed(app.main), "window lost its maximized state"

    print(" closing the last popup doesn't quit while hidden")
    app.close_to_tray()
    app.close(app.popup)
    wait_for("popup closes", lambda: not app.visible(app.popup))
    stays("application keeps running", app.running)

    print(" quit from the tray menu")
    app.quit_from_tray()
    layout = json.loads(
        (directory / "Settings" / "window-layout.json").read_text("utf-8"))
    assert any(w["type"] == "main" for w in layout["windows"]), layout


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        directory = Path(temp) / "app"
        shutil.copytree(sys.argv[1], directory)
        (directory / "modes").write_text("portable\n")
        for test in (test_default_quits, test_tray):
            print(test.__name__, flush=True)
            steps = test(directory)
            app = next(steps)
            try:
                next(steps, None)
            except AssertionError:
                for window in windows(app.process.pid):
                    print("  window:", window)
                raise
            finally:
                if app.running():
                    app.process.kill()
                    app.process.wait()
    print("All tests passed")


if __name__ == "__main__":
    main()
