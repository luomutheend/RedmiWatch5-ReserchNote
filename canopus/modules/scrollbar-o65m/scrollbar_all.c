/*
 * scrollbar_enhancer.c — REDMI Watch 5 eSIM (o65m, FW 3.110.078)
 * Lightweight Native Scrollbar Enabler v1.0.0 (Canopus ABI v2)
 *
 * How it works:
 *   - Stock o65m firmware builds nearly all native scrollable pages and lists
 *     on top of LVGL custom class `xwin` (0x618f91d0) and its subclasses
 *     `xlist` (0x618f89f4), `pageview` (0x618ff598), and `xtileview` (0x618f90a0).
 *   - `xwin` natively implements a thin vertical scrollbar with both manual
 *     virtual-list range tracking and automatic LVGL scroll-offset calculation,
 *     defaulting to AUTO (2) in its constructor — but 139 native page setups
 *     explicitly call `xwin_set_scrollbar_mode(obj, 1)` (OFF) to hide it.
 *   - This zero-firmware-patch Canopus module runs a tiny 350 ms LVGL main-loop
 *     timer that walks the active screen tree and switches eligible `xwin`
 *     containers from OFF (1) back to AUTO (2) (or ON (0) if chosen).
 *   - Zero firmware binary patch, zero malloc, zero libc, zero float,
 *     zero foreign LVGL object creation, clean removal at any time.
 */

#include <stdint.h>
#include <stddef.h>

#include "canopus_module_entry.h"
#include "canopus_ui.h"

#define SB_MODULE_ID      "scrollbar"
#define SB_MODULE_VERSION "2.0.0"

#ifndef CANOPUS_TARGET_ID
#define CANOPUS_TARGET_ID "redmi-watch-5-esim-3.110.078"
#endif

/* --------------------------------------------------------------------------
 * Verified o65m 3.110.078 Thumb callable addresses (base 0x605C0000)
 * -------------------------------------------------------------------------- */
/* NuttX VFS (for tiny 16-byte config persistence) */
#define FW_NUTTX_OPEN                   0x60b75ffdu
#define FW_NUTTX_READ                   0x60b766cdu
#define FW_NUTTX_WRITE                  0x60b77a05u
#define FW_NUTTX_CLOSE                  0x60b728b5u

/* LVGL v9 core */
#define FW_LV_DISPLAY_GET_SCREEN_ACTIVE 0x609b9159u
#define FW_LV_DISPLAY_GET_LAYER_TOP     0x609b91d9u
#define FW_LV_OBJ_GET_CHILD_COUNT       0x609b6fadu
#define FW_LV_OBJ_GET_CHILD             0x609b6f19u
#define FW_LV_OBJ_GET_WIDTH             0x609afcf5u
#define FW_LV_OBJ_GET_HEIGHT            0x609afd09u
#define FW_LV_OBJ_HAS_FLAG              0x609ae4a5u
#define FW_LV_TIMER_CREATE              0x60a616f5u
#define FW_LV_TIMER_DEL                 0x60a61769u

/* Native xwin scrollbar API & class descriptors */
#define FW_XWIN_SET_SCROLLBAR_MODE      0x60efae1du
#define FW_CLASS_XWIN                   0x618f91d0u
#define FW_CLASS_XLIST                  0x618f89f4u
#define FW_CLASS_XTILEVIEW              0x618f90a0u
#define FW_CLASS_PAGEVIEW               0x618ff598u

/* Flash rodata bounds on o65m (for safe class pointer validation) */
#define FW_FLASH_START                  0x605c0000u
#define FW_FLASH_END                    0x61d00000u

/* LVGL v9 flags & xwin offsets */
#define SB_LV_OBJ_FLAG_HIDDEN           (1u << 0)
#define SB_XWIN_OFF_MODE                0x3cu

/* xwin scrollbar modes (verified from 0x60efae1c) */
#define SB_XWIN_MODE_ON                 0u
#define SB_XWIN_MODE_OFF                1u
#define SB_XWIN_MODE_AUTO               2u

/* Scanner tuning
 * v2.0.0: size gate lowered to 1x1 so EVERY scrollable xwin-family page is
 * covered, not just large full-screen containers. Stack/node limits raised
 * so deep page trees are fully traversed. */
#define SB_SCAN_PERIOD_MS               200u
#define SB_MIN_CONTAINER_W              1
#define SB_MIN_CONTAINER_H              1
#define SB_MAX_STACK_DEPTH              64u
#define SB_MAX_NODES_PER_SCAN           512u

/* Config file on /data */
#define SB_CFG_PATH                     "/data/scrollbar_enhancer.cfg"
#define SB_CFG_MAGIC                    0x53424531u /* "SBE1" */

/* NuttX open flags */
#define SB_O_RDONLY                     0x0001
#define SB_O_WRONLY                     0x0002
#define SB_O_CREAT                      0x0008
#define SB_O_TRUNC                      0x0020

/* UI event IDs */
#define EV_TOGGLE_ENABLE                101u
#define EV_TOGGLE_MODE                  102u
#define EV_TOGGLE_TILEVIEW              103u
#define EV_SCAN_NOW                     104u

#define CALL_FW(type, addr) ((type)(uintptr_t)(addr))

typedef int (*fn_open_t)(const char *, int, ...);
typedef int (*fn_read_t)(int, void *, size_t);
typedef int (*fn_write_t)(int, const void *, size_t);
typedef int (*fn_close_t)(int);

typedef void *(*fn_lv_disp_get_obj_t)(void *);
typedef uint32_t (*fn_lv_obj_get_child_cnt_t)(const void *);
typedef void *(*fn_lv_obj_get_child_t)(const void *, int32_t);
typedef int32_t (*fn_lv_obj_get_coord_t)(const void *);
typedef uint32_t (*fn_lv_obj_has_flag_t)(const void *, uint32_t);
typedef void *(*fn_lv_timer_create_t)(void (*)(void *), uint32_t, void *);
typedef void (*fn_lv_timer_del_t)(void *);
typedef void (*fn_xwin_set_mode_t)(void *, uint32_t);

struct sb_cfg_disk {
    uint32_t magic;
    uint8_t enabled;
    uint8_t always_on;
    uint8_t include_tileview;
    uint8_t reserved;
};

struct sb_state {
    const struct canopus_context_v1 *ctx;
    struct canopus_ui_context_v1 *ui_ctx;
    void *scan_timer;
    uint8_t ui_open;
    uint8_t enabled;
    uint8_t always_on;         /* 0 = AUTO (2), 1 = ON (0) */
    uint8_t include_tileview;  /* 0 = exclude xtileview, 1 = include */
    uint32_t patched_total;
    uint32_t last_seen_xwin;
    uint32_t scan_ticks;
};

static struct sb_state g_sb;

/* --------------------------------------------------------------------------
 * Minimal zero-libc helpers
 * -------------------------------------------------------------------------- */
static void sb_zero(void *dst, uint32_t len)
{
    uint8_t *p = (uint8_t *)dst;
    while (len--) *p++ = 0u;
}

static uint32_t sb_strlen(const char *s)
{
    uint32_t n = 0u;
    if (!s) return 0u;
    while (s[n] != '\0') n++;
    return n;
}

static uint32_t sb_append_str(char *dst, uint32_t pos, uint32_t cap, const char *s)
{
    if (!dst || cap == 0u || !s) return pos;
    while (*s != '\0' && pos + 1u < cap) {
        dst[pos++] = *s++;
    }
    dst[pos] = '\0';
    return pos;
}

static uint32_t sb_append_u32(char *dst, uint32_t pos, uint32_t cap, uint32_t v)
{
    char tmp[12];
    uint32_t n = 0u;
    if (!dst || cap == 0u) return pos;
    if (v == 0u) {
        if (pos + 1u < cap) dst[pos++] = '0';
        dst[pos] = '\0';
        return pos;
    }
    while (v > 0u && n < (uint32_t)sizeof(tmp)) {
        tmp[n++] = (char)('0' + (v % 10u));
        v /= 10u;
    }
    while (n > 0u && pos + 1u < cap) {
        dst[pos++] = tmp[--n];
    }
    dst[pos] = '\0';
    return pos;
}

/* --------------------------------------------------------------------------
 * Config persistence (/data/scrollbar_enhancer.cfg)
 * -------------------------------------------------------------------------- */
static void sb_load_cfg(void)
{
    struct sb_cfg_disk disk;
    int fd = CALL_FW(fn_open_t, FW_NUTTX_OPEN)(SB_CFG_PATH, SB_O_RDONLY);
    if (fd < 0) return;
    sb_zero(&disk, (uint32_t)sizeof(disk));
    if (CALL_FW(fn_read_t, FW_NUTTX_READ)(fd, &disk, sizeof(disk)) == (int)sizeof(disk) &&
        disk.magic == SB_CFG_MAGIC) {
        g_sb.enabled = disk.enabled ? 1u : 0u;
        g_sb.always_on = disk.always_on ? 1u : 0u;
        g_sb.include_tileview = disk.include_tileview ? 1u : 0u;
    }
    (void)CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(fd);
}

static void sb_save_cfg(void)
{
    struct sb_cfg_disk disk;
    int fd;
    disk.magic = SB_CFG_MAGIC;
    disk.enabled = g_sb.enabled;
    disk.always_on = g_sb.always_on;
    disk.include_tileview = g_sb.include_tileview;
    disk.reserved = 0u;
    fd = CALL_FW(fn_open_t, FW_NUTTX_OPEN)(
        SB_CFG_PATH, SB_O_WRONLY | SB_O_CREAT | SB_O_TRUNC, 0644);
    if (fd < 0) return;
    (void)CALL_FW(fn_write_t, FW_NUTTX_WRITE)(fd, &disk, sizeof(disk));
    (void)CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(fd);
}

/* --------------------------------------------------------------------------
 * Core xwin tree scanner (runs on LVGL main thread via lv_timer)
 * -------------------------------------------------------------------------- */
static uint32_t is_valid_class_ptr(uintptr_t p)
{
    return (p >= (uintptr_t)FW_FLASH_START &&
            p < (uintptr_t)FW_FLASH_END &&
            (p & 3u) == 0u) ? 1u : 0u;
}

/*
 * v2.0.0: classify ANY scrollable container in the xwin family.
 * Returns 1 for xwin / xlist / pageview / xtileview and any subclass;
 * 0 for unrelated objects. No size/tileview exclusions — every scrollable
 * page gets the native scrollbar restored.
 */
static uint32_t classify_xwin_obj(const void *obj)
{
    uintptr_t cls;
    uint32_t depth;

    if (!obj) return 0u;
    cls = *(const uintptr_t *)obj; /* lv_obj_t->class_p at +0x00 */
    if (!is_valid_class_ptr(cls)) return 0u;

    for (depth = 0u; depth < 8u && is_valid_class_ptr(cls); depth++) {
        if (cls == (uintptr_t)FW_CLASS_XWIN ||
            cls == (uintptr_t)FW_CLASS_XTILEVIEW) {
            return 1u;   /* xwin, xlist, pageview, tileview + subclasses */
        }
        cls = *(const uintptr_t *)cls; /* lv_obj_class_t->base_class at +0x00 */
    }
    return 0u;
}

static void scan_root_tree(void *root, uint32_t restore_off,
                           uint32_t *out_seen, uint32_t *out_patched)
{
    void *stack[SB_MAX_STACK_DEPTH];
    uint32_t sp = 0u;
    uint32_t visited = 0u;
    uint32_t target_mode = g_sb.always_on ? SB_XWIN_MODE_ON : SB_XWIN_MODE_AUTO;

    if (!root) return;
    stack[sp++] = root;

    while (sp > 0u && visited < SB_MAX_NODES_PER_SCAN) {
        void *obj = stack[--sp];
        uint32_t kind;
        uint32_t child_cnt;
        uint32_t i;

        if (!obj) continue;
        visited++;

        if (CALL_FW(fn_lv_obj_has_flag_t, FW_LV_OBJ_HAS_FLAG)(obj, SB_LV_OBJ_FLAG_HIDDEN)) {
            continue;
        }

        kind = classify_xwin_obj(obj);
        if (kind == 1u) {   /* v2: all xwin-family scrollable pages */
            int32_t w = CALL_FW(fn_lv_obj_get_coord_t, FW_LV_OBJ_GET_WIDTH)(obj);
            int32_t h = CALL_FW(fn_lv_obj_get_coord_t, FW_LV_OBJ_GET_HEIGHT)(obj);
            if (w >= SB_MIN_CONTAINER_W && h >= SB_MIN_CONTAINER_H) {
                uint8_t cur_mode = ((const uint8_t *)obj)[SB_XWIN_OFF_MODE];
                if (out_seen) (*out_seen)++;
                if (restore_off) {
                    if (cur_mode == SB_XWIN_MODE_AUTO) {
                        CALL_FW(fn_xwin_set_mode_t, FW_XWIN_SET_SCROLLBAR_MODE)(
                            obj, SB_XWIN_MODE_OFF);
                    }
                } else {
                    /*
                     * Only upgrade OFF (1) -> target_mode (AUTO or ON).
                     * Never override pages that already explicitly set ON (0)
                     * such as Alipay, unless switching AUTO <-> ON on demand.
                     */
                    if (cur_mode == SB_XWIN_MODE_OFF) {
                        CALL_FW(fn_xwin_set_mode_t, FW_XWIN_SET_SCROLLBAR_MODE)(
                            obj, target_mode);
                        if (out_patched) (*out_patched)++;
                    } else if (g_sb.always_on && cur_mode == SB_XWIN_MODE_AUTO) {
                        CALL_FW(fn_xwin_set_mode_t, FW_XWIN_SET_SCROLLBAR_MODE)(
                            obj, SB_XWIN_MODE_ON);
                    }
                }
            }
        }

        child_cnt = CALL_FW(fn_lv_obj_get_child_cnt_t, FW_LV_OBJ_GET_CHILD_COUNT)(obj);
        for (i = 0u; i < child_cnt && sp < SB_MAX_STACK_DEPTH; i++) {
            void *ch = CALL_FW(fn_lv_obj_get_child_t, FW_LV_OBJ_GET_CHILD)(obj, (int32_t)i);
            if (ch) stack[sp++] = ch;
        }
    }
}

static void sb_run_scan(uint32_t restore_off)
{
    void *scr = CALL_FW(fn_lv_disp_get_obj_t, FW_LV_DISPLAY_GET_SCREEN_ACTIVE)(0);
    void *top = CALL_FW(fn_lv_disp_get_obj_t, FW_LV_DISPLAY_GET_LAYER_TOP)(0);
    uint32_t seen = 0u;
    uint32_t patched = 0u;

    if (scr) scan_root_tree(scr, restore_off, &seen, &patched);
    if (top && top != scr) scan_root_tree(top, restore_off, &seen, &patched);

    g_sb.last_seen_xwin = seen;
    g_sb.patched_total += patched;
    g_sb.scan_ticks++;
}

static void sb_timer_cb(void *timer)
{
    (void)timer;
    if (!g_sb.enabled) return;
    sb_run_scan(0u);
}

static void sb_start_timer(void)
{
    if (!g_sb.scan_timer) {
        g_sb.scan_timer = CALL_FW(fn_lv_timer_create_t, FW_LV_TIMER_CREATE)(
            sb_timer_cb, SB_SCAN_PERIOD_MS, 0);
    }
}

static void sb_stop_timer(void)
{
    if (g_sb.scan_timer) {
        CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(g_sb.scan_timer);
        g_sb.scan_timer = 0;
    }
}

/* --------------------------------------------------------------------------
 * Canopus UI settings page ("滚动条增强")
 * -------------------------------------------------------------------------- */
static int32_t render_ui(const struct canopus_context_v1 *ctx,
                         struct canopus_ui_context_v1 *ui)
{
    struct canopus_ui_tree_v1 *tree = 0;
    int32_t rc;
    char stat_buf[64];
    uint32_t pos = 0u;

    if (!ctx || !ctx->ui || !ui) return CANOPUS_UI_ERR_STATE;
    rc = ctx->ui->tree_begin(ui, &tree);
    if (rc != CANOPUS_UI_OK || !tree) return rc;

    pos = sb_append_str(stat_buf, pos, sizeof(stat_buf),
                        g_sb.enabled ? "运行中 · 已接管 " : "已暂停 · 累计 ");
    pos = sb_append_u32(stat_buf, pos, sizeof(stat_buf), g_sb.patched_total);
    pos = sb_append_str(stat_buf, pos, sizeof(stat_buf), " 次 (当前 ");
    pos = sb_append_u32(stat_buf, pos, sizeof(stat_buf), g_sb.last_seen_xwin);
    (void)sb_append_str(stat_buf, pos, sizeof(stat_buf), ")");

    {
        struct canopus_ui_navigation_page_props_v1 page = {
            sizeof(page), "滚动条增强", sb_strlen("滚动条增强")
        };
        rc = ctx->ui->navigation_page(tree, 1u, &page);
    }

    if (rc == CANOPUS_UI_OK) {
        struct canopus_ui_section_props_v1 sec = {
            sizeof(sec), "原生滚动条 v2 · 全页面", sb_strlen("原生滚动条 v2 · 全页面")
        };
        rc = ctx->ui->section(tree, 10u, &sec);
    }
    if (rc == CANOPUS_UI_OK) {
        struct canopus_ui_status_row_props_v1 st = {
            sizeof(st),
            "状态", sb_strlen("状态"),
            stat_buf, sb_strlen(stat_buf)
        };
        rc = ctx->ui->status_row(tree, 11u, &st);
    }
    if (rc == CANOPUS_UI_OK) {
        const char *detail = g_sb.enabled
            ? "为全部可滑动页面启用原生滚动条"
            : "已关闭，恢复系统默认隐藏行为";
        struct canopus_ui_switch_row_props_v1 sw = {
            sizeof(sw),
            "启用原生滚动条", sb_strlen("启用原生滚动条"),
            detail, sb_strlen(detail),
            EV_TOGGLE_ENABLE,
            g_sb.enabled ? 1u : 0u,
            1u
        };
        rc = ctx->ui->switch_row(tree, 12u, &sw);
    }
    if (rc == CANOPUS_UI_OK) {
        const char *detail = g_sb.always_on
            ? "当前：常显 (ON)"
            : "当前：滚动时显示并自动淡出 (AUTO)";
        struct canopus_ui_switch_row_props_v1 sw_mode = {
            sizeof(sw_mode),
            "常显模式", sb_strlen("常显模式"),
            detail, sb_strlen(detail),
            EV_TOGGLE_MODE,
            g_sb.always_on ? 1u : 0u,
            g_sb.enabled ? 1u : 0u
        };
        rc = ctx->ui->switch_row(tree, 13u, &sw_mode);
    }
    if (rc == CANOPUS_UI_OK) {
        const char *detail = "v2 已覆盖全部可滑动页面 (含 Tileview)";
        struct canopus_ui_switch_row_props_v1 sw_tv = {
            sizeof(sw_tv),
            "包含 Tileview", sb_strlen("包含 Tileview"),
            detail, sb_strlen(detail),
            EV_TOGGLE_TILEVIEW,
            g_sb.include_tileview ? 1u : 0u,
            g_sb.enabled ? 1u : 0u
        };
        rc = ctx->ui->switch_row(tree, 14u, &sw_tv);
    }
    if (rc == CANOPUS_UI_OK) {
        struct canopus_ui_action_row_props_v1 act = {
            sizeof(act),
            "立即扫描当前页", sb_strlen("立即扫描当前页"),
            "刷新检测统计并应用设置", sb_strlen("刷新检测统计并应用设置"),
            EV_SCAN_NOW,
            g_sb.enabled ? 1u : 0u
        };
        rc = ctx->ui->action_row(tree, 15u, &act);
    }

    if (rc == CANOPUS_UI_OK) rc = ctx->ui->end(tree); /* close section */
    if (rc == CANOPUS_UI_OK) rc = ctx->ui->end(tree); /* close navigation_page */
    if (rc == CANOPUS_UI_OK) return ctx->ui->tree_commit(tree);
    ctx->ui->tree_abort(tree);
    return rc;
}

static int32_t ui_on_open(const struct canopus_context_v1 *ctx,
                          struct canopus_ui_context_v1 *ui, void *user_data)
{
    (void)user_data;
    g_sb.ctx = ctx;
    g_sb.ui_ctx = ui;
    g_sb.ui_open = 1u;
    return render_ui(ctx, ui);
}

static int32_t ui_on_event(const struct canopus_context_v1 *ctx,
                           struct canopus_ui_context_v1 *ui,
                           const struct canopus_ui_event_v1 *event, void *user_data)
{
    (void)user_data;
    if (!event) return CANOPUS_UI_OK;
    if (event->type != CANOPUS_UI_EVENT_ACTIVATE &&
        event->type != CANOPUS_UI_EVENT_VALUE_CHANGED) {
        return CANOPUS_UI_OK;
    }

    g_sb.ui_ctx = ui;

    if (event->event_id == EV_TOGGLE_ENABLE) {
        g_sb.enabled = g_sb.enabled ? 0u : 1u;
        sb_save_cfg();
        if (g_sb.enabled) {
            sb_start_timer();
            sb_run_scan(0u);
        } else {
            sb_stop_timer();
            sb_run_scan(1u);
        }
    } else if (event->event_id == EV_TOGGLE_MODE) {
        g_sb.always_on = g_sb.always_on ? 0u : 1u;
        sb_save_cfg();
        if (g_sb.enabled) sb_run_scan(0u);
    } else if (event->event_id == EV_TOGGLE_TILEVIEW) {
        g_sb.include_tileview = g_sb.include_tileview ? 0u : 1u;
        sb_save_cfg();
        if (g_sb.enabled) sb_run_scan(0u);
    } else if (event->event_id == EV_SCAN_NOW) {
        if (g_sb.enabled) sb_run_scan(0u);
    }

    return render_ui(ctx, ui);
}

static int32_t ui_on_back(const struct canopus_context_v1 *ctx,
                          struct canopus_ui_context_v1 *ui, void *user_data)
{
    (void)ctx;
    (void)ui;
    (void)user_data;
    return CANOPUS_UI_OK;
}

static void ui_on_close(const struct canopus_context_v1 *ctx, void *user_data)
{
    (void)ctx;
    (void)user_data;
    g_sb.ui_open = 0u;
    g_sb.ui_ctx = 0;
}

static const struct canopus_ui_entry_v1 s_ui_entry = {
    sizeof(struct canopus_ui_entry_v1),
    "滚动条增强",
    ui_on_open,
    ui_on_event,
    ui_on_back,
    ui_on_close,
    0,
    0u,
    0,
    0,
};

/* --------------------------------------------------------------------------
 * Canopus module lifecycle
 * -------------------------------------------------------------------------- */
static int32_t sb_prepare(const struct canopus_context_v1 *ctx)
{
    sb_zero(&g_sb, (uint32_t)sizeof(g_sb));
    g_sb.ctx = ctx;
    g_sb.enabled = 1u;          /* Default ON when user installs & activates */
    g_sb.always_on = 0u;        /* Default AUTO (fade out after scroll) */
    g_sb.include_tileview = 1u; /* v2: include ALL scrollable pages incl. tileviews */
    sb_load_cfg();
    return 0;
}

static int32_t sb_activate(const struct canopus_context_v1 *ctx)
{
    g_sb.ctx = ctx;
    if (ctx != 0 && ctx->ui != 0 && ctx->ui->set_entry != 0) {
        (void)ctx->ui->set_entry(ctx, &s_ui_entry);
    }
    if (g_sb.enabled) {
        sb_start_timer();
    }
    return 0;
}

static int32_t sb_deactivate(const struct canopus_context_v1 *ctx)
{
    sb_stop_timer();
    sb_run_scan(1u);
    if (ctx != 0 && ctx->ui != 0 && ctx->ui->set_entry != 0) {
        (void)ctx->ui->set_entry(ctx, 0);
    }
    g_sb.ui_open = 0u;
    g_sb.ui_ctx = 0;
    return 0;
}

static int32_t sb_stop(const struct canopus_context_v1 *ctx)
{
    return sb_deactivate(ctx);
}

static int32_t sb_query(struct canopus_status_writer_v1 *writer)
{
    (void)writer;
    return 0;
}

/*
 * Populate target_id dynamically from SHF_STRINGS literal CANOPUS_TARGET_ID
 * to keep "i-wa" (0x61772d69) out of .data (flash-pointer validator safety).
 */
static struct canopus_module_descriptor_v1 s_descriptor = {
    sizeof(struct canopus_module_descriptor_v1),
    CANOPUS_ABI_MAJOR,
    CANOPUS_ABI_MINOR,
    0u,
    SB_MODULE_ID,
    SB_MODULE_VERSION,
    "scrollbar-enhancer-o65m",
    "",
    sb_prepare,
    sb_activate,
    sb_deactivate,
    sb_stop,
    sb_query,
    0,
    0,
};

static int sb_register_self(const struct canopus_context_v1 *ctx)
{
    const char *tid = CANOPUS_TARGET_ID;
    uint32_t i = 0u;
    while (tid[i] != '\0' && i + 1u < (uint32_t)sizeof(s_descriptor.target_id)) {
        s_descriptor.target_id[i] = (uint8_t)tid[i];
        i++;
    }
    s_descriptor.target_id[i] = 0u;
    return canopus_module_register(ctx, &s_descriptor);
}

__attribute__((constructor)) static void canopus_module_entry(
    const struct canopus_context_v1 *ctx)
{
    (void)sb_register_self(ctx);
}

#ifdef CANOPUS_SUP_ET_REL_ENTRY
int module_initialize(void *modinfo);
int __attribute__((used)) module_initialize(void *modinfo)
{
    (void)modinfo;
    return sb_register_self(0);
}
#endif
