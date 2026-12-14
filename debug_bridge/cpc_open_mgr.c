#include <stdint.h>
#include <stddef.h>

extern int open(const char *path, int oflag, void *mode_ptr); /* ($i*)i */
extern int read(int fd, void *buf, uint32_t count);          /* (i*i)i */
extern int write(int fd, const void *buf, uint32_t count);   /* (i*i)i */
extern int close(int fd);                                    /* (i)i */

#define O_RDWR 0x0003

static const uint8_t req_native_stage0[40] = {
    0x32, 0x43, 0x50, 0x43,
    0x24, 0x00, 0x01, 0x00,
    0x02, 0x00, 0x00, 0x00,
    0x28, 0x00, 0x00, 0x00,
    0x0d, 0x00, 0x00, 0x00,
    0x0a, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00,
    0x04, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00
};

static const uint8_t req_open_mgr[36] = {
    0x32, 0x43, 0x50, 0x43,
    0x24, 0x00, 0x01, 0x00,
    0x02, 0x00, 0x00, 0x00,
    0x24, 0x00, 0x00, 0x00,
    0x1d, 0x00, 0x00, 0x00,
    0x0b, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00
};

static void write_str(const char *s) {
    uint32_t n = 0;
    while (s[n]) n++;
    if (n) write(1, s, n);
}

static void write_int(int v) {
    char buf[16];
    int i = 0;
    uint32_t u;
    if (v < 0) {
        write(1, "-", 1);
        u = (uint32_t)(-(v + 1)) + 1u;
    } else {
        u = (uint32_t)v;
    }
    if (u == 0) {
        write(1, "0", 1);
        return;
    }
    while (u > 0) {
        buf[i++] = (char)('0' + (u % 10u));
        u /= 10u;
    }
    while (i > 0) {
        write(1, &buf[--i], 1);
    }
}

static void write_hex(const uint8_t *buf, int len) {
    static const char hex[] = "0123456789abcdef";
    char out[2];
    for (int i = 0; i < len; i++) {
        out[0] = hex[(buf[i] >> 4) & 0xf];
        out[1] = hex[buf[i] & 0xf];
        write(1, out, 2);
    }
}

static void send_frame(const char *label, const uint8_t *req, uint32_t len) {
    uint8_t resp[512];
    int dfd = open("/dev/canopus", O_RDWR, NULL);
    write_str(label);
    if (dfd < 0) {
        write_str(": open_err=");
        write_int(dfd);
        write_str("\n");
        return;
    }
    int w = write(dfd, req, len);
    int r = (w >= 0) ? read(dfd, resp, sizeof(resp)) : -1;
    close(dfd);
    write_str(": write=");
    write_int(w);
    write_str(" read=");
    write_int(r);
    if (r > 0) {
        write_str(" hex=");
        write_hex(resp, r);
    }
    write_str("\n");
}

int main(void) {
    send_frame("NATIVE_STAGE0", req_native_stage0, 40);
    send_frame("OPEN_MGR", req_open_mgr, 36);
    return 0;
}
