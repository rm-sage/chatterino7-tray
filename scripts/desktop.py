"""Windows, mouse, keyboard and pictures of the screen, for the tests.

Everything is in physical pixels, a rectangle is (left, top, right, bottom).
"""

import ctypes
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path

import mss
import mss.tools

user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
# Otherwise, Windows scales the positions
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CAPTION, WS_THICKFRAME = 0xC00000, 0x40000
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x80, 0x40000
SW_MINIMIZE, SW_RESTORE = 6, 9
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 1, 2, 4, 0x10
# For windows of other programs, which can take their time
SWP_ASYNCWINDOWPOS = 0x4000
GA_ROOT, GA_ROOTOWNER = 2, 3
VK = {"ctrl": 0x11, "shift": 0x10, "win": 0x5B, "escape": 0x1B,
      "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "f11": 0x7A}

EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
for name, result, arguments in [
        ("EnumWindows", wintypes.BOOL, [EnumProc, wintypes.LPARAM]),
        ("EnumChildWindows", wintypes.BOOL,
         [wintypes.HWND, EnumProc, wintypes.LPARAM]),
        ("GetWindowRect", wintypes.BOOL,
         [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]),
        ("IsWindowVisible", wintypes.BOOL, [wintypes.HWND]),
        ("GetWindow", wintypes.HWND, [wintypes.HWND, wintypes.UINT]),
        ("GetAncestor", wintypes.HWND, [wintypes.HWND, wintypes.UINT]),
        ("GetForegroundWindow", wintypes.HWND, []),
        ("WindowFromPoint", wintypes.HWND, [wintypes.POINT]),
        ("GetWindowLongPtrW", ctypes.c_ssize_t, [wintypes.HWND, ctypes.c_int]),
        ("GetDpiForWindow", wintypes.UINT, [wintypes.HWND]),
        ("ShowWindow", wintypes.BOOL, [wintypes.HWND, ctypes.c_int]),
        ("SetWindowPos", wintypes.BOOL,
         [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
          ctypes.c_int, ctypes.c_int, wintypes.UINT]),
        ("GetWindowTextW", ctypes.c_int,
         [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
        ("GetClassNameW", ctypes.c_int,
         [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
        ("GetWindowThreadProcessId", wintypes.DWORD,
         [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)])]:
    getattr(user32, name).restype = result
    getattr(user32, name).argtypes = arguments


def rect(hwnd):
    result = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(result))
    return result.left, result.top, result.right, result.bottom


def frame(hwnd):
    """What can be seen of the window, without its invisible borders"""
    result = wintypes.RECT()
    dwmapi.DwmGetWindowAttribute(
        wintypes.HWND(hwnd), 9, ctypes.byref(result), ctypes.sizeof(result))
    return result.left, result.top, result.right, result.bottom


def title(hwnd):
    buffer = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buffer, 512)
    return buffer.value


def class_name(hwnd):
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def process(hwnd):
    result = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(result))
    return result.value


def style(hwnd):
    return user32.GetWindowLongPtrW(hwnd, GWL_STYLE)


def ex_style(hwnd):
    return user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)


def in_taskbar(hwnd):
    """By the rules that the taskbar has"""
    styles = ex_style(hwnd)
    owner = user32.GetWindow(hwnd, 4)
    return bool(styles & WS_EX_APPWINDOW
                or not styles & WS_EX_TOOLWINDOW and not owner)


def visible_windows():
    """All visible top-level windows, the topmost one first"""
    found = []

    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(EnumProc(callback), 0)
    return found


def windows_between(upper, lower):
    """The visible windows between the two, from the top. None if the order is
    the other way around. Without those that belong to the lower one, such as
    its menus."""
    order = visible_windows()
    first, last = order.index(upper), order.index(lower)
    if first > last:
        return None
    return [hwnd for hwnd in order[first + 1:last]
            if user32.GetAncestor(hwnd, GA_ROOTOWNER) != lower]


def child(hwnd, name):
    """A window inside of the window with this class, or None"""
    found = []

    def callback(hwnd, _):
        if class_name(hwnd) == name:
            found.append(hwnd)
        return True

    user32.EnumChildWindows(hwnd, EnumProc(callback), 0)
    return found[0] if found else None


def root(hwnd):
    return user32.GetAncestor(hwnd, GA_ROOT)


def window_at(x, y):
    return root(user32.WindowFromPoint(wintypes.POINT(int(x), int(y))))


def center(area):
    return (area[0] + area[2]) // 2, (area[1] + area[3]) // 2


def move(hwnd, x, y):
    user32.SetWindowPos(hwnd, None, x, y, 0, 0,
                        SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
                        | SWP_ASYNCWINDOWPOS)


def raise_window(hwnd):
    """In front of the others, but not active"""
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE
                        | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS)


def click(x, y):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    user32.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.2)


def drag(start, moves, interval):
    """Holds the mouse button down on a path of points"""
    user32.SetCursorPos(*start)
    time.sleep(0.1)
    user32.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.1)
    try:
        for point in moves:
            user32.SetCursorPos(*point)
            time.sleep(interval)
    finally:
        user32.mouse_event(4, 0, 0, 0, 0)


def show_windows_while_dragging():
    """Not only their outline, which is what Windows Server does. Until the
    user signs out."""
    assert user32.SystemParametersInfoW(0x25, True, None, 0)


def press(*keys):
    """Keys together, such as "ctrl", "a" """
    codes = [VK.get(key) or ord(key.upper()) for key in keys]
    # The Windows key and the arrows are extended keys
    flags = [1 if code in (0x5B, 0x25, 0x26, 0x27, 0x28) else 0 for code in codes]
    for code, flag in zip(codes, flags):
        user32.keybd_event(code, 0, flag, 0)
        time.sleep(0.02)
    for code, flag in reversed(list(zip(codes, flags))):
        user32.keybd_event(code, 0, flag | 2, 0)
        time.sleep(0.02)
    time.sleep(0.2)


def type_text(text):
    """Only letters, digits and spaces"""
    for character in text:
        press(character)


def powershell(command):
    return subprocess.run(
        ["powershell", "-NoProfile", "-Command", command], check=True,
        capture_output=True, text=True, timeout=60).stdout.strip()


def clipboard():
    return powershell("Get-Clipboard -Raw")


def set_clipboard(text):
    powershell(f"Set-Clipboard '{text}'")


def ui_element(hwnd, name):
    """Where a button, checkbox or similar with this text is in the window, or
    None. Only right without scaling."""
    found = powershell(f"""
        Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
        $all = [Windows.Automation.AutomationElement]
        $name = New-Object Windows.Automation.PropertyCondition(
            $all::NameProperty, '{name}')
        $element = $all::FromHandle({hwnd}).FindFirst('Descendants', $name)
        if ($element) {{
            $r = $element.Current.BoundingRectangle
            "$($r.Left) $($r.Top) $($r.Right) $($r.Bottom)"
        }}""")
    return tuple(int(float(part)) for part in found.split()) or None


def screenshot(name):
    Path("screenshots").mkdir(exist_ok=True)
    with mss.MSS() as screen:
        image = screen.grab(screen.monitors[0])
        mss.tools.to_png(image.rgb, image.size,
                         output=f"screenshots/{name}.png")


def find_color(color, area):
    """A pixel that has about this colour, or None"""
    with mss.MSS() as screen:
        image = screen.grab(area)
    for y in range(image.height):
        for x in range(image.width):
            if all(abs(a - b) < 40 for a, b in zip(image.pixel(x, y), color)):
                return image.left + x, image.top + y
    return None


def cpu_seconds(handle):
    """The processor time that a process has used"""
    times = [wintypes.FILETIME() for _ in range(4)]
    assert kernel32.GetProcessTimes(wintypes.HANDLE(int(handle)),
                                    *map(ctypes.byref, times))
    return sum((t.dwHighDateTime << 32 | t.dwLowDateTime) / 1e7
               for t in times[2:])


class Watcher(threading.Thread):
    """Calls a function all the time, and keeps what it returned whenever that
    changed: [(time, value), ...]"""

    def __init__(self, look, interval=0.005):
        super().__init__(daemon=True)
        self.look = look
        self.interval = interval
        self.log = []
        self.is_done = threading.Event()

    def run(self):
        while not self.is_done.is_set():
            value = self.look()
            if not self.log or self.log[-1][1] != value:
                self.log.append((time.monotonic(), value))
            time.sleep(self.interval)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_):
        self.is_done.set()
        self.join()

    def spans(self, fits):
        """How long each time lasted in which the value fitted, in seconds"""
        ends = [at for at, _ in self.log[1:]] + [time.monotonic()]
        spans = []
        was_fitting = False
        for (start, value), end in zip(self.log, ends):
            if fits(value):
                if was_fitting:
                    spans[-1] += end - start
                else:
                    spans.append(end - start)
            was_fitting = bool(fits(value))
        return spans


def set_scale(percent):
    """The scaling of the main monitor, without signing out"""
    import struct
    scales = [100, 125, 150, 175, 200, 225, 250, 300]
    paths, modes = ctypes.c_uint32(), ctypes.c_uint32()
    user32.GetDisplayConfigBufferSizes(
        2, ctypes.byref(paths), ctypes.byref(modes))
    path = ctypes.create_string_buffer(72 * paths.value)
    mode = ctypes.create_string_buffer(64 * modes.value)
    assert user32.QueryDisplayConfig(
        2, ctypes.byref(paths), path, ctypes.byref(modes), mode, None) == 0
    source = path.raw[:12]
    # Neither is documented. Steps count from the recommended scaling.
    known = ctypes.create_string_buffer(
        struct.pack("<iI", -3, 32) + source + bytes(12), 32)
    assert user32.DisplayConfigGetDeviceInfo(known) == 0
    lowest = struct.unpack("<i", known.raw[20:24])[0]
    wanted = ctypes.create_string_buffer(
        struct.pack("<iI", -4, 24) + source
        + struct.pack("<i", scales.index(percent) + lowest), 24)
    assert user32.DisplayConfigSetDeviceInfo(wanted) == 0
    time.sleep(3)
