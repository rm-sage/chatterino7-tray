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
    import contextlib
    import ctypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)

    def describe(hwnd):
        band = ctypes.c_uint()
        user32.GetWindowBand(ctypes.c_void_p(hwnd), ctypes.byref(band))
        props = []
        callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p,
                                      ctypes.c_void_p, ctypes.c_void_p)

        def add(_, name, value):
            props.append(ctypes.wstring_at(name) if name > 0xffff else name)
            return 1

        user32.EnumPropsW(ctypes.c_void_p(hwnd), callback(add))
        return (f"style {desktop.style(hwnd):#x} {desktop.ex_style(hwnd):#x} "
                f"band {band.value} enabled "
                f"{user32.IsWindowEnabled(ctypes.c_void_p(hwnd))} hung "
                f"{user32.IsHungAppWindow(ctypes.c_void_p(hwnd))} {props}")

    page, overlay = stage.begin()
    left, top, right, bottom = desktop.rect(overlay)
    area = (left - 500, top + 50, left + 100, bottom - 100)
    sent = []
    repeat = page.repeat

    def noted():
        sent.append(time.monotonic())
        return repeat()

    page.repeat = noted
    for i in range(3):
        for name in ("quiet", "repeating"):
            page.repeat()
            with (page.repeating() if name == "repeating"
                  else contextlib.nullcontext()):
                with test_overlay.other_window(area) as other:
                    names = {overlay: "chat", page.hwnd: "browser",
                             other: "other"}

                    def order():
                        return " ".join(
                            names[hwnd] for hwnd in desktop.visible_windows()
                            if hwnd in names)

                    if i == 0:
                        for hwnd in names:
                            print(f"    {names[hwnd]}: {describe(hwnd)}")
                    with desktop.Watcher(order) as watcher:
                        start = time.monotonic()
                        stage.click_input(overlay)
                        time.sleep(1.5)
                        pushed = time.monotonic()
                        if name == "quiet":
                            # The other way around
                            desktop.user32.SetWindowPos(
                                other, page.hwnd, 0, 0, 0, 0, 0x13)
                            time.sleep(0.5)
                print(f"    {name}:",
                      [(round(at - start, 2), v) for at, v in watcher.log],
                      "messages:", [round(at - start, 2) for at in sent
                                    if at > start - 5],
                      "pushed:", round(pushed - start, 2))
            time.sleep(0.5)
    stage.shot("end")


test_overlay.TESTS = [test_order]
test_overlay.main()
