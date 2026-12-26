"""The userscript in the real Violentmonkey, on Twitch itself, logged out.

Usage: python live.py <firefox|edge> <Violentmonkey, unpacked>

Opens a few pages and prints what the script reports there and what the page
looks like. Fails if a channel, its chat or the player's side isn't found.
"""

import json
import os
import re
import sys
import threading
import time

import mss
import mss.tools
from selenium.common.exceptions import (NoAlertPresentException,
                                        TimeoutException, WebDriverException)

import stand_ins as fakes

sys.path.insert(0, str(fakes.HERE.parents[1] / "scripts"))
import browsers  # noqa: E402

LINKS = "a[data-a-target='preview-card-image-link']"
SIDEBAR = "a.side-nav-card__link, a[data-test-selector='recommended-channel']"

LOOK = r"""
const lists = {
  chat: ['.right-column .chat-shell', '.channel-root__right-column',
         'section[data-test-selector="chat-room-component-layout"]'],
  column: ['.right-column'],
  player: ['.persistent-player', '.video-player__container', '.channel-root__player'],
};
const name = (e) => e && `${e.tagName.toLowerCase()}#${e.id}.${[...e.classList].join('.')}`;
const result = {
  title: document.title, path: location.pathname, dpr: devicePixelRatio,
  inner: [innerWidth, innerHeight], bare: document.querySelectorAll('.chat-shell').length,
  now: Math.round(performance.now()),
};
for (const [part, selectors] of Object.entries(lists)) {
  for (const selector of selectors) {
    result[`${part} ${selector}`] = [...document.querySelectorAll(selector)].map((e) => {
      const {x, y, width, height} = e.getBoundingClientRect();
      return [x, y, width, height].map(Math.round).join(' ')
          + (e.checkVisibility({visibilityProperty: true}) ? '' : ' hidden');
    });
  }
}
const chat = document.querySelector('.right-column .chat-shell');
if (chat) {
  const {left, top, right, bottom} = chat.getBoundingClientRect();
  const column = chat.closest('.right-column');
  const over = new Set();
  for (const x of [left + 8, (left + right) / 2, right - 8]) {
    for (const y of [top + 8, (top + bottom) / 2, bottom - 8]) {
      const element = document.elementFromPoint(x, y);
      if (!column.contains(element)) over.add(name(element));
    }
  }
  result['over the chat'] = [...over];
  const start = performance.now();
  for (let i = 0; i < 1500; i += 1) {
    document.elementsFromPoint(left + 8 + i % 300, top + 8 + i % 500);
  }
  result['ms for 100 checks of what is over the chat'] = performance.now() - start;
  const parents = [];
  for (let e = chat; e !== document.body; e = e.parentElement) {
    if (/right-column|chat-shell/.test(e.className)) parents.push(name(e));
  }
  result['around the chat'] = parents;
}
return result;
"""


def screenshot(name):
    os.makedirs("screenshots", exist_ok=True)
    with mss.MSS() as screen:
        image = screen.grab(screen.monitors[0])
        mss.tools.to_png(image.rgb, image.size,
                         output=f"screenshots/live-{name}.png")


def wait_for(what, condition, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = condition()
        if result:
            return result
        time.sleep(0.05)
    raise AssertionError(f"timed out: {what}")


def install_violentmonkey(name, directory):
    if name == "firefox":
        driver = browsers.firefox()
        driver.install_web_extension(directory, permanent=False)
        time.sleep(3)
        return driver
    driver = browsers.edge(
        {"extensions.ui.developer_mode": True},
        arguments=["--load-extension=" + directory,
                   "--disable-features=DisableLoadExtensionCommandLineSwitch"])
    time.sleep(3)
    driver.get("edge://extensions/")
    # What "Allow User Scripts" on the extension's page does
    print("Violentmonkey:", driver.execute_async_script("""
        const done = arguments[0];
        (async () => {
          const api = chrome.developerPrivate;
          const all = await api.getExtensionsInfo({});
          const {id} = all.find((one) => /violentmonkey/i.test(one.name));
          await api.updateProfileConfiguration({inDeveloperMode: true});
          await api.updateExtensionConfiguration({extensionId: id, userScriptsAccess: true});
          // Violentmonkey only looks for the permission when it starts
          await api.reload(id, {failQuietly: true});
          return id;
        })().then(done, (error) => done(`failed: ${error}`));"""))
    time.sleep(3)
    return driver


def install_script(driver):
    page = fakes.Server(("127.0.0.1", 0), ScriptHandler)
    threading.Thread(target=page.serve_forever, daemon=True).start()
    driver.set_page_load_timeout(10)
    try:
        driver.get(f"http://127.0.0.1:{page.server_port}/{fakes.SCRIPT.name}")
    except (TimeoutException, WebDriverException):
        pass  # Violentmonkey opens its own page instead

    def confirm():
        for handle in driver.window_handles:
            try:
                driver.switch_to.window(handle)
                for button in driver.find_elements("css selector", "#confirm"):
                    if button.is_enabled():
                        button.click()
                        return True
            except WebDriverException:
                pass  # the page is still loading or closes itself
        return False

    wait_for("Violentmonkey's page for installing", confirm)
    time.sleep(3)
    driver.set_page_load_timeout(60)
    driver.switch_to.new_window("tab")


class ScriptHandler(fakes.Handler):
    def do_GET(self):
        self.reply(200, fakes.SCRIPT.read_bytes(), "text/javascript")


def report(app, start, seconds):
    """Prints each message that differs from the one before"""
    time.sleep(max(0, start + seconds - time.time()))
    before = None
    for message in app.since(start):
        chat = message["chat"]
        text = (f"{message['channel']} title={message['window']['title']!r} "
                f"visible={message['visible']} show={message['show']} "
                f"player={message['player']} chat="
                f"{[round(chat[k], 2) for k in ('x', 'y', 'width', 'height')]}")
        if text != before:
            print(f"  {message['at'] - start:6.2f} s  {text}")
        before = text


def explain_failure(driver, name):
    screenshot(f"{name}-failed")
    if name == "edge":
        for entry in driver.get_log("browser"):
            # Twitch logs a lot itself
            if not re.search(r"assets\.twitch|Tracking Prevention",
                             entry["message"]):
                print("  log:", entry["level"], entry["message"][:300])


def look(driver):
    for name, value in driver.execute_script(LOOK).items():
        print(f"    {name}: {json.dumps(value)}")


def enter_key(driver, app):
    def dialog():
        try:
            return driver.switch_to.alert
        except NoAlertPresentException:
            return None

    prompt = wait_for("the question for the key", dialog)
    print("asked:", prompt.text)
    prompt.send_keys(app.connection)
    prompt.accept()


def new_tab(app, start):
    """The page that was loaded after that time. The old one still says goodbye"""
    old = {m["tab"] for m in app.messages if m["at"] < start}
    return app.wait(lambda m: m["tab"] not in old, start)["tab"]


def title_after_load(driver, app, start):
    """How long the script saw a page that was just called "Twitch" """
    loaded = driver.execute_script("""
        const [entry] = performance.getEntriesByType('navigation');
        return (performance.timeOrigin + entry.domContentLoadedEventEnd) / 1000""")
    page = new_tab(app, start)
    named = app.wait(lambda m: m["tab"] == page
                     and m["window"]["title"] not in ("", "Twitch"))
    print(f"  title there {named['at'] - loaded:.2f} s after DOMContentLoaded, "
          f"which was {loaded - start:.2f} s after the start")


def title_after_change(app, start, path, before):
    """When the script saw the channel, and when its title"""
    name = path.strip("/").lower()
    seen = app.wait(lambda m: m["channel"] == name, start)
    named = app.wait(lambda m: m["channel"] == name
                     and m["window"]["title"] not in (before, "", "Twitch"), start)
    shown = app.wait(lambda m: m["channel"] == name and m["show"], start)
    print(f"  channel after {seen['at'] - start:.2f} s, called "
          f"{seen['window']['title']!r}; its own title after "
          f"{named['at'] - start:.2f} s; shown after {shown['at'] - start:.2f} s")


def side(driver, app, width, scroll):
    """The player's side in a window of that width, scrolled or not"""
    driver.set_window_rect(20, 20, width, 950)
    time.sleep(2)
    # Twitch loads the rest of the page while scrolling
    for _ in range(5):
        driver.execute_script("""
            for (let e = document.querySelector('.persistent-player'); e;
                 e = e.parentElement) {
              e.scrollTop = arguments[0];
            }""", scroll)
        time.sleep(0.7)
    message = app.messages[-1]
    inner, player, chat = driver.execute_script("""
        return [innerWidth, ...['.persistent-player', '.right-column .chat-shell']
            .map((selector) => {
              const r = document.querySelector(selector).getBoundingClientRect();
              return [r.x, r.y, r.width, r.height].map(Math.round);
            })]""")
    print(f"  {inner} px wide, scrolled by {scroll}: {message['player']}, "
          f"channel={message['channel']} show={message['show']} "
          f"player={player} chat={chat}")


def main(name, violentmonkey):
    app = fakes.Chatterino()
    driver = install_violentmonkey(name, os.path.abspath(violentmonkey))
    try:
        print("version", driver.capabilities["browserVersion"])
        driver.set_window_rect(20, 20, 1600, 950)
        install_script(driver)
        screenshot(f"{name}-installed")

        print("directory")
        driver.get("https://www.twitch.tv/directory/all")
        cards = wait_for("live channels", lambda: driver.execute_script(
            "return [...document.querySelectorAll(arguments[0])]"
            ".map((link) => link.pathname)", LINKS))
        assert app.requests == [], "nothing is sent without a key"
        first, second = cards[0], cards[1]

        print("first channel, from the directory without a reload", first)
        driver.execute_script("document.querySelector(arguments[0]).click()",
                              LINKS)
        enter_key(driver, app)
        start = time.time()
        report(app, start, 12)
        look(driver)
        screenshot(f"{name}-first")

        print("second channel, loaded", second)
        start = time.time()
        driver.get("https://www.twitch.tv" + second)
        report(app, start, 15)
        title_after_load(driver, app, start)
        look(driver)
        screenshot(f"{name}-second")
        page = new_tab(app, start)
        shown = app.wait(lambda m: m["show"] and m["tab"] == page)
        assert shown["channel"] == second.strip("/").lower()
        assert shown["chat"]["width"] >= 100 and shown["player"] == "left"

        print("third channel, from the sidebar without a reload")
        start = time.time()
        third = driver.execute_script("""
            const link = [...document.querySelectorAll(arguments[0])]
                .find((one) => one.pathname !== location.pathname);
            link?.click();
            return link?.pathname""", SIDEBAR)
        print(" ", third)
        report(app, start, 12)
        look(driver)
        screenshot(f"{name}-third")

        print("the player's side")
        for width in (1600, 880, 520):
            for scroll in (0, 2000):
                side(driver, app, width, scroll)
                screenshot(f"{name}-side-{width}-{scroll}")
        side(driver, app, 1600, 0)

        print("chat collapsed, and expanded again")
        for _ in range(2):
            start = time.time()
            print("  button there:", driver.execute_script("""
                const button = document.querySelector(
                    '[data-a-target="right-column__toggle-collapse-btn"]');
                button?.click();
                return !!button"""))
            report(app, start, 3)
            look(driver)

        print("another tab, and back")
        own = driver.current_window_handle
        start = time.time()
        driver.switch_to.new_window("tab")
        time.sleep(2)
        driver.close()
        driver.switch_to.window(own)
        report(app, start, 4)

        print("directory again, loaded")
        start = time.time()
        driver.get("https://www.twitch.tv/directory")
        report(app, start, 6)
        title_after_load(driver, app, start)

        print("fourth channel, from the directory without a reload")
        driver.get("https://www.twitch.tv/directory/all")
        wait_for("live channels", lambda: driver.execute_script(
            "return document.querySelector(arguments[0])", LINKS))
        time.sleep(3)
        before = driver.title
        print("  title before:", before)
        start = time.time()
        fourth = driver.execute_script("""
            const link = document.querySelector(arguments[0]);
            link.click();
            return link.pathname""", LINKS)
        print(" ", fourth)
        report(app, start, 8)
        title_after_change(app, start, fourth, before)

        for _, status, headers in app.requests:
            origin = headers.get("Origin")
            assert status == 200, status
            # As in UserscriptServer.cpp
            assert origin is None or origin.startswith(
                ("moz-extension://", "chrome-extension://")), origin
        print(len(app.requests), "requests, all accepted; Origin:",
              {headers.get("Origin") for *_, headers in app.requests})
        assert not app.problems, app.problems
        assert third and app.wait(
            lambda m: m["show"] and m["channel"] == third.strip("/").lower())
    except BaseException:
        explain_failure(driver, name)
        print("problems:", app.problems, "last messages:", app.messages[-3:])
        raise
    finally:
        driver.quit()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main(*sys.argv[1:])
