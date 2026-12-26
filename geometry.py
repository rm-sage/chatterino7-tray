"""Raw numbers from the page versus the real windows and pixels."""
import sys, time, math, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import mss
from common import *
HTML='''<!doctype html><title>%s</title><style>body{margin:0;background:#fff}#m{position:fixed;background:#ff00ff;top:50px;height:300px;width:200px;%s}</style><div id=m></div>
<script>addEventListener('mousemove',e=>window.mm=[e.screenX,e.screenY,e.clientX,e.clientY])</script>'''
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        q=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        b=(HTML%(q.get('t',['x'])[0],q.get('s',['left'])[0]+':0')).encode()
        self.send_response(200); self.send_header('Content-Type','text/html'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
threading.Thread(target=ThreadingHTTPServer(('127.0.0.1',38918),H).serve_forever,daemon=True).start()
JS='''const r=document.getElementById('m').getBoundingClientRect();return {win:[screenX,screenY,outerWidth,outerHeight],inner:[innerWidth,innerHeight],dpr:devicePixelRatio,moz:[window.mozInnerScreenX,window.mozInnerScreenY],m:[r.x,r.y,r.width,r.height],mouse:window.mm||null,avail:[screen.availLeft,screen.availTop,screen.width,screen.height]}'''
def marker():
    with mss.mss() as s:
        i=s.grab(s.monitors[0]); W,Hh=i.size; raw=i.raw; ox,oy=s.monitors[0]['left'],s.monitors[0]['top']
    pat=b'\xff\x00\xff'; xs=[];ys=[]
    for y in range(0,Hh):
        row=raw[y*W*4:(y+1)*W*4]; a=row.find(pat)
        while a!=-1 and a%4: a=row.find(pat,a+1)
        if a==-1: continue
        e=row.rfind(pat)
        while e%4: e=row.rfind(pat,0,e+2)
        if (e-a)//4<20: continue
        ys.append(y); xs.append((a//4,e//4+1))
    if not ys: return None
    xs.sort(); m=xs[len(xs)//2]; return [m[0]+ox,ys[0]+oy,m[1]+ox,ys[-1]+1+oy]
def measure(d,label,t):
    time.sleep(1.2); j=d.execute_script(JS); hs=[h for h in tops() if text(h).startswith(t)]
    mk=marker()
    log('CASE',label); log('  page',j); log('  marker(true px)',mk)
    for h in hs:
        r=rect(h); dpi=u.GetDpiForWindow(h); s=dpi/96
        log('  hwnd',{'title':text(h)[:60],'rect':r,'frame':frame(h),'dpi':dpi,'zoomed':bool(u.IsZoomed(h))})
        log('  children',[c for c in children(h) if 'Render' in c[0] or 'Mozilla' in c[0]][:6])
        if mk:
            pr={}
            if j['moz'][0] is not None:
                pr['ff moz*dpr']=[round((j['moz'][0]+j['m'][0])*j['dpr'])-mk[0],round((j['moz'][1]+j['m'][1])*j['dpr'])-mk[1]]
                pr['ff win-size-err']=[round(j['win'][k]*j['dpr'])-[r[0],r[1],r[2]-r[0],r[3]-r[1]][k] for k in range(4)]
            else:
                pr['edge win-err rect']=[round(j['win'][k]*s)-[r[0],r[1],r[2]-r[0],r[3]-r[1]][k] for k in range(4)]
                for c in children(h):
                    if c[0]=='Chrome_RenderWidgetHostHWND' and c[1]: pr['edge child+rect*dpr']=[round(c[2][0]+j['m'][0]*j['dpr'])-mk[0],round(c[2][1]+j['m'][1]*j['dpr'])-mk[1]]
            log('  ERROR px',pr)
which=sys.argv[1]; tag=sys.argv[2]
def run(make,label,zoom=None):
    d=make(); T=f'T{int(time.time()*1000)%100000}'
    try:
        for side in ('left','right'):
            d.get(f'http://127.0.0.1:38918/?t={T}&s={side}')
            if zoom:
                with d.context('chrome'): d.execute_script('gBrowser.selectedBrowser.fullZoom=arguments[0]',zoom)
            d.set_window_rect(60,40,900,650); measure(d,f'{tag} {which} {label} {side} normal',T)
            if side=='left':
                d.set_window_rect(133,57,801,603); measure(d,f'{tag} {which} {label} {side} odd size',T)
                shot(f'{tag}-{which}-{label}'.replace(' ','_'))
            d.maximize_window(); measure(d,f'{tag} {which} {label} {side} maximized',T)
    finally: d.quit()
if which=='firefox':
    run(firefox,'plain'); run(firefox,'zoom125',1.25); run(firefox,'zoom90',.9)
    run(lambda:firefox({'sidebar.revamp':True,'sidebar.verticalTabs':True}),'verticaltabs')
else:
    run(edge,'plain')
    for z in (1.25,.9): run(lambda:edge(prefs={'partition.default_zoom_level':{'x':math.log(z)/math.log(1.2)}}),f'zoom{int(z*100)}')
