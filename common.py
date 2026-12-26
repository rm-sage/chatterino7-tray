import ctypes, json, os, time
from ctypes import wintypes as w
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32; dwm = ctypes.windll.dwmapi
u.GetDpiForWindow.argtypes=[w.HWND]; u.GetWindowRect.argtypes=[w.HWND,ctypes.POINTER(w.RECT)]
u.IsZoomed.argtypes=[w.HWND]; u.IsWindowVisible.argtypes=[w.HWND]
Proc=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
def rect(h):
    r=w.RECT(); u.GetWindowRect(h,ctypes.byref(r)); return [r.left,r.top,r.right,r.bottom]
def frame(h):
    r=w.RECT(); dwm.DwmGetWindowAttribute(w.HWND(h),9,ctypes.byref(r),16); return [r.left,r.top,r.right,r.bottom]
def text(h,cls=False):
    b=ctypes.create_unicode_buffer(300); (u.GetClassNameW if cls else u.GetWindowTextW)(w.HWND(h),b,300); return b.value
def tops():
    out=[]
    def cb(h,_):
        if u.IsWindowVisible(h) and text(h): out.append(h)
        return True
    u.EnumWindows(Proc(cb),0); return out
def children(h):
    out=[]
    def cb(c,_):
        out.append([text(c,True),bool(u.IsWindowVisible(c)),rect(c)]); return True
    u.EnumChildWindows(w.HWND(h),Proc(cb),0); return out
def log(*a): print(*[x if isinstance(x,str) else json.dumps(x) for x in a],flush=True)

def firefox(prefs={}):
    from selenium import webdriver
    from selenium.webdriver.firefox.service import Service
    o=webdriver.FirefoxOptions(); o.add_argument('-remote-allow-system-access')
    for k,v in prefs.items(): o.set_preference(k,v)
    return webdriver.Firefox(o,Service(os.environ['GECKOWEBDRIVER']+r'\geckodriver.exe'))
def edge(args=(),prefs={}):
    from selenium import webdriver
    from selenium.webdriver.edge.service import Service
    o=webdriver.EdgeOptions()
    for a in args: o.add_argument(a)
    if prefs: o.add_experimental_option('prefs',prefs)
    o.add_experimental_option('excludeSwitches',['disable-extensions'])
    return webdriver.Edge(o,Service(os.environ['EDGEWEBDRIVER']+r'\msedgedriver.exe'))
def shot(name):
    import mss, mss.tools
    os.makedirs('out',exist_ok=True)
    with mss.mss() as s:
        i=s.grab(s.monitors[0]); mss.tools.to_png(i.rgb,i.size,output=f'out/{name}.png')
