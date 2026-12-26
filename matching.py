"""Several windows at once: does the proposed rule always pick the right one?"""
import sys, threading, time
import geometry_lib as g
from common import *
which,tag=sys.argv[1],sys.argv[2]
EXE={'firefox':'MozillaWindowClass','edge':'Chrome_WidgetWin_1'}[which]
def candidates(): return [h for h in tops() if text(h,True)==EXE]
def errs(j,h):
    r=rect(h); s=u.GetDpiForWindow(h)/96
    if which=='firefox': k=j['dpr']; X=[r[0],r[1],r[2]-r[0],r[3]-r[1]]
    else:
        k=s; f=frame(h) if u.IsZoomed(h) else r; X=[f[0],f[1],f[2]-f[0],f[3]-f[1]]
    return [round(j['win'][i]*k)-X[i] for i in range(4)],X
def match(j,title):
    ok=[]
    for h in candidates():
        e,X=errs(j,h)
        if all(abs(e[i])<=4+0.012*abs(X[i]) for i in range(4)): ok.append(h)
    if len(ok)>1:
        t=[h for h in ok if text(h).startswith(title)]
        return (t[0],'title') if len(t)==1 else (None,'ambiguous %d'%len(ok))
    return (ok[0],'position') if ok else (None,'none')
def check(d,label,wins):
    time.sleep(1.2)
    for w_,title,uniq in wins:
        d.switch_to.window(w_); time.sleep(.3); j=d.execute_script(g.JS); h,how=match(j,title)
        real=[x for x in candidates() if text(x).startswith(uniq)]
        good=(h is not None and text(h).startswith(uniq)) if uniq else None
        log('MATCH',tag,which,label,title,'->',how,'RIGHT' if good else ('n/a' if good is None else 'WRONG/NONE'),'dpr %.4f'%j['dpr'],'err',errs(j,real[0])[0] if real else None)
d=firefox() if which=='firefox' else edge()
W=[]
for i in range(2):
    if i: d.switch_to.new_window('window')
    d.get(f'http://127.0.0.1:38918/?t=WIN{i}&s=left'); W.append((d.current_window_handle,f'WIN{i}',f'WIN{i}'))
sw=d.execute_script('return [screen.availWidth,screen.availHeight]')
def place(i,r): d.switch_to.window(W[i][0]); d.set_window_rect(*r)
def zoom(z):
    if which!='firefox': return
    for w_,_,_ in W:
        d.switch_to.window(w_)
        with d.context('chrome'): d.execute_script('gBrowser.selectedBrowser.fullZoom=arguments[0]',z)
for z in ((1,.67,.8,.9,1.1,1.33) if which=='firefox' else (1,)):
    zoom(1); half=sw[0]//2
    place(0,(0,0,half,sw[1])); place(1,(half,0,half,sw[1])); zoom(z); check(d,f'zoom{z} side by side',W)
    zoom(1); place(0,(100,60,800,560)); place(1,(120,80,800,560)); zoom(z); check(d,f'zoom{z} cascaded by 20',W)
    zoom(1)
    for w_,_,_ in W: d.switch_to.window(w_); d.maximize_window()
    zoom(z); check(d,f'zoom{z} both maximized',W)
for w_,_,_ in W: d.switch_to.window(w_); d.execute_script("document.title='SAME'")
check(d,'both maximized, same title',[(W[0][0],'SAME',''),(W[1][0],'SAME','')])
# how quickly does the native title follow the page?
d.switch_to.window(W[0][0]); t=time.time(); d.execute_script("document.title='CHANGED'")
while time.time()-t<5 and not any(text(h).startswith('CHANGED') for h in candidates()): time.sleep(.005)
log('TITLE follows after ms',round((time.time()-t)*1000)); 
d.switch_to.new_window('tab'); d.get('http://127.0.0.1:38918/?t=OTHERTAB'); time.sleep(1); log('titles after new tab',[text(h) for h in candidates()])
d.fullscreen_window(); time.sleep(1); log('fullscreen',d.execute_script(g.JS)['win'],[rect(h) for h in candidates()]); shot(f'{tag}-{which}-fs')
d.quit()
