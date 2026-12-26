"""Stand-ins for the tests: a page like Twitch's, Violentmonkey's functions, and
Chatterino's server. Needs Selenium only for the driver that it's given."""

import http.server
import json
import re
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

HERE = Path(__file__).parent
SCRIPT = HERE.parent / "chatterino-twitch.user.js"
KEY = "not-a-real-key_not-a-real-key_not-a-real-ke"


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
                status, content = app.answer(status, content, body)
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

    def answer(self, status, content, body):
        """Replaced where the real Chatterino answers"""
        return status, content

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

    def __init__(self, driver, app=None):
        self.driver = driver
        self.app = app or Chatterino()
        # False: only page.html
        self.has_script = True
        self.inject_into = "content"
        # False: setInterval does nothing
        self.has_timer = True
        # What GM_setValue stored
        self.values = {"connection": self.app.connection}
        # What is typed into the next prompts. None cancels.
        self.answers = []
        # When each prompt opened
        self.asked = []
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
                    twitch.asked.append(time.time())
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
                if twitch.has_script:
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
