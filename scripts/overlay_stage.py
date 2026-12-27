"""What test_overlay.py needs to run: Chatterino, a browser with a page like
Twitch's, and a stand-in for Twitch's chat."""

import contextlib
import http.client
import json
import os
import socketserver
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import browsers
import desktop
from test_tray import App, wait_for

sys.path.insert(0, str(Path(__file__).parents[1] / "userscript" / "tests"))
import stand_ins  # noqa: E402

PORT = 38917
KEY = stand_ins.KEY
ON = {"misc": {"userscript": {
    "enabled": True, "port": PORT, "key": KEY}}}
# The names in the stand-in's messages
NAME_COLOR = (0, 255, 0)
# With "stays", nobody can change its place in the order after a click on it.
# With "belongs-to", it's like a window that another program opened itself.
OTHER_WINDOW = """
import ctypes, sys, tkinter
from ctypes import wintypes
user32 = ctypes.WinDLL('user32')
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
window = tkinter.Tk()
window.title('Another window')
window.configure(background='#fc0')
window.geometry(sys.argv[1])

class WindowPos(ctypes.Structure):
    _fields_ = [('hwnd', wintypes.HWND), ('after', wintypes.HWND),
                ('x', ctypes.c_int), ('y', ctypes.c_int),
                ('width', ctypes.c_int), ('height', ctypes.c_int),
                ('flags', wintypes.UINT)]

Procedure = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                               wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int,
                                     ctypes.c_void_p]
user32.CallWindowProcW.restype = ctypes.c_ssize_t
user32.CallWindowProcW.argtypes = [ctypes.c_ssize_t, wintypes.HWND,
                                   wintypes.UINT, wintypes.WPARAM,
                                   wintypes.LPARAM]

@Procedure
def procedure(hwnd, message, first, second):
    if message == 0x46:  # WM_WINDOWPOSCHANGING
        WindowPos.from_address(second).flags |= 4  # SWP_NOZORDER
    return user32.CallWindowProcW(original, hwnd, message, first, second)

def stay():
    global original
    original = user32.SetWindowLongPtrW(
        int(window.wm_frame(), 16), -4,  # GWLP_WNDPROC
        ctypes.cast(procedure, ctypes.c_void_p))
    window.title('Another window that stays')

original = 0
if 'stays' in sys.argv:
    window.bind('<ButtonRelease-1>', lambda _: window.after(200, stay))
if 'belongs-to' in sys.argv:
    window.update()
    user32.SetWindowLongPtrW(
        int(window.wm_frame(), 16), -8, int(sys.argv[-1]))  # GWLP_HWNDPARENT
window.mainloop()
"""


class Irc(socketserver.StreamRequestHandler):
    """As much of Twitch's chat as Chatterino needs"""

    def send(self, line):
        self.wfile.write(f"{line}\r\n".encode())

    def handle(self):
        try:
            for line in self.rfile:
                command, _, rest = line.decode().strip().partition(" ")
                self.answer(command.upper(), rest)
        except ConnectionError:
            pass  # Chatterino was closed

    def answer(self, command, rest):
        server = ":tmi.twitch.tv"
        if command == "CAP" and rest.startswith("LS"):
            self.send(f"{server} CAP * LS :twitch.tv/tags twitch.tv/commands "
                      "twitch.tv/membership")
        elif command == "CAP" and rest.startswith("REQ"):
            self.send(f"{server} CAP * ACK {rest[4:]}")
        elif command == "NICK":
            self.send(f"{server} 001 {rest} :Welcome, GLHF!")
            self.send(f"{server} 376 {rest} :>")
        elif command == "PING":
            self.send(f"{server} PONG tmi.twitch.tv {rest}")
        elif command == "JOIN":
            for channel in rest.split(","):
                self.send(f":justinfan!justinfan@justinfan.tmi.twitch.tv JOIN "
                          f"{channel}")
                self.send(f"@emote-only=0;followers-only=-1;r9k=0;slow=0;"
                          f"subs-only=0 {server} ROOMSTATE {channel}")
                for i in range(1, 9):
                    self.send(
                        f"@color=#00FF00;display-name=viewer{i};id={uuid.uuid4()};"
                        f"tmi-sent-ts={int(time.time() * 1000)};user-id={i} "
                        f":viewer{i}!viewer{i}@viewer{i}.tmi.twitch.tv PRIVMSG "
                        f"{channel} :This is message {i} in {channel}")


def start_irc():
    """Every Chatterino that is started later uses it"""
    irc = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Irc)
    irc.daemon_threads = True
    threading.Thread(target=irc.serve_forever, daemon=True).start()
    os.environ.update({
        "CHATTERINO2_TWITCH_SERVER_HOST": "127.0.0.1",
        "CHATTERINO2_TWITCH_SERVER_PORT": str(irc.server_address[1]),
        "CHATTERINO2_TWITCH_SERVER_SECURE": "false",
        # Nobody listens there
        "CHATTERINO2_RECENT_MESSAGES_URL": "http://127.0.0.1:9/%1",
    })


# How long Chatterino's answers took since the case began
answer_times = []


def post(body):
    """Sends a message to Chatterino, returns the status and the answer"""
    start = time.monotonic()
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
    try:
        connection.request("POST", "/v1/state", body, {
            "Content-Type": "application/json",
            "X-Chatterino-Key": KEY})
        response = connection.getresponse()
        answer = json.loads(response.read() or b"{}")
        answer_times.append(time.monotonic() - start)
        return response.status, answer
    finally:
        connection.close()


class Relay(stand_ins.Chatterino):
    """Passes the userscript's messages on to Chatterino, which refuses those of
    a page. The stand-ins for Violentmonkey are a part of the page."""

    # Firefox doesn't always send a page's last message, but the stand-ins do
    drops_goodbyes = False

    def answer(self, status, content, body):
        if self.drops_goodbyes and not json.loads(body)["visible"]:
            return status, content
        return post(body) if status == 200 else (status, content)


STATE = """
const {x, y, width, height} =
    document.querySelector('div.chat-shell').getBoundingClientRect();
const page = {width: innerWidth, height: innerHeight, dpr: devicePixelRatio};
const isFirefox = typeof mozInnerScreenX === 'number';
if (isFirefox) {
  Object.assign(page, {screenX: mozInnerScreenX, screenY: mozInnerScreenY});
}
return {
  channel: location.pathname.slice(1),
  chat: {x, y, width, height},
  page,
  window: {x: screenX, y: screenY, width: outerWidth, height: outerHeight,
           title: document.title},
  browser: isFirefox ? 'firefox' : 'chromium',
};"""


class Page(stand_ins.Twitch):
    """A tab. Without the userscript, the test sends the messages itself."""

    def __init__(self, driver, has_script):
        super().__init__(driver, Relay())
        self.has_script = has_script
        self.message = {"protocol": 1, "tab": uuid.uuid4().hex, "seq": 0,
                        "visible": True, "focused": False, "show": True,
                        "player": "left"}
        self.lock = threading.Lock()

    def load(self, channel):
        self.open("/" + channel)
        self.handle = self.driver.current_window_handle
        title = self.driver.title
        self.hwnd = wait_for("the browser's window", lambda: next(
            (hwnd for hwnd in desktop.visible_windows()
             if desktop.class_name(hwnd) in ("MozillaWindowClass",
                                             "Chrome_WidgetWin_1")
             and desktop.title(hwnd).startswith(title)), None))
        if desktop.user32.GetForegroundWindow() != self.hwnd:
            # Windows doesn't always allow a new window to come to the front
            left, top, _, _ = desktop.rect(self.hwnd)
            desktop.click(left + 60, top + 300)

    def read(self, **changes):
        """What the page would report now"""
        state = self.run(STATE)
        with self.lock:
            self.message.update(state, **changes)

    def repeat(self):
        with self.lock:
            self.message["seq"] += 1
            body = json.dumps(self.message)
        status, answer = post(body)
        assert status == 200, status
        return answer["attached"]

    def send(self, **changes):
        self.read(**changes)
        return self.repeat()

    @contextlib.contextmanager
    def repeating(self):
        """Or Chatterino would hide the chat after 6 seconds"""
        is_done = threading.Event()

        def run():
            # Until Chatterino has quit
            with contextlib.suppress(OSError):
                while not is_done.wait(2):
                    self.repeat()

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        try:
            yield
        finally:
            is_done.set()
            thread.join()

    def select(self):
        """Brings the tab to the front"""
        self.driver.switch_to.window(self.handle)
        if self.driver.name != "firefox":
            self.driver.execute_cdp_cmd("Page.bringToFront", {})


class Stage:
    """Chatterino and a browser"""

    def __init__(self, browser, directory, name, scale):
        self.browser = browser
        self.directory = directory
        self.name = name
        self.scale = scale
        self.app = None
        self.driver = None
        self.pages = []

    def start_app(self, settings=ON, close_behavior=None):
        self.app = App(self.directory, close_behavior, settings)
        # Out of the way
        desktop.move(self.app.main, 1290, 560)
        desktop.move(self.app.popup, 1480, 40)

    def start_browser(self, zoom=None, prefs={}):
        self.close_browser()
        self.driver = getattr(browsers, self.browser)(prefs, zoom)
        height = 800 if self.scale == 1 else 600
        self.driver.set_window_rect(60, 40, 1100, height)

    def close_browser(self):
        pages, self.pages = self.pages, []
        driver, self.driver = self.driver, None
        if driver:
            driver.quit()
        for page in pages:
            page.close()

    def close(self):
        try:
            self.close_browser()
        finally:
            if self.app and self.app.running():
                self.app.process.kill()
                self.app.process.wait()

    def open(self, channel, has_script=False):
        page = Page(self.driver, has_script)
        self.pages.append(page)
        page.load(channel)
        return page

    def overlays(self):
        """The visible overlays, as a list of (hwnd, channel)"""
        prefix = "Chatterino - "
        return [(hwnd, desktop.title(hwnd)[len(prefix):])
                for hwnd in desktop.visible_windows()
                if desktop.process(hwnd) == self.app.process.pid
                and desktop.title(hwnd).startswith(prefix)]

    def channels(self):
        return [channel for _, channel in self.overlays()]

    def overlay(self, channel):
        return next((hwnd for hwnd, shown in self.overlays()
                     if shown == channel), None)

    def wait_shown(self, channel, timeout=5):
        return wait_for(f"the chat of {channel} is shown",
                        lambda: self.overlay(channel), timeout)

    def wait_hidden(self, timeout=5):
        wait_for("no chat is shown", lambda: not self.overlays(), timeout)

    def shot(self, label):
        desktop.screenshot(f"{self.name}-{label}".replace(" ", "-"))

    def assert_covers(self, page, label, **changes):
        """Shows the chat, and compares its place with the pixels that the
        page's chat has without it"""
        channel = page.run("return location.pathname.slice(1)")
        if page.has_script:
            before = self.wait_shown(channel)
            place = desktop.rect(before)
            page.choose("Show Twitch's chat in this tab")
        else:
            page.send(**{**changes, "show": False})
        wait_for("the chat is hidden", lambda: not self.overlay(channel), 5)
        time.sleep(0.3)
        chat = browsers.marker_rect(area=desktop.frame(page.hwnd))
        assert chat, "the page's chat isn't on the screen"
        if page.has_script:
            assert near(place, chat), f"it was at {place}, not at {chat}"
            page.choose("Show Chatterino in this tab")
        else:
            page.send(**{**changes, "show": True})
        hwnd = self.wait_shown(channel)
        time.sleep(0.3)
        actual = desktop.rect(hwnd)
        print(f"  {label}: page {chat}, Chatterino {actual}", flush=True)
        self.shot(label)
        assert near(actual, chat), f"{actual} isn't {chat}"
        assert desktop.user32.GetDpiForWindow(hwnd) == 96 * self.scale
        top = desktop.window_at(*desktop.center(chat))
        assert top == hwnd, f"under {desktop.title(top)!r}"
        return hwnd

    def begin(self, channel="alpha", has_script=False, **app):
        """Starts everything, and waits for the chat"""
        self.start_app(**app)
        self.start_browser()
        page = self.open(channel, has_script)
        if not has_script:
            page.send()
        return page, self.wait_shown(channel)

    def window(self, text):
        """A visible window of Chatterino with this in its title"""
        return next((hwnd for hwnd in desktop.visible_windows()
                     if desktop.process(hwnd) == self.app.process.pid
                     and text in desktop.title(hwnd)), None)

    def click_input(self, overlay):
        left, _, _, bottom = desktop.rect(overlay)
        desktop.click(left + 60, bottom - 15)
        wait_for("the chat has the focus", lambda:
                 desktop.user32.GetForegroundWindow() == overlay, 3)

    def open_menu(self, overlay):
        """The emote menu"""
        self.click_input(overlay)
        desktop.press("ctrl", "e")
        return wait_for("the emote menu opens",
                        lambda: self.window("Emotes in"), 5)

    def open_user_card(self, overlay):
        """With a click on a name"""
        name = desktop.find_color(NAME_COLOR, desktop.rect(overlay))
        assert name, "no name in the chat"
        desktop.click(*name)
        card = wait_for("a user card opens", lambda: self.window("sercard"), 5)
        time.sleep(1)
        return card

    def input_text(self, overlay):
        """What's in the text box, read as a user would copy it"""
        self.click_input(overlay)
        desktop.set_clipboard("nothing")
        desktop.press("ctrl", "a")
        desktop.press("ctrl", "c")
        return desktop.clipboard()

    def has_foreground(self):
        hwnd = desktop.user32.GetForegroundWindow()
        return bool(hwnd) and desktop.process(hwnd) == self.app.process.pid

    def quit(self):
        self.app.close(self.app.main)
        self.app.assert_exits()

    def assert_no_crash(self):
        dumps = list(self.directory.rglob("*.dmp"))
        assert not dumps, dumps


def near(a, b, limit=2):
    return all(abs(x - y) <= limit for x, y in zip(a, b))


@contextlib.contextmanager
def other_window(area, *arguments):
    """Another program's window at (left, top, right, bottom), in front"""
    left, top, right, bottom = area
    process = subprocess.Popen([
        sys.executable, "-c", OTHER_WINDOW,
        f"{right - left}x{bottom - top}+{left}+{top}", *arguments])
    try:
        hwnd = wait_for("the other window opens", lambda: next(
            (hwnd for hwnd in desktop.visible_windows()
             if desktop.title(hwnd) == "Another window"), None))
        time.sleep(0.5)
        desktop.raise_window(hwnd)
        desktop.click(*desktop.center(desktop.rect(hwnd)))
        yield hwnd
    finally:
        process.kill()
        process.wait()
