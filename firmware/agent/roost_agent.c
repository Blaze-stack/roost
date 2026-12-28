/* roost-agent: runs on the bird feeder camera (Ingenic T23, MIPS32 LE).
 *
 *  1. Keeps the camera off the internet. Two "unreachable" routes, 0.0.0.0/1 and 128.0.0.0/1,
 *     beat whatever default route the stock app adds. Only the local network and the single
 *     addresses this program opens for Roost can be reached.
 *  2. Talks to Roost: directly on the home network when Roost answers there, otherwise through
 *     Roost's own web address (url=) over HTTPS. Every request and every answer is signed with
 *     the camera's key, so orders and updates are only taken from the real Roost.
 *  3. Uploads new recordings, sends live video with sound while somebody is watching, plays what
 *     they say, restarts the camera and installs updates when Roost says so.
 *  4. Lets the camera sleep when nobody needs it, with its Wi-Fi chip waiting for Roost's call,
 *     tells Roost when the motion sensor sees something, and shows it what is on the SD card.
 *  5. Switches the light, sounds the siren and changes camera settings, by talking to the stock
 *     camera program on the camera itself (see "the stock camera program" below).
 *
 * usage: roost-agent [--trial] roost.conf [fallback.conf ...]   (the first readable file wins)
 * Exit codes: 3 another copy is running, 42 a new version waits in /tmp/roost-agent.new.
 * No libc: the camera has uClibc and no compiler, so this makes its own system calls.
 */
#include "sys.h"
#include <string.h>
#include <mbedtls/md.h>
#include <mbedtls/memory_buffer_alloc.h>
#include <mbedtls/sha256.h>
#include <mbedtls/ssl.h>
#include "certs.h"

#define VERSION "3.8"
#define CARD "/tmp/sdcard"
#define DCIM CARD "/DCIM"
#define SEEN_FILE CARD "/roost/uploaded.txt"
#define STATUS_FILE CARD "/roost/status.txt"
#define FW_PART CARD "/roost/firmware.part"
#define FW_MARK CARD "/roost/firmware.state"
#define FW_FILE CARD "/upgrade.fw"
#define NEW_AGENT "/tmp/roost-agent.new"
#define UPDATE_NOTE "/tmp/roost-update" /* what start.sh and the trial copy need to know */
#define MAX_CLIP (32 * 1024 * 1024)     /* Roost refuses larger bodies */
#define MAX_AGENT (1024 * 1024)
#define PART (128 * 1024)
#define SEEN_SLOTS 32768                /* power of two */
#define TRIAL_SECONDS 180
#define LAN_RETRY 120                   /* look for Roost at home this often while away */

/* ---- small helpers ------------------------------------------------------ */
static int len(const char *s) { return (int)strlen(s); }
static int same(const char *a, const char *b) { return !strcmp(a, b); }
static int starts(const char *s, const char *p) { while (*p) if (*s++ != *p++) return 0; return 1; }
static int digit(char c) { return c >= '0' && c <= '9'; }

struct buf { char *p; int n, cap; };
static void put(struct buf *b, const char *s) { while (*s && b->n < b->cap - 1) b->p[b->n++] = *s++; b->p[b->n] = 0; }
static void putu(struct buf *b, u32 v) {
    char t[11]; int i = 10; t[10] = 0;
    do t[--i] = '0' + v % 10, v /= 10; while (v);
    put(b, t + i);
}
static void puti(struct buf *b, int v) { if (v < 0) { put(b, "-"); putu(b, 0u - (u32)v); } else putu(b, v); }
/* Addresses are kept in network order, as they sit in memory. */
static void putip(struct buf *b, u32 a) { for (int i = 0; i < 4; i++) { if (i) put(b, "."); putu(b, (a >> (8 * i)) & 255); } }

static int parse_ip(const char *s, u32 *out) {
    u32 a = 0;
    for (int i = 0; i < 4; i++) {
        u32 v = 0; int d = 0;
        while (digit(*s) && d < 4) v = v * 10 + (*s++ - '0'), d++;
        if (!d || v > 255) return 0;
        a |= v << (8 * i);
        if (i < 3 && *s++ != '.') return 0;
    }
    if (*s) return 0;
    *out = a; return 1;
}
static int parse_int(const char *s, int def) {
    int v = 0, d = 0;
    while (digit(*s) && d < 9) v = v * 10 + (*s++ - '0'), d++;
    return d && !*s ? v : def;
}
static long parse_long(const char *s) { long v = 0; while (digit(*s)) v = v * 10 + (*s++ - '0'); return v; }
static u32 parse_hex(const char *s) {
    u32 v = 0;
    for (;; s++) {
        char c = *s;
        if (digit(c)) v = v << 4 | (u32)(c - '0');
        else if (c >= 'A' && c <= 'F') v = v << 4 | (u32)(c - 'A' + 10);
        else if (c >= 'a' && c <= 'f') v = v << 4 | (u32)(c - 'a' + 10);
        else return v;
    }
}
static int slurp(const char *path, char *b, int cap) {
    int f = sys_open(path, O_RDONLY, 0), n = 0, r;
    if (f < 0) return -1;
    while (n < cap - 1 && (r = sys_read(f, b + n, cap - 1 - n)) > 0) n += r;
    sys_close(f); b[n] = 0;
    return n;
}
static long now(void) { struct timespec t = {0, 0}; sys_clock_gettime(1, &t); return t.sec; }
static u32 now_ms(void) { struct timespec t = {0, 0}; sys_clock_gettime(1, &t); return (u32)t.sec * 1000u + (u32)(t.nsec / 1000000); }
static void nap_ms(int ms) { struct timespec t = {ms / 1000, ms % 1000 * 1000000L}; sys_nanosleep(&t); }
static void nap(int s) { struct timespec t = {s, 0}; sys_nanosleep(&t); }

static void hex(const u8 *d, int n, char *o) { for (int i = 0; i < n; i++) { *o++ = "0123456789abcdef"[d[i] >> 4]; *o++ = "0123456789abcdef"[d[i] & 15]; } *o = 0; }
static int unhex(const char *s, u8 *d, int n) {
    for (int i = 0; i < 2 * n; i++) {
        char c = s[i]; int v = digit(c) ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
        if (v < 0) return 0;
        d[i / 2] = (u8)(i & 1 ? d[i / 2] | v : v << 4);
    }
    return !s[2 * n];
}
static int spit(const char *path, const char *d, int n) { /* write a small file; 0 on success */
    int f = sys_open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (f < 0) return f;
    int r = sys_write(f, d, n) == n ? sys_fsync(f) : -28;
    sys_close(f);
    return r;
}
static int exists(const char *p) { int f = sys_open(p, O_RDONLY, 0); if (f >= 0) sys_close(f); return f >= 0; }
static void randoms(u8 *b, int n) {
    int f = sys_open("/dev/urandom", O_RDONLY, 0);
    if (f < 0 || sys_read(f, b, n) != n) sys_exit(9); /* nothing here is safe without it */
    sys_close(f);
}
static int file_sha(const char *path, u8 out[32]) { /* size, or negative */
    static u8 t[16384]; mbedtls_sha256_context h; int f = sys_open(path, O_RDONLY, 0), r, n = 0;
    if (f < 0) return f;
    mbedtls_sha256_init(&h); mbedtls_sha256_starts(&h, 0);
    while ((r = sys_read(f, t, sizeof t)) > 0) { mbedtls_sha256_update(&h, t, r); n += r; }
    mbedtls_sha256_finish(&h, out); sys_close(f);
    return r < 0 ? r : n;
}
/* Runs a stock program and waits. */
static void run(const char *path) {
    char *a[] = {(char *)"sh", (char *)path, 0}, *e[] = {(char *)"PATH=/system/bin:/bin:/sbin:/usr/bin:/usr/sbin", (char *)"LD_LIBRARY_PATH=/system/lib:/usr/lib", 0};
    if (sys_fork() == 0) { sys_execve("/bin/sh", a, e); sys_exit(127); }
}

/* Hands memory back that was only needed for a moment. The camera has very little, and its own program none to
 * spare. The next use finds zeros. */
static void give_back(void *p, u32 n) {
    u32 a = ((u32)p + 4095) & ~4095u, e = ((u32)p + n) & ~4095u;
    if (e > a) sys_madvise((void *)a, e - a, 4); /* MADV_DONTNEED */
}

/* ---- settings ------------------------------------------------------------ */
/* Where Roost says it is at home, when that has changed since the files on the card were made. */
#define HOME_FILE "/config/roost/home"
struct conf {
    u32 server; int port, clips, block, backfill, sub, haskey, cport;
    u8 key[32]; char host[129], camera[49], ssid[65], pass[65];
};
static struct conf C; static char g_home[24]; /* the address in use from HOME_FILE */
static u32 key_mark(const u8 *k) { u32 h = 2166136261u; for (int i = 0; i < 32; i++) h = (h ^ k[i]) * 16777619u; return h; }
static int parse_home(char *s, u32 *ip, int *port) { /* address:port */
    char *p = strchr(s, ':'); if (!p) return 0;
    *p = 0; int ok = parse_ip(s, ip); *p = ':'; *port = parse_int(p + 1, 0);
    return ok && *port > 0 && *port < 65535;
}

static void unhex_text(const char *s, char *d, int cap) { /* written as hex, so that any character is fine */
    int n = len(s) / 2;
    if (n >= cap || len(s) != 2 * n || !unhex(s, (u8 *)d, n)) n = 0;
    d[n] = 0;
}

static int load_conf(int n, char **paths) {
    static char t[4096];
    struct conf c; memset(&c, 0, sizeof c);
    c.port = 8787; c.clips = 1; c.block = 1; c.sub = 1; c.cport = 443;
    memcpy(c.camera, "birdfeeder", 11);
    int got = -1;
    for (int i = 0; i < n && got < 0; i++) got = slurp(paths[i], t, sizeof t);
    if (got < 0) return 0;
    char *p = t;
    if (starts(p, "\xef\xbb\xbf")) p += 3; /* Notepad's byte order mark */
    while (*p) {
        char *line = p, *eq = 0, *e;
        while (*p && *p != '\n') { if (*p == '=' && !eq) eq = p; p++; }
        e = p; if (*p) p++;
        while (e > line && (e[-1] == '\r' || e[-1] == ' ' || e[-1] == '\t')) e--;
        *e = 0;
        while (*line == ' ' || *line == '\t') line++;
        if (*line == '#' || !eq || eq < line || eq >= e) continue;
        char *v = eq + 1, *k = eq;
        while (k > line && k[-1] == ' ') k--;
        *k = 0;
        while (*v == ' ') v++;
        if (same(line, "server")) { if (!parse_ip(v, &c.server)) c.server = 0; }
        else if (same(line, "port")) c.port = parse_int(v, 8787);
        else if (same(line, "key")) c.haskey = unhex(v, c.key, 32);
        else if (same(line, "upload_clips")) c.clips = !same(v, "0");
        else if (same(line, "block_internet")) c.block = !same(v, "0");
        else if (same(line, "wifi_name")) unhex_text(v, c.ssid, sizeof c.ssid);
        else if (same(line, "wifi_password")) unhex_text(v, c.pass, sizeof c.pass);
        else if (same(line, "backfill")) c.backfill = same(v, "1");
        else if (same(line, "live_quality")) c.sub = !same(v, "high");
        else if (same(line, "url")) { /* https://name[:port] only: this path crosses the internet */
            int j = 0;
            if (!starts(v, "https://")) continue;
            for (v += 8; *v && *v != '/' && *v != ':' && j < 128; v++) c.host[j++] = *v;
            c.host[j] = 0;
            if (*v == ':') { char *q = ++v; while (digit(*q)) q++; *q = 0; c.cport = parse_int(v, 443); }
        } else if (same(line, "camera")) {
            int j = 0; /* goes into JSON, so keep only plain characters */
            for (; *v && j < 48; v++) if (*v >= 32 && *v < 127 && *v != '"' && *v != '\\') c.camera[j++] = *v;
            c.camera[j] = 0;
        }
    }
    /* "<mark of the key> <address>:<port>", so another Roost's card is not led astray */
    char h[40]; u32 ip; int port;
    g_home[0] = 0;
    if (slurp(HOME_FILE, h, sizeof h) > 9 && h[8] == ' ' && (h[8] = 0, parse_hex(h) == key_mark(c.key)) && len(h + 9) < (int)sizeof g_home && parse_home(h + 9, &ip, &port)) {
        c.server = ip; c.port = port; memcpy(g_home, h + 9, len(h + 9) + 1);
    }
    C = c;
    return 1;
}

/* ---- keeping the camera off the internet ------------------------------------ */
#define RTF_UP 1
#define RTF_GATEWAY 2
#define RTF_HOST 4
#define RTF_REJECT 0x200
#define HALF 0x80u /* 128.0.0.0 in network order */
#define ALL 0xffffffffu
static u32 g_gw, g_cloud, g_cloud2, g_kept, g_dns, g_open[8]; /* g_kept: the web address the chip has */ static int g_blocked;

static int route_dev(int add, u32 dst, u32 mask, u32 gw, int flags, char *dev) {
    struct rtentry r; memset(&r, 0, sizeof r); r.dev = dev;
    r.dst.family = r.gateway.family = r.genmask.family = AF_INET;
    r.dst.addr = dst; r.genmask.addr = mask; r.gateway.addr = gw; r.flags = (u16)flags;
    int s = sys_socket(AF_INET, SOCK_DGRAM, 0);
    if (s < 0) return s;
    int e = sys_ioctl(s, add ? SIOCADDRT : SIOCDELRT, &r);
    sys_close(s);
    return e;
}

/* Puts the block in place and opens single addresses: Roost at home, Roost's web address, and a
 * name server while one is being asked. Addresses no longer needed are closed again. */
static int route(int add, u32 dst, u32 mask, u32 gw, int flags) { return route_dev(add, dst, mask, gw, flags, 0); }

/* The stock video server answers anyone on the same network, without a password. This program asks it from
 * inside the camera, so nobody else needs it: refuse to answer the network, except for the router, Roost and
 * the name server. Two halves again, because they win over the network's own route. If the connection
 * to Roost is lost with it, it is opened again. */
static u32 swap(u32 a) { return a << 24 | (a & 0xff00) << 8 | (a >> 8 & 0xff00) | a >> 24; }
static int g_shut, shut_done; static u32 shut_net, shut_mask; static long shut_retry; /* g_shut: Roost wants it */
static u32 upper_half(void) { u32 m = swap(shut_mask); return swap(swap(shut_net) | (m & (~m + 1))); }
static void lan_open(void) {
    if (!shut_done) return;
    route(0, shut_net, shut_mask, 0, RTF_UP | RTF_REJECT); route(0, upper_half(), shut_mask, 0, RTF_UP | RTF_REJECT);
    shut_done = 0;
}
static void lan_shut(u32 net, u32 mask, char *dev, const u32 *keep, int n) {
    u32 half = swap(mask); half |= half >> 1; half = swap(half);
    if (shut_done && (shut_net != net || shut_mask != half)) lan_open();
    for (int i = 0; i < n; i++) if (keep[i] && (keep[i] & mask) == net) route_dev(1, keep[i], ALL, 0, RTF_UP | RTF_HOST, dev);
    if (shut_done) return;
    shut_net = net; shut_mask = half; shut_done = 1;
    for (int again = 1; route(1, shut_net, half, 0, RTF_UP | RTF_REJECT) | route(1, upper_half(), half, 0, RTF_UP | RTF_REJECT); again--) {
        lan_open(); /* they may still be there from the version before an update */
        if (!again) { shut_retry = now() + 600; return; }
        shut_done = 1;
    }
}

static void guard(void) {
    static char t[8192], dev[16]; u32 net[4], mask[4]; char devs[4][16]; int nets = 0;
    u32 want[4], via[4]; int nw = 0, lo = 0, hi = 0, onlan[4];
    if (slurp("/proc/net/route", t, sizeof t) < 0) return;
    if (C.server) want[nw++] = C.server;
    if (g_cloud) want[nw++] = g_cloud;
    if (g_cloud2) want[nw++] = g_cloud2;
    if (g_dns) want[nw++] = g_dns;
    for (int i = 0; i < nw; i++) via[i] = 0, onlan[i] = 0;
    g_gw = 0;
    char *p = t;
    while (*p && *p != '\n') p++;
    while (*p) {
        char *f[8]; int n = 0; p++;
        while (*p && *p != '\n') {
            while (*p == '\t' || *p == ' ') p++;
            if (!*p || *p == '\n') break;
            if (n < 8) f[n++] = p;
            while (*p && *p != '\t' && *p != ' ' && *p != '\n') p++;
        }
        if (n < 8) continue;
        u32 d = parse_hex(f[1]), g = parse_hex(f[2]), fl = parse_hex(f[3]), m = parse_hex(f[7]);
        if (fl & RTF_REJECT) { if (m == HALF) { if (d == 0) lo = 1; if (d == HALF) hi = 1; } continue; }
        if (!m) { if (fl & RTF_GATEWAY) g_gw = g; continue; }
        if (!g && m != ALL && m != HALF && nets < 4) {
            int k = 0; while (k < 15 && f[0][k] > 32) { devs[nets][k] = f[0][k]; k++; }
            devs[nets][k] = 0; net[nets] = d; mask[nets++] = m;
        }
        for (int i = 0; i < nw; i++) {
            if (m == ALL && d == want[i] && g) via[i] = g;
            else if ((want[i] & m) == d && m != HALF) onlan[i] = 1;
        }
    }
    if (C.block) {
        if (!lo) lo = route(1, 0, HALF, 0, RTF_UP | RTF_REJECT) == 0;
        if (!hi) hi = route(1, HALF, HALF, 0, RTF_UP | RTF_REJECT) == 0;
    } else {
        if (lo) route(0, 0, HALF, 0, RTF_UP | RTF_REJECT);
        if (hi) route(0, HALF, HALF, 0, RTF_UP | RTF_REJECT);
        lo = hi = 0;
    }
    g_blocked = lo && hi;
    for (int j = 0; j < 8; j++) {
        int keep = 0;
        for (int i = 0; i < nw; i++) keep |= g_open[j] == want[i];
        if (g_open[j] && !(keep && C.block)) { route(0, g_open[j], ALL, 0, RTF_UP | RTF_HOST); g_open[j] = 0; }
    }
    if (C.block) for (int i = 0; i < nw; i++) {
        if (onlan[i] || !g_gw || via[i] == g_gw) continue;
        if (via[i]) route(0, want[i], ALL, via[i], RTF_UP | RTF_GATEWAY | RTF_HOST);
        if (route(1, want[i], ALL, g_gw, RTF_UP | RTF_GATEWAY | RTF_HOST) == 0) {
            int j = 0;
            while (j < 7 && g_open[j] && g_open[j] != want[i]) j++;
            g_open[j] = want[i];
        }
    }
    if (!C.block || !g_shut || now() < shut_retry) lan_open();
    else for (int i = 0; i < nets; i++) if (g_gw && (g_gw & mask[i]) == net[i] && swap(mask[i]) < 0xfffffffcu) {
        u32 keep[5] = {g_gw}; memcpy(keep + 1, want, (unsigned)nw * 4); memcpy(dev, devs[i], 16);
        lan_shut(net[i], mask[i], dev, keep, nw + 1);
    }
}

/* ---- finding Roost's web address ---------------------------------------------- */
static int dial(int type, u32 ip, int port, int wait) {
    struct sockaddr_in a; struct timeval to = {wait, 0}; memset(&a, 0, sizeof a);
    a.family = AF_INET; a.port = (u16)((port & 255) << 8 | port >> 8); a.addr = ip;
    int s = sys_socket(AF_INET, type, 0), e;
    if (s < 0) return s;
    sys_setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, &to, sizeof to); /* also bounds connect() */
    sys_setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &to, sizeof to);
    if ((e = sys_connect(s, &a, sizeof a)) < 0) { sys_close(s); return e; }
    return s;
}

/* A web address often has several. This program always uses the lowest one and leaves the highest to the
 * camera's Wi-Fi chip (*last): the chip keeps everything that comes from the address and port it was
 * given for itself, so sharing one would cut this program off. */
#define order_of swap
static u32 ask_dns(u32 server, const char *name, u32 *last) {
    u32 low = 0, high = 0;
    u8 q[512]; int n = 12, r;
    memset(q, 0, 12); randoms(q, 2); q[2] = 1; q[5] = 1;
    for (const char *p = name; *p; ) {
        int l = 0; while (p[l] && p[l] != '.') l++;
        if (!l || l > 63 || n + l > 250) return 0;
        q[n++] = (u8)l; memcpy(q + n, p, l); n += l; p += l; if (*p) p++;
    }
    q[n++] = 0; q[n++] = 0; q[n++] = 1; q[n++] = 0; q[n++] = 1;
    int s = dial(SOCK_DGRAM, server, 53, 3), qlen = n;
    if (s < 0) return 0;
    u8 id0 = q[0], id1 = q[1];
    r = sys_send(s, q, n) == n ? sys_recv(s, q, sizeof q) : -1;
    sys_close(s);
    if (r < qlen || q[0] != id0 || q[1] != id1 || !(q[2] & 128) || (q[3] & 15)) return 0;
    int answers = q[6] << 8 | q[7];
    for (n = qlen; answers-- > 0; ) {
        while (n < r && q[n] && q[n] < 192) n += q[n] + 1;
        n += n < r && q[n] >= 192 ? 2 : 1;
        if (n + 10 > r) return 0;
        int type = q[n] << 8 | q[n + 1], l = q[n + 8] << 8 | q[n + 9];
        n += 10;
        if (n + l > r) return 0;
        if (type == 1 && l == 4) {
            u32 a; memcpy(&a, q + n, 4);
            if (!low || order_of(a) < order_of(low)) low = a;
            if (!high || order_of(a) > order_of(high)) high = a;
        }
        n += l;
    }
    if (!low) return 0;
    if (high == low) high = 0;
    if (high && low == g_kept) { low = high; high = g_kept; } /* the chip has this one already */
    *last = high;
    return low;
}

static void find_cloud(void) {
    static char t[1024]; u32 s[6], a = 0; int n = 0;
    if (parse_ip(C.host, &a)) { g_cloud = a; guard(); return; }
    if (slurp("/etc/resolv.conf", t, sizeof t) > 0)
        for (char *p = t; (p = strstr(p, "nameserver ")) && n < 3; ) {
            char w[16]; int i = 0; p += 11;
            while ((digit(*p) || *p == '.') && i < 15) w[i++] = *p++;
            w[i] = 0; if (parse_ip(w, &s[n])) n++;
        }
    if (g_gw) s[n++] = g_gw;
    parse_ip("1.1.1.1", &s[n++]); parse_ip("8.8.8.8", &s[n++]);
    for (int i = 0; i < n && !a; i++) { g_dns = s[i]; guard(); a = ask_dns(s[i], C.host, &g_cloud2); }
    g_dns = 0; if (a) g_cloud = a;
    guard();
}

/* ---- one connection to Roost, plain at home or HTTPS outside --------------------- */
static struct { int fd, up; } L = {-1, 0};
static int g_cloudy;                  /* 1 = using the web address */
static u32 g_ip; static int g_http;   /* own address; last HTTP status or a negative error */
static mbedtls_ssl_context ssl; static mbedtls_ssl_config tls;
static mbedtls_x509_crt roots;
#define E_TLS (-900)
#define E_CERT (-901)
#define E_SIGN (-902)
#define E_NAME (-903)

static int rng(void *x, u8 *b, size_t n) { (void)x; randoms(b, (int)n); return 0; }
static int bio_send(void *x, const u8 *b, size_t n) { (void)x; int r = sys_send(L.fd, b, (long)n); return r > 0 ? r : MBEDTLS_ERR_SSL_TIMEOUT; }
static int bio_recv(void *x, u8 *b, size_t n) { (void)x; int r = sys_recv(L.fd, b, (long)n); return r >= 0 ? r : MBEDTLS_ERR_SSL_TIMEOUT; }

static void tls_setup(void) {
    static u8 heap[160 * 1024] __attribute__((aligned(8)));
    mbedtls_memory_buffer_alloc_init(heap, sizeof heap);
    mbedtls_x509_crt_init(&roots); mbedtls_ssl_config_init(&tls); mbedtls_ssl_init(&ssl);
    for (unsigned i = 0; i < sizeof ROOTS / sizeof *ROOTS; i++) mbedtls_x509_crt_parse_der_nocopy(&roots, ROOTS[i].der, ROOTS[i].len);
    mbedtls_ssl_config_defaults(&tls, MBEDTLS_SSL_IS_CLIENT, MBEDTLS_SSL_TRANSPORT_STREAM, MBEDTLS_SSL_PRESET_DEFAULT);
    /* Expiry dates are not checked: the camera may wake up without a clock. The issuer, the name
     * and the signatures are, and Roost also has to prove that it holds the camera's key. */
    mbedtls_ssl_conf_authmode(&tls, MBEDTLS_SSL_VERIFY_REQUIRED);
    mbedtls_ssl_conf_ca_chain(&tls, &roots, 0);
    mbedtls_ssl_conf_rng(&tls, rng, 0);
}

static void hangup(void) {
    if (L.fd < 0) return;
    if (g_cloudy) { if (L.up) mbedtls_ssl_close_notify(&ssl); mbedtls_ssl_free(&ssl); mbedtls_ssl_init(&ssl); }
    sys_close(L.fd); L.fd = -1; L.up = 0;
}

static int connect_roost(void) {
    if (!g_cloudy) {
        if (!C.server) return E_NAME;
        L.fd = dial(SOCK_STREAM, C.server, C.port, 3);
    } else {
        if (!C.host[0]) return E_NAME;
        if (!g_cloud) find_cloud();
        if (!g_cloud) return E_NAME;
        L.fd = dial(SOCK_STREAM, g_cloud, C.cport, 10);
    }
    if (L.fd < 0) { int e = L.fd; L.fd = -1; if (g_cloudy) g_cloud = 0; return e; }
    struct timeval to = {120, 0}; /* giving up on a clip too early would upload it twice */
    struct sockaddr_in me; int l = sizeof me;
    if (sys_getsockname(L.fd, &me, &l) >= 0) g_ip = me.addr;
    if (g_cloudy) {
        int r = mbedtls_ssl_setup(&ssl, &tls);
        if (!r) r = mbedtls_ssl_set_hostname(&ssl, C.host);
        mbedtls_ssl_set_bio(&ssl, 0, bio_send, bio_recv, 0);
        if (!r) r = mbedtls_ssl_handshake(&ssl);
        if (r) { int bad = r == MBEDTLS_ERR_X509_CERT_VERIFY_FAILED; g_cloud = 0; hangup(); return bad ? E_CERT : E_TLS; }
    }
    sys_setsockopt(L.fd, SOL_SOCKET, SO_RCVTIMEO, &to, sizeof to);
    L.up = 1;
    return 0;
}

static int tx(const void *d, int n) {
    const u8 *b = d;
    while (n > 0) {
        int r = g_cloudy ? mbedtls_ssl_write(&ssl, b, n) : sys_send(L.fd, b, n);
        if (r <= 0) return r ? (g_cloudy ? E_TLS : r) : -32;
        b += r; n -= r;
    }
    return 0;
}
static int rx(void *b, int n) {
    int r = g_cloudy ? mbedtls_ssl_read(&ssl, b, n) : sys_recv(L.fd, b, n);
    return r < 0 ? (g_cloudy ? (r == MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY ? 0 : E_TLS) : r) : r;
}

/* ---- signed requests ---------------------------------------------------------------- */
static u8 R[PART + 8192]; static int Rn; /* the last answer, always followed by a 0 */
static long g_skew;                      /* Roost's clock minus ours */
static long wall(void) { struct timeval t = {0, 0}; sys_gettimeofday(&t); return t.sec; }

static void sign(const char *text, int n, char out[65]) {
    u8 m[32]; mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), C.key, 32, (const u8 *)text, n, m);
    hex(m, 32, out);
}
/* Value of a header, name given in lower case with its colon. */
static const char *header(const char *h, const char *name) {
    for (; *h; h++) {
        if (*h != '\n') continue;
        const char *p = h + 1, *q = name;
        while (*q && (*p >= 'A' && *p <= 'Z' ? *p + 32 : *p) == *q) p++, q++;
        if (!*q) { while (*p == ' ') p++; return p; }
    }
    return 0;
}

/* Reads the answer into R. Returns the HTTP status; *sig gets the signature or an empty string. */
static int answer(char sig[65]) {
    static char h[4096]; int n = 0, r, code, want = -1, chunked = 0, closes;
    sig[0] = 0; Rn = 0;
    char *end = 0;
    while (!end) {
        if (n >= (int)sizeof h - 1) return -71;
        r = rx(h + n, (int)sizeof h - 1 - n);
        if (r <= 0) return r ? r : -104;
        n += r; h[n] = 0; end = strstr(h, "\r\n\r\n");
    }
    if (!starts(h, "HTTP/1.") || n < 13) return -71;
    code = (h[9] - '0') * 100 + (h[10] - '0') * 10 + h[11] - '0';
    int body = (int)(end - h) + 4, have = n - body;
    end[2] = 0;
    const char *v = header(h, "content-length:");
    if (v) for (want = 0; digit(*v) && want < 100000000; v++) want = want * 10 + *v - '0';
    if ((v = header(h, "transfer-encoding:"))) chunked = (*v | 32) == 'c';
    v = header(h, "connection:");
    closes = h[7] == '0' || (v && (*v | 32) == 'c');
    if ((v = header(h, "x-roost-sign:"))) { int i = 0; while (i < 64 && v[i] > 32) sig[i] = v[i], i++; sig[i] = 0; }
    if (have > (int)sizeof R - 1) return -71;
    memcpy(R, h + body, have); Rn = have;
    if (!chunked) {
        while (want < 0 || Rn < want) {
            if (Rn >= (int)sizeof R - 1) { if (want < 0 || want > Rn) return -71; }
            int room = (int)sizeof R - 1 - Rn; if (want >= 0 && want - Rn < room) room = want - Rn;
            r = rx(R + Rn, room);
            if (r < 0) return r;
            if (!r) { if (want >= 0) return -104; closes = 1; break; }
            Rn += r;
        }
    } else { /* decoded in place */
        int in = 0, out = 0;
        for (;;) {
            u8 *nl;
            while (!(nl = (u8 *)strstr((char *)R + in, "\r\n"))) {
                if (Rn >= (int)sizeof R - 1 || (r = rx(R + Rn, (int)sizeof R - 1 - Rn)) <= 0) return -71;
                Rn += r; R[Rn] = 0;
            }
            int sz = (int)parse_hex((char *)R + in), at = (int)(nl - R) + 2;
            if (sz < 0 || sz > PART + 4096) return -71;
            while (Rn < at + sz + 2) { if (Rn >= (int)sizeof R - 1 || (r = rx(R + Rn, (int)sizeof R - 1 - Rn)) <= 0) return -71; Rn += r; R[Rn] = 0; }
            memmove(R + out, R + at, sz); out += sz; in = at + sz + 2;
            if (!sz) break;
        }
        Rn = out;
    }
    R[Rn] = 0;
    if (closes) hangup();
    return code;
}

/* Sends one request. The body is `size` bytes at `body`, or from the open file `file`.
 * Returns the HTTP status only if the answer was signed by Roost; otherwise a negative error,
 * or the plain status of an unsigned refusal, in which case the content of R must not be used. */
static int file_from; /* where in the file to start */
static int ask_once(const char *path, const void *body, int size, int file) {
    static char io[16384], line[512];
    u8 d[32]; char sum[65], sig[65], nonce[33], ok[65]; int e, r, left;
    mbedtls_sha256_context s;
    randoms(d, 16); hex(d, 16, nonce);
    mbedtls_sha256_init(&s); mbedtls_sha256_starts(&s, 0);
    if (file < 0) mbedtls_sha256_update(&s, body, size);
    else {
        sys_lseek(file, file_from, SEEK_SET);
        for (left = size; left > 0; left -= r) {
            r = sys_read(file, io, left < (int)sizeof io ? left : (int)sizeof io);
            if (r <= 0) return -5;
            mbedtls_sha256_update(&s, (u8 *)io, r);
        }
        sys_lseek(file, file_from, SEEK_SET);
    }
    mbedtls_sha256_finish(&s, d); hex(d, 32, sum);
    struct buf b = {line, 0, sizeof line};
    u32 t = (u32)(wall() + g_skew);
    put(&b, "request\n"); put(&b, path); put(&b, "\n"); putu(&b, t); put(&b, "\n"); put(&b, nonce); put(&b, "\n"); put(&b, sum);
    sign(line, b.n, sig);
    if (L.fd < 0 && (e = connect_roost()) < 0) return e;
    struct buf h = {io, 0, sizeof io};
    put(&h, "POST "); put(&h, path); put(&h, " HTTP/1.1\r\nHost: ");
    if (g_cloudy) put(&h, C.host); else { putip(&h, C.server); put(&h, ":"); putu(&h, C.port); }
    put(&h, "\r\nUser-Agent: RoostCamera/" VERSION "\r\nContent-Type: application/octet-stream\r\nContent-Length: "); putu(&h, size);
    put(&h, "\r\nX-Roost-Time: "); putu(&h, t); put(&h, "\r\nX-Roost-Nonce: "); put(&h, nonce);
    put(&h, "\r\nX-Roost-Body: "); put(&h, sum); put(&h, "\r\nX-Roost-Sign: "); put(&h, sig); put(&h, "\r\n\r\n");
    e = tx(io, h.n);
    if (e >= 0 && file < 0) e = tx(body, size);
    else for (left = size; e >= 0 && left > 0; left -= r) {
        r = sys_read(file, io, left < (int)sizeof io ? left : (int)sizeof io);
        if (r <= 0) { hangup(); return -5; } /* the file shrank or the card was pulled */
        e = tx(io, r);
    }
    if (e >= 0) e = answer(sig);
    if (e < 0) { hangup(); return e; }
    mbedtls_sha256(R, Rn, d, 0); hex(d, 32, sum);
    b.n = 0;
    put(&b, "answer\n"); put(&b, nonce); put(&b, "\n"); putu(&b, e); put(&b, "\n"); put(&b, sum);
    sign(line, b.n, ok);
    int diff = len(sig) != 64;
    for (int i = 0; i < 64 && !diff; i++) diff |= sig[i] ^ ok[i];
    if (diff) { hangup(); return e == 200 || e == 409 ? E_SIGN : e; } /* both are acted on */
    return e;
}

/* First value of "name=" in the answer, up to the end of the line. */
static int field(const char *name, char *out, int cap) {
    const char *p = (char *)R; int n = len(name), i = 0;
    while (*p) {
        if (!strncmp(p, name, n) && p[n] == '=') { for (p += n + 1; *p && *p != '\n' && i < cap - 1; ) out[i++] = *p++; out[i] = 0; return 1; }
        while (*p && *p != '\n') p++;
        if (*p) p++;
    }
    out[0] = 0; return 0;
}

static int ask(const char *path, const void *body, int size, int file) {
    int was_open = L.fd >= 0, e = ask_once(path, body, size, file); char v[24];
    /* A kept connection may have been closed in the meantime. */
    if (was_open && (e == -104 || e == -32 || e == E_TLS)) e = ask_once(path, body, size, file);
    if (e == 409 && field("time", v, sizeof v)) { /* signed: "your clock is off, it is ..." */
        g_skew = parse_long(v) - wall();
        e = ask_once(path, body, size, file);
    }
    return g_http = e;
}

/* ---- the stock camera program ----------------------------------------------------------------
 * dev_app keeps trying to reach VicoHome's remote-viewing service (addx_webrtc) at IPC. That service
 * is switched off here, so this program can take its place for a moment and send the same requests
 * the VicoHome app's buttons end up as. Frames are a 16-byte header and a payload:
 *     u16 0xa4c0, u8 2, u8 16, u16 type, u16 flags, u32 number, u32 payload size
 * flags: 1 request, 2 answer, 4 notice, 0x40 set by the service. Answers start with i32 status, value.
 * The connection stays open while the light is on, because dev_app cleans up when it is lost.
 *
 * Settings go through dev_app's own maintenance socket, like the camera's "cmdline" tool does:
 * "protobufcfg <name> <value>" stores a setting. The program reads most of them only when it starts.
 */
#define IPC "/tmp/addx_webrtc_ipc.sock"
#define CMDLINE "/tmp/debug_socket"
#define OP_LIGHT 0x710       /* u32: 2 = on. (1 forces infrared; "back to the night setting" is the next one) */
#define OP_LIGHT_AUTO 0x711
#define OP_SIREN 0x712
#define LIGHT_SECONDS 600    /* never leave the light on: it empties the battery */
#define E_CONTROL (-9001)
static int D = -1, g_light; static long light_until, ipc_until; static u32 ipc_number;
static u8 ib[2048]; static int ib_n, ib_skip;

static int unix_socket(const char *path, struct sockaddr_un *a) {
    memset(a, 0, sizeof *a); a->family = AF_UNIX; memcpy(a->path, path, len(path));
    return sys_socket(AF_UNIX, SOCK_STREAM, 0);
}
static void ipc_close(void) { if (D >= 0) sys_close(D); D = -1; g_light = 0; ib_n = ib_skip = 0; }

static int ipc_open(void) {
    struct sockaddr_un a; struct timeval to = {8, 0}; int s;
    if (D >= 0) return 0;
    if ((s = unix_socket(IPC, &a)) < 0) return s;
    sys_unlink(IPC);
    if (sys_bind(s, &a, sizeof a) >= 0 && sys_listen(s, 1) >= 0) {
        sys_chmod(IPC, 0600);
        sys_setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &to, sizeof to); /* dev_app tries every five seconds at most */
        D = sys_accept(s);
    }
    sys_close(s); sys_unlink(IPC);
    if (D < 0) { D = -1; return E_CONTROL; }
    to.sec = 3; sys_setsockopt(D, SOL_SOCKET, SO_SNDTIMEO, &to, sizeof to);
    ib_n = ib_skip = 0;
    return 0;
}
static int ipc_send(int type, int flags, u32 number, const void *p, int n) {
    u8 f[16 + 16] = {0xc0, 0xa4, 2, 16, (u8)type, (u8)(type >> 8), (u8)flags, 0};
    memcpy(f + 8, &number, 4); memcpy(f + 12, &n, 4); if (n) memcpy(f + 16, p, n);
    return sys_send(D, f, 16 + n) == 16 + n ? 0 : -1;
}
/* Reads what has arrived, without waiting. Returns 1 when the answer to `number` was in it, -1 when
 * the connection is gone. dev_app's own requests get "not supported", so it never waits for us. */
static int ipc_read(u32 number, int *status) {
    int r = sys_recv_now(D, ib + ib_n, sizeof ib - ib_n), got = 0;
    if (r == 0 || (r < 0 && r != -EAGAIN)) return -1;
    if (r > 0) ib_n += r;
    for (;;) {
        if (ib_skip) { int k = ib_skip < ib_n ? ib_skip : ib_n; ib_n -= k; ib_skip -= k; memmove(ib, ib + k, ib_n); if (ib_skip) break; }
        if (ib_n < 16) break;
        int type = ib[4] | ib[5] << 8, flags = ib[6], n; u32 nr;
        memcpy(&nr, ib + 8, 4); memcpy(&n, ib + 12, 4);
        if (ib[0] != 0xc0 || ib[1] != 0xa4 || ib[2] != 2 || ib[3] != 16 || n < 0 || n > 0x40000) return -1;
        int need = 16 + (n < 12 ? n : 12); /* the interesting part of any frame */
        if (ib_n < need) break;
        if (flags & 2) { if (nr == number) { got = 1; *status = -1; if (n >= 4) memcpy(status, ib + 16, 4); } }
        else if (flags & 1) { int no[3] = {-38, 0, 0}; if (ipc_send(type, 2, nr, no, 12) < 0) return -1; }
        ib_skip = 16 + n;
    }
    return got;
}
static int ipc_do(int type, const void *p, int n) {
    int status = -1, r = 0;
    for (int tries = 0; tries < 2; tries++) {
        if (ipc_open() < 0) return E_CONTROL;
        u32 number = ++ipc_number;
        if (ipc_send(type, 0x41, number, p, n) == 0)
            for (int i = 0; i < 40 && (r = ipc_read(number, &status)) == 0; i++) nap_ms(100);
        if (r > 0) { ipc_until = now() + 30; return status; }
        ipc_close(); /* the camera program was restarted, or does not answer: once more from the start */
    }
    return E_CONTROL;
}
static int light(int on) {
    u32 v = 2; int e = on ? ipc_do(OP_LIGHT, &v, 4) : ipc_do(OP_LIGHT_AUTO, 0, 0);
    if (e == 0) { g_light = on; light_until = now() + LIGHT_SECONDS; }
    return e;
}
/* Called about once a second, also during live video. */
static void ipc_tend(void) {
    int s;
    if (D < 0) return;
    if (ipc_read(0, &s) < 0) { ipc_close(); return; }
    if (g_light && now() >= light_until) light(0);
    if (!g_light && now() >= ipc_until) ipc_close();
}

static int command(const char *text) { /* one line to the maintenance socket, for example "ss " */
    struct sockaddr_un a; int s = unix_socket(CMDLINE, &a), e = E_CONTROL;
    if (s < 0) return s;
    if (sys_connect(s, &a, sizeof a) >= 0 && sys_send(s, text, len(text)) == len(text)) { e = 0; nap_ms(500); }
    sys_close(s);
    return e;
}

/* list: name=value,name=value ... Checked again here, although it comes from a signed answer. */
static int store_settings(const char *list) {
    struct sockaddr_un a; char c[96]; int s = unix_socket(CMDLINE, &a), e = 0;
    if (s < 0) return s;
    if (sys_connect(s, &a, sizeof a) < 0) { sys_close(s); return E_CONTROL; }
    while (*list && !e) {
        struct buf b = {c, 0, sizeof c}; int eq = 0, digits = 0;
        put(&b, "protobufcfg ");
        for (; *list && *list != ','; list++) {
            char k = *list, t[2] = {k, 0};
            if (k == '=' && !eq && b.n > 12) { eq = 1; t[0] = ' '; }
            else if (eq ? !digit(k) : !((k >= 'a' && k <= 'z') || (k >= 'A' && k <= 'Z'))) { e = -22; break; }
            else digits += eq;
            put(&b, t);
        }
        if (*list == ',') list++;
        if (e || !digits || b.n > 80) { e = -22; break; }
        put(&b, " ");
        if (sys_send(s, c, b.n) != b.n) e = E_CONTROL;
        nap_ms(700); /* one command per read, and it saves to flash in between */
    }
    sys_close(s);
    return e;
}

/* ---- a look inside the stock program ------------------------------------------------------
 *
 * The battery level and the "may I sleep" switch only exist as variables inside dev_app 1.19.900.
 * They are read from there, never written. Two instructions of the code are compared first, so
 * another version of the program is left alone.
 */
#define APP_BATTERY 0x96b79c   /* u8 percent, u8 flags: bits 4-5 are 0 while power comes in */
#define APP_VOLTAGE 0x96b79f   /* u16 millivolts. The percentage is worked out from it slowly, and starts over with the camera */
#define APP_STANDBY 0x9211ec   /* u8: 1 = go to sleep when idle. longlive=1 starts it as 0 */
#define APP_LAMP 0x9217ed      /* u8 changed, u8 lit or not: the status light, as the stock program's light manager keeps it */
#define APP_LAMP_WHY 0x9116b0  /* u32: a bit for every reason to keep it dark. Bit 2 is VicoHome's own switch for it */
#define APP_LAMP_SET 0x910d88  /* u32: that switch as it was read from flash, or -1 */
static int g_app = -1; static long app_at; /* /proc/<pid>/mem */

static int app_get(u32 at, void *b, int n) {
    if (g_app < 0 || sys_lseek(g_app, (long)at, SEEK_SET) < 0) return -1;
    return sys_read(g_app, b, n) == n ? 0 : -1;
}
static void app_open(void) {
    static char d[2048]; char p[32], w[64]; long r; u32 a, b;
    if (now() < app_at) return;
    app_at = now() + 5;
    if (g_app >= 0) sys_close(g_app);
    g_app = -1;
    int f = sys_open("/proc", O_RDONLY, 0);
    if (f < 0) return;
    while (g_app < 0 && (r = sys_getdents64(f, d, sizeof d)) > 0)
        for (long at = 0; at < r && g_app < 0; ) {
            char *name = d + at + 19; at += *(u16 *)(d + at + 16);
            if (!digit(name[0]) || len(name) > 9) continue;
            struct buf s = {p, 0, sizeof p}; put(&s, "/proc/"); put(&s, name); int k = s.n;
            put(&s, "/stat");
            if (slurp(p, w, sizeof w) <= 0 || !strstr(w, "(dev_app)")) continue;
            s.n = k; put(&s, "/mem");
            g_app = (int)sys_open(p, O_RDWR, 0); /* it is only written to for the status light */
            if (g_app < 0) g_app = (int)sys_open(p, O_RDONLY, 0);
            if (app_get(0x75692c, &a, 4) || app_get(0x477fb0, &b, 4) || a != 0x906211ec || b != 0x9043b79c) {
                if (g_app >= 0) sys_close(g_app);
                g_app = -1;
            }
        }
    sys_close(f);
}
static int app_byte(u32 at) {
    u8 v;
    if (app_get(at, &v, 1)) { app_open(); if (app_get(at, &v, 1)) return -1; }
    return v;
}

static int app_put(u32 at, const void *b, int n) {
    if (g_app < 0 || sys_lseek(g_app, (long)at, SEEK_SET) < 0) return -1;
    return sys_write(g_app, b, n) == n ? 0 : -1;
}
/* The status light. The stock program has a switch for it that only VicoHome could set, and keeps it in raw flash.
 * This does what the switch does, in memory, after every start: nothing is written to flash. */
static int g_lamp = -1; /* what Roost wants: 1 lit, 0 dark, -1 has not said */
static void lamp_tend(void) {
    static int dark; int lit = app_byte(APP_LAMP + 1); u32 why, set; u8 say[2] = {1, 0};
    if (g_lamp < 0 || lit < 0 || lit > 1 || app_get(APP_LAMP_WHY, &why, 4) || (why & ~0xffu)) return;
    if (!g_lamp && (lit || !(why & 4))) {
        why |= 4; set = 0; dark = 1;
        app_put(APP_LAMP_WHY, &why, 4); app_put(APP_LAMP_SET, &set, 4); app_put(APP_LAMP, say, 2);
    } else if (g_lamp && dark) {
        why &= ~4u; set = 1; dark = 0; say[1] = 1;
        app_put(APP_LAMP_WHY, &why, 4); app_put(APP_LAMP_SET, &set, 4); if (!why) app_put(APP_LAMP, say, 2);
    }
}

/* ---- sleep --------------------------------------------------------------------------------
 *
 * The camera's Wi-Fi chip is a small computer of its own. It stays on while the rest of the camera
 * is off, and keeps one web socket open to the address in /config/websocket_info.json: VicoHome's,
 * as delivered. A WAKE_UP on that connection switches the camera on. Here the address is Roost's.
 *
 * The file is a link into /tmp, so nothing is written to flash, a restart forgets it, and the
 * saved VicoHome session (websocket_info.json.vico) is never overwritten.
 *
 * hardware_test.conf starts the camera with longlive=1: awake until told otherwise. Letting it
 * sleep flips the switch in memory only, so every start is a start that stays reachable.
 */
#define WAKE_FILE "/config/websocket_info.json"
#define WAKE_REAL "/tmp/roost-wake.json"
#define SAVER_FILE "/config/roost/saver"   /* there while Roost wants the camera to save its battery */
#define DAEMON "/tmp/dbus-addx.mcu.daemon"
#define LOST_SLEEP 300                     /* no Roost for this long after a start: sleep anyway */
#define LOST_ALARM 1800
static int g_sleep, g_alone, g_chip = -1, g_down; static long heard; /* g_down: the switch is on */

static u8 chip_msg[0x20f4];
static void chip_say(const char *what, int question, const void *p, int n) { /* fills in chip_msg */
    u8 *m = chip_msg;
    memset(m, 0, sizeof chip_msg);
    memcpy(m, "\xa5\x5a\xa5\x5a", 4); randoms(m + 4, 3);
    memcpy(m + 8, "roost", 5); memcpy(m + 0x48, "addx.mcu.daemon", 15); m[0x88] = (u8)question;
    memcpy(m + 0x8c, what, len(what)); memcpy(m + 0xd0, &n, 4); if (n) memcpy(m + 0xd4, p, n);
}
static int chip_send(const char *what, const void *p, int n) { /* a message to the chip's service */
    u8 *m = chip_msg; struct sockaddr_un a; int s = unix_socket(DAEMON, &a), e = E_CONTROL;
    if (s < 0) return s;
    chip_say(what, 0, p, n);
    if (sys_connect(s, &a, sizeof a) >= 0 && sys_send(s, m, sizeof chip_msg) == (long)sizeof chip_msg) { e = 0; nap_ms(300); }
    sys_close(s);
    return e;
}

static int chip_there(void) { /* whether the service runs. Asked until it does, at most every ten seconds */
    static int there; static long at; struct sockaddr_un a;
    if (there || now() < at) return there;
    at = now() + 10;
    int s = unix_socket(DAEMON, &a);
    if (s >= 0) { there = sys_connect(s, &a, sizeof a) >= 0; sys_close(s); }
    return there;
}

/* What the chip notices while the camera is on: motion, the button, power. The service keeps a list
 * of its own for everybody who asks by name, so the stock program misses nothing. Each entry has its
 * kind at 9 (0 = the motion sensor), a size at 16 and that many bytes from 20. */
static int g_kinds[32]; static int g_pir = -1; /* whether Roost wants the motion sensor on */
static int g_moves; /* how often the motion sensor has seen something since this program started */
static const u8 *chip_data = chip_msg + 0xd4;
static int chip_question(const char *what) { /* returns how much was answered, or less than 0; it is at chip_data */
    static int s = -1; static long retry; struct sockaddr_un a; u8 *m = chip_msg; int n, r, code;
    if (s < 0) {
        if (now() < retry || (s = unix_socket(DAEMON, &a)) < 0) return -1;
        retry = now() + 10;
        if (sys_connect(s, &a, sizeof a) < 0) { sys_close(s); s = -1; return -1; }
    }
    chip_say(what, 1, 0, 0);
    n = sys_send(s, m, sizeof chip_msg) == (long)sizeof chip_msg ? 0 : -1;
    while (n >= 0 && n < (int)sizeof chip_msg) { r = sys_recv(s, m + n, (int)sizeof chip_msg - n); n = r > 0 ? n + r : -1; }
    if (n < 0 || memcmp(m, "\xa5\x5a\xa5\x5a", 4)) { sys_close(s); s = -1; return -1; }
    memcpy(&code, m + 0xcc, 4);
    return code > 0x2020 ? -1 : code;
}

static int g_rssi, g_wifi = -1; /* signal in dBm, 0: unknown; whether the chip is connected, -1: unknown */
/* The answer has a byte that says whether it is connected, the network's name in 65, and the signal in 4. */
static void wifi_look(void) {
    static long at; int v;
    if (now() < at || !chip_there()) return;
    at = now() + (g_wifi == 1 && g_rssi ? 30 : 3);
    if (chip_question("method.addx.mcu.get.wifi.status") < 70) return;
    g_wifi = chip_data[0] == 1;
    memcpy(&v, chip_data + 66, 4);
    g_rssi = g_wifi && v < 0 && v > -110 ? v : 0;
}
/* What the solar panel or a cable brings in: millivolts behind the percentage and the battery's own voltage.
 * The stock program prints them as usb_voltage. */
static int g_sun = -1;
static void sun_look(void) {
    static long at;
    if (now() < at || !chip_there()) return;
    at = now() + 20;
    int n = chip_question("method.addx.mcu.get.charge.info");
    g_sun = n >= 5 ? chip_data[3] | chip_data[4] << 8 : -1;
}
/* A new camera knows no Wi-Fi, and one that has moved knows the wrong one. The name and password can come with
 * the card, for when its own network has not turned up. Laid out the way the stock program tells the chip. */
static void wifi_join(void) {
    static long next; struct { char ssid[65], pass[65]; u8 kind[4]; } w;
    if (!C.ssid[0] || g_wifi != 0 || g_down) { if (g_wifi == 1) next = 0; return; }
    if (!next) { next = now() + 20; return; }
    if (now() < next) return;
    next = now() + 45;
    memset(&w, 0, sizeof w);
    memcpy(w.ssid, C.ssid, len(C.ssid)); memcpy(w.pass, C.pass, len(C.pass)); w.kind[0] = C.pass[0] ? 4 : 0;
    chip_send("signal.addx.mcu.set.wifi.disconnect", 0, 0);
    chip_send("signal.addx.mcu.set.wifi.connect", &w, sizeof w);
}

/* For finding out what the chip knows about power and light: raw answers, on request. */
static char g_probe[420];
static void probe(void) {
    static const char *const ask_for[] = {"usb.pin.vol", "new.usb.pin.vol", "charge.info", "charger.state", "battery.status", "als.current.value", "voltameter.status"};
    struct buf b = {g_probe, 0, sizeof g_probe};
    for (int i = 0; i < (int)(sizeof ask_for / sizeof *ask_for); i++) {
        char q[64]; struct buf k = {q, 0, sizeof q}; put(&k, "method.addx.mcu.get."); put(&k, ask_for[i]);
        int n = chip_question(q);
        if (i) put(&b, " ");
        put(&b, ask_for[i]); put(&b, ":"); puti(&b, n); put(&b, ":");
        for (int j = 0; j < n && j < 20; j++) { char c[3] = {"0123456789abcdef"[chip_data[j] >> 4], "0123456789abcdef"[chip_data[j] & 15], 0}; put(&b, c); }
    }
}

static void chip_events(void) {
    static long at; const u8 *m = chip_msg; int code;
    if (now() == at || !chip_there()) return;
    at = now();
    wifi_look(); wifi_join(); sun_look();
    for (int i = 0; i < 32; i++) {
        code = chip_question("method.addx.mcu.get.event.info");
        if (code < 20) return; /* no more */
        if (m[0xd4 + 9] < 32) g_kinds[m[0xd4 + 9]]++;
        if (m[0xd4 + 9] == 0) g_moves++;
    }
}

/* The stock program switches the motion sensor off now and then, and counts on VicoHome to have it on again. */
static void motion_on(void) {
    static long next; static int moves; u8 on = 1;
    if (!next) next = now() + 40;
    if (g_moves != moves) { moves = g_moves; next = now() + 300; }
    if (g_pir != 1) return;
    if (now() < next || !chip_there()) return;
    next = now() + 300;
    chip_send("signal.addx.mcu.set.pir.switch", &on, 1);
}

static int json_text(const char *j, const char *name, char *out, int cap) {
    const char *p = strstr(j, name); int n = 0;
    if (!p || p[len(name)] != '"' || p[-1] != '"') return 0;
    for (p += len(name) + 1; *p == ':' || *p == ' ' || *p == '\t'; p++);
    if (*p++ != '"') return 0;
    while (*p && *p != '"' && n < cap - 1) if (*p != '\\') out[n++] = *p++; else p++;
    out[n] = 0;
    return n;
}
/* How the address is written is not documented. Try the way VicoHome's is written, then the others.
 * Roost says which one the chip answered to. Ways 0-4 lead to Roost on the home network, 5-8 to its
 * web address, for a camera on another network. */
#define WAY_WEB 5
static int chip_web_port(void) { return g_cloud2 || C.cport != 443 ? C.cport : 8443; } /* Cloudflare answers there as well */
static void wake_address(int way, char *out, int cap) {
    static char t[1024]; char old[64]; struct buf b = {out, 0, cap}; const char *scheme = "ws://"; int port = 1;
    if (way == 0 || way == WAY_WEB) {
        scheme = "wss://"; if (way) port = 0;
        if (slurp(WAKE_FILE ".vico", t, sizeof t) > 0 && json_text(t, "signalServer", old, sizeof old)) {
            if (starts(old, "ws://")) scheme = "ws://"; else if (!strstr(old, "://")) scheme = "";
            const char *h = strstr(old, "://"); h = h ? h + 3 : old;
            port = strchr(h, ':') != 0;
        }
    } else if (way == 2 || way == 6) scheme = "wss://";
    else if (way == 3) scheme = "";
    else if (way == 4 || way == 8) { scheme = ""; port = 0; }
    else if (way == 7) port = 0;
    put(&b, scheme);
    if (way < WAY_WEB) putip(&b, C.server); else put(&b, C.host);
    /* At home Roost has a port of its own for the chip, the next one. See ask_dns() for why. */
    if (port || (way >= WAY_WEB && way != 7 && chip_web_port() != 443)) { put(&b, ":"); putu(&b, way < WAY_WEB ? C.port + 1 : chip_web_port()); }
}
static void wake_token(char out[33]) {
    u8 h[32]; char x[65];
    mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), C.key, 32, (const u8 *)"wake", 4, h);
    hex(h, 32, x); memcpy(out, x, 32); out[32] = 0;
}
static void wake_forget(void) {
    char l[40]; long n = sys_readlink(WAKE_FILE, l, sizeof l - 1);
    if (n > 0) { l[n] = 0; if (same(l, WAKE_REAL)) sys_unlink(WAKE_FILE); }
    sys_unlink(WAKE_REAL); g_chip = -1; g_kept = 0;
}
static int wake_file(void) { /* puts VicoHome's address aside */
    char l[40]; long n = sys_readlink(WAKE_FILE, l, sizeof l - 1);
    if (n >= 0 && (l[n] = 0, same(l, WAKE_REAL))) return 0;
    if (exists(WAKE_FILE)) { if (exists(WAKE_FILE ".vico")) sys_unlink(WAKE_FILE); else sys_rename(WAKE_FILE, WAKE_FILE ".vico"); }
    else sys_unlink(WAKE_FILE);
    return sys_symlink(WAKE_REAL, WAKE_FILE);
}
static int chip_link(int way) { /* tell the Wi-Fi chip where Roost is; it connects right away */
    static struct { char server[64], ip[64], path[64], token[256], sn[64]; u16 every, port; u32 x; u8 more[32]; } w;
    static char t[640]; struct buf b = {t, 0, sizeof t}, i = {w.ip, 0, sizeof w.ip};
    int web = way >= WAY_WEB, port = !web ? C.port + 1 : way == 7 ? 80 : chip_web_port();
    if (!C.block || way < 0 || way > 8 || (web ? !C.host[0] || !g_cloud || !g_cloudy : !C.server || g_cloudy)) return -1;
    memset(&w, 0, sizeof w);
    wake_address(way, w.server, sizeof w.server); putip(&i, !web ? C.server : g_cloud2 ? g_cloud2 : g_cloud);
    memcpy(w.path, "/roost-wake", 11); wake_token(w.token); memcpy(w.sn, "roost-", 6); memcpy(w.sn + 6, w.token, 12);
    w.every = 60; w.port = (u16)port;
    put(&b, "{\"keepAliveInterval\":60,\"signalServer\":\""); put(&b, w.server); put(&b, "\",\"address\":\""); put(&b, w.ip);
    put(&b, "\",\"websocketPath\":\""); put(&b, w.path); put(&b, "\",\"accessToken\":\""); put(&b, w.token);
    put(&b, "\",\"port\":"); putu(&b, port); put(&b, "}");
    if (wake_file() < 0) return -1;
    if (spit(WAKE_REAL, t, b.n) < 0) return -1;
    if (chip_send("signal.addx.mcu.set.websocket.info", &w, sizeof w)) return -1;
    g_chip = way; g_kept = web ? g_cloud2 : 0;
    return 0;
}

/* Takes the address away from the chip again, in case it is what keeps this program from Roost. */
static void chip_unlink(void) {
    static u8 none[552];
    if (!C.block || chip_send("signal.addx.mcu.set.websocket.info", none, sizeof none)) return;
    wake_forget();
}

/* For a chip that cannot get through to Roost: no address at all, so it does not keep trying. Motion, a
 * button and the timer still wake the camera. */
static int chip_alone(void) {
    static u8 none[552];
    if (!C.block || wake_file() < 0) return -1;
    sys_unlink(WAKE_REAL); g_chip = -1; g_kept = 0;
    return chip_send("signal.addx.mcu.set.websocket.info", none, sizeof none);
}

static int standby(int on) { /* "ss" flips the switch, so look before and after */
    int v = app_byte(APP_STANDBY);
    if (v != 0 && v != 1) return -1;
    if (v != on) { if (command("ss ")) return -1; v = app_byte(APP_STANDBY); }
    return v == on ? 0 : -1;
}
/* seconds: the camera starts by itself after that long, whatever happens to the connection. */
static int g_now, g_alarm;
static int set_alarm(int seconds) {
    u8 a[7] = {1, (u8)seconds, (u8)(seconds >> 8), (u8)(seconds >> 16), (u8)(seconds >> 24), 0, 3};
    return chip_send("signal.addx.mcu.set.alarm", a, sizeof a);
}
/* On its way down the stock program misses the chip's connection and sets the timer itself: to 15 seconds,
 * and twice as long each time it wakes up for nothing. So keep saying ours until the power goes. */
static void hold_alarm(void) { for (int i = 0; i < 4; i++) if (set_alarm(g_alarm)) { nap(1); return; } }

/* The hours in which nothing should wake the camera: its motion sensor is off while it sleeps. The file is there
 * from then until the sensor is on again, so that no start leaves it off by mistake. */
#define DARK_FILE "/config/roost/dark"
static int g_dark = -1; /* 1: these are such hours, 0: they are not, -1: Roost has not said */
static int sensor(u8 on) { return chip_send("signal.addx.mcu.set.pir.switch", &on, 1); }
static void dark_tend(long since) { /* since: seconds since the start */
    if (g_down || g_dark == 1 || (g_dark < 0 && since < 25) || !exists(DARK_FILE) || !chip_there()) return;
    if (!sensor(1)) sys_unlink(DARK_FILE);
}
static void let_sleep(int seconds) {
    if (g_down || (g_alone ? chip_alone() : !exists(WAKE_REAL))) return;
    if (g_dark == 1) { sys_mkdir("/config/roost", 0755); if (spit(DARK_FILE, "1", 1) < 0 || sensor(0)) return; }
    if (set_alarm(g_alarm = seconds)) return;
    sys_sync();
    if (standby(1) == 0) g_down = g_now = 1; /* tell Roost before it happens */
}
static void stay_awake(void) { if (g_down && standby(0) == 0) g_down = 0; }

/* ---- updates --------------------------------------------------------------------------- */
static struct { char id[17], kind; int size, at, bad; u8 sha[32]; } U; /* kind: 'a'gent, 'f'irmware, 0 none */
static char g_note[96];      /* "<id> <what happened>", reported to Roost */
static char g_build[13] = "unknown"; static int g_trial;

static void note(const char *id, const char *what) { struct buf b = {g_note, 0, sizeof g_note}; put(&b, id); put(&b, " "); put(&b, what); }
static void update_failed(const char *why) { note(U.id, why); U.kind = 0; sys_unlink(NEW_AGENT); }

/* update=<id>:<agent|firmware>:<size>:<sha256>  (from a signed answer) */
static void consider_update(void) {
    char v[160], *f[4]; int n = 0;
    if (!field("update", v, sizeof v)) { U.kind = 0; return; }
    for (char *p = v; n < 4; ) { f[n++] = p; while (*p && *p != ':') p++; if (!*p) break; *p++ = 0; }
    if (n != 4 || len(f[0]) > 16 || (U.kind && same(U.id, f[0])) || (starts(g_note, f[0]) && g_note[len(f[0])] == ' ')) return;
    memset(&U, 0, sizeof U); memcpy(U.id, f[0], len(f[0]) + 1);
    U.kind = f[1][0]; U.size = parse_int(f[2], 0);
    if (!unhex(f[3], U.sha, 32) || (U.kind != 'a' && U.kind != 'f') || U.size < 1000 || U.size > (U.kind == 'a' ? MAX_AGENT : 16 * 1024 * 1024)) { update_failed("failed: Roost sent something this version does not understand"); return; }
    const char *to = U.kind == 'a' ? NEW_AGENT : FW_PART;
    if (U.kind == 'f' && !exists(DCIM) && !exists(CARD "/roost")) { update_failed("failed: a firmware update needs the SD card in the camera"); return; }
    int fd = sys_open(to, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (fd < 0) update_failed("failed: no room to save it"); else { sys_close(fd); note(U.id, "downloading"); }
}

/* Puts the running program where the camera starts it from. Only called once it has proven itself. */
static int save_self(void) {
    static const char *const homes[] = {CARD "/roost", "/config/roost"};
    static u8 me[MAX_AGENT]; u8 a[32], b[32]; int saved = 0, any = 0, n = slurp("/proc/self/exe", (char *)me, sizeof me);
    if (n <= 0) return 0;
    mbedtls_sha256(me, n, a, 0);
    for (int i = 0; i < 2; i++) {
        char part[64], final[64]; struct buf p = {part, 0, 64}, q = {final, 0, 64};
        put(&q, homes[i]); put(&q, "/roost-agent"); put(&p, final); put(&p, ".part");
        int there = exists(final);
        any |= there;
        if (!there && !(i == 1 && !any && exists("/system/roost/roost-agent") && (sys_mkdir("/config/roost", 0755), 1))) continue;
        if (spit(part, (char *)me, n) == 0 && file_sha(part, b) == n && !memcmp(a, b, 32) && (sys_chmod(part, 0755), sys_rename(part, final)) == 0) saved++;
        else sys_unlink(part);
    }
    sys_sync(); give_back(me, sizeof me);
    return saved;
}

static void fetch_part(void) {
    char q[64]; struct buf b = {q, 0, sizeof q};
    put(&b, U.id); put(&b, " "); putu(&b, U.at); put(&b, " "); putu(&b, PART);
    int want = U.size - U.at < PART ? U.size - U.at : PART;
    int e = ask("/api/camera/part", q, b.n, -1);
    if (e != 200) { if (e == 404) update_failed("failed: Roost no longer has the file"); return; }
    const char *to = U.kind == 'a' ? NEW_AGENT : FW_PART;
    if (Rn != want) { update_failed("failed: the file changed while downloading"); return; }
    int f = sys_open(to, O_WRONLY | O_APPEND, 0); /* appended, so U.at must match what is there */
    int ok = f >= 0 && sys_lseek(f, 0, SEEK_END) == U.at && sys_write(f, R, Rn) == Rn;
    if (f >= 0) { if (ok && U.kind == 'f') sys_fsync(f); sys_close(f); }
    if (!ok) { update_failed("failed: could not save it (card full or removed?)"); return; }
    U.at += Rn;
    if (U.at < U.size) return;
    u8 h[32];
    if (file_sha(to, h) != U.size || memcmp(h, U.sha, 32)) { update_failed("failed: the download was damaged"); return; }
    if (U.kind == 'a') { /* start.sh tries it and comes back to this version if it cannot reach Roost */
        if (slurp(NEW_AGENT, (char *)R, 32) < 20 || memcmp(R, "\x7f" "ELF\x01\x01", 6) || R[18] != 8) { update_failed("failed: not a camera program"); return; }
        spit(UPDATE_NOTE, U.id, len(U.id));
        if (g_light) light(0); /* the next copy would not know about it */
        hangup(); sys_exit(42);
    }
    /* The stock updater looks for upgrade.fw when the card is mounted, so restart. See firmware_state(). */
    if (spit(FW_MARK, "armed ", 6) || sys_rename(FW_PART, FW_FILE)) { update_failed("failed: could not save it (card full or removed?)"); return; }
    int m = sys_open(FW_MARK, O_WRONLY | O_APPEND, 0); if (m >= 0) { sys_write(m, U.id, len(U.id)); sys_fsync(m); sys_close(m); }
    sys_sync(); note(U.id, "installing"); U.kind = 0;
    { char m[128]; struct buf b = {m, 0, sizeof m}; put(&b, "{\"update\":\""); put(&b, g_note); put(&b, "\"}"); ask("/api/camera/poll", m, b.n, -1); }
    hangup(); run("/usr/bin/reboot"); nap(60);
}

/* The stock updater installs upgrade.fw again on every start while the file is there. So: leave it
 * for one start ("armed" -> "started"), and move it out of the way on the next, whatever happened. */
static void firmware_state(void) {
    static int done; static long first; static char t[40];
    if (done || !exists(CARD "/roost")) return;
    int n = slurp(FW_MARK, t, sizeof t);
    if (n <= 0) { done = 1; return; }
    char *id = strchr(t, ' '); id = id ? id + 1 : t;
    if (starts(t, "armed")) {
        if (!first) {
            char w[40]; struct buf b = {w, 0, sizeof w}; put(&b, "started "); put(&b, id);
            spit(FW_MARK, w, b.n); sys_sync(); first = now(); note(id, "installing");
            return;
        }
    }
    if (first && now() - first < 300) return; /* the updater has not started yet; it can take a while */
    sys_rename(FW_FILE, CARD "/roost/last-upgrade.fw");
    sys_unlink(FW_MARK); sys_sync(); done = 1;
    note(id, first ? "failed: the camera did not start the update (battery too low?)" : "finished");
}

/* do=<id> <light|siren|set> [argument]. Roost repeats it until it has seen the answer. */
static char g_done[64];
static void act(void) {
    char v[1200], *w, *arg; int e, later = 0;
    if (!field("do", v, sizeof v) || !(w = strchr(v, ' ')) || w - v > 16) return;
    *w++ = 0; g_now = 1; /* report back right away */
    if (starts(g_done, v) && g_done[len(v)] == ' ') return;
    if ((arg = strchr(w, ' '))) *arg++ = 0; else arg = w + len(w);
    if (!C.block) e = E_CONTROL - 1;
    else if (same(w, "light")) e = light(arg[0] == '1');
    else if (same(w, "siren")) e = ipc_do(OP_SIREN, 0, 0);
    else if (same(w, "set")) {
        e = store_settings(arg);
        /* Going back to the night setting reads it again, so this one works without a restart. */
        if (!e && strstr(arg, "nightVisionMode=") && !g_light) later = ipc_do(OP_LIGHT_AUTO, 0, 0) != 0;
    }
    else e = -38;
    struct buf b = {g_done, 0, sizeof g_done}; put(&b, v);
    put(&b, e == 0 ? later ? " ok later" : " ok" : e == E_CONTROL ? " failed: the camera program does not answer" : e == E_CONTROL - 1 ? " failed: VicoHome is switched on (block_internet=0)" : " failed: the camera program refused it");
}

/* ---- polling ------------------------------------------------------------------------------ */
static int g_main = -1; /* 1 = the big picture for live video, 0 = the small one, -1 = as in roost.conf */
static int g_wake = -1, g_hello, g_sent, g_live, g_next = 5;
static char g_system[33] = "stock";

static char g_why[64]; /* how the last live video went */
static char card_job[420], card_id[17], card_last[17]; /* what Roost wants to know about the SD card */

static void learn_home(char *v);
static void order(void) { /* act on a signed answer to a poll or to live video */
    char v[48];
    g_live = field("live", v, sizeof v) && v[0] == '1';
    if (field("next", v, sizeof v)) { g_next = parse_int(v, 5); if (g_next < 1) g_next = 1; if (g_next > 300) g_next = 300; }
    if (field("time", v, sizeof v)) {
        long t = parse_long(v), off = t - wall(); g_skew = 0;
        struct timeval tv = {t, 0};
        if (t > 1700000000 && (off > 2 || off < -2)) { if (sys_settimeofday(&tv) < 0) g_skew = off; }
    }
    if (field("quality", v, sizeof v)) g_main = v[0] == 'h';
    g_sleep = field("sleep", v, sizeof v) ? parse_int(v, 0) : 0;
    g_alone = field("alone", v, sizeof v) && v[0] == '1';
    g_shut = field("lan", v, sizeof v) && v[0] == '0';
    if (field("home", v, sizeof v)) learn_home(v);
    if (field("probe", v, sizeof v)) probe(); else g_probe[0] = 0;
    g_pir = field("pir", v, sizeof v) ? v[0] == '1' : -1;
    g_dark = field("dark", v, sizeof v) ? v[0] == '1' : 0;
    g_lamp = field("lamp", v, sizeof v) ? v[0] == '1' : -1;
    if (field("saver", v, sizeof v)) { /* 0, or 1 + the way of writing the address that works, or a: sleep without a connection */
        char old[8]; if (slurp(SAVER_FILE, old, sizeof old) <= 0) old[0] = '0';
        if (v[0] == '0' && old[0] != '0') { sys_unlink(SAVER_FILE); wake_forget(); }
        else if (((v[0] >= '1' && v[0] <= '9') || v[0] == 'a') && v[0] != old[0]) { sys_mkdir("/config/roost", 0755); spit(SAVER_FILE, v, 1); }
    }
    if (field("chip", v, sizeof v)) chip_link(parse_int(v, 0));
    { static char j[sizeof card_job + 20]; char *w;
      if (field("card", j, sizeof j) && (w = strchr(j, ' ')) && w - j <= 16) {
        *w++ = 0;
        if (!same(j, card_last)) { memcpy(card_id, j, len(j) + 1); memcpy(card_job, w, len(w) + 1); }
      } }
    heard = now();
    consider_update();
    act();
    if (field("command", v, sizeof v) && same(v, "restart")) { hangup(); sys_sync(); run("/usr/bin/reboot"); nap(60); }
}

/* Now and then a line on the card about what the camera is doing. After an unexplained restart the last one
 * tells what it was doing before. */
#define TRAIL_FILE CARD "/roost/last.txt"
static char g_before[100];
static int clips_open = -1; /* a recording is still growing or waiting to be sent; -1: not looked yet */
static void trail(void) {
    static long at; static int was = -1; static char m[1024]; int is = g_live | g_down << 1; char l[100], *k; struct buf b = {l, 0, sizeof l};
    if (g_trial || !exists(CARD "/roost") || (is == was && now() < at)) return;
    if (was < 0 && slurp(TRAIL_FILE, g_before, sizeof g_before) < 0) g_before[0] = 0;
    for (char *p = g_before; *p; p++) if (*p < 32 || *p > 126 || *p == '"' || *p == '\\') *p = 0;
    was = is; at = now() + (now() < 30 ? 6 : 60);
    put(&b, g_down ? "going to sleep" : g_live ? "sending live video" : "awake"); put(&b, " after "); putu(&b, now()); put(&b, " s, woken by "); puti(&b, g_wake);
    if (slurp("/proc/meminfo", m, sizeof m) > 0 && ((k = strstr(m, "MemAvailable:")) || (k = strstr(m, "MemFree:")))) {
        while (*k && *k != ' ') k++;
        while (*k == ' ') k++;
        put(&b, ", "); putu(&b, (u32)parse_long(k)); put(&b, " kB free");
    }
    spit(TRAIL_FILE, l, b.n);
}

static long lan_at; /* when to look for the home network again */
/* Roost's address at home has been changed: remember it, and see whether it answers. */
static void learn_home(char *v) {
    u32 ip; int port; char h[40]; struct buf b = {h, 0, sizeof h}; u32 k = key_mark(C.key);
    if (len(v) >= (int)sizeof g_home || same(v, g_home) || !parse_home(v, &ip, &port) || (!g_home[0] && ip == C.server && port == C.port)) return;
    for (int i = 28; i >= 0; i -= 4) { char c[2] = {"0123456789abcdef"[k >> i & 15], 0}; put(&b, c); }
    put(&b, " "); put(&b, v);
    sys_mkdir("/config/roost", 0755);
    if (spit(HOME_FILE, h, b.n)) return;
    memcpy(g_home, v, len(v) + 1); C.server = ip; C.port = port; lan_at = 0;
}

static int poll_roost(void) {
    static char t[2000], w[512];
    struct buf b = {t, 0, sizeof t};
    put(&b, "{\"agent\":\"" VERSION "\",\"build\":\""); put(&b, g_build); put(&b, "\",\"system\":\""); put(&b, g_system);
    put(&b, "\",\"camera\":\""); put(&b, C.camera); put(&b, "\",\"uptime\":"); putu(&b, now());
    put(&b, ",\"trial\":"); put(&b, g_trial ? "true" : "false");
    if (!g_hello) put(&b, ",\"started\":true");
    if (g_wake >= 0) { put(&b, ",\"wake\":"); putu(&b, g_wake); }
    put(&b, ",\"internet_blocked\":"); put(&b, g_blocked ? "true" : "false");
    put(&b, ",\"can_rest\":true,\"lan_closed\":"); put(&b, shut_done ? "true" : "false");
    put(&b, ",\"card\":"); put(&b, exists(CARD "/roost") ? "true" : "false");
    if (g_ip) { put(&b, ",\"ip\":\""); putip(&b, g_ip); put(&b, "\""); }
    put(&b, ",\"controls\":"); put(&b, C.block ? "true" : "false"); put(&b, ",\"light\":"); put(&b, g_light ? "true" : "false");
    put(&b, ",\"dark\":"); put(&b, g_dark == 1 ? "true" : "false"); put(&b, ",\"lamp\":"); put(&b, app_byte(APP_LAMP + 1) == 1 ? "true" : "false");
    if (g_rssi) { put(&b, ",\"rssi\":"); puti(&b, g_rssi); }
    if (g_probe[0]) { put(&b, ",\"probe\":\""); put(&b, g_probe); put(&b, "\""); }
    if (g_done[0]) { put(&b, ",\"done\":\""); put(&b, g_done); put(&b, "\""); }
    int p = app_byte(APP_BATTERY), f = app_byte(APP_BATTERY + 1), z = app_byte(APP_STANDBY);
    if (p > 0 && p <= 100) { put(&b, ",\"battery\":"); putu(&b, p); if (f >= 0) { put(&b, ",\"charging\":"); put(&b, f & 0x30 ? "false" : "true"); } }
    put(&b, ",\"can_sleep\":"); put(&b, (z == 0 || z == 1) && C.block && (g_cloudy ? C.host[0] != 0 : C.server != 0) && chip_there() ? "true" : "false");
    { int lo = app_byte(APP_VOLTAGE), hi = app_byte(APP_VOLTAGE + 1); /* millivolts, straight from the battery */
      if (lo >= 0 && hi >= 0 && (lo | hi << 8) > 1000) { put(&b, ",\"millivolts\":"); putu(&b, lo | hi << 8); }
      if (f >= 0) { put(&b, ",\"power_flags\":"); putu(&b, f); }
      if (g_sun >= 0) { put(&b, ",\"charge_mv\":"); putu(&b, g_sun); } }
    put(&b, ",\"moves\":"); putu(&b, g_moves);
    put(&b, ",\"signals\":\""); /* what else the chip has told, by kind */
    for (int i = 0, first = 1; i < 32; i++) if (g_kinds[i]) { if (!first) put(&b, " "); first = 0; putu(&b, i); put(&b, "x"); putu(&b, g_kinds[i]); }
    put(&b, "\"");
    {
        static u32 f[32]; static long at; static int ok; /* struct statfs64: size of a block at 4, blocks at 16, free ones at 24 */
        if (now() >= at) { at = now() + 60; ok = exists(DCIM) && sys_statfs64(DCIM, f) == 0 && f[1] >= 512; }
        if (ok) { u32 k = f[1] / 512; put(&b, ",\"card_mb\":"); putu(&b, f[4] / 2048 * k); put(&b, ",\"card_free_mb\":"); putu(&b, f[6] / 2048 * k); }
    }
    put(&b, ",\"sleeping\":"); put(&b, z == 1 ? "true" : "false");
    if (g_chip >= 0) { put(&b, ",\"chip\":"); putu(&b, g_chip); }
    if (g_why[0]) { put(&b, ",\"video\":\""); put(&b, g_why); put(&b, "\""); }
    if (clips_open >= 0) { put(&b, ",\"recording\":"); put(&b, clips_open ? "true" : "false"); }
    if (g_before[0]) { put(&b, ",\"before\":\""); put(&b, g_before); put(&b, "\""); }
    if (g_note[0]) { put(&b, ",\"update\":\""); put(&b, g_note); put(&b, "\""); }
    if (U.kind) { put(&b, ",\"update_at\":"); putu(&b, U.at); }
    if (!g_rssi && slurp("/proc/net/wireless", w, sizeof w) > 0) { /* third line: iface status link level ... */
        char *p = w; int nl = 0, f = 0;
        while (*p && nl < 2) if (*p++ == '\n') nl++;
        while (*p && f < 3) { while (*p == ' ') p++; while (*p && *p != ' ') p++; f++; }
        while (*p == ' ') p++;
        int neg = *p == '-', v = 0; if (neg) p++;
        if (digit(*p)) { while (digit(*p)) v = v * 10 + (*p++ - '0'); put(&b, ",\"rssi\":"); puti(&b, neg ? -v : v); }
    }
    put(&b, "}");
    g_now = 0;
    int e = ask("/api/camera/poll", t, b.n, -1);
    if (e == 200) {
        g_hello = 1;
        if (g_trial) { /* this new version works: keep it */
            sys_alarm(0); g_trial = 0; spit("/tmp/roost-trial-ok", "1", 1);
            char id[17]; if (slurp(UPDATE_NOTE, id, sizeof id) < 0) id[0] = 0;
            sys_unlink(UPDATE_NOTE);
            note(id, save_self() ? "finished" : "finished, but only until the next restart: could not save it");
        }
        order();
    }
    return e;
}

/* Home network first. Away from home, look for it again now and then. */
static int reach_roost(void) {
    static int misses;
    if (g_cloudy && C.server && now() >= lan_at) {
        hangup(); g_cloudy = 0; int e = poll_roost();
        if (e == 200) return e;
        hangup(); g_cloudy = 1; lan_at = now() + LAN_RETRY;
    }
    int e = poll_roost();
    if (e == 200) {
        misses = 0;
        if (g_chip >= 0 && (g_chip >= WAY_WEB) != g_cloudy) { g_chip = -1; g_now = 1; } /* on another network now: the chip needs the other address */
        return e;
    }
    if (!g_cloudy && C.host[0] && (++misses >= 2 || !C.server)) { hangup(); g_cloudy = 1; lan_at = now() + LAN_RETRY; e = poll_roost(); }
    if (e != 200 && g_cloudy && lan_at > now() + 10) lan_at = now() + 10; /* neither works: try both in turn */
    return e;
}

static int g_other; /* the camera does not serve the picture that was asked for, so take the other one */
static int rtsp(int s, const char *what, const char *more, char *out, int cap) {
    static int seq; static char t[512]; struct buf b = {t, 0, sizeof t}; int n = 0, r;
    put(&b, what); put(&b, " rtsp://127.0.0.1/"); put(&b, (g_main < 0 ? C.sub : !g_main) != g_other ? "SubStream" : "MainStream");
    if (starts(what, "SETUP")) put(&b, "/streamid=0");
    put(&b, " RTSP/1.0\r\nCSeq: "); putu(&b, ++seq); put(&b, "\r\nUser-Agent: roost\r\n"); put(&b, more); put(&b, "\r\n");
    if (sys_send(s, t, b.n) != b.n) return -1;
    for (;;) {
        if (n >= cap - 1) return -2;
        if ((r = sys_recv(s, out + n, starts(what, "PLAY") ? 1 : cap - 1 - n)) <= 0) return r ? r : -3; /* video follows PLAY at once */
        n += r; out[n] = 0;
        char *e = strstr(out, "\r\n\r\n");
        if (!e) continue;
        const char *v = header(out, "content-length:"); int l = 0;
        if (v) while (digit(*v)) l = l * 10 + *v++ - '0';
        if (n >= (int)(e - out) + 4 + l) return strstr(out, " 200 ") ? (int)(e - out) + 4 : -1000 - (int)parse_long(out + 9);
    }
}

/* ---- sound -------------------------------------------------------------------------------
 *
 * The stock RTSP server has no sound. dev_app keeps its newest video and sound in shared memory,
 * which VicoHome's viewer read. This only looks, and takes no part in the locking: a frame is
 * complete before the number of the next free place moves past it.
 *
 *   0x1c4  u32 next free place            0x2f0  8196 places of 38 bytes:
 *   0x98710  2.5 MB of data                      u32 kind (1 = AAC with its ADTS header), u32,
 *                                                u32 size, u32 offset, u64 microseconds, ...
 */
#define RING_SIZE 0x418710
#define RING_DATA 0x98710
#define RING_ROOM 0x280000
#define RING_PLACES 0x2004
static u8 *ring; static u32 ring_at;

static int ring_open(void) {
    static char t[4096];
    if (ring) return 1;
    if (slurp("/proc/sysvipc/shm", t, sizeof t) <= 0) return 0;
    for (char *p = strchr(t, '\n'); p && *++p; p = strchr(p, '\n')) {
        long v[4] = {0, 0, 0, 0}; char *q = p; /* key shmid perms size */
        for (int i = 0; i < 4; i++) { while (*q == ' ') q++; int neg = *q == '-'; if (neg) q++; while (digit(*q)) v[i] = (long)((u32)v[i] * 10u + (u32)(*q++ - '0')); if (neg) v[i] = -v[i]; }
        if ((u32)v[0] >> 24 == 16 && v[3] == RING_SIZE && sys_shmat((int)v[1], &ring) < 0) ring = 0;
        if (ring) return 1;
    }
    return 0;
}
static u32 ring_next(void) { u32 n = *(volatile u32 *)(ring + 0x1c4); return n < RING_PLACES ? n : 0; }

/* Copies the sound that is new into the RTSP stream, as channel 2: 8 bytes of time, then the frame. */
static int sound(u8 *out, int cap) {
    int n = 0; u32 end = ring_next();
    for (int i = 0; ring_at != end && i < RING_PLACES; i++, ring_at = (ring_at + 1) % RING_PLACES) {
        const u8 *e = ring + 0x2f0 + ring_at * 38; u32 f[6];
        memcpy(f, e, sizeof f);
        if (f[0] != 1 || f[2] < 8 || f[2] > 2048 || f[3] > RING_ROOM - f[2]) continue;
        int size = 8 + (int)f[2];
        if (n + 4 + size > cap) break;
        const u8 *d = ring + RING_DATA + f[3];
        if (d[0] != 0xff || (d[1] & 0xf6) != 0xf0) continue;
        out[n] = '$'; out[n + 1] = 2; out[n + 2] = (u8)(size >> 8); out[n + 3] = (u8)size;
        for (int k = 0; k < 4; k++) { out[n + 4 + k] = (u8)(f[5] >> (24 - 8 * k)); out[n + 8 + k] = (u8)(f[4] >> (24 - 8 * k)); }
        memcpy(out + n + 12, d, f[2]); n += 4 + size;
    }
    return n;
}

/* ---- talking -----------------------------------------------------------------------------
 *
 * dev_app plays what it finds in a ring in /dev/shm, 16 kHz, 16 bit: a 64-byte head, then
 * records of { u32 size, u32 0, samples }. VicoHome's viewer used to fill it. A message with an
 * eventfd attached starts the playing, another one ends it.
 */
#define TALK_FILE "/dev/shm/addx_audio_play"
#define TALK_ROOM 0x10000
#define OP_TALK 0x601
#define OP_TALK_END 0x602
static int talk_file = -1, talk_event = -1; static u32 talk_at; static long talk_until;

static int talk_open(void) {
    static const char name[32] = "/addx_audio_play";
    u32 head[16] = {0xa4ad, 1, TALK_ROOM + 64, TALK_ROOM, 0, 0, 1}; u8 f[16 + 48];
    static u8 zero[4096];
    if (talk_file >= 0) return 0;
    if (ipc_open() < 0) return -1;
    sys_unlink(TALK_FILE); sys_mkdir("/dev/shm", 0777);
    int m = (int)sys_open(TALK_FILE, O_RDWR | O_CREAT, 0600), ev = (int)sys_eventfd();
    if (m < 0 || ev < 0 || sys_write(m, head, 64) != 64) goto bad;
    for (int i = 0; i < TALK_ROOM; i += (int)sizeof zero) if (sys_write(m, zero, sizeof zero) != (long)sizeof zero) goto bad;
    memset(f, 0, sizeof f);
    memcpy(f, "\xc0\xa4\x02\x10\x01\x06\x14\x00", 8); u32 v[4] = {1, TALK_ROOM + 64, TALK_ROOM, 16}, size = 48;
    memcpy(f + 12, &size, 4); memcpy(f + 16, v, 16); memcpy(f + 32, name, 32);
    { /* the eventfd travels with the message */
        struct { u32 len; int level, type, fd; } c = {16, SOL_SOCKET, 1, ev};
        struct { void *p; u32 n; } io = {f, sizeof f};
        struct { void *name; u32 namelen; void *iov; u32 iovlen; void *control; u32 controllen; int flags; } h = {0, 0, &io, 1, &c, sizeof c, 0};
        if (sys_sendmsg(D, &h) != (long)sizeof f) goto bad;
    }
    talk_file = m; talk_event = ev; talk_at = 0;
    return 0;
bad:
    if (m >= 0) sys_close(m);
    if (ev >= 0) sys_close(ev);
    return -1;
}
static void talk_close(void) {
    u32 off = 0;
    if (talk_file < 0) return;
    sys_lseek(talk_file, 24, SEEK_SET); sys_write(talk_file, &off, 4);
    if (D >= 0) ipc_send(OP_TALK_END, 4, 0, 0, 0);
    sys_close(talk_file); sys_close(talk_event); sys_unlink(TALK_FILE); talk_file = talk_event = -1;
}
static void talk_put(const void *p, u32 n) {
    u32 first = TALK_ROOM - talk_at < n ? TALK_ROOM - talk_at : n;
    sys_lseek(talk_file, 64 + talk_at, SEEK_SET); sys_write(talk_file, p, first);
    if (first < n) { sys_lseek(talk_file, 64, SEEK_SET); sys_write(talk_file, (const u8 *)p + first, n - first); }
    talk_at = (talk_at + n) % TALK_ROOM;
}
static int base64(char c) { return c >= 'A' && c <= 'Z' ? c - 'A' : c >= 'a' && c <= 'z' ? c - 'a' + 26 : digit(c) ? c - '0' + 52 : c == '+' ? 62 : c == '/' ? 63 : -1; }

/* talk=<base64 of 8 kHz mu-law>, up to about a second at a time */
static void talk(const char *v) {
    static short last; short pcm[320]; int n = 0, have = 0; u32 bits = 0, rp = 0; u64 tick = 1;
    if (!C.block || talk_open() < 0) return;
    talk_until = now() + 3; ipc_until = now() + 30;
    for (int c; (c = base64(*v)) >= 0; v++) {
        bits = bits << 6 | (u32)c; have += 6;
        if (have < 8) continue;
        have -= 8;
        int u = ~(bits >> have) & 0xff, s = (((u & 15) << 3) + 0x84) << (u >> 4 & 7); s = u & 0x80 ? 0x84 - s : s - 0x84;
        pcm[n++] = (short)((last + s) / 2); pcm[n++] = last = (short)s; /* 8 to 16 kHz */
        if (n < 320) continue;
        n = 0;
        sys_lseek(talk_file, 20, SEEK_SET); sys_read(talk_file, &rp, 4);
        if (((rp - talk_at - 1) & (TALK_ROOM - 1)) < 648) continue; /* full */
        u32 h[2] = {640, 0};
        talk_put(h, 8); talk_put(pcm, 640);
        sys_lseek(talk_file, 16, SEEK_SET); sys_write(talk_file, &talk_at, 4);
        sys_write(talk_event, &tick, 8);
    }
}

/* ---- live video: hand the camera's own RTSP stream on to Roost, with the sound --------------------- */
#define LIVE_EVERY 350 /* ms */
static int card_run(void);
static void why(const char *what, int n) { struct buf b = {g_why, 0, sizeof g_why}; put(&b, what); put(&b, " "); puti(&b, n); }
/* The stock program only starts its video server when hardware_test.conf on the card or in /config says so.
 * With a new or emptied card and no copy on the camera it is missing: write it, and start again once. */
static void no_server(int e) {
    static const char T[] = "[hardware_test]\nlonglive=1\nrtsp=1\n", *const at[] = {CARD "/hardware_test.conf", "/config/hardware_test.conf"};
    static char t[2048]; int have = 0;
    for (int i = 0; i < 2; i++) if (slurp(at[i], t, sizeof t) > 0) { have = strstr(t, "rtsp=1") ? 1 : 2; break; } /* the card's counts */
    why(have == 1 ? "no video server, although it is switched on" : have ? "the video server is switched off on the SD card" : "no video server", e);
    if (have || !C.block || !exists("/config/roost/start.sh") || g_trial) return;
    if (spit(at[1], T, sizeof T - 1)) return;
    sys_sync(); why("no video server, so the camera starts again with one", e); poll_roost();
    hangup(); run("/usr/bin/reboot"); nap(60);
}
static void live(void) {
    static char t[4096]; static u8 v[PART]; char path[64], id[9]; u8 r4[4]; int s = -1, at, n = 0, whole = 0, r, seq = 0; long beat = now();
    /* Right after a start the video server may still be starting. */
    for (int k = 0; ; k++) {
        for (int i = 0; i < 20 && (s = dial(SOCK_STREAM, i & 1 && g_ip ? g_ip : 0x0100007f, 554, 10)) < 0; i++) nap_ms(300);
        if (s < 0) { no_server(s); return; }
        if ((at = rtsp(s, "DESCRIBE", "Accept: application/sdp\r\n", t, sizeof t - 40)) >= 0) break;
        why(g_other ? "no answer to DESCRIBE for the other picture" : "no answer to DESCRIBE", at);
        sys_close(s); g_other = !g_other;
        if (k) return;
        if (reach_roost() != 200 || !g_live) return; /* this takes a while, so ask whether it is still wanted */
    }
    randoms(r4, 4); hex(r4, 4, id);
    struct buf b = {path, 0, sizeof path};
#define LIVE_PATH b.n = 0; put(&b, "/api/camera/live/"); put(&b, id); put(&b, "/"); putu(&b, seq++)
    LIVE_PATH;
    { struct buf d = {t, len(t), sizeof t}; if (ring_open()) put(&d, "\r\na=roost-sound:aac\r\n"); }
    if ((r = ask(path, t + at, len(t + at), -1)) != 200) { why("Roost did not take the video", r); goto out; }
    if ((r = rtsp(s, "SETUP", "Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\n", t, sizeof t)) < 0) { why("no answer to SETUP", r); goto out; }
    const char *ses = header(t, "session:"); char m[96]; struct buf q = {m, 0, sizeof m};
    put(&q, "Session: ");
    if (ses) for (char c[2] = {0, 0}; *ses > 32 && *ses != ';' && q.n < 80; ses++) { c[0] = *ses; put(&q, c); }
    put(&q, "\r\nRange: npt=0.000-\r\n");
    if ((r = rtsp(s, "PLAY", m, t, sizeof t)) < 0) { why("no answer to PLAY", r); goto out; }
    struct timeval to = {0, 50000}; sys_setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &to, sizeof to);
    if (ring) ring_at = ring_next();
    u32 sent = now_ms(), got = sent;
    for (;;) {
        r = sys_recv(s, v + n, (int)sizeof v - n - 8192);
        if (r == 0 || (r < 0 && r != -EAGAIN) || (r < 0 && now_ms() - got > 10000)) { why(seq < 3 ? "the camera sent no video" : "the video ended", r); break; }
        if (r > 0) { n += r; got = now_ms(); }
        /* `whole` is where the last complete packet ends. Sound may only go in there. */
        while (n - whole >= 4 && v[whole] == '$') { int k = 4 + (v[whole + 2] << 8 | v[whole + 3]); if (n - whole < k) break; whole += k; }
        if (n - whole >= 4 && v[whole] != '$') whole = n;
        if (ring && whole < (int)sizeof v - 24576) {
            static u8 a[8192]; int k = sound(a, sizeof a);
            if (k) { memmove(v + whole + k, v + whole, n - whole); memcpy(v + whole, a, k); whole += k; n += k; }
        }
        if (n < (int)sizeof v - 24576 && (now_ms() - sent < LIVE_EVERY || !whole)) continue;
        if (!whole) whole = n;
        LIVE_PATH;
        if ((r = ask(path, v, whole, -1)) != 200) { why("Roost stopped taking the video", r); break; }
        if (seq == 3) why("sending", 0);
        n -= whole; memmove(v, v + whole, n); whole = 0; sent = now_ms();
        char f[4], *w = strstr((char *)R, "\ntalk="); int asked = field("poll", f, sizeof f); /* Roost has something for us right now */
        if (!field("live", f, sizeof f) || f[0] != '1') g_live = 0;
        if (w) talk(w + 6); else if (talk_file >= 0 && now() >= talk_until) talk_close();
        guard(); ipc_tend(); chip_events(); trail();
        if (card_run()) g_now = 1;
        if (asked || g_now || now() - beat >= 10) { beat = now(); if (poll_roost() != 200) break; }
        if (!g_live || U.kind) break;
    }
out:
    talk_close();
    sys_close(s);
    give_back(v, sizeof v);
}

/* ---- uploading recordings ------------------------------------------------------ */
static u32 seen[SEEN_SLOTS]; static int nseen, seen_ready;
static struct { u32 h; int size, live; long since; } pend[16];
static long clip_retry;

static u32 hash(const char *s) { u32 h = 2166136261u; while (*s) h = (h ^ (u8)*s++) * 16777619u; return h ? h : 1; }
static int is_seen(u32 h) { for (u32 i = h & (SEEN_SLOTS - 1); seen[i]; i = (i + 1) & (SEEN_SLOTS - 1)) if (seen[i] == h) return 1; return 0; }
static void mark(u32 h) {
    if (nseen >= SEEN_SLOTS - 64 || is_seen(h)) return;
    u32 i = h & (SEEN_SLOTS - 1); while (seen[i]) i = (i + 1) & (SEEN_SLOTS - 1);
    seen[i] = h; nseen++;
}
static void remember(u32 h) {
    char l[10]; mark(h);
    for (int i = 0; i < 8; i++) l[i] = "0123456789abcdef"[(h >> (28 - 4 * i)) & 15];
    l[8] = '\n';
    int f = sys_open(SEEN_FILE, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (f >= 0) { sys_write(f, l, 9); sys_close(f); }
}
static int load_seen(void) { /* returns 1 if there was a list */
    static char t[4096]; int f = sys_open(SEEN_FILE, O_RDONLY, 0), r, k = 0; u32 v = 0;
    memset(seen, 0, sizeof seen); nseen = 0;
    if (f < 0) return 0;
    while ((r = sys_read(f, t, sizeof t)) > 0) for (int i = 0; i < r; i++) {
        char c = t[i];
        if (c == '\n') { if (k == 8 && v) mark(v); k = 0; v = 0; }
        else { v = v << 4 | (u32)(digit(c) ? c - '0' : (c - 'a' + 10) & 15); k++; }
    }
    sys_close(f); return 1;
}

/* Calls found() for each recording below DCIM, and each picture if asked; stops when found() returns nonzero. */
static int walk_pictures;
static int walk(const char *dir, int depth, int (*found)(const char *, u32)) {
    char path[256]; int f = sys_open(dir, O_RDONLY, 0), r, stop = 0;
    char ents[2048] __attribute__((aligned(8)));
    if (f < 0) return -1;
    while (!stop && (r = sys_getdents64(f, ents, sizeof ents)) > 0) {
        for (int o = 0; o < r && !stop; ) {
            struct d64 { u64 ino, off; u16 reclen; u8 type; char name[]; } *d = (void *)(ents + o);
            o += d->reclen;
            int n = len(d->name);
            if (d->name[0] == '.' || len(dir) + n + 2 > (int)sizeof path) continue;
            struct buf b = {path, 0, sizeof path}; put(&b, dir); put(&b, "/"); put(&b, d->name);
            if (d->type == 4) { if (depth < 4) stop = walk(path, depth + 1, found) > 0; }
            else if (n > 4 && (same(d->name + n - 4, ".mp4") || (walk_pictures && same(d->name + n - 4, ".jpg")))) stop = found(path, hash(path + sizeof DCIM - 1));
        }
    }
    sys_close(f); return stop;
}
static int note_old(const char *p, u32 h) { (void)p; if (!is_seen(h)) remember(h); return 0; }

/* A recording cannot be played before its index ("moov") is written, which the camera does at the end. */
static int has_index(int f, int size) {
    u8 b[8]; u32 at = 0;
    for (int i = 0; i < 4000 && at + 8 <= (u32)size; i++) {
        if (sys_lseek(f, at, SEEK_SET) < 0 || sys_read(f, b, 8) != 8) return 0;
        u32 n = (u32)b[0] << 24 | b[1] << 16 | b[2] << 8 | b[3];
        if (n < 8 || n > (u32)size - at) return 0;
        if (b[4] == 'm' && b[5] == 'o' && b[6] == 'o' && b[7] == 'v') return 1;
        at += n;
    }
    return 0;
}

static int consider(const char *path, u32 h) {
    if (is_seen(h)) return 0;
    int f = sys_open(path, O_RDONLY, 0), size, i, spare = -1; char m[8];
    if (f < 0) return 0;
    size = sys_lseek(f, 0, SEEK_END); sys_lseek(f, 0, SEEK_SET);
    int ok = sys_read(f, m, 8) == 8 && m[4] == 'f' && m[5] == 't' && m[6] == 'y' && m[7] == 'p';
    for (i = 0; i < 16 && pend[i].h != h; i++) if (!pend[i].h) spare = i;
    if (i == 16) { /* new: wait until the camera has finished writing it */
        if (spare >= 0) { pend[spare].h = h; pend[spare].size = size; pend[spare].since = now(); pend[spare].live = 1; }
        sys_close(f); return 0;
    }
    pend[i].live = 1;
    if (!ok || size != pend[i].size) { pend[i].size = size; pend[i].since = now(); sys_close(f); return 0; }
    /* Every second counts for the battery, so off it goes as soon as it has its index. Without one, a restart
     * has cut it short. Roost gets it after a minute and decides. */
    if (now() - pend[i].since < 60 && !has_index(f, size)) { sys_close(f); return 0; }
    sys_lseek(f, 0, SEEK_SET);
    int code = 413;
    if (size > 0 && size <= MAX_CLIP) { /* the name says when it was recorded */
        char to[128]; struct buf b = {to, 0, sizeof to}; const char *n = path; int fine = 1;
        for (const char *p = path; *p; p++) if (*p == '/') n = p + 1;
        for (const char *p = n; *p; p++) if (!digit(*p) && !(*p >= 'A' && *p <= 'Z') && !(*p >= 'a' && *p <= 'z') && !strchr("-+._", *p)) fine = 0;
        put(&b, "/api/camera/clip"); if (fine && len(n) < 80) { put(&b, "/"); put(&b, n); }
        code = ask(to, 0, size, f);
    }
    sys_close(f);
    if (code == 200 || code == 400 || code == 413) { /* done, or Roost will never take it */
        remember(h); pend[i].h = 0; if (code == 200) { g_sent++; g_now = 1; } /* and ask Roost right away whether that was all */
    } else clip_retry = now() + 60;
    return 1; /* one per round, so the guard keeps running */
}

static void clips(void) {
    int d = sys_open(DCIM, O_RDONLY, 0);
    if (d < 0) { seen_ready = 0; return; } /* no card, or it was changed */
    sys_close(d);
    if (!seen_ready) {
        sys_mkdir(CARD "/roost", 0755);
        if (!load_seen()) {
            int f = sys_open(SEEN_FILE, O_WRONLY | O_CREAT, 0644);
            if (f < 0) return;
            sys_close(f);
            if (!C.backfill) walk(DCIM, 0, note_old); /* recordings from before Roost stay put */
        }
        memset(pend, 0, sizeof pend); seen_ready = 1;
    }
    if (now() < clip_retry) return;
    for (int i = 0; i < 16; i++) pend[i].live = 0;
    if (walk(DCIM, 0, consider) == 0) /* a full pass: forget files that were deleted */
        for (int i = 0; i < 16; i++) if (!pend[i].live) pend[i].h = 0;
    clips_open = 0;
    for (int i = 0; i < 16; i++) if (pend[i].h) clips_open = 1;
}

/* ---- looking at the SD card from Roost ------------------------------------------------------
 *
 * card=<id> list                          names and sizes, in pages; the last line is "."
 * card=<id> read <from> <bytes> <name>    part of one file
 * Answers go to /api/camera/card/<id>/<page>, or .../no when it did not work.
 */
static char page[16384]; static struct buf pg = {page, 0, sizeof page}; static int page_no, page_bad;
static const char *card_path(const char *what) {
    static char p[64]; struct buf b = {p, 0, sizeof p};
    put(&b, "/api/camera/card/"); put(&b, card_id); put(&b, "/"); if (what) put(&b, what); else putu(&b, page_no++);
    return p;
}
static int list_one(const char *path, u32 h) {
    int f = sys_open(path, O_RDONLY, 0); (void)h;
    if (f < 0) return 0;
    int size = sys_lseek(f, 0, SEEK_END); sys_close(f);
    if (size <= 0) return 0;
    if (pg.n > (int)sizeof page - 300) { if (ask(card_path(0), page, pg.n, -1) != 200) return page_bad = 1; pg.n = 0; guard(); }
    putu(&pg, size); put(&pg, " "); put(&pg, path + sizeof DCIM); put(&pg, "\n");
    return 0;
}
static int card_run(void) { /* 1 if there was something to do */
    char *p = card_job; int from, n, f = -1, size;
    if (!card_id[0]) return 0;
    memcpy(card_last, card_id, sizeof card_id);
    if (same(p, "list")) {
        pg.n = page_no = page_bad = 0; walk_pictures = 1;
        int r = walk(DCIM, 0, list_one); walk_pictures = 0;
        if (r < 0) ask(card_path("no"), "no card", 7, -1);
        else if (!page_bad) { put(&pg, ".\n"); ask(card_path(0), page, pg.n, -1); }
    } else if (starts(p, "read ") && !strstr(p, "..")) {
        char to[300]; struct buf b = {to, 0, sizeof to};
        from = (int)parse_long(p + 5); p = strchr(p + 5, ' '); n = p ? (int)parse_long(p + 1) : -1; p = p ? strchr(p + 1, ' ') : 0;
        put(&b, DCIM "/"); if (p && len(p) < 256) { put(&b, p + 1); f = sys_open(to, O_RDONLY, 0); }
        size = f < 0 ? -1 : (int)sys_lseek(f, 0, SEEK_END);
        if (from < 0 || n <= 0 || from >= size) ask(card_path("no"), "no such file", 12, -1);
        else { page_no = 0; file_from = from; ask(card_path(0), 0, n < size - from ? n : size - from, f); file_from = 0; }
        if (f >= 0) sys_close(f);
    } else ask(card_path("no"), "?", 1, -1);
    card_id[0] = 0;
    return 1;
}

/* ---- status.txt on the card, for when there is no other way to see in ----------- */
static void status(int force) {
    static char t[1024], old[1024]; static long last;
    struct buf b = {t, 0, sizeof t};
    if (!force && now() - last < 60) return;
    put(&b, "roost-agent " VERSION "\r\nConnected to Roost: ");
    if (g_http == 200) put(&b, g_cloudy ? "yes, through its web address" : "yes, on the home network");
    else if (!C.haskey) put(&b, "NO - key= is missing in roost.conf. Download the card files from Roost again");
    else if (g_http == 401 || g_http == 403) { put(&b, "NO - Roost refused the camera ("); putu(&b, g_http); put(&b, "). Download the card files again, and check that Remote Access is on in Roost"); }
    else if (g_http == E_CERT) put(&b, "NO - the web address did not prove that it is yours (certificate)");
    else if (g_http == E_TLS) put(&b, "NO - no secure connection to the web address");
    else if (g_http == E_SIGN) put(&b, "NO - something answered, but it is not this camera's Roost");
    else if (g_http == E_NAME) put(&b, "NO - could not look up the web address (no internet on this Wi-Fi?)");
    else if (!g_http) put(&b, "not tried yet");
    else { put(&b, g_http > 0 ? "NO - HTTP " : "NO - connection error "); puti(&b, g_http > 0 ? g_http : -g_http); }
    put(&b, "\r\nRoost at home:      "); if (C.server) { putip(&b, C.server); put(&b, ":"); putu(&b, C.port); } else put(&b, "not set");
    put(&b, "\r\nRoost anywhere:     "); put(&b, C.host[0] ? C.host : "not set");
    put(&b, "\r\nCamera address:     "); if (g_ip) putip(&b, g_ip); else put(&b, "unknown");
    put(&b, "\r\nInternet blocked:   "); put(&b, g_blocked ? "yes, except Roost" : C.block ? "NO - could not add the block" : "no (block_internet=0)");
    put(&b, "\r\nClips uploaded:     "); putu(&b, g_sent);
    put(&b, "\r\nLast update:        "); put(&b, g_note[0] ? g_note : "none"); put(&b, "\r\n");
    if (same(t, old)) return;
    if (spit(STATUS_FILE, t, b.n) < 0) return;
    memcpy(old, t, sizeof t); last = now();
}

static int main_(int argc, char **argv) {
    char w[40]; u8 h[32]; long beat = 0, reread = 0, scan = 0, born = now(); int wait = 2;
    int lock = sys_open("/tmp/roost-agent.lock", O_WRONLY | O_CREAT, 0600);
    if (lock >= 0 && sys_flock(lock, LOCK_EX_NB) < 0) return 3; /* already running */
    argc--; argv++;
    if (argc && same(*argv, "--trial")) { g_trial = 1; argc--; argv++; sys_alarm(TRIAL_SECONDS); }
    C.block = 1; guard(); /* before anything else */
    if (file_sha("/proc/self/exe", h) > 0) { hex(h, 6, g_build); }
    if (slurp("/tmp/wakeup_type", w, sizeof w) > 0) { for (int i = 0; w[i]; i++) if (!digit(w[i])) w[i] = 0; g_wake = parse_int(w, -1); }
    if (slurp("/system/roost/build", g_system, sizeof g_system) > 0) { for (char *p = g_system; *p; p++) if (*p < 33 || *p > 126 || *p == '"' || *p == '\\') *p = 0; }
    else memcpy(g_system, "stock", 6);
    if (!g_trial && slurp(UPDATE_NOTE, w, 17) > 0) { note(w, "failed: the new version could not reach Roost, so the old one is back"); sys_unlink(UPDATE_NOTE); }
    tls_setup();
    /* It slept away from home, so it has most likely woken up there: save the seconds of looking for home first. */
    if (slurp(SAVER_FILE, w, sizeof w) > 0 && w[0] - '1' >= WAY_WEB) { g_cloudy = 1; lan_at = now() + 30; }
    if (app_byte(APP_STANDBY) == 1) g_down = 1; /* an earlier copy of this program allowed it */
    for (;;) {
        long t = now();
        if (t >= reread) { load_conf(argc, argv); reread = t + 10; }
        guard(); ipc_tend(); trail();
        { int m = g_moves; chip_events(); if (g_moves != m) g_now = 1; }
        if (!g_trial && g_http == 200 && !g_down && g_dark != 1) motion_on();
        if (!g_trial) { dark_tend(t - born); lamp_tend(); }
        if (!g_trial) firmware_state();
        if (C.haskey && (t >= beat || (g_now && g_http == 200))) {
            int was = g_http, e = reach_roost();
            if (e == 200) wait = 2; else if ((wait *= 2) > (g_hello ? 60 : 8)) wait = g_hello ? 60 : 8; /* hurry at start, while Wi-Fi comes up */
            { static long lost, cut; /* no connection for a while: make sure the chip is not in the way */
              if (e == 200) lost = 0; else if (!lost) lost = now();
              if (lost && shut_done && now() - lost > 15) { shut_retry = now() + 1800; guard(); }
              if (lost && now() - lost > 45 && now() >= cut && !g_down) { cut = now() + 600; chip_unlink(); g_cloud = 0; } }
            beat = now() + (e == 200 ? g_now ? 0 : g_next : wait);
            status(g_http != was);
        } else status(0);
        if (g_http == 200 && !g_trial) {
            if (U.kind) { fetch_part(); beat = U.at % (PART * 8) ? beat : 0; continue; }
            if (card_run()) { beat = 0; continue; }
            if (g_live) { stay_awake(); live(); beat = 0; }
            if (C.clips && now() >= scan) { clips(); scan = now() + (clips_open > 0 || now() - born < 20 ? 1 : 5); }
        }
        /* Sleep when Roost says so. Without Roost, sleep too: motion wakes the camera, and a timer. */
        if (g_trial || U.kind || g_light) stay_awake();
        else if (g_http == 200) { if (g_sleep && !g_live && clips_open < 1) let_sleep(g_sleep); else stay_awake(); }
        else if (!g_down && now() - heard > LOST_SLEEP && now() - born > LOST_SLEEP && slurp(SAVER_FILE, w, sizeof w) > 0) {
            g_cloudy = w[0] - '1' >= WAY_WEB; if (g_cloudy && !g_cloud) find_cloud();
            g_alone = w[0] == 'a';
            if (g_alone || g_chip >= 0 || chip_link(w[0] - '1') == 0) let_sleep(LOST_ALARM);
        }
        if (Rn > 16384) { Rn = 0; give_back(R, sizeof R); }
        if (g_down && g_dark == 1) sensor(0); /* the stock program may switch it on again on its way down */
        if (g_down && g_alone && g_alarm && !g_now) hold_alarm(); else nap(1);
    }
}

__attribute__((used)) void start_c(long *sp) { sys_exit(main_((int)sp[0], (char **)(sp + 1))); }
__asm__(".globl __start\n.type __start,@function\n.set push\n.set noreorder\n.set noat\n__start:\n"
        "move $4, $sp\naddiu $sp, $sp, -32\nli $1, -8\nand $sp, $sp, $1\njal start_c\nnop\n.set pop\n");
