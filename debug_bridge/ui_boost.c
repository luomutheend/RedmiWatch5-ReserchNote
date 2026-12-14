/*
 * ui_boost.c — Zero-Idle-Drain Dynamic 333.3 MHz UI Boost Daemon
 * targeting REDMI Watch 5 eSIM (o65m, FW 3.110.078) built-in `iwasm` (WAMR).
 *
 * Verified on real o65m hardware (2026-12-14):
 *   - Stock firmware leaves `clk_ap_main` at 200 MHz (650 mV) during list scroll
 *     (only `marconi_modem_rptun_start` calls `cpufreq_qos_update_request`).
 *   - Engaging `333.3 MHz @ 750 mV` (`clk_com_main = 200 MHz`, ~58.6% dynamic
 *     power vs `500 MHz @ 800 mV`) eliminates non-watchface list stutter.
 *   - Hardware-safe staging:
 *       1. `xr_dvfs_qos add uib 500000 500000` (sets `clk_com_main=200MHz` + bus_div=1)
 *       2. `echo 394000000 > /proc/dvfs/clk_ap_main` (rounds down cleanly to 333.3 MHz @ 750 mV)
 *       3. `xr_dvfs_qos rmv uib` (restores 200 MHz @ 650 mV, `clk_com_main=125MHz`, bus_div=0)
 *
 * State machine (zero wakelocks, read-only `/proc/fb` polling):
 *   - Kill-switch: create `/data/no_uiboost` to immediately unboost & exit.
 *   - Screen OFF (`sleep in count != sleep out count`): unboost & poll every 500 ms.
 *   - Screen ON: poll every 50 ms; boost when `pandisplay` delta >= 2 in 50 ms OR
 *     2 consecutive windows have delta >= 1 (>= 10 FPS animation, ignoring 1 Hz AOD/watchface);
 *     unboost after 1.8 s (36 ticks) of static screen.
 *
 * Build:
 *   /opt/homebrew/opt/llvm/bin/clang --target=wasm32 -Os -nostdlib -fno-builtin \
 *     -Wl,--no-entry -Wl,--export=main -Wl,--allow-undefined \
 *     -o ui_boost.wasm ui_boost.c
 */

#include <stdint.h>
#include <stddef.h>

/* Verified WAMR NativeSymbol imports on o65m FW 3.110.078 */
extern int open(const char *path, int oflag, void *mode_ptr);          /* ($i*)i */
extern int read(int fd, void *buf, uint32_t count);                    /* (i*i)i */
extern int write(int fd, const void *buf, uint32_t count);             /* (i*i)i */
extern int close(int fd);                                              /* (i)i */
extern int unlink(const char *pathname);                               /* ($)i */
extern int dup(int oldfd);                                             /* (i)i */
extern int dup2(int oldfd, int newfd);                                 /* (ii)i */
extern int posix_spawn(int *pid, const char *path, void *file_actions,
                       void *attrp, char *const argv[], char *const envp[]); /* (*$**$$)i */
extern int waitpid(int pid, int *status, int options);                 /* (i*i)i */
extern int usleep(uint32_t usec);                                      /* (i)i */
extern unsigned int sleep(unsigned int seconds);                       /* (i)i */

#define O_RDONLY  0x0001
#define O_WRONLY  0x0002
#define O_CREAT   0x0004
#define O_TRUNC   0x0020

static size_t c_strlen(const char *s) {
    size_t n = 0;
    while (s[n]) n++;
    return n;
}

static int write_all(int fd, const char *buf, int len) {
    int off = 0;
    while (off < len) {
        int w = write(fd, buf + off, (uint32_t)(len - off));
        if (w <= 0) return -1;
        off += w;
    }
    return off;
}

static int file_exists(const char *path) {
    int fd = open(path, O_RDONLY, NULL);
    if (fd >= 0) {
        close(fd);
        return 1;
    }
    return 0;
}

static void run_nsh_script(const char *script) {
    const char *in_path = "/tmp/uib_in.sh";
    int mode = 0644;

    unlink(in_path);
    int in_w = open(in_path, O_WRONLY | O_CREAT | O_TRUNC, &mode);
    if (in_w < 0) {
        return;
    }
    write_all(in_w, script, (int)c_strlen(script));
    close(in_w);

    int saved_in = dup(0);
    int saved_out = dup(1);
    int saved_err = dup(2);

    int in_r = open(in_path, O_RDONLY, NULL);
    int null_fd = open("/dev/null", O_WRONLY, NULL);
    if (in_r >= 0) {
        dup2(in_r, 0);
        close(in_r);
    }
    if (null_fd >= 0) {
        dup2(null_fd, 1);
        dup2(null_fd, 2);
        close(null_fd);
    }

    int pid = -1;
    int rc = posix_spawn(&pid, "/bin/sh", NULL, NULL, NULL, NULL);

    if (saved_in >= 0) {
        dup2(saved_in, 0);
        close(saved_in);
    }
    if (saved_out >= 0) {
        dup2(saved_out, 1);
        close(saved_out);
    }
    if (saved_err >= 0) {
        dup2(saved_err, 2);
        close(saved_err);
    }

    if (rc == 0 && pid > 0) {
        int st = 0;
        waitpid(pid, &st, 0);
    }
    unlink(in_path);
}

static void do_boost(void) {
    run_nsh_script(
        "xr_dvfs_qos add uib 500000 500000\r\n"
        "echo 394000000 > /proc/dvfs/clk_ap_main\r\n"
        "exit\r\n"
    );
}

static void do_unboost(void) {
    run_nsh_script(
        "xr_dvfs_qos rmv uib\r\n"
        "exit\r\n"
    );
}

static int parse_fb_metric(const char *buf, int len, const char *key, uint32_t *out) {
    int klen = (int)c_strlen(key);
    for (int i = 0; i + klen < len; i++) {
        int match = 1;
        for (int j = 0; j < klen; j++) {
            if (buf[i + j] != key[j]) {
                match = 0;
                break;
            }
        }
        if (!match) continue;
        int pos = i + klen;
        while (pos < len && (buf[pos] == ' ' || buf[pos] == '\t' || buf[pos] == ':')) {
            pos++;
        }
        if (pos < len && buf[pos] >= '0' && buf[pos] <= '9') {
            uint32_t v = 0;
            while (pos < len && buf[pos] >= '0' && buf[pos] <= '9') {
                v = v * 10u + (uint32_t)(buf[pos] - '0');
                pos++;
            }
            *out = v;
            return 1;
        }
    }
    return 0;
}

static int read_fb_stats(uint32_t *pan, uint32_t *sleep_in, uint32_t *sleep_out) {
    int fd = open("/proc/fb", O_RDONLY, NULL);
    if (fd < 0) return 0;

    char buf[512];
    int total = 0;
    while (total < (int)sizeof(buf) - 1) {
        int n = read(fd, buf + total, (uint32_t)(sizeof(buf) - 1 - total));
        if (n <= 0) break;
        total += n;
    }
    close(fd);
    if (total <= 0) return 0;
    buf[total] = '\0';

    if (!parse_fb_metric(buf, total, "pandisplay count", pan)) return 0;
    if (!parse_fb_metric(buf, total, "sleep in count", sleep_in)) return 0;
    if (!parse_fb_metric(buf, total, "sleep out count", sleep_out)) return 0;
    return 1;
}

int main(void) {
    const char *kill_path = "/data/no_uiboost";
    if (file_exists(kill_path)) {
        return 0;
    }
    do_unboost();

    uint32_t prev_pan = 0;
    uint32_t pan = 0, sleep_in = 0, sleep_out = 0;
    int have_prev = 0;
    int boosted = 0;
    int consec = 0;
    int idle_ticks = 0;
    int kill_check_ticks = 0;

    for (;;) {
        kill_check_ticks++;
        if (kill_check_ticks >= 200) {
            kill_check_ticks = 0;
            if (file_exists(kill_path)) {
                if (boosted) do_unboost();
                return 0;
            }
        }

        if (!read_fb_stats(&pan, &sleep_in, &sleep_out)) {
            if (boosted) {
                do_unboost();
                boosted = 0;
            }
            sleep(1);
            continue;
        }

        if (sleep_in != sleep_out) {
            /* Screen is OFF: unboost immediately and sleep 500 ms */
            if (boosted) {
                do_unboost();
                boosted = 0;
            }
            prev_pan = pan;
            have_prev = 1;
            consec = 0;
            idle_ticks = 0;
            kill_check_ticks += 9; /* check kill-switch ~every 10s even while sleeping */
            usleep(500000);
            continue;
        }

        if (!have_prev) {
            prev_pan = pan;
            have_prev = 1;
            usleep(50000);
            continue;
        }

        uint32_t delta = pan - prev_pan;
        prev_pan = pan;

        if (!boosted) {
            if (delta >= 2u || (delta == 1u && consec >= 1)) {
                do_boost();
                boosted = 1;
                consec = 0;
                idle_ticks = 0;
            } else if (delta == 1u) {
                consec++;
            } else {
                consec = 0;
            }
        } else {
            if (delta > 0u) {
                idle_ticks = 0;
            } else {
                idle_ticks++;
                if (idle_ticks >= 36) {
                    do_unboost();
                    boosted = 0;
                    consec = 0;
                    idle_ticks = 0;
                }
            }
        }

        usleep(50000);
    }
    return 0;
}
