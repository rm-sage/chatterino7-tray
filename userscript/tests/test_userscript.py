"""The userscript in a real browser, on a page like Twitch's.

Usage: BROWSER=firefox python -m pytest userscript/tests   (or BROWSER=edge)

Violentmonkey is replaced by stand-ins for its functions, and Chatterino by a
server that records the messages. live.py uses the real Violentmonkey.
"""

import http.server
import itertools
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import pytest

HERE = Path(__file__).parent
SCRIPT = HERE.parent / "chatterino-twitch.user.js"
sys.path.insert(0, str(HERE.parents[1] / "scripts"))

KEY = "not-a-real-key_not-a-real-key_not-a-real-ke"
OTHER_KEY = KEY[::-1]
# As an answer: Cancel, but only after more than a minute
LATE_CANCEL = {"cancelAfter": 70000}
SHOW_TWITCH = "Show Twitch's chat in this tab"
SHOW_CHATTERINO = "Show Chatterino in this tab"
ENTER_KEY = "Enter key"
NOTHING = {"x": 0, "y": 0, "width": 0, "height": 0}

# As in the design
RESERVED = """_deck activate annual-recap bits bits-checkout claim directory
    dj-program dj-signup downloads drops email-unsubscribe embed event friends
    gl inventory jobs messages moderator p partner payments popout prime privacy
    products redeem search settings store stream subs subscriptions turbo
    unsubscribe videos wallet""".split()


def refusal(message):
    """Why Chatterino refuses the message, with the rules of StreamState.cpp"""
    def number(value, low, high):
        return type(value) in (int, float) and low <= value <= high

    def size(value):
        return (number(value.get("width"), 0, 1e6)
                and number(value.get("height"), 0, 1e6))

    def point(x, y):
        return number(x, -1e6, 1e6) and number(y, -1e6, 1e6)

    def rect(value):
        return point(value.get("x"), value.get("y")) and size(value)

    channel, page = message.get("channel"), message.get("page") or {}
    window, browser = message.get("window") or {}, message.get("browser")
    has_position = "screenX" in page or "screenY" in page
    rules = {
        "tab": isinstance(message.get("tab"), str)
        and 1 <= len(message["tab"]) <= 64,
        "seq": type(message.get("seq")) is int and message["seq"] >= 0,
        "channel": "channel" in message and (channel is None or (
            isinstance(channel, str)
            and re.fullmatch("[A-Za-z0-9_]{1,25}", channel) is not None)),
        "flags": all(isinstance(message.get(name), bool)
                     for name in ("visible", "focused", "show")),
        "show without a channel": not (message.get("show") and not channel),
        "chat": rect(message.get("chat") or {}),
        "player": message.get("player") in ("left", "right", "above", "below"),
        "page": size(page) and number(page.get("dpr"), 0.1, 50),
        "position": point(page.get("screenX"), page.get("screenY"))
        if browser == "firefox" or has_position else True,
        "window": rect(window) and isinstance(window.get("title"), str),
        "browser": browser in ("firefox", "chromium"),
    }
    return ", ".join(name for name, kept in rules.items() if not kept)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # Browsers drop connections; everything else is worth seeing
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length", 0)))

    def reply(self, status, content, content_type="application/json", **headers):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(content)


class Chatterino:
    """Answers like UserscriptServer.cpp and records what arrives"""

    def __init__(self):
        self.key = KEY
        self.protocol = 1
        self.messages = []
        self.problems = []
        # (time, status, headers) of every request
        self.requests = []
        self.changed = threading.Condition()
        # Cleared: requests are accepted, but not answered
        self.answering = threading.Event()
        self.answering.set()
        self.open = self.most_open = 0
        self.port = 0
        self.start()

    def start(self):
        app = self

        class AppHandler(Handler):
            # Only for the stand-ins, which are a part of the page
            cors = {"Access_Control_Allow_Origin": "*",
                    "Access_Control_Allow_Headers": "*, X-Chatterino-Key, Content-Type",
                    "Access_Control_Max_Age": "600"}

            def do_OPTIONS(self):
                self.reply(204, b"", **self.cors)

            def do_POST(self):
                at, body = time.time(), self.body()
                with app.changed:
                    app.open += 1
                    app.most_open = max(app.most_open, app.open)
                    status, content = app.receive(self, body, at)
                    app.requests.append((at, status, dict(self.headers)))
                    app.changed.notify_all()
                app.answering.wait(30)
                with app.changed:
                    app.open -= 1
                self.reply(status, json.dumps(content).encode(), **self.cors)

        self.server = Server(("127.0.0.1", self.port), AppHandler)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.answering.set()
        self.server.shutdown()
        self.server.server_close()

    def receive(self, request, body, at):
        if request.path != "/v1/state":
            self.problems.append(f"path {request.path}")
            return 404, {}
        if request.headers.get_all("Host") != [f"127.0.0.1:{self.port}"]:
            self.problems.append("host")
            return 403, {}
        if request.headers.get_all("X-Chatterino-Key") != [self.key]:
            return 401, {}
        if len(body) > 8192 or "Transfer-Encoding" in request.headers:
            self.problems.append("body")
            return 413, {}
        message = json.loads(body)
        if message.get("protocol") != self.protocol:
            return 409, {"protocol": self.protocol}
        problem = refusal(message)
        if problem:
            self.problems.append(f"{problem}: {message}")
            return 400, {}
        self.messages.append({**message, "at": at})
        return 200, {"attached": message["show"], "protocol": self.protocol}

    @property
    def connection(self):
        """What "Copy key" copies"""
        return f"{self.port}:{self.key}"

    def since(self, start):
        with self.changed:
            return [m for m in self.messages if m["at"] >= start]

    def wait(self, fits, since=0, timeout=5):
        """The first message since that time that fits"""
        found = []

        def look():
            found[:] = [m for m in self.messages
                        if m["at"] >= since and fits(m)][:1]
            return found

        with self.changed:
            if not self.changed.wait_for(look, timeout):
                last = "\n".join(map(str, self.messages[-4:])) or "none"
                raise AssertionError(f"no such message. The last ones:\n{last}")
        return found[0]


STAND_INS = r"""
(() => {
  // Synchronous, so that nothing has to be stored in the page
  function ask(method, path, content) {
    const request = new XMLHttpRequest();
    request.open(method, `/__test/${path}`, false);
    request.send(JSON.stringify(content));
    return JSON.parse(request.responseText);
  }
  const {script, injectInto, hasTimer, values} = ask('GET', 'setup');
  if (!hasTimer) {
    window.setInterval = () => 0;
  }
  const testing = window.testing = {
    menu: {}, dialogs: [], errors: [], sentInPage: [], aborted: 0,
    // As if another tab had stored it
    setValue(name, value) { values[name] = value; },
    before: document.documentElement.outerHTML,
  };
  addEventListener('error', (e) => testing.errors.push(e.message));
  addEventListener('unhandledrejection', (e) => testing.errors.push(String(e.reason)));

  // What the page could see of the script
  for (const name of ['log', 'info', 'warn', 'error', 'debug', 'trace', 'dir']) {
    console[name] = (...parts) => testing.sentInPage.push(parts.map(String).join(' '));
  }
  window.postMessage = (message) => testing.sentInPage.push(JSON.stringify(message));
  const dispatch = EventTarget.prototype.dispatchEvent;
  EventTarget.prototype.dispatchEvent = function (event) {
    testing.sentInPage.push(`${event.type} ${JSON.stringify(event.detail)}`);
    return dispatch.call(this, event);
  };

  window.prompt = (text) => {
    testing.dialogs.push(['prompt', text]);
    const answer = ask('GET', 'answer');
    if (answer?.cancelAfter) {
      values.askedAt -= answer.cancelAfter;
      return null;
    }
    return answer;
  };
  window.alert = (text) => { testing.dialogs.push(['alert', text]); };

  const api = {
    GM_info: {injectInto, scriptHandler: 'Violentmonkey'},
    GM_getValue: (name, fallback) => (name in values ? values[name] : fallback),
    GM_setValue(name, value) {
      values[name] = value;
      ask('POST', 'values', {name, value});
    },
    // The same id replaces an entry, without an id the text is the id
    GM_registerMenuCommand(text, click, options) {
      testing.menu[options?.id ?? text] = {text, click};
    },
    GM_xmlhttpRequest(request) {
      const abort = new AbortController();
      fetch(request.url, {
        method: request.method, headers: request.headers, body: request.data,
        credentials: 'omit', signal: abort.signal, keepalive: true,
      }).then(async (response) => ({
        status: response.status, responseText: await response.text(),
      })).then((response) => request.onload?.(response), () => {
        if (abort.signal.aborted) {
          request.onabort?.({});
        } else {
          request.onerror?.({});
        }
      });
      return {abort() { testing.aborted += 1; abort.abort(); }};
    },
  };
  new Function(...Object.keys(api), script)(...Object.values(api));
})();
"""


class Twitch:
    """A tab with page.html, and what the stand-ins do in it"""

    def __init__(self, driver):
        self.driver = driver
        self.app = Chatterino()
        self.inject_into = "content"
        # False: setInterval does nothing
        self.has_timer = True
        # What GM_setValue stored
        self.values = {"connection": self.app.connection}
        # What is typed into the next prompts. None cancels.
        self.answers = []
        self.server = Server(("127.0.0.1", 0), self.handler())
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def handler(self):
        twitch = self

        class PageHandler(Handler):
            def do_GET(self):
                if self.path == "/__test/setup":
                    return self.reply(200, json.dumps({
                        "script": SCRIPT.read_text("utf-8")
                        if SCRIPT.exists() else "",
                        "injectInto": twitch.inject_into,
                        "hasTimer": twitch.has_timer,
                        "values": twitch.values,
                    }).encode())
                if self.path == "/__test/answer":
                    answer = twitch.answers.pop(0) if twitch.answers else None
                    return self.reply(200, json.dumps(answer).encode())
                if self.path == "/__test/stand-ins.js":
                    return self.reply(200, STAND_INS.encode(), "text/javascript")
                if self.path == "/__test/other-site":
                    return self.reply(200, b"<title>Other</title>", "text/html")
                if self.path == "/__test/frame":
                    return self.reply(
                        200, b"<iframe src='/forsen' width=1000 height=600>",
                        "text/html")
                page = (HERE / "page.html").read_text("utf-8")
                page += '<script src="/__test/stand-ins.js"></script>'
                self.reply(200, page.encode(), "text/html; charset=utf-8")

            def do_POST(self):
                value = json.loads(self.body())
                twitch.values[value["name"]] = value["value"]
                self.reply(200, b"null")

        return PageHandler

    def close(self):
        self.app.stop()
        self.server.shutdown()
        self.server.server_close()

    def url(self, path):
        return f"http://127.0.0.1:{self.server.server_port}{path}"

    def open(self, path, title=None):
        query = "?" + urlencode({"title": title}) if title is not None else ""
        start = time.time()
        self.driver.get(self.url(path + query))
        return start

    def run(self, script, *arguments):
        return self.driver.execute_script(script, *arguments)

    def change(self, script, *arguments):
        """Runs a script and returns when it started"""
        return self.run("const start = Date.now();" + script
                        + ";return start / 1000", *arguments)

    def navigate(self, path, title=None):
        return self.change(
            "navigate(arguments[0], arguments[1] ?? undefined)", path, title)

    def toggle(self, name):
        return self.change(
            "document.querySelector(`[data-toggles=${arguments[0]}]`).click()",
            name)

    def layout(self, classes):
        return self.change("layout.className = arguments[0]", classes)

    def menu(self):
        return sorted(self.run(
            "return Object.values(testing.menu).map((entry) => entry.text)"))

    def choose(self, text):
        return self.change(
            "Object.values(testing.menu)"
            ".find((entry) => entry.text === arguments[0]).click()", text)

    def dialogs(self):
        return [tuple(d) for d in self.run("return testing.dialogs")]

    def rect(self, selector):
        return self.run(
            "const {x, y, width, height} = document.querySelector(arguments[0])"
            ".getBoundingClientRect(); return {x, y, width, height}", selector)

    def set_value(self, name, value):
        """Another tab stores a value"""
        self.values[name] = value
        self.run("testing.setValue(arguments[0], arguments[1])", name, value)

    def shown(self, since=0, timeout=5):
        return self.app.wait(lambda m: m["show"], since, timeout)

    def not_shown(self, since=0, timeout=5):
        return self.app.wait(lambda m: not m["show"], since, timeout)

    def open_channel(self):
        """Opens a channel and waits until only the regular messages are left"""
        self.open("/forsen")
        self.shown()
        time.sleep(0.7)

    def pass_a_minute(self):
        """For the script, the last question is a minute older"""
        self.set_value("askedAt", self.values.get("askedAt", 0) - 61000)

    def look_at_another_tab(self, seconds=0):
        """Checks that leaving and coming back are reported at once. Returns
        the message about leaving, and when it started to come back."""
        self.run("""
            window.times = [];
            document.onvisibilitychange = () => times.push(Date.now() / 1000);
            """)
        own = self.driver.current_window_handle
        start = time.time()
        self.driver.switch_to.new_window("tab")
        hidden = self.app.wait(lambda m: not m["visible"], start)
        assert not hidden["show"]
        time.sleep(seconds)
        start = time.time()
        self.driver.close()
        self.driver.switch_to.window(own)
        visible = self.app.wait(lambda m: m["visible"], start)
        times = self.run("return times")
        assert hidden["at"] - times[0] < 0.3
        assert visible["at"] - times[1] < 0.3
        return hidden, start

    def assert_stays_shown(self, start, seconds=0.8):
        time.sleep(seconds)
        assert all(m["show"] for m in self.app.since(start))


def wait_until(condition, timeout=5):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.05)


def flat(message):
    """The message without what always changes"""
    return {k: v for k, v in message.items() if k not in ("seq", "at")}


@pytest.fixture(scope="session")
def browser():
    import browsers
    driver = getattr(browsers, os.environ["BROWSER"])()
    driver.set_window_rect(60, 40, 1100, 800)
    yield driver
    driver.quit()


@pytest.fixture
def twitch(browser):
    first = browser.current_window_handle
    browser.switch_to.new_window("tab")
    own = browser.current_window_handle
    page = Twitch(browser)
    yield page

    browser.switch_to.window(own)
    errors = page.run("return window.testing?.errors ?? []")
    browser.close()
    browser.switch_to.window(first)
    page.close()

    assert not errors
    assert not page.app.problems
    for earlier, message in itertools.combinations(page.app.messages, 2):
        if earlier["tab"] == message["tab"]:
            assert earlier["seq"] != message["seq"]
            # An abandoned request can still arrive just after the next one
            if message["at"] - earlier["at"] > 0.5:
                assert earlier["seq"] < message["seq"]
    for message in page.app.messages:
        if message["channel"] is None:
            assert not message["show"] and message["chat"] == NOTHING
        assert message["visible"] or not message["show"]
        assert ("screenX" in message["page"]) == (
            os.environ["BROWSER"] == "firefox")


def test_header():
    # These decide what Violentmonkey lets the script and the page do
    header = SCRIPT.read_text("utf-8").split("// ==/UserScript==")[0]
    entries = re.findall(r"^// @([\w-]+) *(.*)$", header, re.MULTILINE)
    link = ("https://raw.githubusercontent.com/rm-sage/chatterino7-tray/"
            "userscript-release/chatterino-twitch.user.js")
    for entry in [("match", "https://www.twitch.tv/*"), ("noframes", ""),
                  ("inject-into", "content"), ("sandbox", "DOM"),
                  ("connect", "127.0.0.1"), ("version", "1.0.0"),
                  ("downloadURL", link), ("updateURL", link)]:
        assert [e for e in entries if e[0] == entry[0]] == [entry]
    assert sorted(value for name, value in entries if name == "grant") == [
        "GM_getValue", "GM_registerMenuCommand", "GM_setValue",
        "GM_xmlhttpRequest"]
    assert "unsafeWindow" not in SCRIPT.read_text("utf-8")


def test_reports_the_channel(twitch):
    twitch.open("/ForSen")
    twitch.shown()
    window = twitch.run("""return {
        x: screenX, y: screenY, width: outerWidth, height: outerHeight,
        title: document.title}""")
    # In Edge, a new tab can say at first that it's at 0
    message = twitch.app.wait(lambda m: m["show"] and m["window"] == window)
    assert message["channel"] == "forsen"
    assert message["visible"]
    assert message["chat"] == twitch.rect("div.chat-shell")
    assert message["window"]["title"] == "ForSen - Twitch"

    is_firefox = os.environ["BROWSER"] == "firefox"
    assert message["browser"] == ("firefox" if is_firefox else "chromium")
    page = twitch.run("""return {
        width: innerWidth, height: innerHeight, dpr: devicePixelRatio}""")
    if is_firefox:
        page["screenX"], page["screenY"] = twitch.run(
            "return [mozInnerScreenX, mozInnerScreenY]")
    assert message["page"] == page


def test_repeats_every_two_seconds(twitch):
    twitch.open_channel()
    start = time.time()
    time.sleep(6.5)
    times = [m["at"] for m in twitch.app.since(start)]
    assert len(times) == 3
    assert all(1.9 < b - a < 2.6 for a, b in zip(times, times[1:]))


def test_reserved_and_deep_paths(twitch):
    for path in ("/", "/directory", "/search", "/forsen/videos", "/a-b"):
        start = twitch.open(path)
        # The old page can still say goodbye
        message = twitch.app.wait(lambda m: m["visible"], start)
        time.sleep(0.5)
        for message in [m for m in twitch.app.since(start) if m["visible"]]:
            assert message["channel"] is None, path
            assert not message["show"]
            assert message["chat"] == NOTHING

    start = time.time()
    for name in RESERVED:
        twitch.navigate("/" + name)
        time.sleep(0.25)
    assert [m["channel"] for m in twitch.app.since(start)
            if m["channel"]] == []
    # The same way does work for a channel
    assert twitch.shown(twitch.navigate("/wallets"))["channel"] == "wallets"


def test_waits_for_the_title(twitch):
    twitch.open("/forsen", title="Twitch")
    first = twitch.app.wait(lambda m: m["channel"] == "forsen")
    assert not first["show"]
    time.sleep(1)
    assert not any(m["show"] for m in twitch.app.messages)
    start = twitch.change("document.title = 'forsen - Twitch'")
    assert twitch.shown(start)["at"] - start < 0.3

    # The title never comes
    start = twitch.navigate("/xqc", title="Twitch")
    message = twitch.app.wait(lambda m: m["channel"] == "xqc", start)
    assert not message["show"]
    assert 4.7 < twitch.shown(message["at"], 8)["at"] - start < 5.8


def test_missing_parts(twitch):
    twitch.open_channel()
    # Over the outer parts
    twitch.run("document.getElementById('above').remove()")
    parts = ["div.chat-shell", "div.channel-root__right-column", "section"]
    rects = [twitch.rect(part) for part in parts]
    assert len({json.dumps(r) for r in rects}) == 3

    def lose(selector, change):
        return twitch.change("document.querySelector(arguments[0])" + change,
                             selector)

    # The elements stay where they are, but can't be found any more
    start = lose(parts[0], ".classList.remove('chat-shell')")
    twitch.run("document.querySelector('section').parentElement.style.cssText ="
               "'height: 100%; padding: 10px'")
    assert twitch.app.wait(lambda m: m["chat"] == rects[1], start)["show"]
    start = twitch.change("""
        const outer = document.querySelector(arguments[0]);
        outer.className = '';
        outer.style.cssText = 'position: absolute; right: 0; width: 340px;'
            + 'height: 100%; padding: 30px 0 0';
        """, parts[1])
    assert twitch.app.wait(lambda m: m["chat"] == rects[2], start)["show"]
    start = lose(parts[2], ".removeAttribute('data-test-selector')")
    assert twitch.not_shown(start)["channel"] is None


def test_channel_change_without_reload(twitch):
    twitch.open_channel()
    for name in ("xqc", "forsen"):
        start = twitch.navigate("/" + name)
        message = twitch.app.wait(lambda m: m["channel"] == name, start)
        assert message["at"] - start < 0.5
        twitch.app.wait(lambda m: m["channel"] == name and m["show"]
                        and m["chat"] == twitch.rect("div.chat-shell")
                        and m["window"]["title"] == f"{name} - Twitch", start)
    assert len({m["tab"] for m in twitch.app.messages}) == 1

    # The new chat is watched too
    start = twitch.change(
        "document.querySelector('div.chat-shell').style.height = '50%'")
    message = twitch.app.wait(
        lambda m: m["chat"] == twitch.rect("div.chat-shell"), start)
    assert message["at"] - start < 0.5


def test_events_are_noticed_without_the_timer(twitch):
    twitch.has_timer = False
    twitch.open("/forsen")
    twitch.shown()
    time.sleep(0.7)

    def assert_reported(start):
        rect = twitch.rect("div.chat-shell")
        twitch.app.wait(lambda m: m["chat"] == rect, start, 1)

    # The size (changed from outside), a scrolled page and an animation
    chat = "document.querySelector('div.chat-shell').style"
    assert_reported(twitch.change("layout.style.height = '120%'"))
    time.sleep(0.5)
    assert_reported(twitch.change("document.body.scrollTop = 40"))
    twitch.run(chat + ".transition = 'transform 0.3s'")
    time.sleep(0.5)
    start = twitch.change(chat + ".transform = 'translateX(-50px)'")
    time.sleep(0.6)
    assert_reported(start)

    # The title, and something new in the column
    start = twitch.change("document.title = 'Another title'")
    twitch.app.wait(
        lambda m: m["window"]["title"] == "Another title", start, 1)
    time.sleep(0.5)
    start = twitch.change("""
        const card = document.createElement('div');
        card.className = 'viewer-card';
        card.style.cssText = 'position: absolute; inset: 100px 0';
        document.querySelector('.channel-root__right-column').append(card)""")
    twitch.not_shown(start, 1)


def test_player_side(twitch):
    twitch.open_channel()
    assert twitch.app.messages[-1]["player"] == "left"
    for classes, side in [("swapped", "right"), ("portrait", "above"),
                          ("portrait swapped", "below"), ("", "left")]:
        start = twitch.layout(classes)
        message = twitch.app.wait(lambda m: m["player"] == side, start)
        assert message["show"], side
        assert message["at"] - start < 0.5

    # Next to each other or over the player, scrolling it away changes nothing
    for classes, side in [("swapped", "right"), ("", "left"),
                          ("narrow swapped", "right"), ("narrow", "left")]:
        twitch.layout(classes)
        for position in (0, 2000):
            twitch.run("document.querySelector('main').scrollTop = arguments[0]",
                       position)
            time.sleep(0.7)
            player, chat = map(twitch.rect,
                               (".persistent-player", "div.chat-shell"))
            assert (player["y"] + player["height"] < chat["y"]) == (position > 0)
            message = twitch.app.messages[-1]
            assert message["chat"] == chat
            assert message["player"] == side, (classes, position)
        twitch.run("document.querySelector('main').scrollTop = 0")

    # Without a player, the side with more room
    twitch.run("document.querySelector('.persistent-player').remove()")
    for classes, side in [("swapped", "right"), ("", "left")]:
        start = twitch.layout(classes)
        assert twitch.app.wait(lambda m: m["player"] == side, start)["show"]


def test_steps_aside_and_returns(twitch):
    twitch.open_channel()
    for name in ("dialog", "panel", "picker", "tab", "card"):
        start = twitch.toggle(name)
        assert twitch.not_shown(start)["at"] - start < 0.4, name
        time.sleep(0.5)
        closed = twitch.toggle(name)
        assert 0.25 < twitch.shown(closed)["at"] - closed < 1, name

    # Also in a busy chat, where the script looks more often
    for _ in range(5):
        twitch.not_shown(twitch.toggle("dialog"))
        time.sleep(0.5)
        closed = twitch.toggle("dialog")
        twitch.run("""
            window.traffic = setInterval(() => document
                .querySelector('.channel-root__right-column')
                .append(document.createElement('i')), 40)""")
        assert 0.25 < twitch.shown(closed)["at"] - closed < 1
        twitch.run("clearInterval(traffic)")

    # Opened again right away
    twitch.toggle("dialog")
    time.sleep(0.5)
    start = twitch.toggle("dialog")
    time.sleep(0.1)
    twitch.toggle("dialog")
    time.sleep(0.6)
    assert not any(m["show"] for m in twitch.app.since(start))
    twitch.shown(twitch.toggle("dialog"))

    # Neither is in the way
    for name in ("corner", "pin"):
        twitch.assert_stays_shown(twitch.toggle(name))


def test_tooltips_are_ignored(twitch):
    twitch.open_channel()
    twitch.assert_stays_shown(twitch.toggle("tooltips"))
    # They don't hide what is below them
    twitch.not_shown(twitch.toggle("dialog"))


def test_closed_menus_are_ignored(twitch):
    twitch.open_channel()
    start = twitch.change("""
        for (const id of ['panel', 'picker', 'tab', 'card']) {
          const menu = document.getElementById(id);
          menu.style.visibility = 'hidden';
          menu.hidden = false;
        }""")
    twitch.assert_stays_shown(start)


def test_fullscreen_and_collapsed(twitch):
    twitch.open_channel()
    for name in ("fullscreen-player", "fullscreen-page"):
        start = time.time()
        # A real click, because fullscreen needs one
        twitch.driver.find_element("id", name).click()
        assert twitch.not_shown(start)["at"] - start < 1.5, name
        time.sleep(1)
        assert twitch.run("return !!document.fullscreenElement")
        assert not twitch.app.messages[-1]["show"], name
        twitch.shown(twitch.change("document.exitFullscreen()"))
        time.sleep(1)

    # Moved out of the window, or still there but not to be seen
    for classes, collapsed in [("", "collapsed"), ("swapped", "collapsed"),
                               ("", "hidden-column")]:
        twitch.layout(classes)
        time.sleep(0.5)
        assert twitch.not_shown(twitch.layout(f"{classes} {collapsed}"))
        time.sleep(0.5)
        assert not twitch.app.messages[-1]["show"]
        assert twitch.shown(twitch.layout(classes))


def test_repeats_after_a_move(twitch):
    twitch.open_channel()
    old = twitch.driver.get_window_rect()
    position = twitch.app.messages[-1]["window"]["x"]
    start = time.time()
    # As while dragging it
    for i in range(4):
        time.sleep(max(0, start + 0.3 * i - time.time()))
        last = time.time()
        twitch.driver.set_window_position(old["x"] + 20 * (i + 1), old["y"] + 30)
    time.sleep(1.6)
    messages = twitch.app.since(start)
    twitch.driver.set_window_position(old["x"], old["y"])

    assert messages[-1]["window"]["x"] == position + 80
    same = [m for m in messages if flat(m) == flat(messages[-1])]
    assert same[0]["at"] - last < 0.6
    assert len(same) == 2
    assert 0.5 < same[1]["at"] - same[0]["at"] < 0.9
    # Only repeated after it stood still
    assert all(b["at"] - a["at"] > 0.5 for a, b in zip(messages, messages[1:])
               if flat(a) == flat(b))


def test_hidden_tab_is_reported_at_once(twitch):
    twitch.open_channel()
    hidden, start = twitch.look_at_another_tab(3)
    # Nothing more from the hidden tab
    assert [m for m in twitch.app.since(hidden["at"] + 0.001)
            if m["at"] < start] == []
    twitch.shown(start)

    # It doesn't wait for the answer to another message
    twitch.app.answering.clear()
    twitch.app.wait(lambda m: m["channel"] == "xqc", twitch.navigate("/xqc"))
    twitch.look_at_another_tab()


def test_hidden_tab_needs_no_timer(twitch):
    # Browsers slow the timers of hidden tabs down
    twitch.has_timer = False
    twitch.open("/forsen")
    twitch.shown()
    _, start = twitch.look_at_another_tab()
    twitch.shown(start)

    # Other events can give it away as well in Edge, so here is this one alone
    time.sleep(0.7)
    hide = """
        Object.defineProperty(document, 'visibilityState',
                              {value: arguments[0], configurable: true});
        document.dispatchEvent(new Event('visibilitychange'))"""
    start = twitch.change(hide, "hidden")
    twitch.app.wait(lambda m: not m["visible"], start, 1)
    twitch.shown(twitch.change(hide, "visible"))


def test_going_back(twitch):
    twitch.open_channel()
    twitch.navigate("/xqc")
    twitch.app.wait(lambda m: m["channel"] == "xqc" and m["show"])
    start = twitch.change("history.back()")
    message = twitch.app.wait(lambda m: m["channel"] == "forsen", start)
    assert message["at"] - start < 0.5

    start = time.time()
    twitch.driver.get(twitch.url("/__test/other-site"))
    message = twitch.app.wait(lambda m: not m["visible"], start)
    assert not message["show"]
    time.sleep(0.5)
    start = time.time()
    twitch.driver.back()
    assert twitch.shown(start)["channel"] == "forsen"


def test_leaving_is_enough(twitch):
    # Even if the tab doesn't get hidden first
    twitch.has_timer = False
    twitch.open("/forsen")
    twitch.shown()
    time.sleep(0.7)
    leave = "dispatchEvent(new PageTransitionEvent(arguments[0]))"
    start = twitch.change(leave, "pagehide")
    twitch.app.wait(lambda m: not m["visible"], start, 1)
    twitch.shown(twitch.change(leave, "pageshow"), 1)


def test_one_request_at_a_time_and_the_newest_wins(twitch):
    twitch.open_channel()
    twitch.app.most_open = 0
    twitch.app.answering.clear()
    start = twitch.navigate("/a1")
    twitch.app.wait(lambda m: m["channel"] == "a1", start)
    twitch.navigate("/b2")
    time.sleep(0.4)
    twitch.navigate("/c3")
    time.sleep(0.4)
    assert {m["channel"] for m in twitch.app.since(start)} == {"a1"}

    released = time.time()
    twitch.app.answering.set()
    message = twitch.app.wait(lambda m: m["channel"] != "a1", start)
    assert message["channel"] == "c3"
    assert message["at"] - released < 0.3
    assert twitch.app.most_open == 1


def test_server_that_never_answers(twitch):
    twitch.open_channel()
    twitch.app.answering.clear()
    start = twitch.navigate("/a1")
    first = twitch.app.wait(lambda m: m["channel"] == "a1", start)
    second = twitch.app.wait(lambda m: True, first["at"] + 0.001)
    assert 2.9 < second["at"] - first["at"] < 3.7
    assert twitch.run("return testing.aborted") == 1

    twitch.app.answering.set()
    start = twitch.navigate("/b2")
    message = twitch.app.wait(lambda m: m["channel"] == "b2", start)
    assert message["at"] - start < 0.5


def test_server_starts_later(twitch):
    twitch.app.stop()
    twitch.open("/forsen")
    time.sleep(4)
    start = time.time()
    twitch.app.start()
    assert twitch.shown(start)["channel"] == "forsen"
    assert twitch.dialogs() == []


def test_not_in_frames_or_page_context(twitch):
    twitch.values.clear()
    twitch.answers = [twitch.app.connection] * 5
    twitch.open("/__test/frame")
    time.sleep(1.5)
    twitch.driver.switch_to.frame(0)
    assert twitch.run("return document.title") == "forsen - Twitch"
    assert twitch.dialogs() == []
    assert twitch.menu() == []
    twitch.driver.switch_to.default_content()

    twitch.inject_into = "page"
    for values in ({}, {"connection": twitch.app.connection}):
        twitch.values = dict(values)
        twitch.open("/forsen")
        time.sleep(1.5)
        # It says why, but only once
        (kind, text), = twitch.dialogs()
        assert kind == "alert"
        # On Twitch, "auto" is the page's context as well
        assert '"content"' in text and "auto" not in text
        twitch.open("/forsen")
        assert twitch.dialogs() == []
    assert twitch.app.requests == []


def test_key_with_spaces_and_quotes(twitch):
    twitch.values.clear()
    twitch.answers = [f' "{twitch.app.port}: {KEY[:20]}\r\n{KEY[20:]}"\n']
    twitch.open("/directory")
    time.sleep(1)
    assert twitch.dialogs() == []
    start = twitch.navigate("/forsen")
    assert twitch.shown(start)["channel"] == "forsen"
    assert [kind for kind, _ in twitch.dialogs()] == ["prompt"]


def test_cancelled_and_broken_keys(twitch):
    twitch.values.clear()
    twitch.open("/forsen")
    time.sleep(2.5)
    assert [kind for kind, _ in twitch.dialogs()] == ["prompt"]
    # Only the first channel asks, also much later
    twitch.pass_a_minute()
    twitch.navigate("/xqc")
    time.sleep(0.5)
    assert len(twitch.dialogs()) == 1
    twitch.open("/forsen")
    time.sleep(1)
    assert twitch.dialogs() == []
    assert twitch.app.requests == []

    # Until it's a key
    twitch.answers = ["", "38917", KEY, twitch.app.connection]
    twitch.shown(twitch.choose(ENTER_KEY))
    assert [kind for kind, _ in twitch.dialogs()] == ["prompt"] * 4


def test_question_that_was_not_answered(twitch):
    twitch.values.clear()
    # Reloaded while it asks
    twitch.open("/forsen")
    assert len(twitch.dialogs()) == 1
    twitch.open("/forsen")
    time.sleep(2.5)
    assert twitch.dialogs() == [], "not again at once"

    twitch.pass_a_minute()
    wait_until(lambda: len(twitch.dialogs()) == 1)
    # Edge closes it when another tab is chosen
    own = twitch.driver.current_window_handle
    twitch.driver.switch_to.new_window("tab")
    time.sleep(3)
    twitch.driver.close()
    twitch.driver.switch_to.window(own)
    twitch.pass_a_minute()
    wait_until(lambda: len(twitch.dialogs()) == 2)

    # The page is left, and shown again from the browser's history
    twitch.run("""
        for (const event of ['pagehide', 'pageshow']) {
          dispatchEvent(new PageTransitionEvent(event));
        }""")
    time.sleep(2.5)
    twitch.pass_a_minute()
    wait_until(lambda: len(twitch.dialogs()) == 3)


def test_cancel_after_a_long_time(twitch):
    twitch.values.clear()
    twitch.answers = [LATE_CANCEL]
    twitch.open("/forsen")
    time.sleep(2.5)
    assert len(twitch.dialogs()) == 1


def test_question_after_the_clock_was_set_back(twitch):
    twitch.values = {"askedAt": (time.time() + 3 * 3600) * 1000}
    twitch.open("/forsen")
    time.sleep(1)
    assert len(twitch.dialogs()) == 1


def test_key_from_another_tab(twitch):
    twitch.app.key = OTHER_KEY
    twitch.open("/forsen")
    wait_until(twitch.dialogs)
    time.sleep(2.5)
    assert len(twitch.app.requests) == 1
    start = time.time()
    twitch.set_value("connection", twitch.app.connection)
    twitch.shown(start)
    assert len(twitch.dialogs()) == 1

    # It's replaced again while a message with the old one is on its way
    twitch.app.answering.clear()
    twitch.app.key = KEY[1:] + "y"
    start = twitch.navigate("/xqc")
    wait_until(lambda: twitch.app.requests[-1][1] == 401)
    twitch.set_value("connection", twitch.app.connection)
    twitch.app.answering.set()
    assert twitch.shown(start)["channel"] == "xqc"
    time.sleep(0.5)
    assert len(twitch.dialogs()) == 1


def test_outdated_page_only_stops_itself(twitch):
    twitch.open_channel()
    # This page isn't told, like one that is kept for going back
    twitch.app.key = OTHER_KEY
    twitch.values["connection"] = twitch.app.connection
    wait_until(twitch.dialogs)
    (kind, text), = twitch.dialogs()
    assert kind == "alert" and "reload this page" in text

    start = twitch.open("/xqc")
    assert twitch.shown(start)["channel"] == "xqc"
    assert twitch.dialogs() == []


def test_wrong_key_asks_once(twitch):
    twitch.app.key = OTHER_KEY
    twitch.open("/forsen")
    time.sleep(3)
    (kind, text), = twitch.dialogs()
    assert kind == "alert" and "key" in text
    twitch.open("/forsen")
    time.sleep(2.5)
    assert twitch.dialogs() == []
    assert [status for _, status, _ in twitch.app.requests] == [401]

    # The same one again, then the right one
    twitch.answers = [f"{twitch.app.port}:{KEY}"]
    twitch.choose(ENTER_KEY)
    time.sleep(1)
    assert [kind for kind, _ in twitch.dialogs()] == ["prompt", "alert"]
    twitch.answers = [twitch.app.connection]
    twitch.shown(twitch.choose(ENTER_KEY))


def test_other_protocol_names_the_older_side(twitch):
    for protocol, older in ((2, "userscript"), (0, "Chatterino")):
        twitch.app.protocol = protocol
        twitch.open("/forsen")
        time.sleep(3)
        (kind, text), = twitch.dialogs()
        assert kind == "alert"
        assert re.search(rf"\b{older} is (too old|older)", text), text
        twitch.open("/forsen")
        time.sleep(0.7)
        assert twitch.dialogs() == []

    # After the update, it goes on by itself
    twitch.app.protocol = 1
    twitch.shown(time.time())


def test_menu_switches_to_twitch_chat(twitch):
    twitch.open_channel()
    assert twitch.menu() == sorted([SHOW_TWITCH, ENTER_KEY])
    start = twitch.choose(SHOW_TWITCH)
    assert twitch.not_shown(start)["at"] - start < 0.3
    assert twitch.menu() == sorted([SHOW_CHATTERINO, ENTER_KEY])
    # In the whole tab
    twitch.navigate("/xqc")
    time.sleep(0.7)
    assert not any(m["show"] for m in twitch.app.since(start))

    start = twitch.choose(SHOW_CHATTERINO)
    assert twitch.shown(start)["at"] - start < 0.3
    assert twitch.menu() == sorted([SHOW_TWITCH, ENTER_KEY])


def test_nothing_of_the_page_is_changed(twitch):
    twitch.open_channel()
    # These leave no trace of their own when they're closed
    for name in ("panel", "picker"):
        twitch.not_shown(twitch.toggle(name))
        twitch.shown(twitch.toggle(name))
    assert twitch.run(
        "return document.documentElement.outerHTML === testing.before")


def test_key_never_reaches_the_page(twitch):
    def seen_by_the_page():
        return twitch.run("""
            const texts = [
              document.documentElement.outerHTML, document.cookie,
              JSON.stringify({...localStorage}), JSON.stringify({...sessionStorage}),
              JSON.stringify(history.state), location.href,
              ...testing.sentInPage, ...testing.errors,
              ...testing.dialogs.map(([, text]) => text),
              ...performance.getEntries().map((entry) => entry.name),
            ];
            for (const name of Object.getOwnPropertyNames(window)) {
              if (!['localStorage', 'sessionStorage'].includes(name)) {
                const value = window[name];
                if (typeof value === 'string') texts.push(value);
              }
            }
            return texts.join('\\n')""")

    def assert_unseen():
        text = seen_by_the_page()
        assert "Messages" in text
        for key in (KEY, OTHER_KEY):
            assert key not in text

    # Entered and used
    twitch.values.clear()
    twitch.answers = [twitch.app.connection]
    twitch.open("/forsen")
    twitch.shown()
    assert_unseen()
    # Refused
    twitch.app.key = OTHER_KEY
    time.sleep(3)
    assert len(twitch.dialogs()) == 2
    assert_unseen()
    # Not a key, then the right one, then nobody answers
    twitch.answers = [f"key {KEY}", twitch.app.connection]
    twitch.shown(twitch.choose(ENTER_KEY))
    twitch.app.stop()
    time.sleep(3)
    assert_unseen()
    twitch.app.start()
