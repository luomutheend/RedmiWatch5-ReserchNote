#include <stdint.h>
#include <stddef.h>

extern int open(const char *path, int oflag, void *mode_ptr);
extern int read(int fd, void *buf, uint32_t count);
extern int write(int fd, const void *buf, uint32_t count);
extern int close(int fd);

#define O_RDONLY 0x0001
#define O_RDWR   0x0003

static uint8_t req_buf[256];
static uint8_t resp_buf[512];

static size_t c_strlen(const char *s) {
    size_t n = 0;
    while (s[n]) n++;
    return n;
}

static void out_str(const char *s) {
    write(1, s, (uint32_t)c_strlen(s));
}

static void out_int(int v) {
    char buf[16];
    int i = 0;
    if (v == 0) {
        write(1, "0", 1);
        return;
    }
    if (v < 0) {
        write(1, "-", 1);
        v = -v;
    }
    uint32_t u = (uint32_t)v;
    while (u > 0 && i < 15) {
        buf[i++] = (char)('0' + (u % 10u));
        u /= 10u;
    }
    while (i > 0) {
        write(1, &buf[--i], 1);
    }
}

static void out_hex(const uint8_t *p, int len) {
    static const char hx[] = "0123456789abcdef";
    char pair[2];
    for (int i = 0; i < len; i++) {
        pair[0] = hx[(p[i] >> 4) & 0xf];
        pair[1] = hx[p[i] & 0xf];
        write(1, pair, 2);
    }
}

static void send_one(const char *label, const char *req_path) {
    int rfd = open(req_path, O_RDONLY, NULL);
    if (rfd < 0) {
        out_str(label);
        out_str(": open_req=");
        out_int(rfd);
        out_str("\n");
        return;
    }
    int n = read(rfd, req_buf, sizeof(req_buf));
    close(rfd);
    if (n <= 0) {
        out_str(label);
        out_str(": read_req=");
        out_int(n);
        out_str("\n");
        return;
    }
    int dfd = open("/dev/canopus", O_RDWR, NULL);
    if (dfd < 0) {
        out_str(label);
        out_str(": open_dev=");
        out_int(dfd);
        out_str("\n");
        return;
    }
    int w = write(dfd, req_buf, (uint32_t)n);
    int r = read(dfd, resp_buf, sizeof(resp_buf));
    close(dfd);

    out_str(label);
    out_str(": write=");
    out_int(w);
    out_str(" read=");
    out_int(r);
    if (r > 0) {
        out_str(" hex=");
        out_hex(resp_buf, r);
    }
    out_str("\n");
}

int main(void) {
    send_one("INSTALL", "/tmp/req_install.bin");
    send_one("ENABLE", "/tmp/req_enable.bin");
    send_one("ACTIVATE", "/tmp/req_activate.bin");
    return 0;
}
