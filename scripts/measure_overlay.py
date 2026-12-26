"""TEMPORARY: numbers and pictures for the report. Same arguments."""
import math
import time

import browsers
import desktop
import test_overlay
from overlay_stage import ON


def cpu(stage, label, action=lambda: time.sleep(10)):
    handle = stage.app.process._handle
    before, start = desktop.cpu_seconds(handle), time.monotonic()
    action()
    used = desktop.cpu_seconds(handle) - before
    took = time.monotonic() - start
    print(f"  CPU {label}: {used:.2f} s in {took:.1f} s = "
          f"{100 * used / took:.1f} % of one core")


def drag(hwnd):
    left, top, right, _ = desktop.frame(hwnd)
    start = (right - 260, top + 18)
    desktop.drag(start, [
        (start[0] + int(300 * math.sin(i / 25)),
         start[1] + int(100 * math.sin(i / 14)) + 101)
        for i in range(600)], 0.016)


def test_cpu(stage):
    for label, settings in (("off", {}), ("on", ON)):
        stage.start_app(settings=settings)
        stage.start_browser()
        page = stage.open("alpha", has_script=settings == ON)
        if settings:
            stage.wait_shown("alpha")
        time.sleep(5)
        cpu(stage, f"setting {label}, idle")
        cpu(stage, f"setting {label}, browser dragged", lambda: drag(page.hwnd))
        stage.quit()


def test_dialog(stage):
    page, overlay = stage.begin(has_script=True)
    for width in (1100, 520):
        stage.driver.set_window_rect(60, 40, width, 800)
        page.layout("narrow" if width < 920 else "")
        time.sleep(1.5)
        with desktop.Watcher(lambda: stage.channels()) as watcher:
            page.run("setTimeout(() => confirm('Do you really want to leave "
                     "this page? '.repeat(4)), 100)")
            time.sleep(1.5)
            stage.shot(f"dialog {width}")
            time.sleep(7)
            stage.shot(f"dialog {width} later")
        start = watcher.log[0][0]
        print("  ", width, [(round(at - start, 1), v) for at, v in watcher.log])
        stage.driver.switch_to.alert.dismiss()
        stage.wait_shown("alpha")


FAKE = """
import ctypes, sys, time, tkinter
user32 = ctypes.WinDLL('user32', use_last_error=True)
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
way, browser, other, area = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
user32.SetWindowPos.argtypes = [ctypes.c_void_p] * 2 + [ctypes.c_int] * 4 + [ctypes.c_uint]
user32.GetForegroundWindow.restype = ctypes.c_void_p
window = tkinter.Tk()
window.title('Fake chat')
window.geometry(area)
window.attributes('-toolwindow', True)
window.update()
me = int(window.frame(), 16)
def put(hwnd, after, more=0):
    ctypes.set_last_error(0)
    r = user32.SetWindowPos(hwnd, after, 0, 0, 0, 0, 0x13 | more)
    print('     ', way, 'result', r, 'error', ctypes.get_last_error(),
          'in front', user32.GetForegroundWindow() == me, flush=True)
def click(event):
    pid = ctypes.c_uint()
    user32.GetWindowThreadProcessId(ctypes.c_void_p(browser), ctypes.byref(pid))
    if way == 'async': put(browser, me, 0x4000)
    if way == 'sync': put(browser, me)
    if way == 'allow':
        print('      allowed', user32.AllowSetForegroundWindow(pid), flush=True)
        put(browser, me, 0x4000)
    if way == 'top':
        put(browser, 0)
        put(me, 0)
    if way == 'topmost':
        put(browser, -1)
        put(browser, -2)
        put(me, 0)
    if way == 'push': put(other, browser, 0x4000)
window.bind('<Button-1>', click)
window.mainloop()
"""


def test_order(stage):
    """What brings the browser along, from a window that's in front"""
    import subprocess
    import sys
    stage.start_app()
    stage.start_browser()
    page = stage.open("alpha")
    left, top, right, bottom = browsers.marker_rect()
    area = (left - 500, top + 50, left + 100, bottom - 100)
    for way in ("async", "sync", "allow", "top", "topmost", "push", "async"):
        with test_overlay.other_window(area) as other:
            process = subprocess.Popen([
                sys.executable, "-c", FAKE, way, str(page.hwnd), str(other),
                f"300x500+{left + 20}+{top + 20}"])
            try:
                chat = test_overlay.wait_for("fake", lambda: next(
                    (hwnd for hwnd in desktop.visible_windows()
                     if desktop.title(hwnd) == "Fake chat"), None))
                time.sleep(0.5)
                names = {chat: "chat", page.hwnd: "browser", other: "other"}

                def order():
                    return " ".join(
                        names[hwnd] for hwnd in desktop.visible_windows()
                        if hwnd in names)

                desktop.click(left - 200, top + 200)
                time.sleep(0.3)
                with desktop.Watcher(order) as watcher:
                    start = time.monotonic()
                    desktop.click(left + 200, top + 300)
                    time.sleep(1)
                print(f"    {way}:", [(round(at - start, 2), value)
                                      for at, value in watcher.log])
            finally:
                process.kill()
                process.wait()
        time.sleep(0.5)


test_overlay.TESTS = [test_order]
test_overlay.main()
