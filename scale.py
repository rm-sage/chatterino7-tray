"""Try to change the monitor's scaling without signing out."""
import sys, ctypes, struct, time
from common import *
want=int(sys.argv[1]); vals=[100,125,150,175,200,225,250,300]
np,nm=ctypes.c_uint32(),ctypes.c_uint32()
u.GetDisplayConfigBufferSizes(2,ctypes.byref(np),ctypes.byref(nm))
p=ctypes.create_string_buffer(72*np.value); m=ctypes.create_string_buffer(64*nm.value)
log('query',u.QueryDisplayConfig(2,ctypes.byref(np),p,ctypes.byref(nm),m,None),np.value)
ad=p.raw[0:8]; sid=p.raw[8:12]
g=ctypes.create_string_buffer(struct.pack('<iI',-3,32)+ad+sid+b'\0'*12,32)
log('get',u.DisplayConfigGetDeviceInfo(g),struct.unpack('<iii',g.raw[20:32]))
lo,cur,hi=struct.unpack('<iii',g.raw[20:32])
s=ctypes.create_string_buffer(struct.pack('<iI',-4,24)+ad+sid+struct.pack('<i',vals.index(want)+lo),24)
log('set',u.DisplayConfigSetDeviceInfo(s)); time.sleep(3)
import tkinter; t=tkinter.Tk(); t.title('dpiprobe'); t.update()
h=[x for x in tops() if text(x)=='dpiprobe']; log('dpi now',u.GetDpiForWindow(h[0]) if h else None)
