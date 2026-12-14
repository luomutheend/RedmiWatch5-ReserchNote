/*
 * Silent WAMR boot initializer for Canopus Supervisor on o65m (3.110.078).
 *
 * Mirrors the production installer's post-insmod CPC2 sequence without opening
 * the Manager UI on cold boot:
 *   1. NATIVE_STAGE 0  (cmd=13, stage=0) -> register native Manager app
 *   2. NATIVE_STAGE 2  (cmd=13, stage=2) -> publish Manager launcher icon
 *   3. RESTORE_BOOT    (cmd=14)          -> restore & activate enabled modules
 *   4. NATIVE_STAGE 1  (cmd=13, stage=1) -> register enabled module pages
 *   5. NATIVE_STAGE 2  (cmd=13, stage=2) -> refresh launcher app list
 *
 * Build on host (clang + lld):
 *   clang --target=wasm32 -O2 -nostdlib -Wl,--no-entry \
 *     -Wl,--export=main -Wl,--allow-undefined \
 *     -o cpc_boot_init.wasm cpc_boot_init.c
 *
 * Run on watch (65 KB WAMR stack; avoids /bin/sh 4 KB stack overflow):
 *   iwasm --interp --heap-size=16384 /data/canopus/cpc_boot_init.wasm
 */
#include <stdint.h>
#include <stddef.h>

extern int open(const char *path, int oflag, void *mode_ptr); /* ($i*)i */
extern int read(int fd, void *buf, uint32_t count);          /* (i*i)i */
extern int write(int fd, const void *buf, uint32_t count);   /* (i*i)i */
extern int close(int fd);                                    /* (i)i */

#define O_RDWR 0x0003

#define CPC2_MAGIC        0x43504332u
#define CPC2_HEADER_SIZE  36u
#define CPC2_VERSION      1u
#define CPC2_ABI_MAJOR    2u
#define CMD_NATIVE_STAGE  13u
#define CMD_RESTORE_BOOT  14u
#define RESULT_COMPLETED  5u

static void put_u16le(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t)(v & 0xffu);
    p[1] = (uint8_t)((v >> 8) & 0xffu);
}

static void put_u32le(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xffu);
    p[1] = (uint8_t)((v >> 8) & 0xffu);
    p[2] = (uint8_t)((v >> 16) & 0xffu);
    p[3] = (uint8_t)((v >> 24) & 0xffu);
}

static uint32_t get_u32le(const uint8_t *p) {
    return (uint32_t)p[0] |
           ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) |
           ((uint32_t)p[3] << 24);
}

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

static int send_cpc2(const char *label, uint32_t cmd, uint32_t req_id,
                     int has_u32_payload, uint32_t payload_val) {
    uint8_t req[40];
    uint8_t resp[64];
    uint32_t plen = has_u32_payload ? 4u : 0u;
    uint32_t total = CPC2_HEADER_SIZE + plen;

    put_u32le(req + 0, CPC2_MAGIC);
    put_u16le(req + 4, CPC2_HEADER_SIZE);
    put_u16le(req + 6, CPC2_VERSION);
    put_u16le(req + 8, CPC2_ABI_MAJOR);
    put_u16le(req + 10, 0u);
    put_u32le(req + 12, total);
    put_u32le(req + 16, cmd);
    put_u32le(req + 20, req_id);
    put_u32le(req + 24, 0u);
    put_u32le(req + 28, 0u);
    put_u32le(req + 32, plen);
    if (has_u32_payload) {
        put_u32le(req + 36, payload_val);
    }

    int dfd = open("/dev/canopus", O_RDWR, NULL);
    write_str("canopus_boot: ");
    write_str(label);
    if (dfd < 0) {
        write_str(" open_err=");
        write_int(dfd);
        write_str("\n");
        return -1;
    }
    int w = write(dfd, req, total);
    /* Single read immediately after write; never loop-read /dev/canopus. */
    int r = (w == (int)total) ? read(dfd, resp, CPC2_HEADER_SIZE) : -1;
    close(dfd);

    write_str(" w=");
    write_int(w);
    write_str(" r=");
    write_int(r);
    if (r >= (int)CPC2_HEADER_SIZE && get_u32le(resp) == CPC2_MAGIC) {
        uint32_t res = get_u32le(resp + 28);
        write_str(" result=");
        write_int((int)res);
        write_str("\n");
        return (res == RESULT_COMPLETED) ? 0 : (int)res;
    }
    write_str(" bad_reply\n");
    return -2;
}

int main(void) {
    int rc = 0;
    if (send_cpc2("STAGE0_MGR", CMD_NATIVE_STAGE, 1u, 1, 0u) != 0) rc = 1;
    if (send_cpc2("STAGE2_ICON", CMD_NATIVE_STAGE, 2u, 1, 2u) != 0) rc = 1;
    /* Non-critical: third-party module restore failure must not block Manager. */
    (void)send_cpc2("RESTORE_BOOT", CMD_RESTORE_BOOT, 3u, 0, 0u);
    (void)send_cpc2("STAGE1_MODS", CMD_NATIVE_STAGE, 4u, 1, 1u);
    (void)send_cpc2("STAGE2_REFRESH", CMD_NATIVE_STAGE, 5u, 1, 2u);
    return rc;
}
