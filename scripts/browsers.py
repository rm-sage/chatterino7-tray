"""Firefox and Edge for the tests, and where a colour is on the screen.

Usage: python scripts/browsers.py <firefox|edge>   checks these functions

Needs Windows with a desktop session, selenium and mss. The WebDrivers are the
ones that come with GitHub's runners.
"""

import ctypes
import math
import os
import sys
import time

import mss
from selenium import webdriver

# Otherwise, Windows scales the positions
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

MARKER = (255, 0, 255)


def firefox(prefs={}, zoom=None):
    """`prefs` are those of about:config, `zoom` is a factor such as 1.25"""
    options = webdriver.FirefoxOptions()
    # Real dialogs are left to the test
    options.unhandled_prompt_behavior = "ignore"
    # A new profile asks for a place in the taskbar, with a notification that
    # covers a part of the screen
    options.set_preference("browser.bypassAutoTriggerActions", True)
    for name, value in prefs.items():
        options.set_preference(name, value)
    driver = webdriver.Firefox(options, webdriver.FirefoxService(
        os.path.join(os.environ["GECKOWEBDRIVER"], "geckodriver.exe"),
        service_args=["--allow-system-access"]))
    if zoom:
        # The default zoom of the settings page
        try:
            with driver.context("chrome"):
                driver.execute_async_script("""
                    const [zoom, done] = arguments;
                    Cc["@mozilla.org/content-pref/service;1"]
                        .getService(Ci.nsIContentPrefService2)
                        .setGlobal("browser.content.full-zoom", zoom, null,
                                   {handleCompletion: () => done()});
                """, zoom)
        except BaseException:
            driver.quit()
            raise
    return driver


def edge(prefs={}, zoom=None, arguments=()):
    """`prefs` are those of the profile, `zoom` is a factor such as 1.25"""
    options = webdriver.EdgeOptions()
    options.unhandled_prompt_behavior = "ignore"
    # Selenium turns extensions off
    options.add_experimental_option("excludeSwitches", ["disable-extensions"])
    for argument in arguments:
        options.add_argument(argument)
    if zoom:
        level = math.log(zoom) / math.log(1.2)
        prefs = {**prefs, "partition.default_zoom_level": {"x": level}}
    if prefs:
        options.add_experimental_option("prefs", dict(prefs))
    return webdriver.Edge(options, webdriver.EdgeService(
        os.path.join(os.environ["EDGEWEBDRIVER"], "msedgedriver.exe")))


def marker_rect(color=MARKER, area=None):
    """The place of a colour on the screen, or in a part of it, as (left, top,
    right, bottom) in physical pixels, or None. Rows with less than 20 pixels of
    it in a row don't count."""
    with mss.MSS() as screen:
        image = screen.grab(area or screen.monitors[0])
        origin = image.left, image.top
    run = bytes(color) * 20
    rows = []
    for y in range(image.height):
        row = image.rgb[y * image.width * 3:(y + 1) * image.width * 3]
        # Only where a pixel starts
        starts = [x for x in (row.find(run), row.rfind(run)) if x >= 0]
        if starts:
            left = starts[0]
            while left >= 0 and left % 3:
                left = row.find(run, left + 1)
            right = starts[-1]
            while right >= 0 and right % 3:
                right = row.rfind(run, 0, right + len(run) - 1)
            if left >= 0 and right >= 0:
                rows.append((left // 3, y, right // 3 + 20))
    if not rows:
        return None
    return (min(row[0] for row in rows) + origin[0], rows[0][1] + origin[1],
            max(row[2] for row in rows) + origin[0], rows[-1][1] + 1 + origin[1])


def check(start, scale=1):
    """`scale` is that of the screen, such as 1.5"""
    for zoom in (None, 0.9, 1.25):
        driver = start(zoom=zoom)
        try:
            driver.set_window_rect(60, 40, 900, 650)
            driver.get("data:text/html,<body style='background:white'><div "
                       "style='position:fixed;left:40px;top:50px;width:200px;"
                       "height:300px;background:rgb(255,0,255)'>")
            time.sleep(1.5)
            ratio = driver.execute_script("return devicePixelRatio")
            rect = marker_rect()
        finally:
            driver.quit()
        print(f"zoom {zoom}: devicePixelRatio {ratio}, marker {rect}")
        assert rect, "marker not found"
        size = rect[2] - rect[0], rect[3] - rect[1]
        assert abs(ratio - (zoom or 1) * scale) < 0.02 * scale, ratio
        assert abs(size[0] - 200 * ratio) <= 1, size
        assert abs(size[1] - 300 * ratio) <= 1, size


if __name__ == "__main__":
    check({"firefox": firefox, "edge": edge}[sys.argv[1]])
