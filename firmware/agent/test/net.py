# Two network namespaces joined by a cable, without the ip tool (not installed here).
import ctypes,os,socket,struct,subprocess,fcntl,sys,time
libc=ctypes.CDLL(None,use_errno=True)
def spawn_ns():
    r,w=os.pipe(); p=os.fork()
    if p==0:
        if libc.unshare(0x40000000): os._exit(1)
        os.write(w,b'x'); time.sleep(10**6)
    assert os.read(r,1)==b'x'; return p
def enter(p):
    f=os.open(f'/proc/{p}/ns/net',os.O_RDONLY)
    assert libc.setns(f,0x40000000)==0; os.close(f)
def attr(t,d): d=bytes(d); return struct.pack('<HH',4+len(d),t)+d+b'\0'*(-len(d)%4)
def veth(a,b,peer):
    s=socket.socket(socket.AF_NETLINK,socket.SOCK_RAW,0); s.bind((0,0))
    ifi=struct.pack('<BxHiII',0,0,0,0,0)
    pi=attr(1,ifi+attr(3,b.encode()+b'\0')+attr(19,struct.pack('<I',peer)))
    m=ifi+attr(3,a.encode()+b'\0')+attr(18,attr(1,b'veth')+attr(2,pi))
    s.send(struct.pack('<IHHII',16+len(m),16,0x1|0x4|0x400|0x200,1,0)+m)
    e=struct.unpack_from('<i',s.recv(4096),16)[0]; assert e==0,os.strerror(-e)
def io(req,name,data):
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); fcntl.ioctl(s,req,struct.pack('16s24s',name.encode(),data)); s.close()
def sa(ip): return struct.pack('<HH4s8x',2,0,socket.inet_aton(ip))
def addr(ifn,ip,mask): io(0x8916,ifn,sa(ip)); io(0x891c,ifn,sa(mask)); up(ifn)
def up(ifn): io(0x8914,ifn.split(':')[0],struct.pack('<H',0x41))
def default(gw):
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    r=struct.pack('<8s16s16s16sHh4xQh6xQQQH6x',b'',sa(gw)*0+sa('0.0.0.0'),sa(gw),sa('0.0.0.0'),3,0,0,0,0,0,0,0)
    fcntl.ioctl(s,0x890B,r)
def routes(): return open('/proc/self/net/route').read()
def reach(ip,port,t=2):
    try: socket.create_connection((ip,port),t).close(); return 'reachable'
    except OSError as e: return f'{e.__class__.__name__}: {e.strerror or e}'
