"""TEMPORARY: numbers and pictures for the report. Same arguments."""
import math
import time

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


def test_order(stage):
    """What decides whether the browser comes along"""
    import ctypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetWindow.restype = ctypes.c_void_p
    user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.SetWindowPos.argtypes = [ctypes.c_void_p] * 2 + [
        ctypes.c_int] * 4 + [ctypes.c_uint]

    def chain(names):
        """All windows from the first to the last one with a name"""
        hwnd, found = user32.GetWindow(names["any"], 0), []
        while hwnd:
            name = names.get(hwnd)
            if name or found:
                owner = user32.GetWindow(hwnd, 4)
                found.append(name or "%s%s%s" % (
                    desktop.class_name(hwnd),
                    "" if user32.IsWindowVisible(ctypes.c_void_p(hwnd))
                    else " hidden",
                    f" of {names.get(owner, 'another')}" if owner else ""))
            if name == "browser":
                break
            hwnd = user32.GetWindow(hwnd, 2)
        return found

    click = desktop.click
    for clicked_first in (False, True, False, True):
        if not clicked_first:
            desktop.click = lambda x, y: None
        page, overlay = stage.begin()
        desktop.click = click
        print("  browser clicked:", clicked_first, "in front:",
              user32.GetForegroundWindow() == page.hwnd)
        left, top, right, bottom = desktop.rect(overlay)
        area = (left - 500, top + 50, left + 100, bottom - 100)
        for name in ("message before", "none before", "sync", "no changing",
                     "defer", "top"):
            page.repeat()
            with test_overlay.other_window(area) as other:
                names = {overlay: "chat", page.hwnd: "browser",
                         other: "other", "any": page.hwnd}
                if name == "message before":
                    page.repeat()
                    time.sleep(0.5)
                before = chain(names)
                stage.click_input(overlay)
                time.sleep(0.5)
                after = chain(names)
                print(f"    {name}: {before} -> {after}")
                ctypes.set_last_error(0)
                if name in ("sync", "no changing"):
                    result = user32.SetWindowPos(
                        page.hwnd, overlay, 0, 0, 0, 0,
                        0x13 if name == "sync" else 0x413)
                elif name == "top":
                    result = user32.SetWindowPos(page.hwnd, 0, 0, 0, 0, 0,
                                                 0x13)
                elif name == "defer":
                    user32.BeginDeferWindowPos.restype = ctypes.c_void_p
                    user32.DeferWindowPos.restype = ctypes.c_void_p
                    user32.DeferWindowPos.argtypes = [ctypes.c_void_p] * 3 + [
                        ctypes.c_int] * 4 + [ctypes.c_uint]
                    user32.EndDeferWindowPos.argtypes = [ctypes.c_void_p]
                    result = user32.EndDeferWindowPos(user32.DeferWindowPos(
                        user32.BeginDeferWindowPos(1), page.hwnd, overlay,
                        0, 0, 0, 0, 0x13))
                else:
                    continue
                error = ctypes.get_last_error()
                now = chain(names)
                time.sleep(0.5)
                print(f"      result {result}, error {error}: {now} -> "
                      f"{chain(names)}")
        stage.quit()


test_overlay.TESTS = [test_order]
test_overlay.main()
