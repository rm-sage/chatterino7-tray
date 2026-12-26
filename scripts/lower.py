"""TEMPORARY: does a browser's window obey when it's lowered?"""
import sys
import time
import browsers, desktop
from overlay_stage import other_window, Page
name = sys.argv[-1]
driver = getattr(browsers, name)()
driver.set_window_rect(60, 40, 1100, 800)
page = Page(driver, False)
page.load("alpha")
order = lambda: ["other" if h == other else "browser" for h in desktop.visible_windows() if h in (other, page.hwnd)]
with other_window((900, 100, 1300, 500)) as other:
    desktop.click(300, 400)
    print("browser in front:", order())
    for flags in (0x4000, 0):
        for i in range(3):
            result = desktop.user32.SetWindowPos(page.hwnd, other, 0, 0, 0, 0, 0x13 | flags)
            time.sleep(0.5)
            print(f"  lowered {flags:#x}: {result} {order()}")
            desktop.click(300, 400)
            time.sleep(0.3)
            print("    clicked:", order())
    desktop.click(1250, 450)
    print("other in front:", order())
    for flags in (0x4000, 0):
        result = desktop.user32.SetWindowPos(other, page.hwnd, 0, 0, 0, 0, 0x13 | flags)
        time.sleep(0.5)
        print(f"  the other one lowered {flags:#x}: {result} {order()}")
        desktop.click(1250, 450)
driver.quit()
page.close()
