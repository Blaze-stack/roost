// Tiny MIPS32r2 LE user-mode runner for testing roost-agent. Integer subset; unknown opcodes abort.
// /proc/self/exe is the program being run, and programs it starts are only noted in $ROOT/tmp/ran.
// Paths under / are redirected to $ROOT when they start with /tmp/ so tests don't touch the host.
#define _GNU_SOURCE
#include <sys/vfs.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <time.h>
#include <sys/time.h>
#include <sys/stat.h>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <netinet/in.h>
#include <net/route.h>
#include <sys/un.h>
#include <sys/mman.h>
#include <sys/shm.h>
#include <sys/eventfd.h>
static uint8_t*M; static uint32_t R[34]; // 32=lo 33=hi
#define P(a) (M+(uint32_t)(a))
static uint32_t rd4(uint32_t a){if(a&3){fprintf(stderr,"unaligned lw %x\n",a);abort();}uint32_t v;memcpy(&v,P(a),4);return v;}
static const char*self;static const char*path(uint32_t a){static char b[2][512];static int i;const char*p=(char*)P(a);if(!strcmp(p,"/proc/self/exe"))return self;if((!strncmp(p,"/tmp/",5)||!strncmp(p,"/dev/shm",8)||!strcmp(p,"/proc")||(!strncmp(p,"/proc/",6)&&p[6]>='0'&&p[6]<='9')||!strncmp(p,"/config/",8)||!strncmp(p,"/system/",8)||!strcmp(p,"/etc/resolv.conf"))&&getenv("ROOT")){i^=1;snprintf(b[i],512,"%s%s",getenv("ROOT"),p);return b[i];}return p;}
static int sopt(int o){return o==0x1005?SO_SNDTIMEO:o==0x1006?SO_RCVTIMEO:-1;}
static long skew;
static void sc(void){uint32_t n=R[2]-4000,a=R[4],b=R[5],c=R[6],d=R[7];long r=-1;errno=0;int trace=getenv("TRACE")!=0;
 switch(n){
 case 1: exit(a);
 case 2: r=fork();break;
 case 10: r=unlink(path(a));break; case 15: r=chmod(path(a),b);break; case 36: r=0;break; case 118: r=fsync(a);break;
 case 38: r=rename(path(a),path(b));break;
 case 27:{const char*q=getenv("ALARM_DIV");r=alarm(a?(a/(q?atoi(q):1))+1:0);break;}
 case 11:{char f[600];snprintf(f,600,"%s/tmp/ran",getenv("ROOT"));FILE*h=fopen(f,"a");fprintf(h,"%s\n",(char*)P(rd4(b+4)));fclose(h);_exit(0);}
 case 3: r=read(a,P(b),c);break; case 4: r=write(a,P(b),c);break;
 case 5:{int f=b&3,k=b&~3;if(k&0x100)f|=O_CREAT;if(k&8)f|=O_APPEND;if(k&0x200)f|=O_TRUNC;if(k&~0x308){fprintf(stderr,"open flags %x\n",b);abort();}r=open(path(a),f,c);break;}
 case 6: r=close(a);break; case 19: r=lseek(a,(int)b,c);break; case 39: r=mkdir(path(a),b);break;
 case 54:{struct rtentry e;memset(&e,0,sizeof e);memcpy(&e.rt_dst,P(c+4),16);memcpy(&e.rt_gateway,P(c+20),16);memcpy(&e.rt_genmask,P(c+36),16);memcpy(&e.rt_flags,P(c+52),2);if(rd4(c+68))e.rt_dev=(char*)P(rd4(c+68));r=ioctl(a,b==0x890B?SIOCADDRT:b==0x890C?SIOCDELRT:0,&e);if(trace)fprintf(stderr,"rt %x %08x/%08x gw %08x fl %x = %ld %d\n",b,*(uint32_t*)P(c+8),*(uint32_t*)P(c+40),*(uint32_t*)P(c+24),e.rt_flags,r,errno);break;}
 case 83: r=symlink(path(a),path(b));break;
 case 85:{const char*q=getenv("ROOT");char t[600];r=readlink(path(a),t,sizeof t);if(r>0){int k=strlen(q);if(!strncmp(t,q,k)){memmove(t,t+k,r-=k);}if(r>(long)c)r=c;memcpy(P(b),t,r);}break;}
 case 117:{if(a!=21||c!=010000||rd4(R[29]+16))abort();r=(long)shmat(b,P(0x50000000),SHM_RDONLY|SHM_REMAP);if(r!=-1){uint32_t v=0x50000000;memcpy(P(d),&v,4);r=0;}break;}
 case 179:{struct msghdr m;memset(&m,0,sizeof m);struct iovec v={P(rd4(rd4(b+8))),rd4(rd4(b+8)+4)};char z[64]={0};uint32_t q=rd4(b+16);m.msg_iov=&v;m.msg_iovlen=1;m.msg_control=z;m.msg_controllen=CMSG_SPACE(4);struct cmsghdr*h=(void*)z;h->cmsg_len=CMSG_LEN(4);if(rd4(q)!=16||rd4(q+4)!=0xffff||rd4(q+8)!=1||rd4(b+20)!=16)abort();h->cmsg_level=SOL_SOCKET;h->cmsg_type=SCM_RIGHTS;memcpy(CMSG_DATA(h),P(q+12),4);r=sendmsg(a,&m,MSG_NOSIGNAL);break;}
 case 218: if(a&4095||b&4095||c!=4)abort();memset(P(a),0,b);r=0;break;
 case 325: if(b!=0x80)abort();r=eventfd(a,EFD_NONBLOCK);break;
 case 78:{struct timeval t;r=gettimeofday(&t,0);uint32_t x[2]={t.tv_sec+skew,t.tv_usec};memcpy(P(a),x,8);break;}
 case 79:{struct timeval t;gettimeofday(&t,0);skew=(long)rd4(a)-t.tv_sec;fprintf(stderr,"SETTIME %u skew now %ld\n",rd4(a),skew);r=0;break;}
 case 143: r=flock(a,b);break;
 case 166:{struct timespec t={rd4(a),rd4(a+4)};const char*q=getenv("FAST");if(q)usleep(t.tv_sec*1000000/atoi(q));else nanosleep(&t,0);r=0;break;}
 case 168: r=accept(a,0,0);break; case 174: r=listen(a,b);break;
 case 169: case 170:{struct sockaddr*s=(void*)P(b);struct sockaddr_un u;if(s->sa_family==AF_UNIX){memset(&u,0,sizeof u);u.sun_family=AF_UNIX;strcpy(u.sun_path,path(b+2));s=(void*)&u;c=sizeof u;}r=n==169?bind(a,s,c):connect(a,s,c);break;}
 case 172:{socklen_t l=rd4(c);r=getsockname(a,(void*)P(b),&l);memcpy(P(c),&l,4);break;}
 case 175: r=recv(a,P(b),c,d);break; case 178: r=send(a,P(b),c,d);break;
 case 181:{uint32_t v=rd4(R[29]+16);if(b!=0xffff||v!=8)abort();struct timeval t={rd4(d),rd4(d+4)};r=setsockopt(a,SOL_SOCKET,sopt(c),&t,sizeof t);break;}
 case 183: r=socket(a,b==2?SOCK_STREAM:b==1?SOCK_DGRAM:-1,c);break;
 case 219: r=syscall(SYS_getdents64,a,P(b),c);break;
 case 255:{struct statfs s;uint32_t x[24]={0};if(b!=96)abort();r=statfs(path(a),&s);if(!r){uint64_t v[2]={s.f_blocks,s.f_bfree};x[1]=s.f_bsize;memcpy(x+4,v,16);memcpy(P(c),x,96);}break;}
 case 263:{struct timespec t;r=clock_gettime(b?a:a,&t);static time_t s0;if(!s0)s0=t.tv_sec;const char*q=getenv("FAST");long k=q?atoi(q):1;struct timespec z=t;uint32_t x[2]={k==1?t.tv_sec:(uint32_t)((t.tv_sec*1000+t.tv_nsec/1000000)*k/1000%1000000000),(uint32_t)t.tv_nsec};(void)z;memcpy(P(b),x,8);break;}
 default: fprintf(stderr,"syscall %u\n",n);abort();}
 if(trace&&n!=3&&n!=4)fprintf(stderr,"sys %u(%x,%x,%x)=%ld e%d\n",n,a,b,c,r,r<0?errno:0);
 if(r<0){R[2]=errno;R[7]=1;}else{R[2]=r;R[7]=0;}
 // the kernel may clobber these; make sure the program does not rely on them
 R[1]=R[3]=0xdeadbeef;for(int i=8;i<16;i++)R[i]=0xdeadbeef;R[24]=R[25]=0xdeadbeef;R[32]=R[33]=0xdeadbeef;}
int main(int c,char**v){if(!getenv("ROOST_TEST_NET")){fprintf(stderr,"refusing: the agent cuts this machine off the internet. Run it from e2e.py, inside its own network.\n");return 9;}M=mmap(0,0x80010000ul,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE,-1,0);self=v[1];FILE*f=fopen(v[1],"rb");static uint8_t e[1<<20];fread(e,1,sizeof e,f);uint32_t ph=*(uint32_t*)(e+28);int pn=*(uint16_t*)(e+44);
 for(int i=0;i<pn;i++){uint32_t*p=(void*)(e+ph+32*i);if(p[0]==1)memcpy(P(p[2]),e+p[1],p[4]);}
 uint32_t sp=0x7fff0000,s=sp-0x1000;uint32_t st=(s-4*(c+4))&~7u;uint32_t x=c-1;memcpy(P(st),&x,4);for(int i=1;i<c;i++){strcpy((char*)P(s),v[i]);x=s;memcpy(P(st+4*i),&x,4);s+=strlen(v[i])+1;}
 for(int i=1;i<32;i++)R[i]=0xdeadbeef;R[29]=st;uint32_t pc=*(uint32_t*)(e+24),np=pc+4;
 for(;;){uint32_t w=rd4(pc),nn=np+4;int op=w>>26,rs=w>>21&31,rt=w>>16&31,rdx=w>>11&31,sh=w>>6&31,fn=w&63;int32_t im=(int16_t)w;uint32_t ui=w&0xffff,A=R[rs],B=R[rt],ea=A+im,bt=np+im*4;
#define W(i,x) do{uint32_t _x=(x);if(i)R[i]=_x;}while(0)
#define BR(c) do{if(c)nn=bt;}while(0)
 switch(op){
 case 0: switch(fn){case 0:W(rdx,B<<sh);break;case 2:W(rdx,rs&1?(B>>sh|(sh?B<<(32-sh):0)):B>>sh);break;case 3:W(rdx,(int32_t)B>>sh);break;case 4:W(rdx,B<<(A&31));break;case 6:W(rdx,B>>(A&31));break;case 7:W(rdx,(int32_t)B>>(A&31));break;
  case 8:nn=A;break;case 9:W(rdx,np+0);R[rdx]=pc+8;nn=A;break;case 10:if(!B)W(rdx,A);break;case 11:if(B)W(rdx,A);break;case 12:sc();break;case 16:W(rdx,R[33]);break;case 18:W(rdx,R[32]);break;case 17:R[33]=A;break;case 19:R[32]=A;break;
  case 24:{int64_t q=(int64_t)(int32_t)A*(int32_t)B;R[32]=q;R[33]=q>>32;break;}case 25:{uint64_t q=(uint64_t)A*B;R[32]=q;R[33]=q>>32;break;}case 26:R[32]=(int32_t)A/(int32_t)B;R[33]=(int32_t)A%(int32_t)B;break;case 27:R[32]=A/B;R[33]=A%B;break;
  case 33:W(rdx,A+B);break;case 35:W(rdx,A-B);break;case 36:W(rdx,A&B);break;case 37:W(rdx,A|B);break;case 38:W(rdx,A^B);break;case 39:W(rdx,~(A|B));break;case 42:W(rdx,(int32_t)A<(int32_t)B);break;case 43:W(rdx,A<B);break;case 52:if(A==B)abort();break;case 15:break;default:goto bad;}break;
 case 1:if(rt==0)BR((int32_t)A<0);else if(rt==1)BR((int32_t)A>=0);else if(rt==17){BR((int32_t)A>=0);R[31]=pc+8;}else if(rt==16){BR((int32_t)A<0);R[31]=pc+8;}else goto bad;break;
 case 2:nn=(np&0xf0000000)|(w&0x3ffffff)<<2;break;case 3:R[31]=pc+8;nn=(np&0xf0000000)|(w&0x3ffffff)<<2;break;
 case 4:BR(A==B);break;case 5:BR(A!=B);break;case 6:BR((int32_t)A<=0);break;case 7:BR((int32_t)A>0);break;
 case 8:case 9:W(rt,ea);break;case 10:W(rt,(int32_t)A<im);break;case 11:W(rt,A<(uint32_t)im);break;case 12:W(rt,A&ui);break;case 13:W(rt,A|ui);break;case 14:W(rt,A^ui);break;case 15:W(rt,ui<<16);break;
 case 28:if(fn==2)W(rdx,A*B);else if(fn==32)W(rdx,A?__builtin_clz(A):32);else goto bad;break;
 case 31:if(fn==0)W(rt,(A>>sh)&(rdx==31?~0u:(1u<<(rdx+1))-1));else if(fn==4){uint32_t k=rdx-sh+1,m=(k==32?~0u:(1u<<k)-1)<<sh;W(rt,(B&~m)|(A<<sh&m));}else if(fn==32&&sh==16)W(rdx,(int8_t)B);else if(fn==32&&sh==24)W(rdx,(int16_t)B);else if(fn==32&&sh==2)W(rdx,(B&0xff00ff)<<8|(B>>8&0xff00ff));else goto bad;break;
 case 32:W(rt,(int8_t)*P(ea));break;case 36:W(rt,*P(ea));break;case 33:case 37:{if(ea&1)abort();uint16_t h;memcpy(&h,P(ea),2);W(rt,op==33?(uint32_t)(int16_t)h:h);break;}case 35:W(rt,rd4(ea));break;
 case 40:*P(ea)=B;break;case 41:{if(ea&1)abort();uint16_t h=B;memcpy(P(ea),&h,2);break;}case 43:if(ea&3){fprintf(stderr,"unaligned sw\n");abort();}memcpy(P(ea),&B,4);break;
 case 34:{uint32_t k=ea&3,m=rd4(ea&~3u);W(rt,(B&(0x00ffffffu>>(8*k)))|m<<(24-8*k));break;}case 38:{uint32_t k=ea&3,m=rd4(ea&~3u);W(rt,k?(B&(0xffffff00u<<(24-8*k)))|m>>(8*k):m);break;}
 case 42:{int k=ea&3;for(int i=0;i<=k;i++)*P(ea-i)=B>>(24-8*i);break;}case 46:{int k=ea&3;for(int i=0;i<4-k;i++)*P(ea+i)=B>>(8*i);break;}
 default:bad:fprintf(stderr,"bad op %08x at %x\n",w,pc);abort();}
 pc=np;np=nn;}}
