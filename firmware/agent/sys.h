/* Raw Linux system calls for MIPS32 little-endian, o32 ABI. No libc. */
#ifndef SYS_H
#define SYS_H
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32;
typedef unsigned long long u64;

/* These values differ from x86: they are the MIPS ones. */
#define O_RDONLY 0
#define O_WRONLY 1
#define O_RDWR 2
#define O_APPEND 0x0008
#define O_CREAT 0x0100
#define O_TRUNC 0x0200
#define AF_UNIX 1
#define AF_INET 2
#define SOCK_DGRAM 1
#define SOCK_STREAM 2
#define SOL_SOCKET 0xffff
#define SO_SNDTIMEO 0x1005
#define SO_RCVTIMEO 0x1006
#define MSG_NOSIGNAL 0x4000
#define MSG_DONTWAIT 0x40
#define SIOCADDRT 0x890B
#define SIOCDELRT 0x890C
#define LOCK_EX_NB 6
#define SEEK_SET 0
#define SEEK_END 2
#define EAGAIN 11
#define EEXIST 17

struct timeval { long sec, usec; };
struct timespec { long sec, nsec; };
struct sockaddr_in { u16 family; u16 port; u32 addr; u8 zero[8]; };
struct sockaddr_un { u16 family; char path[108]; };
struct rtentry {
    unsigned long pad1;
    struct sockaddr_in dst, gateway, genmask;
    u16 flags; short pad2;
    unsigned long pad3; void *pad4;
    short metric; char *dev;
    unsigned long mtu, window; u16 irtt;
};

static inline long sys5(long nr, long a, long b, long c, long d, long e) {
    register long v0 __asm__("$2") = nr;
    register long a0 __asm__("$4") = a;
    register long a1 __asm__("$5") = b;
    register long a2 __asm__("$6") = c;
    register long a3 __asm__("$7") = d;
    register long t0 __asm__("$8") = e;
    __asm__ volatile(
        ".set push\n.set noreorder\n"
        "addiu $sp, $sp, -32\n"
        "sw $8, 16($sp)\n"
        "syscall\n"
        "addiu $sp, $sp, 32\n"
        ".set pop\n"
        : "+r"(v0), "+r"(a3), "+r"(t0)
        : "r"(a0), "r"(a1), "r"(a2)
        : "$1", "$3", "$9", "$10", "$11", "$12", "$13", "$14", "$15", "$24", "$25", "hi", "lo", "memory");
    return a3 ? -v0 : v0; /* a3 is the error flag, v0 the positive errno */
}
#define S(n, a, b, c, d) sys5(4000 + (n), (long)(a), (long)(b), (long)(c), (long)(d), 0)

static inline void sys_exit(int c) { for (;;) S(1, c, 0, 0, 0); }
static inline long sys_read(int f, void *b, long n) { return S(3, f, b, n, 0); }
static inline long sys_fork(void) { return S(2, 0, 0, 0, 0); }
static inline long sys_unlink(const char *p) { return S(10, p, 0, 0, 0); }
static inline long sys_execve(const char *p, char **a, char **e) { return S(11, p, a, e, 0); }
static inline long sys_madvise(void *p, long n, int what) { return S(218, p, n, what, 0); }
static inline long sys_alarm(int s) { return S(27, s, 0, 0, 0); }
static inline long sys_sync(void) { return S(36, 0, 0, 0, 0); }
static inline long sys_rename(const char *a, const char *b) { return S(38, a, b, 0, 0); }
static inline long sys_fsync(int f) { return S(118, f, 0, 0, 0); }
static inline long sys_chmod(const char *p, int m) { return S(15, p, m, 0, 0); }
static inline long sys_write(int f, const void *b, long n) { return S(4, f, b, n, 0); }
static inline long sys_open(const char *p, int fl, int m) { return S(5, p, fl, m, 0); }
static inline long sys_close(int f) { return S(6, f, 0, 0, 0); }
static inline long sys_lseek(int f, long o, int w) { return S(19, f, o, w, 0); }
static inline long sys_mkdir(const char *p, int m) { return S(39, p, m, 0, 0); }
static inline long sys_ioctl(int f, long r, void *a) { return S(54, f, r, a, 0); }
static inline long sys_gettimeofday(struct timeval *t) { return S(78, t, 0, 0, 0); }
static inline long sys_settimeofday(struct timeval *t) { return S(79, t, 0, 0, 0); }
static inline long sys_flock(int f, int op) { return S(143, f, op, 0, 0); }
static inline long sys_nanosleep(struct timespec *t) { return S(166, t, 0, 0, 0); }
static inline long sys_accept(int f) { return S(168, f, 0, 0, 0); }
static inline long sys_bind(int f, void *a, int n) { return S(169, f, a, n, 0); }
static inline long sys_connect(int f, void *a, int n) { return S(170, f, a, n, 0); }
static inline long sys_getsockname(int f, void *a, int *n) { return S(172, f, a, n, 0); }
static inline long sys_listen(int f, int n) { return S(174, f, n, 0, 0); }
static inline long sys_recv(int f, void *b, long n) { return S(175, f, b, n, 0); }
static inline long sys_recv_now(int f, void *b, long n) { return S(175, f, b, n, MSG_DONTWAIT); }
static inline long sys_send(int f, const void *b, long n) { return S(178, f, b, n, MSG_NOSIGNAL); }
static inline long sys_setsockopt(int f, int l, int o, void *v, int n) { return sys5(4181, f, l, o, (long)v, n); }
static inline long sys_socket(int d, int t, int p) { return S(183, d, t, p, 0); }
static inline long sys_getdents64(int f, void *b, long n) { return S(219, f, b, n, 0); }
static inline long sys_statfs64(const char *p, u32 out[32]) { return S(255, p, 96, out, 0); }
static inline long sys_symlink(const char *to, const char *p) { return S(83, to, p, 0, 0); }
static inline long sys_readlink(const char *p, char *b, int n) { return S(85, p, b, n, 0); }
static inline long sys_sendmsg(int f, void *m) { return S(179, f, m, MSG_NOSIGNAL, 0); }
static inline long sys_eventfd(void) { return S(325, 0, 0x80, 0, 0); } /* 0x80: never wait */
static inline long sys_shmat(int id, u8 **at) { return sys5(4117, 21, id, 010000, (long)at, 0); } /* 010000: read only */
static inline long sys_clock_gettime(int c, struct timespec *t) { return S(263, c, t, 0, 0); }
#endif
