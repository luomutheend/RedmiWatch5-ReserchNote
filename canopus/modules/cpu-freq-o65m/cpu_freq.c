/*
 * cpu_freq.c — Selectable 200 / 333 / 500 MHz Wake CPU Frequency Module
 * Target: REDMI Watch 5 eSIM (miwear.watch.o65m, FW 3.110.078)
 *
 * Works together with the zero-wakelock WAMR daemon `ui_boost.wasm` (v2.0):
 *   - Persists user choice to `/data/cpu_freq_mode` (e.g. "333 dynamic\n").
 *   - Touches `/tmp/cpu_freq_reload` (RAM tmpfs) so `ui_boost.wasm` applies
 *     the new tier within ~50 ms without polling flash.
 *   - Reads live `/proc/dvfs/clk_ap_main` and `/tmp/uib_state` to show
 *     actual AP clock and daemon status directly in native Canopus UI.
 *
 * Strictly uses allowlisted `redmi-watch-5-esim-3.110.078` target symbols
 * (`CANOPUS_SUP_NUTTX_OPEN` + `canopus_fw_read/write/close`) and NuttX flags
 * (`O_RDONLY=0x0001`, `O_WRONLY=0x0002`, `O_CREAT=0x0004`, `O_TRUNC=0x0020`).
 */

#include "canopus_module_entry.h"
#include "canopus_ui.h"
#include "canopus_target_config.h"
#include "canopus_veneer.h"

#define CPU_FREQ_MODULE_ID      "cpu_freq"
#define CPU_FREQ_MODULE_VERSION "1.0.1"

/* Verified NuttX VFS open() flags on o65m (NOT Linux values). */
#define NUTTX_O_RDONLY 0x0001
#define NUTTX_O_WRONLY 0x0002
#define NUTTX_O_CREAT  0x0004
#define NUTTX_O_TRUNC  0x0020

#define CFG_PATH       "/data/cpu_freq_mode"
#define RELOAD_PATH    "/tmp/cpu_freq_reload"
#define STATE_PATH     "/tmp/uib_state"
#define CLK_AP_PATH    "/proc/dvfs/clk_ap_main"

enum {
    TIER_200 = 200u,
    TIER_333 = 333u,
    TIER_500 = 500u,
};

enum {
    POLICY_DYNAMIC = 0u, /* Boost on active UI (>=10 FPS), idle 1.8s -> 200 MHz */
    POLICY_ALWAYS  = 1u, /* Hold selected tier while screen ON, screen OFF -> 200 MHz */
};

enum {
    EV_TIER_200 = 1u,
    EV_TIER_333 = 2u,
    EV_TIER_500 = 3u,
    EV_POLICY   = 4u,
    EV_REFRESH  = 5u,
};

static struct {
    uint32_t tier_mhz;
    uint32_t policy;
    uint32_t live_mhz;
    uint32_t daemon_online;
    uint32_t daemon_active_mhz;
} s_state = {
    TIER_333,
    POLICY_DYNAMIC,
    0u,
    0u,
    0u,
};

typedef int (*nuttx_open_fn)(const char *, int, ...);

static int sys_open(const char *path, int oflag, int mode)
{
    nuttx_open_fn fn = (nuttx_open_fn)(uintptr_t)CANOPUS_SUP_NUTTX_OPEN;
    return fn(path, oflag, mode);
}

static uint32_t str_len(const char *s)
{
    uint32_t n = 0u;
    while (s[n] != '\0') n++;
    return n;
}

static uint32_t append_str(char *dst, uint32_t pos, uint32_t cap, const char *src)
{
    uint32_t i = 0u;
    while (src[i] != '\0' && pos + 1u < cap) {
        dst[pos++] = src[i++];
    }
    if (pos < cap) dst[pos] = '\0';
    return pos;
}

static uint32_t append_u32(char *dst, uint32_t pos, uint32_t cap, uint32_t val)
{
    char digits[12];
    uint32_t n = 0u;
    do {
        digits[n++] = (char)('0' + (val % 10u));
        val /= 10u;
    } while (val != 0u);
    while (n > 0u && pos + 1u < cap) {
        dst[pos++] = digits[--n];
    }
    if (pos < cap) dst[pos] = '\0';
    return pos;
}

static int str_contains(const char *hay, uint32_t hay_len, const char *needle)
{
    uint32_t nlen = str_len(needle);
    uint32_t i, j;
    if (nlen == 0u || hay_len < nlen) return 0;
    for (i = 0u; i + nlen <= hay_len; i++) {
        int ok = 1;
        for (j = 0u; j < nlen; j++) {
            if (hay[i + j] != needle[j]) {
                ok = 0;
                break;
            }
        }
        if (ok) return 1;
    }
    return 0;
}

static int parse_first_u32(const char *buf, uint32_t len, uint32_t *out)
{
    uint32_t i = 0u;
    while (i < len && (buf[i] < '0' || buf[i] > '9')) i++;
    if (i >= len) return 0;
    {
        uint32_t v = 0u;
        while (i < len && buf[i] >= '0' && buf[i] <= '9') {
            v = v * 10u + (uint32_t)(buf[i] - '0');
            i++;
        }
        *out = v;
        return 1;
    }
}

static int parse_key_u32(const char *buf, uint32_t len, const char *key, uint32_t *out)
{
    uint32_t klen = str_len(key);
    uint32_t i, j;
    if (klen == 0u || len < klen) return 0;
    for (i = 0u; i + klen < len; i++) {
        int ok = 1;
        for (j = 0u; j < klen; j++) {
            if (buf[i + j] != key[j]) {
                ok = 0;
                break;
            }
        }
        if (!ok) continue;
        return parse_first_u32(buf + i + klen, len - (i + klen), out);
    }
    return 0;
}

static int read_small_file(const char *path, char *buf, uint32_t cap)
{
    int fd;
    uint32_t total = 0u;
    if (cap < 2u) return -1;
    fd = sys_open(path, NUTTX_O_RDONLY, 0);
    if (fd < 0) return -1;
    while (total + 1u < cap) {
        int n = canopus_fw_read(fd, buf + total, cap - 1u - total);
        if (n <= 0) break;
        total += (uint32_t)n;
    }
    (void)canopus_fw_close(fd);
    buf[total] = '\0';
    return (int)total;
}

static int write_small_file(const char *path, const char *data, uint32_t len)
{
    int fd = sys_open(path, NUTTX_O_WRONLY | NUTTX_O_CREAT | NUTTX_O_TRUNC, 0644);
    uint32_t off = 0u;
    if (fd < 0) return -1;
    while (off < len) {
        int w = canopus_fw_write(fd, data + off, len - off);
        if (w <= 0) {
            (void)canopus_fw_close(fd);
            return -1;
        }
        off += (uint32_t)w;
    }
    (void)canopus_fw_close(fd);
    return 0;
}

static void load_config(void)
{
    char buf[96];
    int n = read_small_file(CFG_PATH, buf, sizeof(buf));
    uint32_t v = 0u;
    if (n <= 0) {
        s_state.tier_mhz = TIER_333;
        s_state.policy = POLICY_DYNAMIC;
        return;
    }
    if (parse_first_u32(buf, (uint32_t)n, &v)) {
        if (v == TIER_200 || v == TIER_333 || v == TIER_500) {
            s_state.tier_mhz = v;
        }
    }
    s_state.policy = str_contains(buf, (uint32_t)n, "always") ? POLICY_ALWAYS : POLICY_DYNAMIC;
}

static void save_config(void)
{
    char buf[48];
    uint32_t pos = 0u;
    pos = append_u32(buf, pos, sizeof(buf), s_state.tier_mhz);
    pos = append_str(buf, pos, sizeof(buf),
                     s_state.policy == POLICY_ALWAYS ? " always\n" : " dynamic\n");
    (void)write_small_file(CFG_PATH, buf, pos);
    /* Signal ui_boost.wasm via RAM tmpfs so it reloads within ~50 ms. */
    (void)write_small_file(RELOAD_PATH, "1\n", 2u);
}

static void refresh_telemetry(void)
{
    char buf[128];
    int n;
    uint32_t raw = 0u;

    s_state.live_mhz = 0u;
    n = read_small_file(CLK_AP_PATH, buf, sizeof(buf));
    if (n > 0 && parse_first_u32(buf, (uint32_t)n, &raw)) {
        if (raw >= 1000000u) {
            s_state.live_mhz = (raw + 500000u) / 1000000u;
        } else if (raw >= 1000u) {
            s_state.live_mhz = (raw + 500u) / 1000u;
        } else {
            s_state.live_mhz = raw;
        }
    }

    s_state.daemon_online = 0u;
    s_state.daemon_active_mhz = 0u;
    n = read_small_file(STATE_PATH, buf, sizeof(buf));
    if (n > 0) {
        s_state.daemon_online = 1u;
        (void)parse_key_u32(buf, (uint32_t)n, "active=", &s_state.daemon_active_mhz);
    }
}

static void trigger_haptic(const struct canopus_context_v1 *ctx)
{
    if (ctx != 0 && ctx->haptics != 0 && ctx->haptics->vibrate_preset != 0) {
        (void)ctx->haptics->vibrate_preset(ctx, CANOPUS_HAPTIC_CLICK);
    }
}

static int32_t add_status(const struct canopus_context_v1 *ctx, struct canopus_ui_tree_v1 *tree,
                          uint32_t key, const char *label, const char *value)
{
    struct canopus_ui_status_row_props_v1 props = {
        sizeof(props), label, str_len(label), value, str_len(value)
    };
    return ctx->ui->status_row(tree, key, &props);
}

static int32_t add_radio(const struct canopus_context_v1 *ctx, struct canopus_ui_tree_v1 *tree,
                         uint32_t key, const char *label, const char *detail,
                         uint32_t event_id, int selected)
{
    uint32_t flags = CANOPUS_UI_NODE_FLAG_ENABLED | CANOPUS_UI_NODE_FLAG_VISIBLE |
                     (selected ? CANOPUS_UI_NODE_FLAG_SELECTED : 0u);
    struct canopus_ui_component_props_v1 props = {
        sizeof(props), label, str_len(label), detail, str_len(detail),
        event_id, flags, 0, 0, 0, 1, 0u
    };
    return ctx->ui->component(tree, key, CANOPUS_UI_NODE_RADIO_ROW, &props);
}

static int32_t add_action(const struct canopus_context_v1 *ctx, struct canopus_ui_tree_v1 *tree,
                          uint32_t key, const char *label, const char *detail, uint32_t event_id)
{
    struct canopus_ui_action_row_props_v1 props = {
        sizeof(props), label, str_len(label), detail, str_len(detail), event_id, 1u
    };
    return ctx->ui->action_row(tree, key, &props);
}

static int32_t render(const struct canopus_context_v1 *ctx, struct canopus_ui_context_v1 *ui)
{
    struct canopus_ui_tree_v1 *tree = 0;
    char live_str[32];
    char daemon_str[40];
    uint32_t pos;
    int32_t rc;

    if (s_state.live_mhz > 0u) {
        pos = 0u;
        pos = append_u32(live_str, pos, sizeof(live_str), s_state.live_mhz);
        (void)append_str(live_str, pos, sizeof(live_str), " MHz");
    } else {
        (void)append_str(live_str, 0u, sizeof(live_str), "读取失败");
    }

    if (s_state.daemon_online) {
        pos = 0u;
        pos = append_str(daemon_str, pos, sizeof(daemon_str), "运行中 (");
        pos = append_u32(daemon_str, pos, sizeof(daemon_str),
                         s_state.daemon_active_mhz ? s_state.daemon_active_mhz : s_state.tier_mhz);
        (void)append_str(daemon_str, pos, sizeof(daemon_str), "M)");
    } else {
        (void)append_str(daemon_str, 0u, sizeof(daemon_str), "未启动 ui_boost");
    }

    rc = ctx->ui->tree_begin(ui, &tree);
    if (rc != CANOPUS_UI_OK) return rc;

    {
        struct canopus_ui_navigation_page_props_v1 page = {
            sizeof(page), "CPU 频率", str_len("CPU 频率")
        };
        rc = ctx->ui->navigation_page(tree, 1u, &page);
    }

    /* Section 1: Live Status */
    if (rc == CANOPUS_UI_OK) {
        struct canopus_ui_section_props_v1 sec = {
            sizeof(sec), "实时状态", str_len("实时状态")
        };
        rc = ctx->ui->section(tree, 2u, &sec);
    }
    if (rc == CANOPUS_UI_OK) rc = add_status(ctx, tree, 3u, "当前 AP 频率", live_str);
    if (rc == CANOPUS_UI_OK) rc = add_status(ctx, tree, 4u, "调频后端", daemon_str);
    if (rc == CANOPUS_UI_OK) rc = ctx->ui->end(tree);

    /* Section 2: Wake Frequency Tier Selection */
    if (rc == CANOPUS_UI_OK) {
        struct canopus_ui_section_props_v1 sec = {
            sizeof(sec), "唤醒频率档位", str_len("唤醒频率档位")
        };
        rc = ctx->ui->section(tree, 5u, &sec);
    }
    if (rc == CANOPUS_UI_OK) {
        rc = add_radio(ctx, tree, 6u, "200 MHz 原厂", "650mV · 省电默认",
                       EV_TIER_200, s_state.tier_mhz == TIER_200);
    }
    if (rc == CANOPUS_UI_OK) {
        rc = add_radio(ctx, tree, 7u, "333 MHz 甜点", "750mV · 流畅均衡",
                       EV_TIER_333, s_state.tier_mhz == TIER_333);
    }
    if (rc == CANOPUS_UI_OK) {
        rc = add_radio(ctx, tree, 8u, "500 MHz 满血", "800mV · 最高性能",
                       EV_TIER_500, s_state.tier_mhz == TIER_500);
    }
    if (rc == CANOPUS_UI_OK) rc = ctx->ui->end(tree);

    /* Section 3: Trigger Policy & Manual Refresh */
    if (rc == CANOPUS_UI_OK) {
        struct canopus_ui_section_props_v1 sec = {
            sizeof(sec), "触发策略", str_len("触发策略")
        };
        rc = ctx->ui->section(tree, 9u, &sec);
    }
    if (rc == CANOPUS_UI_OK) {
        const char *detail = (s_state.policy == POLICY_ALWAYS)
            ? "亮屏锁定所选档位，息屏降回200M"
            : "滑动按需提频，静止1.8s回落200M";
        struct canopus_ui_switch_row_props_v1 sw = {
            sizeof(sw), "亮屏常驻高频", str_len("亮屏常驻高频"),
            detail, str_len(detail),
            EV_POLICY, s_state.policy == POLICY_ALWAYS ? 1u : 0u, 1u
        };
        rc = ctx->ui->switch_row(tree, 10u, &sw);
    }
    if (rc == CANOPUS_UI_OK) {
        rc = add_action(ctx, tree, 11u, "刷新当前频率", "重新读取 /proc/dvfs", EV_REFRESH);
    }
    if (rc == CANOPUS_UI_OK) rc = ctx->ui->end(tree);

    if (rc == CANOPUS_UI_OK) rc = ctx->ui->end(tree); /* page */
    if (rc == CANOPUS_UI_OK) return ctx->ui->tree_commit(tree);
    ctx->ui->tree_abort(tree);
    return rc;
}

static int32_t on_open(const struct canopus_context_v1 *ctx, struct canopus_ui_context_v1 *ui,
                       void *user_data)
{
    (void)user_data;
    load_config();
    refresh_telemetry();
    return render(ctx, ui);
}

static int32_t on_event(const struct canopus_context_v1 *ctx, struct canopus_ui_context_v1 *ui,
                        const struct canopus_ui_event_v1 *event, void *user_data)
{
    int changed = 0;
    (void)user_data;

    if (event->type != CANOPUS_UI_EVENT_ACTIVATE &&
        event->type != CANOPUS_UI_EVENT_VALUE_CHANGED) {
        return CANOPUS_UI_OK;
    }

    switch (event->event_id) {
    case EV_TIER_200:
        s_state.tier_mhz = TIER_200;
        changed = 1;
        break;
    case EV_TIER_333:
        s_state.tier_mhz = TIER_333;
        changed = 1;
        break;
    case EV_TIER_500:
        s_state.tier_mhz = TIER_500;
        changed = 1;
        break;
    case EV_POLICY:
        s_state.policy = (s_state.policy == POLICY_ALWAYS) ? POLICY_DYNAMIC : POLICY_ALWAYS;
        changed = 1;
        break;
    case EV_REFRESH:
        break;
    default:
        return CANOPUS_UI_ERR_ARGUMENT;
    }

    if (changed) {
        save_config();
        trigger_haptic(ctx);
        /* Give ui_boost.wasm a brief window (~120 ms) to apply before reading back. */
        if (ctx->time != 0 && ctx->time->sleep_ms != 0) {
            ctx->time->sleep_ms(ctx, 120u);
        }
    }
    refresh_telemetry();
    return render(ctx, ui);
}

static int32_t on_back(const struct canopus_context_v1 *ctx, struct canopus_ui_context_v1 *ui,
                       void *user_data)
{
    (void)ctx;
    (void)ui;
    (void)user_data;
    return 1; /* close page back to Canopus Manager */
}

static void on_close(const struct canopus_context_v1 *ctx, void *user_data)
{
    (void)ctx;
    (void)user_data;
}

static const struct canopus_ui_entry_v1 s_entry = {
    sizeof(struct canopus_ui_entry_v1),
    "CPU 频率调节",
    on_open,
    on_event,
    on_back,
    on_close,
    0,
    0,
    0,
    0,
};

static int32_t mod_prepare(const struct canopus_context_v1 *ctx)
{
    (void)ctx;
    load_config();
    return 0;
}

static int32_t mod_activate(const struct canopus_context_v1 *ctx)
{
    if (ctx->ui == 0) return -1;
    load_config();
    return ctx->ui->set_entry(ctx, &s_entry);
}

static int32_t mod_deactivate(const struct canopus_context_v1 *ctx)
{
    if (ctx->ui != 0) {
        (void)ctx->ui->set_entry(ctx, 0);
    }
    return 0;
}

static int32_t mod_stop(const struct canopus_context_v1 *ctx)
{
    return mod_deactivate(ctx);
}

static int32_t mod_query(struct canopus_status_writer_v1 *writer)
{
    (void)writer;
    return 0;
}

static const struct canopus_module_descriptor_v1 s_descriptor = {
    sizeof(struct canopus_module_descriptor_v1),
    CANOPUS_ABI_MAJOR,
    CANOPUS_ABI_MINOR,
    0u,
    CPU_FREQ_MODULE_ID,
    CPU_FREQ_MODULE_VERSION,
    "o65m-cpu-freq",
    CANOPUS_TARGET_ID,
    mod_prepare,
    mod_activate,
    mod_deactivate,
    mod_stop,
    mod_query,
    0,
    0,
};

CANOPUS_MODULE_ENTRY(s_descriptor)
