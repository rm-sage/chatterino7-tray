"""Does GM_xmlhttpRequest reach 127.0.0.1 from twitch.tv, without a prompt?"""
import sys, threading, time, json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from common import *
PORT=38917; seen=[]; t0=time.time()
US=r'''// ==UserScript==
// @name spike
// @namespace spike
// @version 1
// @match https://www.twitch.tv/*
// @noframes
// @inject-into content
// @sandbox DOM
// @grant GM_xmlhttpRequest
// @grant GM_setValue
// @grant GM_getValue
// @connect 127.0.0.1
// ==/UserScript==
let seq=0;
function send(why,path='/v1/state',timeout=0){
  const t=performance.now();
  const r=GM_xmlhttpRequest({method:'POST',url:'http://127.0.0.1:38917'+path,anonymous:true,
    headers:{'Content-Type':'application/json','X-Chatterino-Key':'k'},
    data:JSON.stringify({why,seq:++seq,vis:document.visibilityState,focus:document.hasFocus(),url:location.href,
      inject:GM_info.injectInto,sandbox:GM_info.sandboxMode,vm:GM_info.version,
      isolated: typeof window.__pageVar==='undefined', title:document.title, moz:[window.mozInnerScreenX,window.mozInnerScreenY]}),
    onload:x=>{ if(why!=='result') result(why,'load '+x.status+' '+x.responseText,t) },
    onerror:x=>result(why,'error '+(x.error||x.statusText||''),t), onabort:()=>result(why,'abort',t), ontimeout:()=>result(why,'timeout',t)});
  if(timeout) setTimeout(()=>r.abort(),timeout);
}
function result(why,what,t){ if(why==='result')return; GM_xmlhttpRequest({method:'POST',url:'http://127.0.0.1:38917/result',anonymous:true,headers:{'X-Chatterino-Key':'k'},data:JSON.stringify({why,what,ms:Math.round(performance.now()-t)})}) }
send('start'); setTimeout(()=>send('hang','/hang',2000),1500);
document.addEventListener('visibilitychange',()=>send('visibilitychange'));
addEventListener('pagehide',()=>send('pagehide'));
addEventListener('pageshow',e=>send('pageshow persisted='+e.persisted));
setInterval(()=>send('beat'),2000);
'''
class H(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self,*a): pass
    def reply(self,c,b=b'{"protocol":1}',ct='application/json'):
        self.send_response(c); self.send_header('Content-Type',ct); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_OPTIONS(self): seen.append((time.time()-t0,'OPTIONS',self.path,dict(self.headers),'')); self.reply(403)
    def do_GET(self):
        if self.path.endswith('.user.js'): return self.reply(200,US.encode(),'text/javascript')
        self.reply(200,b'<!doctype html><title>other</title>other','text/html')
    def do_POST(self):
        b=self.rfile.read(int(self.headers.get('Content-Length',0))).decode()
        seen.append((time.time()-t0,'POST',self.path,dict(self.headers),b))
        if self.path=='/hang': time.sleep(8)
        try: self.reply(200)
        except OSError: pass
threading.Thread(target=ThreadingHTTPServer(('127.0.0.1',PORT),H).serve_forever,daemon=True).start()
def dump(title,since=0):
    log('##',title)
    for s in seen[since:]: log(f'{s[0]:6.1f}',s[1],s[2],s[4][:430])
    return len(seen)
which=sys.argv[1]; ext=sys.argv[2]
if which=='firefox':
    d=firefox(); d.install_addon(ext,temporary=True)
else:
    d=edge(['--load-extension='+ext,'--disable-features=DisableLoadExtensionCommandLineSwitch'],{'extensions.ui.developer_mode':True})
    time.sleep(3); d.get('edge://extensions/')
    log(d.execute_async_script('''const cb=arguments[0]; (async()=>{ try{ const l=await chrome.developerPrivate.getExtensionsInfo({});
      const v=l.find(x=>/violent/i.test(x.name)); if(!v) return cb('not loaded: '+l.map(x=>x.name));
      await chrome.developerPrivate.updateProfileConfiguration({inDeveloperMode:true});
      try{ await chrome.developerPrivate.updateExtensionConfiguration({extensionId:v.id,userScriptsAccess:true}) }catch(e){ return cb('toggle: '+e) }
      cb(v.id+' '+v.state+' '+JSON.stringify(v.userScriptsAccess)) }catch(e){cb('failed '+e)} })()'''))
time.sleep(3); log('version',d.capabilities['browserVersion'])
base=d.current_window_handle
try: d.get(f'http://127.0.0.1:{PORT}/spike.user.js')
except Exception as e: log('nav',str(e)[:200])
ok=False
for _ in range(30):
    for h in d.window_handles:
        try:
            d.switch_to.window(h)
            b=d.find_elements('css selector','#confirm')
            if b and b[0].is_enabled(): b[0].click(); ok=True; log('clicked install on',d.current_url.split('/')[0]); break
        except Exception as e: err=str(e)[:200]
    if ok: break
    time.sleep(1)
if not ok: log('NO CONFIRM PAGE',[ (d.switch_to.window(h),d.current_url)[1] for h in d.window_handles]); shot(which+'-noconfirm')
time.sleep(3); shot(which+'-installed')
d.switch_to.new_window('tab'); n=0
d.get('https://www.twitch.tv/directory'); d.execute_script('window.__pageVar=1'); time.sleep(9); shot(which+'-twitch')
n=dump('page open 9s (prompt? see screenshot)',n)
if seen: log('HEADERS',seen[0][3])
log('page fetch for contrast:',d.execute_async_script('''const cb=arguments[0];const t=setTimeout(()=>cb('no answer in 5s (prompt?)'),5000);
fetch('http://127.0.0.1:38917/fromPage',{method:'POST',headers:{'X-Chatterino-Key':'x'},body:'{}'}).then(r=>cb('ok '+r.status),e=>cb('blocked '+e))'''))
shot(which+'-pagefetch'); n=dump('after page fetch',n)
tw=d.current_window_handle
d.switch_to.new_window('tab'); time.sleep(5); n=dump('switched to another tab',n)
d.switch_to.window(tw); time.sleep(3); n=dump('switched back',n)
d.get(f'http://127.0.0.1:{PORT}/other'); time.sleep(3); n=dump('navigated away',n)
d.back(); time.sleep(4); n=dump('went back',n)
d.close(); time.sleep(3); n=dump('closed the tab',n)
d.quit()
