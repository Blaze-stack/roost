/* The handful of C library functions Mbed TLS and the agent need. */
#include "sys.h"
#include <stddef.h>
#include <string.h>

void *memcpy(void *d, const void *s, size_t n) {
    u8 *p = d; const u8 *q = s;
    if ((((size_t)p | (size_t)q) & 3) == 0)
        for (; n >= 4; n -= 4, p += 4, q += 4) *(u32 *)p = *(const u32 *)q;
    while (n--) *p++ = *q++;
    return d;
}
void *memmove(void *d, const void *s, size_t n) {
    u8 *p = d; const u8 *q = s;
    if (p <= q || p >= q + n) return memcpy(d, s, n);
    while (n--) p[n] = q[n];
    return d;
}
void *memset(void *d, int c, size_t n) {
    u8 *p = d;
    while (n && ((size_t)p & 3)) *p++ = (u8)c, n--;
    for (u32 w = (u8)c * 0x01010101u; n >= 4; n -= 4, p += 4) *(u32 *)p = w;
    while (n--) *p++ = (u8)c;
    return d;
}
int memcmp(const void *a, const void *b, size_t n) {
    const u8 *p = a, *q = b;
    for (; n--; p++, q++) if (*p != *q) return *p - *q;
    return 0;
}
size_t strlen(const char *s) { size_t n = 0; while (s[n]) n++; return n; }
int strcmp(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return (u8)*a - (u8)*b; }
int strncmp(const char *a, const char *b, size_t n) {
    for (; n && *a && *a == *b; n--) a++, b++;
    return n ? (u8)*a - (u8)*b : 0;
}
char *strchr(const char *s, int c) { for (;; s++) { if (*s == (char)c) return (char *)s; if (!*s) return 0; } }
char *strstr(const char *s, const char *f) {
    size_t n = strlen(f);
    for (; *s; s++) if (!strncmp(s, f, n)) return (char *)s;
    return n ? 0 : (char *)s;
}
int roost_no_snprintf(char *b, size_t n, const char *f, ...) { (void)f; if (n) *b = 0; return -1; }
