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
    """How long the browser takes to come along, and what makes it"""
    page, overlay = stage.begin()
    left, top, right, bottom = desktop.rect(overlay)
    lower = page.hwnd
    for name, more in (("nothing", None), ("nothing", None), ("async", 0x4000),
                       ("sync", 0), ("not sending", 0x400)):
        page.repeat()
        with test_overlay.other_window(
                (left - 500, top + 50, left + 100, bottom - 100)) as other:
            names = {overlay: "chat", lower: "browser", other: "other"}

            def order():
                return [names[hwnd] for hwnd in desktop.visible_windows()
                        if hwnd in names]

            page.repeat()
            time.sleep(1)
            with desktop.Watcher(order) as watcher:
                clicked = time.monotonic()
                stage.click_input(overlay)
                time.sleep(2.2)
                second = time.monotonic()
                if more is None:
                    page.repeat()
                else:
                    print("  returned", desktop.user32.SetWindowPos(
                        lower, overlay, 0, 0, 0, 0, 0x13 | more))
                time.sleep(1)
            print(f"  {name} {second - clicked:.2f} s after the click:",
                  [(round(at - clicked, 2), value)
                   for at, value in watcher.log])
        time.sleep(0.5)


test_overlay.TESTS = [test_order]
test_overlay.main()
