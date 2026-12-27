"""End-to-end test of the chat over Twitch, with real browsers.

Usage: python scripts/test_overlay.py <directory with chatterino.exe>
           [--scale 150] [--browser firefox] [--only <part of a test's name>]

Needs Windows with a desktop session of 1920x1080 and the packages from
requirements.txt. Don't run it next to a Chatterino that's in use, see
test_tray.py. The page is userscript/tests/page.html. Either the test sends the
messages itself, or the real userscript does. Chatterino gets its messages from
a stand-in for Twitch's chat, and nothing is sent to Twitch.
"""

import argparse
import contextlib
import json
import math
import shutil
import socket
import sys
import tempfile
import time
import traceback
import uuid
from pathlib import Path

import browsers
import desktop
from overlay_stage import (KEY, ON, PORT, Page, Stage, answer_times, near,
                           other_window, post, start_irc)
from test_tray import wait_for

ATTEMPTS = 3
# Has no key by default
FILTERS_KEYS = {"hotkeys": {"filters": {
    "category": "split", "keySequence": "Ctrl+Shift+Y",
    "action": "pickFilters", "arguments": []}}}


def test_colours_are_found(stage):
    """What the other tests measure with"""
    browsers.check(getattr(browsers, stage.browser), stage.scale)


def test_covers_the_chat(stage):
    stage.start_app()
    for zoom in (None, 0.9, 1.25):
        stage.start_browser(zoom)
        page = stage.open("alpha")
        for size in ("normal", "maximized"):
            if size == "maximized":
                stage.driver.maximize_window()
            for classes, player in (("", "left"), ("swapped", "right")):
                page.layout(classes)
                time.sleep(1)
                stage.assert_covers(
                    page, f"zoom {zoom or 1} {size} {player}", player=player)


def test_narrow_chat(stage):
    stage.start_app()
    stage.start_browser()
    page = stage.open("alpha")
    page.run("document.querySelector('.channel-root__right-column')"
             ".style.width = '120px'")
    time.sleep(0.5)
    left, _, right, _ = desktop.rect(stage.assert_covers(page, "narrow"))
    assert right - left == 120


def test_no_taskbar_icon(stage):
    page, overlay = stage.begin()
    with page.repeating():
        styles = desktop.ex_style(overlay)
        assert styles & desktop.WS_EX_TOOLWINDOW
        assert not styles & desktop.WS_EX_APPWINDOW

        menu = stage.open_menu(overlay)
        assert not desktop.in_taskbar(menu)
        stage.click_input(overlay)
        desktop.press("ctrl", "e")
        wait_for("the emote menu closes",
                 lambda: not stage.window("Emotes in"), 5)

        card = stage.open_user_card(overlay)
        stage.shot("user-card")
        assert not desktop.in_taskbar(card)


def test_changes_channel(stage):
    page, _ = stage.begin()
    late = json.dumps({**page.message, "seq": page.message["seq"] + 1})
    page.message["seq"] += 1
    page.navigate("/bravo")
    page.send()
    stage.wait_shown("bravo")
    assert stage.channels() == ["bravo"]
    repeated = json.dumps(page.message)
    for message in (late, repeated, late):
        assert post(message)[0] == 200
        end = time.monotonic() + 0.7
        while time.monotonic() < end:
            assert stage.channels() == ["bravo"]


def test_new_channel_with_the_old_title(stage):
    page, _ = stage.begin(has_script=True)
    title = "alpha - Twitch"
    for channel in ("bravo", "alpha", "charlie"):
        before = stage.channels()[0]
        with desktop.Watcher(lambda: tuple(stage.channels())) as watcher:
            start = time.monotonic()
            page.navigate("/" + channel, title)
            time.sleep(0.6)
            title = f"{channel} - Twitch"
            page.run("document.title = arguments[0]", title)
            time.sleep(2)
        seen = [value for _, value in watcher.log]
        away = watcher.spans(lambda value: value != (channel,)
                             and value != (before,))
        assert seen[-1] == (channel,)
        followed = watcher.log[seen.index((channel,))][0] - start
        print(f"  to {channel}: {seen}, shown after {followed:.2f} s, nothing "
              f"for {[round(span, 2) for span in away]} s")
        # Before the title changes
        assert followed < 0.5
        assert (before,) not in seen[seen.index((channel,)):]
        assert sum(away) <= 0.5


def test_text_stays_with_its_channel(stage):
    page, overlay = stage.begin()
    with page.repeating():
        stage.click_input(overlay)
        desktop.type_text("hi")
        for channel, text in (("bravo", "nothing"), ("alpha", "hi")):
            page.navigate("/" + channel)
            page.send()
            overlay = stage.wait_shown(channel)
            time.sleep(0.3)
            stage.shot(channel)
            assert stage.input_text(overlay) == text


def test_with_the_real_userscript(stage):
    stage.start_app()
    stage.start_browser()
    page = Page(stage.driver, True)
    stage.pages.append(page)
    page.answers = [page.values.pop("connection")]
    page.load("alpha")
    stage.wait_shown("alpha")
    assert [kind for kind, _ in page.dialogs()] == ["prompt"]
    page.run("window.isSamePage = true")

    page.navigate("/bravo")
    stage.wait_shown("bravo")
    page.navigate("/directory")
    stage.wait_hidden()
    page.navigate("/alpha")
    stage.wait_shown("alpha")

    stage.quit()
    time.sleep(3)
    start = time.monotonic()
    stage.app.start(settle=0)
    stage.wait_shown("alpha", 5)
    back = time.monotonic() - start
    print(f"  back {back:.1f} s after the start")
    assert back <= 5
    time.sleep(2)
    desktop.move(stage.app.main, 1290, 560)
    assert page.run("return window.isSamePage")
    stage.assert_covers(page, "after the restart")
    assert not page.app.problems


def test_changes_while_loading(stage):
    page, _ = stage.begin(has_script=True)
    column = "document.querySelector('.channel-root__right-column').style"
    for top, bottom in ((184, 0), (222, 0), (222, 60), (90, 0)):
        page.run(f"{column}.padding = '{top}px 0 {bottom}px'")
        time.sleep(0.4)
    time.sleep(1)
    stage.assert_covers(page, "after loading")


def test_two_windows_side_by_side(stage):
    stage.start_app()
    stage.start_browser()
    stage.driver.set_window_rect(0, 0, 950, 820)
    first = stage.open("alpha")
    first.send()
    stage.driver.switch_to.new_window("window")
    stage.driver.set_window_rect(960, 0, 950, 820)
    second = stage.open("bravo")
    assert first.hwnd != second.hwnd
    stage.assert_covers(second, "second")
    first.select()
    stage.assert_covers(first, "first")
    second.repeat()
    assert sorted(stage.channels()) == ["alpha", "bravo"]
    first.repeat()
    first.send(show=False)
    wait_for("only one chat is left", lambda: stage.channels() == ["bravo"], 2)


def test_two_windows_over_each_other(stage):
    stage.start_app()
    stage.start_browser()
    stage.driver.set_window_rect(0, 0, 950, 800)
    first = stage.open("alpha")
    first.send()
    with first.repeating():
        stage.driver.switch_to.new_window("window")
        click_the_covered_chat(stage, first, stage.driver)


def test_under_another_firefox(stage):
    """Other programs can't change the place of Firefox's windows in the order.
    Two processes can't do that for each other either."""
    stage.start_app()
    stage.start_browser()
    stage.driver.set_window_rect(0, 0, 950, 800)
    first = stage.open("alpha")
    first.send()
    with first.repeating():
        driver = browsers.firefox()
        try:
            click_the_covered_chat(stage, first, driver)
        finally:
            driver.quit()


def click_the_covered_chat(stage, first, driver):
    """Opens a second page over a part of the first one's chat"""
    chat = stage.wait_shown("alpha")
    left, _, right, _ = desktop.rect(chat)
    driver.set_window_rect((left + right) // 2, 60, 950, 800)
    second = Page(driver, False)
    stage.pages.append(second)
    second.load("bravo")
    second.send()
    other_chat = stage.wait_shown("bravo")
    names = {chat: "chat 1", first.hwnd: "browser 1",
             other_chat: "chat 2", second.hwnd: "browser 2"}

    def order():
        return tuple(names[hwnd] for hwnd in desktop.visible_windows()
                     if hwnd in names)

    with second.repeating():
        time.sleep(1)
        stage.shot("before")
        assert order() == ("chat 2", "browser 2", "chat 1", "browser 1")
        with desktop.Watcher(order, interval=0) as watcher:
            stage.click_input(chat)
            clicked = time.monotonic()
            time.sleep(3)
        stage.shot("after")
    for at, value in watcher.log:
        print(f"  {at - clicked:+.3f} s: {', '.join(value)}")
    # Each one over its own browser. If neither browser can be moved, it stays as
    # it was.
    assert watcher.log[-1][1] in (
        ("chat 1", "browser 1", "chat 2", "browser 2"),
        ("chat 2", "browser 2", "chat 1", "browser 1"))
    assert watcher.log[-1][0] - clicked < 0.5, "the order changes all the time"
    wrong = watcher.spans(lambda value: "chat 2" not in value or
                          value.index("chat 2") > value.index("browser 2"))
    print(f"  chat 2 behind its browser or hidden: {len(wrong)} times, up to "
          f"{max(wrong, default=0) * 1000:.0f} ms")
    assert max(wrong, default=0) < 0.02
    # It's never the one that has to make room
    assert not [value for _, value in watcher.log if value[-1] == "chat 2"]
    assert desktop.windows_between(chat, first.hwnd) == []
    assert desktop.windows_between(other_chat, second.hwnd) == []


def test_page_goes_silent(stage):
    page, _ = stage.begin()
    # Until the first chat is there, see run()
    start = time.monotonic()
    quick = 0
    while quick < 5:
        assert time.monotonic() - start < 30, "the answers are always late"
        sent = time.monotonic()
        page.repeat()
        quick = quick + 1 if time.monotonic() - sent < 0.1 else 0
        time.sleep(0.2)

    sent = time.monotonic()
    page.repeat()
    while stage.overlays():
        assert time.monotonic() - sent < 9, "it's still there"
        time.sleep(0.01)
    hidden = time.monotonic() - sent
    print(f"  hidden {hidden:.2f} s after the message")
    assert 6 <= hidden <= 7.5


def test_other_tab_without_a_message(stage):
    page, _ = stage.begin()
    with desktop.Watcher(lambda: (desktop.title(page.hwnd),
                                  bool(stage.overlays()))) as watcher:
        stage.driver.switch_to.new_window("tab")
        time.sleep(2)
    changed = next(at for at, (title, _) in watcher.log
                   if not title.startswith("alpha - Twitch"))
    hidden = next((at for at, (_, shown) in watcher.log if not shown), None)
    assert hidden, "the chat stays over another tab"
    print(f"  hidden {hidden - changed:.2f} s after the title changed")
    assert hidden - changed < 1
    assert not stage.overlays()


def test_follows_and_minimizes(stage):
    page, overlay = stage.begin()
    left, top, right, bottom = desktop.rect(page.hwnd)
    place = desktop.rect(overlay)
    desktop.move(page.hwnd, left + 200, top + 50)
    moved = tuple(value + step for value, step in zip(place, (200, 50) * 2))
    wait_for("the chat follows", lambda: near(desktop.rect(overlay), moved), 1)
    time.sleep(0.5)
    assert near(desktop.rect(overlay), moved)
    stage.shot("moved")

    desktop.user32.ShowWindow(page.hwnd, desktop.SW_MINIMIZE)
    stage.wait_hidden(1)
    desktop.user32.ShowWindow(page.hwnd, desktop.SW_RESTORE)
    time.sleep(1)
    page.send()
    overlay = stage.wait_shown("alpha")
    time.sleep(0.6)
    assert near(desktop.rect(overlay), moved)


def test_other_window_stays_on_top(stage):
    page, overlay = stage.begin()
    x, y = desktop.center(desktop.rect(overlay))
    with other_window((x - 250, y - 100, x + 100, y + 100)) as other:
        assert desktop.window_at(x, y) == other
        place = desktop.rect(page.hwnd)
        for i in range(4):
            page.send()
            desktop.move(page.hwnd, place[0] + 5 * i, place[1])
            time.sleep(0.5)
            assert desktop.window_at(x, y) == other
        stage.shot("other")
        assert stage.overlay("alpha")


def test_under_a_window_of_the_browser(stage):
    """Such as Edge's question whether it should save a password.

    This only checks the result. It also passes without coversWindowOf() in
    OverlayPlacement.cpp, the rule that was made for this."""
    stage.start_app()
    stage.start_browser()
    page = stage.open("alpha")
    left, top, right, bottom = browsers.marker_rect()
    area = (left - 100, top + 50, left + 200, top + 250)
    x, y = left + 100, top + 150
    with other_window(area, "belongs-to", str(page.hwnd)) as bubble:
        # The user is in the browser's main window
        desktop.click(left - 200, top + 300)
        assert desktop.window_at(x, y) == bubble
        page.send()
        overlay = stage.wait_shown("alpha")
        time.sleep(0.5)
        stage.shot("bubble")
        assert desktop.window_at(x, y) == bubble
        assert desktop.window_at(x, y + 200) == overlay
        # From the chat, the user can't get behind it
        with page.repeating():
            stage.click_input(overlay)
            time.sleep(0.5)
            assert desktop.windows_between(overlay, page.hwnd) == []


def test_click_brings_the_browser_along(stage):
    page, overlay = stage.begin()
    left, top, right, bottom = desktop.rect(overlay)
    area = (left - 500, top + 50, left + 100, bottom - 100)
    with page.repeating():
        with other_window(area) as other:
            stage.click_input(overlay)
            time.sleep(0.5)
            order = [hwnd for hwnd in desktop.visible_windows()
                     if hwnd in (overlay, page.hwnd, other)]
            stage.shot("after-the-click")
            names = {overlay: "chat", page.hwnd: "browser", other: "other"}
            order = [names[hwnd] for hwnd in order]
            assert order == ["chat", "browser", "other"], order
            assert desktop.windows_between(overlay, page.hwnd) == []


def test_click_next_to_a_window_that_stays(stage):
    """Such as one of a program that runs as administrator"""
    page, overlay = stage.begin()
    left, top, right, bottom = desktop.rect(overlay)
    area = (left - 500, top + 50, left + 100, bottom - 100)
    with page.repeating(), other_window(area, "stays") as other:
        wait_for("the other window stays", lambda:
                 desktop.title(other).endswith("stays"), 5)
        stage.click_input(overlay)
        time.sleep(0.5)
        with desktop.Watcher(lambda: tuple(
                hwnd for hwnd in desktop.visible_windows()
                if hwnd in (overlay, page.hwnd, other))) as watcher:
            time.sleep(3)
        stage.shot("after-the-click")
        names = {overlay: "chat", page.hwnd: "browser", other: "other"}
        print("  order:", [names[hwnd] for hwnd in watcher.log[0][1]])
        assert desktop.windows_between(overlay, page.hwnd) == []
        assert len(watcher.log) == 1, "the order changes all the time"
        assert stage.overlay("alpha") == overlay


def touches(menu, overlay, player):
    menu, chat = desktop.rect(menu), desktop.rect(overlay)
    gap = menu[2] - chat[0] if player == "left" else menu[0] - chat[2]
    return (abs(gap) <= 2 and abs(menu[1] - chat[1]) <= 2
            and abs(menu[3] - chat[3]) <= 2)


def test_emote_menu_side(stage):
    page, overlay = stage.begin()
    with page.repeating():
        menu = stage.open_menu(overlay)
        assert desktop.ex_style(menu) & desktop.WS_EX_TOOLWINDOW
        assert not desktop.style(menu) & (
            desktop.WS_CAPTION | desktop.WS_THICKFRAME), "it isn't docked"
        for classes, player in (("", "left"), ("swapped", "right")):
            page.layout(classes)
            time.sleep(0.3)
            page.send(player=player)
            wait_for(f"the menu is on the {player}", lambda: touches(
                menu, stage.overlay("alpha"), player), 3)
            time.sleep(0.5)
            stage.shot(player)
            assert touches(menu, overlay, player)

        # On the player, away from both
        left, top, right, bottom = desktop.rect(page.hwnd)
        desktop.click(right - 100, top + 300)
        time.sleep(1)
        assert desktop.user32.GetForegroundWindow() == page.hwnd
        assert desktop.window_at(*desktop.center(desktop.rect(menu))) == menu

        # The last tab has the emojis
        x, y = desktop.rect(menu)[:2]
        scale = stage.scale
        desktop.click(x + 60 * scale, y + 20 * scale)
        desktop.press("ctrl", "9")
        time.sleep(1)
        stage.shot("emojis")
        desktop.click(x + 27 * scale, y + 155 * scale)
        time.sleep(0.5)
        assert desktop.window_at(*desktop.center(desktop.rect(menu))) == menu
        text = stage.input_text(overlay)
        print("  picked", ascii(text))
        assert text not in ("", "nothing")


def test_emote_menu_in_a_narrow_window(stage):
    """There, Twitch's chat lies over the player's edge"""
    stage.start_app()
    stage.start_browser()
    stage.driver.set_window_rect(60, 40, 864, 800)
    page = Page(stage.driver, True)
    stage.pages.append(page)
    page.load("alpha")
    for classes, player in (("narrow", "left"), ("narrow swapped", "right")):
        page.layout(classes)
        time.sleep(1)
        overlay = stage.assert_covers(page, player)
        menu = stage.window("Emotes in") or stage.open_menu(overlay)
        time.sleep(0.5)
        stage.shot(f"menu {player}")
        assert touches(menu, overlay, player)


def test_other_layouts(stage):
    page, _ = stage.begin(has_script=True)
    page.layout("portrait")
    time.sleep(1)
    stage.assert_covers(page, "portrait")
    for classes in ("collapsed", "hidden-column"):
        page.layout(classes)
        stage.wait_hidden(2)
        page.layout("")
        stage.wait_shown("alpha")
        time.sleep(0.5)
        stage.assert_covers(page, "after " + classes)


def test_restart(stage):
    page, _ = stage.begin()
    stage.quit()
    stage.app.start()
    page.send()
    stage.wait_shown("alpha", 2)


def test_tray_and_quit(stage):
    page, _ = stage.begin(close_behavior="minimizetotray")
    with page.repeating():
        stage.app.close_to_tray()
        time.sleep(3)
        assert stage.channels() == ["alpha"]
        page.navigate("/bravo")
        page.send()
        stage.wait_shown("bravo")
        # A real click on the tray icon lets Chatterino come to the front. If
        # another program is there, a click on the menu only closes it.
        left, top, _, _ = desktop.rect(stage.app.popup)
        desktop.click(left + 200, top + 200)
        assert stage.has_foreground()
        assert stage.channels() == ["bravo"]
        stage.app.quit_from_tray()
    stage.assert_no_crash()


def test_never_takes_the_focus(stage):
    page, _ = stage.begin(has_script=True)
    with desktop.Watcher(stage.has_foreground) as watcher:
        for channel in ("bravo", "alpha"):
            page.navigate("/" + channel)
            stage.wait_shown(channel)
        page.choose("Show Twitch's chat in this tab")
        stage.wait_hidden()
        page.choose("Show Chatterino in this tab")
        overlay = stage.wait_shown("alpha")
        left, top, _, _ = desktop.rect(page.hwnd)
        desktop.click(left + 300, top + 300)
        time.sleep(1)
    assert True not in [value for _, value in watcher.log]

    # What is typed goes to the browser, not to Chatterino's main window, which
    # had the focus before the chat
    desktop.click(*desktop.center(desktop.rect(stage.app.main)))
    stage.click_input(overlay)
    desktop.type_text("hi")
    stage.driver.switch_to.new_window("tab")
    stage.wait_hidden()
    time.sleep(0.5)
    assert desktop.user32.GetForegroundWindow() == page.hwnd

    # Chatterino had the last click, so Windows would let it come to the front
    with desktop.Watcher(stage.has_foreground) as watcher:
        page.select()
        stage.wait_shown("alpha")
        time.sleep(1)
    assert True not in [value for _, value in watcher.log]

    # Nor does it take the focus from Chatterino's own windows
    main = stage.app.main
    desktop.click(*desktop.center(desktop.rect(main)))
    assert desktop.user32.GetForegroundWindow() == main
    with desktop.Watcher(desktop.user32.GetForegroundWindow) as watcher:
        page.choose("Show Twitch's chat in this tab")
        stage.wait_hidden()
        page.choose("Show Chatterino in this tab")
        stage.wait_shown("alpha")
        page.navigate("/bravo")
        stage.wait_shown("bravo")
        time.sleep(1)
    assert [value for _, value in watcher.log] == [main]


def test_two_tabs_closed_quickly(stage):
    stage.start_app()
    stage.start_browser()
    driver = stage.driver
    driver.get("data:text/html,<title>Something else</title>")
    first = driver.current_window_handle
    # Also without the messages of closed and hidden pages
    for pause, drops_goodbyes in ((0, False), (0.2, False), (0.5, False),
                                  (0, True), (0.5, True)):
        pages = []
        for channel in ("alpha", "bravo"):
            driver.switch_to.new_window("tab")
            pages.append(stage.open(channel, has_script=True))
            pages[-1].app.drops_goodbyes = drops_goodbyes
            stage.wait_shown(channel)
        with desktop.Watcher(lambda: (desktop.title(pages[0].hwnd),
                                      stage.channels())) as watcher:
            for page in reversed(pages):
                page.select()
                time.sleep(pause)
                driver.close()
            driver.switch_to.window(first)
            time.sleep(4)
        wrong = watcher.spans(lambda value: any(
            not value[0].startswith(channel) for channel in value[1]))
        print(f"  pause {pause}, {drops_goodbyes=}: over another tab for "
              f"{[round(span, 2) for span in wrong]} s")
        assert max(wrong, default=0) < 1
        assert watcher.log[-1][1][1] == []


def test_first_message_with_a_wrong_position(stage):
    """In Edge, a new tab can say that its window is at 0"""
    stage.start_app()
    stage.start_browser()
    page = stage.open("alpha")
    chat = browsers.marker_rect()
    page.read()
    right_position = page.message["window"]
    page.message["window"] = {**right_position, "x": 0}
    page.message["focused"] = True
    with desktop.Watcher(
            lambda: [desktop.rect(hwnd) for hwnd, _ in stage.overlays()],
            ) as watcher:
        print("  attached:", page.repeat())
        time.sleep(1)
        page.message["window"] = right_position
        page.repeat()
        time.sleep(1)
    print(f"  page {chat}, Chatterino {watcher.log}")
    assert watcher.log[-1][1] and near(watcher.log[-1][1][0], chat)
    for _, places in watcher.log:
        assert all(near(place, chat) for place in places)


def test_drag(stage):
    page, overlay = stage.begin(has_script=True)
    left, top, right, _ = desktop.frame(page.hwnd)
    desktop.show_windows_while_dragging()
    # An empty part of the tab bar
    start = (right - 260, top + 18)
    path = [(start[0] + int(300 * math.sin(i / 25)),
             start[1] + int(100 * math.sin(i / 14)) + 101) for i in range(380)]
    with desktop.Watcher(lambda: (desktop.frame(page.hwnd)[:2],
                                  desktop.rect(overlay)[:2])) as watcher:
        used = desktop.cpu_seconds(stage.app.process._handle)
        desktop.drag(start, path, 0.016)
        used = desktop.cpu_seconds(stage.app.process._handle) - used
        time.sleep(1)
    places = {window for _, (window, _) in watcher.log}
    assert len(places) > 50, "the browser wasn't dragged"
    first = watcher.log[0][1]
    offset = [b - a for a, b in zip(*first)]
    most = max(abs(chat[i] - window[i] - offset[i]) for i in (0, 1)
               for _, (window, chat) in watcher.log)
    wrong = watcher.spans(lambda value: not near(
        [b - a for a, b in zip(*value)], offset))
    longest = max(wrong, default=0)
    print(f"  {len(places)} places; behind by up to {most} px, for up to "
          f"{longest * 1000:.0f} ms; {len(wrong)} times, "
          f"{sum(wrong) * 1000:.0f} ms in all; CPU time {used:.2f} s")
    # The chat can only follow, so it's a little late after each step. How long
    # that is in all mostly depends on how long the browser needs for a step.
    assert longest < 0.05
    assert stage.overlay("alpha") == overlay
    stage.assert_covers(page, "after dragging")


def test_maximize_and_snap(stage):
    page, overlay = stage.begin(has_script=True)

    def look():
        shown = stage.overlay("alpha")
        return desktop.frame(page.hwnd), shown and desktop.rect(shown)

    desktop.click(*(a + 300 for a in desktop.rect(page.hwnd)[:2]))
    for name, keys in (("maximized", ("win", "up")),
                       ("restored", ("win", "down")),
                       ("left half", ("win", "left")),
                       ("restored again", ("win", "right")),
                       ("right half", ("win", "right"))):
        before = desktop.frame(page.hwnd)
        with desktop.Watcher(look) as watcher:
            desktop.press(*keys)
            time.sleep(3)
        final = watcher.log[-1][1]
        print(f"  {name}: {before} -> {final[0]}")
        assert final[0] != before, "the browser didn't move"
        assert final[1], "the chat is gone"
        wrong = watcher.spans(lambda value: value[0] == final[0] and value[1]
                              and not near(value[1], final[1]))
        away = watcher.spans(lambda value: not value[1])
        print(f"    wrong for {max(wrong, default=0):.2f} s, "
              f"hidden for {max(away, default=0):.2f} s")
        # Only catches a chat that stays in a wrong place. The page's message
        # corrects it as fast as Chatterino does itself.
        assert max(wrong, default=0) < 0.5
        # Windows may offer other windows for the other half
        desktop.press("escape")
        stage.assert_covers(page, name)


def test_fullscreen(stage):
    page, _ = stage.begin(has_script=True)
    desktop.click(*(a + 300 for a in desktop.rect(page.hwnd)[:2]))
    normal = desktop.rect(page.hwnd)
    desktop.press("f11")
    wait_for("fullscreen", lambda: desktop.rect(page.hwnd) != normal, 5)
    time.sleep(2)
    stage.shot("f11")
    if stage.overlays():
        stage.assert_covers(page, "f11 covers")
    else:
        print("  hidden in fullscreen (F11)")
    desktop.press("f11")
    time.sleep(2)
    stage.assert_covers(page, "after f11")

    for button in ("fullscreen-player", "fullscreen-page"):
        page.driver.find_element("id", button).click()
        stage.wait_hidden(2)
        time.sleep(2)
        stage.shot(button)
        assert not stage.overlays()
        page.run("document.exitFullscreen()")
        stage.wait_shown("alpha")
        time.sleep(1)
        stage.assert_covers(page, "after " + button)


VIDEO = """
const [done] = arguments;
const canvas = document.createElement('canvas');
canvas.width = 640; canvas.height = 360;
const context = canvas.getContext('2d');
setInterval(() => {
  context.fillStyle = `hsl(${Date.now() / 50 % 360} 50% 50%)`;
  context.fillRect(0, 0, 640, 360);
}, 50);
const video = document.createElement('video');
video.muted = true; video.id = 'video';
video.style.cssText = 'position: fixed; left: 0; top: 0; width: 600px';
video.srcObject = canvas.captureStream();
document.body.append(video);
video.play().then(() => done(''), (error) => done(String(error)));"""


def test_picture_in_picture(stage):
    page, overlay = stage.begin()
    assert page.driver.execute_async_script(VIDEO) == ""
    time.sleep(1)
    before = set(desktop.visible_windows())
    place = desktop.rect(overlay)
    with page.repeating():
        if stage.browser == "firefox":
            desktop.click(*(a + 300 for a in desktop.rect(page.hwnd)[:2]))
            with page.driver.context("chrome"):
                page.driver.execute_script("""
                    document.getElementById('View:PictureInPicture').doCommand()
                    """)
        else:
            page.run("onclick = () => document.getElementById('video')"
                     ".requestPictureInPicture()")
            page.driver.find_element("id", "video").click()
        small = wait_for("picture-in-picture opens", lambda: next(
            (hwnd for hwnd in desktop.visible_windows()
             if hwnd not in before and desktop.class_name(hwnd) in
             ("MozillaDialogClass", "MozillaWindowClass",
              "Chrome_WidgetWin_1")), None))
        time.sleep(1)
        stage.shot("open")
        for hwnd in (page.hwnd, small):
            print(f"  {desktop.title(hwnd)!r}: {desktop.class_name(hwnd)}, "
                  f"style {desktop.style(hwnd):#x}, {desktop.ex_style(hwnd):#x},"
                  f" {desktop.rect(hwnd)}")
        assert stage.overlay("alpha") == overlay
        assert desktop.rect(overlay) == place

    # A page that says it's in that window isn't found, although it would fit
    left, top, right, bottom = desktop.rect(small)
    child = desktop.child(small, "Chrome_RenderWidgetHostHWND")
    inside = desktop.rect(child or small)
    print("  the page's place:", inside, child and "(child)")
    fitting = {"width": inside[2] - inside[0], "height": inside[3] - inside[1],
               "dpr": page.message["page"]["dpr"]}
    if stage.browser == "firefox":
        fitting.update(screenX=inside[0], screenY=inside[1])
    message = {**page.message, "tab": uuid.uuid4().hex, "channel": "bravo",
               "page": fitting,
               "chat": {"x": 20, "y": 20, "width": 200, "height": 200},
               "window": {"x": left, "y": top, "width": right - left,
                          "height": bottom - top,
                          "title": desktop.title(small)}}
    for _ in range(3):
        message["seq"] += 1
        status, answer = post(json.dumps(message))
        assert status == 200 and not answer["attached"]
    assert stage.channels() == ["alpha"]


def test_turning_it_off(stage):
    page, overlay = stage.begin()
    desktop.click(*desktop.center(desktop.rect(stage.app.main)))
    desktop.press("ctrl", "p")
    settings = wait_for("the settings open", lambda: stage.window("Settings"))
    time.sleep(1)
    stage.shot("settings")
    desktop.press("ctrl", "f")
    desktop.type_text("browser")
    time.sleep(1)
    stage.shot("search for browser")
    assert desktop.ui_element(settings, f"Status: Ready on port {PORT}")
    checkbox = desktop.ui_element(settings, "Allow the Twitch userscript")
    assert checkbox, "the search doesn't find the setting"
    page.send()
    stage.wait_shown("alpha")
    desktop.click(checkbox[0] + 8, (checkbox[1] + checkbox[3]) // 2)
    stage.wait_hidden(2)
    time.sleep(0.5)
    stage.shot("off")
    assert desktop.ui_element(settings, "Status: Off")
    with socket.socket() as client:
        client.settimeout(3)
        assert client.connect_ex(("127.0.0.1", PORT)) != 0
    desktop.click(*desktop.center(desktop.ui_element(settings, "Ok")))
    wait_for("the settings close", lambda: not stage.window("Settings"), 5)
    stage.quit()
    stage.assert_no_crash()
    saved = stage.directory / "Settings" / "settings.json"
    settings = json.loads(saved.read_text("utf-8"))
    assert settings["misc"]["userscript"]["enabled"] is False


def test_quitting_with_open_windows(stage):
    for kind in ("dialog", "user card"):
        page, overlay = stage.begin(close_behavior="minimizetotray",
                                    settings={**ON, **FILTERS_KEYS})
        saved = stage.directory / "Settings" / "settings.json"
        with page.repeating():
            stage.app.close_to_tray()
            if kind == "dialog":
                stage.click_input(overlay)
                desktop.press("ctrl", "shift", "y")
                wait_for("a dialog opens",
                         lambda: stage.window("Select filters"), 5)
            else:
                stage.open_user_card(overlay)
            stage.shot(kind)
            before = saved.stat().st_mtime_ns
        stage.app.quit_from_tray()
        stage.assert_no_crash()
        assert saved.stat().st_mtime_ns > before, "the settings weren't saved"
        settings = json.loads(saved.read_text("utf-8"))
        assert settings["misc"]["userscript"]["key"] == KEY


def test_off_by_default(stage):
    stage.start_app(settings={})
    with socket.socket() as client:
        client.settimeout(3)
        assert client.connect_ex(("127.0.0.1", PORT)) != 0


TESTS = [test for name, test in globals().items()
         if name.startswith("test_") and callable(test)]
SCALED_TESTS = [test_colours_are_found, test_covers_the_chat,
                test_emote_menu_side]
# Needs no browser
WITHOUT_BROWSER = [test_off_by_default]


def run(test, browser, directory, scale):
    """Returns whether it passed, maybe not at the first attempt"""
    name = f"{test.__name__[5:]}-{browser}"
    if scale != 100:
        name += f"-{scale}"
    for attempt in range(1, ATTEMPTS + 1):
        print(f"{name}, attempt {attempt}", flush=True)
        start = time.monotonic()
        stage = Stage(browser, directory, name, scale / 100)
        try:
            test(stage)
            print(f"  passed after {time.monotonic() - start:.0f} s")
            if attempt > 1:
                print(f"::warning::{name} only passed at attempt {attempt}")
            return True
        except Exception:
            traceback.print_exc(file=sys.stdout)
            for hwnd in desktop.visible_windows():
                if desktop.title(hwnd):
                    print("  window:", hwnd, desktop.process(hwnd),
                          desktop.class_name(hwnd), desktop.rect(hwnd),
                          repr(desktop.title(hwnd)))
            with contextlib.suppress(Exception):
                stage.shot(f"failed-{attempt}")
        finally:
            stage.close()
            # On a computer that has just started, Qt blocks Chatterino for some
            # seconds while it reads the fonts for the first message in a chat
            if answer_times:
                longest = max(answer_times)
                answer_times.clear()
                print(f"  longest time until an answer: {longest:.2f} s")
                if longest > 3:
                    print(f"::warning::{name}: Chatterino's answer took "
                          f"{longest:.1f} s")
    print(f"::error::{name} failed")
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory")
    parser.add_argument("--scale", type=int, default=100)
    parser.add_argument("--browser", choices=["firefox", "edge"])
    parser.add_argument("--only", default="")
    options = parser.parse_args()

    start_irc()

    tests = TESTS if options.scale == 100 else SCALED_TESTS
    if options.scale != 100:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                desktop.set_scale(options.scale)
                break
            except AssertionError:
                if attempt == ATTEMPTS:
                    raise
                print("::warning::The scaling couldn't be set, trying again")
                time.sleep(2)
    results = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        directory = Path(temp) / "app"
        shutil.copytree(options.directory, directory)
        (directory / "modes").write_text("portable\n")
        for test in tests:
            for browser in ("firefox", "edge"):
                if test in WITHOUT_BROWSER and browser != "firefox":
                    continue
                if (options.only in test.__name__
                        and options.browser in (None, browser)):
                    results.append(run(test, browser, directory, options.scale))
    print(f"{results.count(True)} of {len(results)} passed")
    sys.exit(0 if results and all(results) else 1)


if __name__ == "__main__":
    main()
