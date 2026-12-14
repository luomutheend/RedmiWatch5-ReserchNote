/*
 * hrv_probe.c — Read-Only uORB PPG / Accel / State Probe for o65m (FW 3.110.078)
 * targeting built-in `iwasm` (WAMR) runtime.
 *
 * Strictly read-only: opens /dev/uorb/* with O_RDONLY | O_NONBLOCK | O_CLOEXEC,
 * queries SNIOC_GET_STATE (0x0A80), captures a ~2s window per PPG/Accel channel,
 * prints compact summary (< 3 KB, safe for 15.5 KB /tmp), and closes all fds so
 * hardware sensors (PPG LED) immediately power down.
 *
 * Verified ABI pitfalls handled:
 *   - NuttX O_RDONLY=0x0001, O_NONBLOCK=0x0040, O_CLOEXEC=0x0400
 *   - WAMR ioctl_wrapper @ 0x607CED78 expects va_list pointer arg `(ii*)i` and
 *     translates *(uint32_t *)arg via wasm_runtime_addr_app_to_native().
 *     -> Safe for pointer-arg ioctls like SNIOC_GET_STATE (0x0A80) & SNIOC_UPDATED (0x0A91).
 *     -> Do NOT pass scalar-arg ioctls like SNIOC_SET_INTERVAL (0x0A81) through it.
 *
 * Build (macOS Homebrew LLVM / clang):
 *   clang --target=wasm32 -Os -nostdlib -fno-builtin \
 *     -Wl,--no-entry -Wl,--export=main -Wl,--allow-undefined \
 *     -o hrv_probe.wasm hrv_probe.c
 *
 * Run on watch (via debug shell):
 *   iwasm --interp --heap-size=16384 /data/quickapp/files/com.hrv.o65m/hrv_probe.wasm
 */

#include <stdint.h>
#include <stddef.h>

/* Verified WAMR NativeSymbol imports on o65m FW 3.110.078 */
extern int open(const char *path, int oflag, void *mode_ptr);     /* ($i*)i */
extern int read(int fd, void *buf, uint32_t count);               /* (i*i)i */
extern int write(int fd, const void *buf, uint32_t count);        /* (i*i)i */
extern int close(int fd);                                         /* (i)i   */
extern int ioctl(int fd, int req, void *va_arg_ptr);              /* (ii*)i */
extern int usleep(uint32_t usec);                                 /* (i)i   */

#define O_RDONLY    0x0001
#define O_NONBLOCK  0x0040
#define O_CLOEXEC   0x0400

/* Verified NuttX _SNIOCBASE = 0x0A00 on o65m FW 3.110.078 (uorb.c @ 0x608D3882) */
#define SNIOC_GET_STATE  0x0A80  /* arg: struct sensor_state_s * */
#define SNIOC_UPDATED    0x0A91  /* arg: uint8_t/bool *          */

/* Verified struct layouts from vela_ap.bin orb_metadata & o_cb disassembly */
struct sensor_state_s {
    uint32_t esize;
    uint32_t nbuffer;
    uint32_t min_latency;
    uint32_t min_interval;
    uint32_t nsubscribers;
    uint32_t nadvertisers;
    uint64_t generation;
};

struct sensor_ppgd_s {
    uint64_t timestamp;  /* +0x00 (us) */
    uint32_t ppg1;       /* +0x08 */
    uint32_t ppg2;       /* +0x0C */
    uint32_t current;    /* +0x10 */
    uint16_t gain1;      /* +0x14 */
    uint16_t gain2;      /* +0x16 */
};

struct sensor_accel_s {
    uint64_t timestamp;  /* +0x00 (us) */
    float temperature;   /* +0x08 */
    float x;             /* +0x0C */
    float y;             /* +0x10 */
    float z;             /* +0x14 */
};

struct algo_u64_u32_s {
    uint64_t timestamp;  /* +0x00 */
    uint32_t val;        /* +0x08 */
    uint32_t pad;        /* +0x0C */
};

/* --- Minimal stdout formatting (zero libc printf varargs ABI risk) --- */
static void out_str(const char *s) {
    uint32_t n = 0;
    while (s[n]) n++;
    if (n > 0) write(1, s, n);
}

static void out_u64(uint64_t v) {
    char buf[24];
    int i = 0;
    if (v == 0) {
        write(1, "0", 1);
        return;
    }
    while (v > 0 && i < 23) {
        buf[i++] = (char)('0' + (v % 10));
        v /= 10;
    }
    while (i > 0) {
        i--;
        write(1, &buf[i], 1);
    }
}

static void out_i32(int32_t v) {
    if (v < 0) {
        write(1, "-", 1);
        out_u64((uint64_t)(-(int64_t)v));
    } else {
        out_u64((uint64_t)v);
    }
}

static void out_hex8(uint8_t v) {
    static const char hex[] = "0123456789abcdef";
    char b[2];
    b[0] = hex[(v >> 4) & 0xF];
    b[1] = hex[v & 0xF];
    write(1, b, 2);
}

/* WAMR ioctl_wrapper expects pointer to a 32-bit slot holding the WASM pointer */
static int uorb_get_state(int fd, struct sensor_state_s *st) {
    uint32_t arg_slot = (uint32_t)(uintptr_t)st;
    return ioctl(fd, SNIOC_GET_STATE, &arg_slot);
}

static void print_state(const struct sensor_state_s *st, int rc) {
    if (rc < 0) {
        out_str(" st=ERR(");
        out_i32(rc);
        out_str(")");
        return;
    }
    out_str(" esz="); out_u64(st->esize);
    out_str(" nbuf="); out_u64(st->nbuffer);
    out_str(" int_us="); out_u64(st->min_interval);
    out_str(" sub="); out_u64(st->nsubscribers);
    out_str(" adv="); out_u64(st->nadvertisers);
}

static void probe_simple_topic(const char *path, uint32_t expect_sz) {
    out_str("[T] "); out_str(path);
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC, NULL);
    if (fd < 0) {
        out_str(" open=ERR\n");
        return;
    }
    struct sensor_state_s st;
    int rc = uorb_get_state(fd, &st);
    print_state(&st, rc);

    uint8_t buf[32];
    uint32_t rsz = (expect_sz <= sizeof(buf)) ? expect_sz : sizeof(buf);
    int n = read(fd, buf, rsz);
    out_str(" rd="); out_i32(n);
    if (n > 0) {
        out_str(" hex=");
        int show = (n < 16) ? n : 16;
        for (int i = 0; i < show; i++) {
            out_hex8(buf[i]);
        }
        if (n >= 12) {
            const struct algo_u64_u32_s *a = (const struct algo_u64_u32_s *)buf;
            out_str(" ts="); out_u64(a->timestamp);
            out_str(" v="); out_i32((int32_t)a->val);
        }
    }
    out_str("\n");
    close(fd);
}

static void probe_ppgd(const char *path) {
    out_str("\n[PPG] "); out_str(path);
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC, NULL);
    if (fd < 0) {
        out_str(" open=ERR\n");
        return;
    }
    struct sensor_state_s st;
    int rc = uorb_get_state(fd, &st);
    print_state(&st, rc);
    out_str("\n");

    struct sensor_ppgd_s batch[16];
    struct sensor_ppgd_s first3[3];
    uint32_t count = 0;
    uint64_t first_ts = 0, last_ts = 0;
    uint32_t min1 = 0xFFFFFFFFu, max1 = 0;
    uint32_t min2 = 0xFFFFFFFFu, max2 = 0;
    uint32_t last_cur = 0;
    uint16_t last_g1 = 0, last_g2 = 0;
    uint32_t agc_changes = 0;

    /* Sample for ~2.0 seconds (200 * 10 ms) */
    for (int tick = 0; tick < 200; tick++) {
        int n = read(fd, batch, sizeof(batch));
        if (n >= (int)sizeof(struct sensor_ppgd_s)) {
            int k = n / (int)sizeof(struct sensor_ppgd_s);
            for (int i = 0; i < k; i++) {
                const struct sensor_ppgd_s *p = &batch[i];
                if (count < 3) first3[count] = *p;
                if (count == 0) {
                    first_ts = p->timestamp;
                    last_cur = p->current;
                    last_g1 = p->gain1;
                    last_g2 = p->gain2;
                } else {
                    if (p->current != last_cur || p->gain1 != last_g1 || p->gain2 != last_g2) {
                        agc_changes++;
                        last_cur = p->current;
                        last_g1 = p->gain1;
                        last_g2 = p->gain2;
                    }
                }
                last_ts = p->timestamp;
                if (p->ppg1 < min1) min1 = p->ppg1;
                if (p->ppg1 > max1) max1 = p->ppg1;
                if (p->ppg2 < min2) min2 = p->ppg2;
                if (p->ppg2 > max2) max2 = p->ppg2;
                count++;
            }
        }
        usleep(10000);
    }
    close(fd);

    out_str("  n="); out_u64(count);
    if (count >= 2 && last_ts > first_ts) {
        uint64_t dt_us = last_ts - first_ts;
        uint64_t hz_x10 = ((uint64_t)(count - 1) * 10000000ULL) / dt_us;
        out_str(" dt_ms="); out_u64(dt_us / 1000ULL);
        out_str(" hz="); out_u64(hz_x10 / 10ULL);
        out_str("."); out_u64(hz_x10 % 10ULL);
    }
    out_str(" agc_chg="); out_u64(agc_changes);
    out_str("\n");

    if (count > 0) {
        out_str("  ppg1=["); out_u64(min1); out_str(".."); out_u64(max1);
        out_str("] ppg2=["); out_u64(min2); out_str(".."); out_u64(max2);
        out_str("] cur="); out_u64(last_cur);
        out_str(" g="); out_u64(last_g1); out_str("/"); out_u64(last_g2);
        out_str("\n");
        uint32_t show = (count < 3) ? count : 3;
        for (uint32_t i = 0; i < show; i++) {
            out_str("  s"); out_u64(i);
            out_str(": ts="); out_u64(first3[i].timestamp);
            out_str(" p1="); out_u64(first3[i].ppg1);
            out_str(" p2="); out_u64(first3[i].ppg2);
            out_str(" cur="); out_u64(first3[i].current);
            out_str(" g="); out_u64(first3[i].gain1);
            out_str("/"); out_u64(first3[i].gain2);
            out_str("\n");
        }
    }
}

static void probe_accel(const char *path) {
    out_str("\n[ACC] "); out_str(path);
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC, NULL);
    if (fd < 0) {
        out_str(" open=ERR\n");
        return;
    }
    struct sensor_state_s st;
    int rc = uorb_get_state(fd, &st);
    print_state(&st, rc);
    out_str("\n");

    struct sensor_accel_s batch[16];
    struct sensor_accel_s first3[3];
    uint32_t count = 0;
    uint64_t first_ts = 0, last_ts = 0;

    /* Sample for ~1.5 seconds (150 * 10 ms) */
    for (int tick = 0; tick < 150; tick++) {
        int n = read(fd, batch, sizeof(batch));
        if (n >= (int)sizeof(struct sensor_accel_s)) {
            int k = n / (int)sizeof(struct sensor_accel_s);
            for (int i = 0; i < k; i++) {
                if (count < 3) first3[count] = batch[i];
                if (count == 0) first_ts = batch[i].timestamp;
                last_ts = batch[i].timestamp;
                count++;
            }
        }
        usleep(10000);
    }
    close(fd);

    out_str("  n="); out_u64(count);
    if (count >= 2 && last_ts > first_ts) {
        uint64_t dt_us = last_ts - first_ts;
        uint64_t hz_x10 = ((uint64_t)(count - 1) * 10000000ULL) / dt_us;
        out_str(" dt_ms="); out_u64(dt_us / 1000ULL);
        out_str(" hz="); out_u64(hz_x10 / 10ULL);
        out_str("."); out_u64(hz_x10 % 10ULL);
    }
    out_str("\n");

    uint32_t show = (count < 3) ? count : 3;
    for (uint32_t i = 0; i < show; i++) {
        out_str("  s"); out_u64(i);
        out_str(": ts="); out_u64(first3[i].timestamp);
        out_str(" mxyz=");
        out_i32((int32_t)(first3[i].x * 1000.0f)); out_str(",");
        out_i32((int32_t)(first3[i].y * 1000.0f)); out_str(",");
        out_i32((int32_t)(first3[i].z * 1000.0f));
        out_str("\n");
    }
}

int main(void) {
    out_str("=== o65m uORB HRV Probe (read-only) ===\n");
    probe_simple_topic("/dev/uorb/algo_off_body0", 16);
    probe_simple_topic("/dev/uorb/algo_sleep0", 24);
    probe_simple_topic("/dev/uorb/app_data_sleep_stage_flag0", 1);
    probe_simple_topic("/dev/uorb/algo_heartrate5", 16);
    probe_simple_topic("/dev/uorb/screen_status0", 16);

    probe_ppgd("/dev/uorb/sensor_ppgd0");
    probe_ppgd("/dev/uorb/sensor_ppgd1");
    probe_ppgd("/dev/uorb/sensor_ppgd2");
    probe_accel("/dev/uorb/sensor_accel0");
    out_str("=== DONE ===\n");
    return 0;
}