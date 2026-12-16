/*
 * video_player.c — REDMI Watch 5 eSIM (o65m, FW 3.110.078)
 * Hardware-accelerated H.264/VP8 + AAC Video Player v0.2.0 (Canopus ABI v2)
 *
 * Features:
 *   - Hardware decode via firmware-native lvx_video_* widget (Hantro x170 VPU
 *     /dev/hx170dec + VG-Lite 2D GPU + /dev/audio/pcm0p A/V sync).
 *   - Built-in bt-net / Wi-Fi HTTP/1.0 video puller (non-blocking 30 ms LVGL
 *     timer streaming straight to /data/video_demo.mp4 with live KB progress).
 *   - Zero libc, zero float, zero boot-time side effects.
 */

#include <stdint.h>
#include <stddef.h>

#include "canopus_module_entry.h"
#include "canopus_ui.h"

#define VP_MODULE_ID      "video_player"
#define VP_MODULE_VERSION "1.0.7"

#ifndef CANOPUS_TARGET_ID
#define CANOPUS_TARGET_ID "redmi-watch-5-esim-3.110.078"
#endif

/* Default Mac HTTP server (overridable via CanopusConnect or server.txt) */
#ifndef VP_DEFAULT_SERVER_IP
#define VP_DEFAULT_SERVER_IP "192.168.1.124"
#endif
#define VP_DEFAULT_SERVER_PORT 8766u

/* --------------------------------------------------------------------------
 * Verified o65m 3.110.078 Thumb callable addresses (base 0x605C0000)
 * -------------------------------------------------------------------------- */
/* NuttX VFS */
#ifndef FW_NUTTX_OPEN
#define FW_NUTTX_OPEN                  0x60b75ffdu
#endif
#ifndef FW_NUTTX_READ
#define FW_NUTTX_READ                  0x60b766cdu
#endif
#ifndef FW_NUTTX_WRITE
#define FW_NUTTX_WRITE                 0x60b77a05u
#endif
#ifndef FW_NUTTX_LSEEK
#define FW_NUTTX_LSEEK                 0x60b75aa9u
#endif
#ifndef FW_NUTTX_CLOSE
#define FW_NUTTX_CLOSE                 0x60b728b5u
#endif
#ifndef FW_NUTTX_ERRNO
#define FW_NUTTX_ERRNO                 0x605f5e95u
#endif

/* NuttX BSD Sockets (recovered from WAMR NativeSymbol wrappers) */
#ifndef FW_NUTTX_SOCKET
#define FW_NUTTX_SOCKET                0x60b7b089u
#endif
#ifndef FW_NUTTX_CONNECT
#define FW_NUTTX_CONNECT               0x60b54f61u
#endif
#ifndef FW_NUTTX_SEND
#define FW_NUTTX_SEND                  0x60b5534du
#endif
#ifndef FW_NUTTX_RECV
#define FW_NUTTX_RECV                  0x60b55201u
#endif
#ifndef FW_NUTTX_SETSOCKOPT
#define FW_NUTTX_SETSOCKOPT            0x60b5597du
#endif

/* Power / Screen */
#ifndef FW_WAKELOCK_CREATE
#define FW_WAKELOCK_CREATE             0x60f0498du
#endif
#ifndef FW_WAKELOCK_ACQUIRE
#define FW_WAKELOCK_ACQUIRE            0x60f04ae1u
#endif
#ifndef FW_WAKELOCK_RELEASE
#define FW_WAKELOCK_RELEASE            0x60f04badu
#endif
#ifndef FW_SCREEN_TURN_ON
#define FW_SCREEN_TURN_ON              0x60f0bb01u
#endif

/* LVGL v9 core */
#ifndef FW_LV_LAYER_TOP
#define FW_LV_LAYER_TOP                0x609b91d9u
#endif
#ifndef FW_LV_OBJ_CREATE
#define FW_LV_OBJ_CREATE               0x609ae2b9u
#endif
#ifndef FW_LV_OBJ_DELETE
#define FW_LV_OBJ_DELETE               0x609b6d41u
#endif
#ifndef FW_LV_OBJ_SET_SIZE
#define FW_LV_OBJ_SET_SIZE             0x609af875u
#endif
#ifndef FW_LV_OBJ_ALIGN
#define FW_LV_OBJ_ALIGN                0x609afaadu
#endif
#ifndef FW_LV_OBJ_ADD_FLAG
#define FW_LV_OBJ_ADD_FLAG             0x609ae2d9u
#endif
#ifndef FW_LV_OBJ_CLEAR_FLAG
#define FW_LV_OBJ_CLEAR_FLAG           0x609ae385u
#endif
#ifndef FW_LV_OBJ_ADD_EVENT_CB
#define FW_LV_OBJ_ADD_EVENT_CB         0x609af391u
#endif
#ifndef FW_LV_OBJ_SET_LOCAL_STYLE_PROP
#define FW_LV_OBJ_SET_LOCAL_STYLE_PROP 0x609b53b1u
#endif
#ifndef FW_LV_OBJ_REMOVE_STYLE_ALL
#define FW_LV_OBJ_REMOVE_STYLE_ALL     0x609b50d1u
#endif
#ifndef FW_LV_LABEL_CREATE
#define FW_LV_LABEL_CREATE             0x60aa3509u
#endif
#ifndef FW_LV_LABEL_SET_TEXT
#define FW_LV_LABEL_SET_TEXT           0x60aa40b5u
#endif
#ifndef FW_LV_EVENT_GET_CODE
#define FW_LV_EVENT_GET_CODE           0x60a5d931u
#endif
#ifndef FW_LV_EVENT_GET_USER_DATA
#define FW_LV_EVENT_GET_USER_DATA      0x60a5d955u
#endif
#ifndef FW_LV_TIMER_CREATE
#define FW_LV_TIMER_CREATE             0x60a616f5u
#endif
#ifndef FW_LV_TIMER_DEL
#define FW_LV_TIMER_DEL                0x60a61769u
#endif
#ifndef FW_LVX_STYLE_APPLY
#define FW_LVX_STYLE_APPLY             0x60b4a5bdu
#endif
#ifndef FW_STYLE_MISANS_MEDIUM_24
#define FW_STYLE_MISANS_MEDIUM_24      0x61ba53ecu
#endif

/* LVGL v9 lvx_video widget (ext/video/lvx_video_adapter.c) */
#ifndef FW_LVX_VIDEO_CREATE
#define FW_LVX_VIDEO_CREATE            0x60aae821u
#endif
#ifndef FW_LVX_VIDEO_SET_SRC
#define FW_LVX_VIDEO_SET_SRC           0x60aae83du
#endif
#ifndef FW_LVX_VIDEO_START
#define FW_LVX_VIDEO_START             0x60aae869u
#endif
#ifndef FW_LVX_VIDEO_STOP
#define FW_LVX_VIDEO_STOP              0x60aae895u
#endif
#ifndef FW_LVX_VIDEO_SEEK
#define FW_LVX_VIDEO_SEEK              0x60aae8d5u
#endif
#ifndef FW_LVX_VIDEO_PAUSE
#define FW_LVX_VIDEO_PAUSE             0x60aae8e9u
#endif
#ifndef FW_LVX_VIDEO_RESUME
#define FW_LVX_VIDEO_RESUME            0x60aae915u
#endif
#ifndef FW_LVX_VIDEO_SET_LOOP
#define FW_LVX_VIDEO_SET_LOOP          0x60aae941u
#endif
#ifndef FW_LVX_VIDEO_SET_EVENT_CB
#define FW_LVX_VIDEO_SET_EVENT_CB      0x60aae955u
#endif
#ifndef FW_LVX_VIDEO_FRAME_CB
#define FW_LVX_VIDEO_FRAME_CB          0x60aae679u
#endif
#ifndef FW_MEDIA_GRAPH_SEND_CMD
#define FW_MEDIA_GRAPH_SEND_CMD        0x60d8f39du
#endif

/* Typed function pointers */
typedef int (*fn_open_t)(const char *, int, ...);
typedef int (*fn_read_t)(int, void *, uint32_t);
typedef int (*fn_write_t)(int, const void *, uint32_t);
typedef int64_t (*fn_lseek_t)(int, int64_t, int);
typedef int (*fn_close_t)(int);
typedef int *(*fn_errno_t)(void);

typedef int (*fn_socket_t)(int, int, int);
typedef int (*fn_connect_t)(int, const void *, uint32_t);
typedef int (*fn_send_t)(int, const void *, uint32_t, int);
typedef int (*fn_recv_t)(int, void *, uint32_t, int);
typedef int (*fn_setsockopt_t)(int, int, int, const void *, uint32_t);

typedef void *(*fn_wakelock_create_t)(uint32_t, const char *);
typedef void (*fn_wakelock_op_t)(void *);
typedef void (*fn_screen_turn_on_t)(const char *, uint32_t);

typedef void *(*fn_lv_layer_top_t)(void *);
typedef void *(*fn_lv_obj_create_t)(void *, const void *);
typedef void (*fn_lv_obj_delete_t)(void *);
typedef void (*fn_lv_obj_set_size_t)(void *, int32_t, int32_t);
typedef void (*fn_lv_obj_align_t)(void *, uint32_t, int32_t, int32_t);
typedef void (*fn_lv_obj_flag_t)(void *, uint32_t);
typedef void *(*fn_lv_obj_add_event_cb_t)(void *, void *, uint32_t, void *);
typedef void (*fn_lv_obj_set_local_style_prop_t)(void *, uint32_t, uint32_t, uint32_t);
typedef void (*fn_lv_obj_remove_style_all_t)(void *);
typedef void *(*fn_lv_label_create_t)(void *);
typedef void (*fn_lv_label_set_text_t)(void *, const char *);
typedef uint32_t (*fn_lv_event_get_code_t)(void *);
typedef void *(*fn_lv_event_get_user_data_t)(void *);
typedef void *(*fn_lv_timer_create_t)(void (*)(void *), uint32_t, void *);
typedef void (*fn_lv_timer_del_t)(void *);
typedef void (*fn_lvx_style_apply_t)(void *, const void *, uint32_t, uint32_t);

typedef void *(*fn_lvx_video_create_t)(void *);
typedef void *(*fn_lvx_video_set_src_t)(void *, const char *);
typedef int (*fn_lvx_video_op_t)(void *);
typedef int (*fn_lvx_video_i32_t)(void *, int32_t);
typedef int (*fn_lvx_video_u32_t)(void *, uint32_t);
typedef int (*fn_lvx_video_set_cb_t)(void *, uint32_t, void *, void (*)(void *));
typedef void (*fn_lvx_video_frame_cb_t)(void *);
typedef int (*fn_adapter_get_frame_t)(void *, void *, void *);
typedef int (*fn_media_graph_send_cmd_t)(const char *, const char *, const char *, char *, int);

#define CALL_FW(type, addr) ((type)(uintptr_t)(addr))

/* Verified NuttX VFS & Socket constants on o65m 3.110.078 */
#define VP_O_RDONLY           0x0001
#define VP_O_WRONLY           0x0002
#define VP_O_CREAT            0x0004
#define VP_O_TRUNC            0x0020
#define VP_O_NONBLOCK         0x0040
#define VP_SEEK_END           2

#define VP_AF_INET            2
#define VP_SOCK_STREAM        1
#define VP_SOL_SOCKET         1
#define VP_SO_RCVTIMEO        10
#define VP_SO_SNDTIMEO        14

struct vp_sockaddr_in {
    uint16_t sin_family;
    uint16_t sin_port;
    uint32_t sin_addr;
    uint8_t  sin_zero[8];
};

struct vp_timeval {
    int64_t tv_sec;
    int64_t tv_usec;
};

/* LVGL v9 constants verified from o65m */
#define VP_SCREEN_W           432
#define VP_SCREEN_H           514
#define VP_VIDEO_W            432
#define VP_VIDEO_H            512

#define VP_ALIGN_TOP_MID      2u
#define VP_ALIGN_BOTTOM_LEFT  4u
#define VP_ALIGN_BOTTOM_MID   5u
#define VP_ALIGN_BOTTOM_RIGHT 6u
#define VP_ALIGN_CENTER       9u

#define VP_FLAG_HIDDEN        (1u << 0)
#define VP_FLAG_CLICKABLE     (1u << 1)
#define VP_FLAG_SCROLLABLE    (1u << 4)

#define VP_EVENT_CLICKED      7u

#define VP_STYLE_RADIUS       12u
#define VP_STYLE_BG_COLOR     28u
#define VP_STYLE_BG_OPA       29u
#define VP_STYLE_BORDER_W     48u
#define VP_STYLE_TEXT_COLOR   88u

/* Canopus UI event IDs */
enum {
    EV_PLAY        = 100,
    EV_PULL_HTTP   = 101,
    EV_TOGGLE_LOOP = 102,
    EV_RESCAN      = 103
};

/* Overlay button IDs */
#define BTN_ID_TOGGLE_HUD  ((void *)(uintptr_t)1u)
#define BTN_ID_PLAY_PAUSE  ((void *)(uintptr_t)2u)
#define BTN_ID_REPLAY      ((void *)(uintptr_t)3u)
#define BTN_ID_EXIT        ((void *)(uintptr_t)4u)

#define VP_DOWNLOAD_PATH   "/data/video_demo.mp4"

static const char *const k_video_candidates[] = {
    "/data/video_demo.mp4",
    "/data/video_demo_15s.mp4",
    "/data/canopus/r0.video_player/video_demo_15s.mp4",
    "/data/canopus/r1.video_player/video_demo_15s.mp4",
    "/data/test.mp4",
    "/data/video.mp4"
};
#define NUM_CANDIDATES (sizeof(k_video_candidates) / sizeof(k_video_candidates[0]))

/* Static state in .bss */
static struct {
    const struct canopus_context_v1 *ctx;
    struct canopus_ui_context_v1 *ui_ctx;
    int ui_open;
    uint32_t loop_enabled;

    /* Server config for bt-net / Wi-Fi HTTP pull */
    char server_ip[24];
    uint16_t server_port;

    /* Active non-blocking HTTP download state */
    int dl_active;
    int dl_sock;
    int dl_fd;
    int dl_hdr_done;
    uint32_t dl_hdr_len;
    uint32_t dl_total;
    uint32_t dl_written;
    uint32_t dl_last_ui_bytes;
    uint32_t dl_stalls;
    void *dl_timer;

    /* Discovered video file */
    const char *active_path;
    int32_t active_size_bytes;
    char status_text[96];

    /* Active fullscreen overlay widgets */
    void *overlay;
    void *video_obj;
    void *hud_top;
    void *hud_bottom;
    void *lbl_play_pause;
    void *lbl_hud_top;
    void *diag_timer;
    uint8_t magic12[12];
    uint32_t media_ev_mask;
    uint32_t media_started;
    int32_t start_rc;
    int32_t last_gf_rc;
    void *pump_timer;
    void *hud_diag;
    void *lbl_diag;
    uint32_t diag_ticks;
    int32_t last_gf_errno;
    uint32_t last_pushed_sig;
    int32_t log_ok;
    uint32_t is_playing;
    uint32_t is_paused;
    uint32_t hud_visible;
    uint32_t exiting;

    /* Wakelock handle */
    void *wakelock;
    uint32_t wakelock_held;
} g_vp;

static uint8_t s_dl_buf[4096];
static char s_dl_hdr[512];

/* --------------------------------------------------------------------------
 * Freestanding helpers
 * -------------------------------------------------------------------------- */
static void vp_zero(void *dst, uint32_t n)
{
    volatile uint8_t *p = (volatile uint8_t *)dst;
    uint32_t i;
    for (i = 0u; i < n; i++) p[i] = 0u;
}

static uint32_t vp_strlen(const char *s)
{
    uint32_t n = 0u;
    if (!s) return 0u;
    while (s[n]) n++;
    return n;
}

static int vp_starts_with(const char *s, const char *p)
{
    while (*p) {
        if (*s++ != *p++) return 0;
    }
    return 1;
}

static uint32_t vp_append_str(char *dst, uint32_t pos, uint32_t cap, const char *src)
{
    if (!dst || cap == 0u || !src) return pos;
    while (*src && pos + 1u < cap) {
        dst[pos++] = *src++;
    }
    dst[pos] = '\0';
    return pos;
}

static uint32_t vp_append_u32(char *dst, uint32_t pos, uint32_t cap, uint32_t v)
{
    char rev[12];
    uint32_t n = 0u;
    do {
        rev[n++] = (char)('0' + (v % 10u));
        v /= 10u;
    } while (v && n < sizeof(rev));
    while (n > 0u && pos + 1u < cap) {
        dst[pos++] = rev[--n];
    }
    dst[pos] = '\0';
    return pos;
}

static void vp_log(const char *msg)
{
    if (g_vp.ctx && g_vp.ctx->log && g_vp.ctx->log->info) {
        g_vp.ctx->log->info(g_vp.ctx, msg);
    }
}

/* Parse IPv4 "a.b.c.d" into network byte order uint32_t; returns 0 on error */
static uint32_t vp_parse_ipv4(const char *s)
{
    uint32_t oct[4] = {0u, 0u, 0u, 0u};
    int part = 0;
    int digits = 0;
    while (*s) {
        if (*s >= '0' && *s <= '9') {
            oct[part] = oct[part] * 10u + (uint32_t)(*s - '0');
            if (oct[part] > 255u) return 0u;
            digits++;
        } else if (*s == '.') {
            if (digits == 0 || part >= 3) return 0u;
            part++;
            digits = 0;
        } else {
            break;
        }
        s++;
    }
    if (part != 3 || digits == 0) return 0u;
    return (oct[0]) | (oct[1] << 8) | (oct[2] << 16) | (oct[3] << 24);
}

static void vp_set_server_from_text(const char *txt, uint16_t default_port)
{
    uint32_t i = 0u, j = 0u;
    uint32_t port = 0u;
    if (!txt) return;
    while (txt[i] == ' ' || txt[i] == '\r' || txt[i] == '\n' || txt[i] == '\t') i++;
    while (txt[i] && txt[i] != ':' && txt[i] != '\r' && txt[i] != '\n' && txt[i] != ' ') {
        if (j + 1u < sizeof(g_vp.server_ip)) g_vp.server_ip[j++] = txt[i];
        i++;
    }
    g_vp.server_ip[j] = '\0';
    if (txt[i] == ':') {
        i++;
        while (txt[i] >= '0' && txt[i] <= '9') {
            port = port * 10u + (uint32_t)(txt[i] - '0');
            i++;
        }
    }
    g_vp.server_port = (port >= 1u && port <= 65535u) ? (uint16_t)port : default_port;
}

static void vp_load_server_config(void)
{
    char buf[64];
    int fd;
    vp_set_server_from_text(VP_DEFAULT_SERVER_IP, VP_DEFAULT_SERVER_PORT);

    /* 1. Module-local server.txt (e.g. "192.168.1.23:8766") */
    fd = CALL_FW(fn_open_t, FW_NUTTX_OPEN)("/data/canopus/m.video_player/server.txt", VP_O_RDONLY);
    if (fd >= 0) {
        int n = CALL_FW(fn_read_t, FW_NUTTX_READ)(fd, buf, (uint32_t)(sizeof(buf) - 1u));
        CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(fd);
        if (n > 6) {
            buf[n] = '\0';
            vp_set_server_from_text(buf, VP_DEFAULT_SERVER_PORT);
            return;
        }
    }

    /* 2. Reuse Mac IP from HRV sync target if configured (keeps port 8766) */
    fd = CALL_FW(fn_open_t, FW_NUTTX_OPEN)("/data/quickapp/files/com.hrv.o65m/hrv_sync_target.txt", VP_O_RDONLY);
    if (fd >= 0) {
        int n = CALL_FW(fn_read_t, FW_NUTTX_READ)(fd, buf, (uint32_t)(sizeof(buf) - 1u));
        CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(fd);
        if (n > 6) {
            uint32_t k = 0u;
            buf[n] = '\0';
            while (k < (uint32_t)n && buf[k] != ':' && buf[k] != '\r' && buf[k] != '\n') k++;
            buf[k] = '\0';
            if (vp_parse_ipv4(buf) != 0u) {
                vp_set_server_from_text(buf, VP_DEFAULT_SERVER_PORT);
            }
        }
    }
}

/* --------------------------------------------------------------------------
 * Wakelock helper
 * -------------------------------------------------------------------------- */
static void vp_acquire_wakelock(void)
{
    if (!g_vp.wakelock) {
        /* Firmware 0x60f0498d takes (level, tag): level 6 = KEEP_ON screen wakelock */
        g_vp.wakelock = CALL_FW(fn_wakelock_create_t, FW_WAKELOCK_CREATE)(6u, "vp_mvp");
    }
    if (g_vp.wakelock && !g_vp.wakelock_held) {
        CALL_FW(fn_wakelock_op_t, FW_WAKELOCK_ACQUIRE)(g_vp.wakelock);
        g_vp.wakelock_held = 1u;
    }
    /* Public wrapper 0x60f0bb01 refreshes dimmer timer when already ON without leaking refcount */
    CALL_FW(fn_screen_turn_on_t, FW_SCREEN_TURN_ON)("video_player", 0x1au);
}

static void vp_release_wakelock(void)
{
    if (g_vp.wakelock && g_vp.wakelock_held && !g_vp.is_playing && !g_vp.dl_active) {
        CALL_FW(fn_wakelock_op_t, FW_WAKELOCK_RELEASE)(g_vp.wakelock);
        g_vp.wakelock_held = 0u;
    }
}

/* --------------------------------------------------------------------------
 * File scanner
 * -------------------------------------------------------------------------- */
static int32_t probe_file_size(const char *path)
{
    int fd = CALL_FW(fn_open_t, FW_NUTTX_OPEN)(path, VP_O_RDONLY);
    if (fd < 0) return -1;
    int64_t sz = CALL_FW(fn_lseek_t, FW_NUTTX_LSEEK)(fd, (int64_t)0, VP_SEEK_END);
    CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(fd);
    return (sz > 0x7fffffffLL) ? 0x7fffffff : (int32_t)sz;
}

static void scan_video_files(void)
{
    uint32_t i;
    g_vp.active_path = 0;
    g_vp.active_size_bytes = -1;

    for (i = 0u; i < NUM_CANDIDATES; i++) {
        int32_t sz = probe_file_size(k_video_candidates[i]);
        if (sz > 1024) {
            g_vp.active_path = k_video_candidates[i];
            g_vp.active_size_bytes = sz;
            break;
        }
    }

    if (g_vp.active_path) {
        uint32_t pos = 0u;
        pos = vp_append_str(g_vp.status_text, pos, sizeof(g_vp.status_text), "已就绪 (");
        pos = vp_append_u32(g_vp.status_text, pos, sizeof(g_vp.status_text),
                            (uint32_t)(g_vp.active_size_bytes / 1024));
        (void)vp_append_str(g_vp.status_text, pos, sizeof(g_vp.status_text), " KB)");
    } else {
        (void)vp_append_str(g_vp.status_text, 0u, sizeof(g_vp.status_text),
                            "无视频 · 请点下方网络拉取");
    }
}

/* Forward decl for UI refresh */
static int32_t render_ui(const struct canopus_context_v1 *ctx, struct canopus_ui_context_v1 *ui);

static void refresh_ui_now(void)
{
    if (g_vp.ui_open && g_vp.ctx && g_vp.ui_ctx) {
        (void)render_ui(g_vp.ctx, g_vp.ui_ctx);
    }
}

/* --------------------------------------------------------------------------
 * Non-blocking HTTP/1.0 video pull over bt-net / Wi-Fi
 * -------------------------------------------------------------------------- */
static void stop_http_download(const char *final_msg, int rescan)
{
    if (g_vp.dl_timer) {
        CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(g_vp.dl_timer);
        g_vp.dl_timer = 0;
    }
    if (g_vp.dl_sock >= 0) {
        CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(g_vp.dl_sock);
        g_vp.dl_sock = -1;
    }
    if (g_vp.dl_fd >= 0) {
        CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(g_vp.dl_fd);
        g_vp.dl_fd = -1;
    }
    g_vp.dl_active = 0;
    vp_release_wakelock();

    if (rescan) {
        scan_video_files();
    } else if (final_msg) {
        (void)vp_append_str(g_vp.status_text, 0u, sizeof(g_vp.status_text), final_msg);
    }
    refresh_ui_now();
}

static uint32_t parse_content_length(const char *hdr, uint32_t len)
{
    uint32_t i;
    for (i = 0u; i + 16u < len; i++) {
        if ((hdr[i] == 'C' || hdr[i] == 'c') &&
            (hdr[i + 1] == 'o' || hdr[i + 1] == 'O') &&
            (hdr[i + 8] == 'L' || hdr[i + 8] == 'l') &&
            hdr[i + 14] == ':') {
            uint32_t j = i + 15u;
            uint32_t v = 0u;
            while (j < len && hdr[j] == ' ') j++;
            while (j < len && hdr[j] >= '0' && hdr[j] <= '9') {
                v = v * 10u + (uint32_t)(hdr[j] - '0');
                j++;
            }
            return v;
        }
    }
    return 0u;
}

static void dl_write_all(const uint8_t *buf, uint32_t len)
{
    uint32_t off = 0u;
    while (off < len) {
        int n = CALL_FW(fn_write_t, FW_NUTTX_WRITE)(g_vp.dl_fd, buf + off, len - off);
        if (n <= 0) {
            stop_http_download("写入 /data 失败", 0);
            return;
        }
        off += (uint32_t)n;
        g_vp.dl_written += (uint32_t)n;
    }
}

static void download_tick_cb(void *timer)
{
    int n;
    (void)timer;
    if (!g_vp.dl_active || g_vp.dl_sock < 0) return;

    n = CALL_FW(fn_recv_t, FW_NUTTX_RECV)(g_vp.dl_sock, s_dl_buf, (uint32_t)sizeof(s_dl_buf), 0);
    if (n == 0) {
        if (g_vp.dl_written > 1024u) {
            stop_http_download(0, 1);
        } else {
            stop_http_download("拉取失败: 服务器返回空文件", 0);
        }
        return;
    }
    if (n < 0) {
        g_vp.dl_stalls++;
        if (g_vp.dl_stalls > 40u) {
            stop_http_download("拉取超时 · 请检查 Mac 服务", 0);
        }
        return;
    }
    g_vp.dl_stalls = 0u;

    if (!g_vp.dl_hdr_done) {
        int i;
        for (i = 0; i < n; i++) {
            if (g_vp.dl_hdr_len + 1u < (uint32_t)sizeof(s_dl_hdr)) {
                s_dl_hdr[g_vp.dl_hdr_len++] = (char)s_dl_buf[i];
                s_dl_hdr[g_vp.dl_hdr_len] = '\0';
            }
            if (g_vp.dl_hdr_len >= 4u &&
                s_dl_hdr[g_vp.dl_hdr_len - 4u] == '\r' &&
                s_dl_hdr[g_vp.dl_hdr_len - 3u] == '\n' &&
                s_dl_hdr[g_vp.dl_hdr_len - 2u] == '\r' &&
                s_dl_hdr[g_vp.dl_hdr_len - 1u] == '\n') {
                g_vp.dl_hdr_done = 1;
                if (!vp_starts_with(s_dl_hdr, "HTTP/1.0 200") &&
                    !vp_starts_with(s_dl_hdr, "HTTP/1.1 200")) {
                    stop_http_download("HTTP 非 200 响应", 0);
                    return;
                }
                g_vp.dl_total = parse_content_length(s_dl_hdr, g_vp.dl_hdr_len);
                if (i + 1 < n) {
                    dl_write_all(s_dl_buf + i + 1, (uint32_t)(n - i - 1));
                    if (!g_vp.dl_active) return;
                }
                break;
            }
        }
        if (!g_vp.dl_hdr_done && g_vp.dl_hdr_len + 2u >= (uint32_t)sizeof(s_dl_hdr)) {
            stop_http_download("HTTP 响应头异常", 0);
            return;
        }
    } else {
        dl_write_all(s_dl_buf, (uint32_t)n);
        if (!g_vp.dl_active) return;
    }

    if (g_vp.dl_total > 0u && g_vp.dl_written >= g_vp.dl_total) {
        stop_http_download(0, 1);
        return;
    }

    if (g_vp.dl_written >= g_vp.dl_last_ui_bytes + 32768u) {
        uint32_t pos = 0u;
        g_vp.dl_last_ui_bytes = g_vp.dl_written;
        pos = vp_append_str(g_vp.status_text, pos, sizeof(g_vp.status_text), "拉取中 ");
        pos = vp_append_u32(g_vp.status_text, pos, sizeof(g_vp.status_text), g_vp.dl_written / 1024u);
        if (g_vp.dl_total > 0u) {
            pos = vp_append_str(g_vp.status_text, pos, sizeof(g_vp.status_text), "/");
            pos = vp_append_u32(g_vp.status_text, pos, sizeof(g_vp.status_text), g_vp.dl_total / 1024u);
        }
        (void)vp_append_str(g_vp.status_text, pos, sizeof(g_vp.status_text), " KB");
        refresh_ui_now();
    }
}

static void start_http_download(void)
{
    uint32_t ip_net;
    int sock, fd;
    struct vp_timeval tv;
    struct vp_sockaddr_in sa;
    char req[160];
    uint32_t pos = 0u;
    int sent;

    if (g_vp.dl_active) {
        stop_http_download("已取消拉取", 0);
        return;
    }

    vp_load_server_config();
    ip_net = vp_parse_ipv4(g_vp.server_ip);
    if (ip_net == 0u) {
        (void)vp_append_str(g_vp.status_text, 0u, sizeof(g_vp.status_text), "服务器 IP 无效");
        refresh_ui_now();
        return;
    }

    sock = CALL_FW(fn_socket_t, FW_NUTTX_SOCKET)(VP_AF_INET, VP_SOCK_STREAM, 0);
    if (sock < 0) {
        (void)vp_append_str(g_vp.status_text, 0u, sizeof(g_vp.status_text), "socket 创建失败");
        refresh_ui_now();
        return;
    }

    tv.tv_sec = 3;
    tv.tv_usec = 0;
    (void)CALL_FW(fn_setsockopt_t, FW_NUTTX_SETSOCKOPT)(sock, VP_SOL_SOCKET, VP_SO_SNDTIMEO, &tv, (uint32_t)sizeof(tv));
    (void)CALL_FW(fn_setsockopt_t, FW_NUTTX_SETSOCKOPT)(sock, VP_SOL_SOCKET, VP_SO_RCVTIMEO, &tv, (uint32_t)sizeof(tv));

    vp_zero(&sa, (uint32_t)sizeof(sa));
    sa.sin_family = VP_AF_INET;
    sa.sin_port = (uint16_t)((g_vp.server_port >> 8) | (g_vp.server_port << 8));
    sa.sin_addr = ip_net;

    if (CALL_FW(fn_connect_t, FW_NUTTX_CONNECT)(sock, &sa, (uint32_t)sizeof(sa)) < 0) {
        CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(sock);
        pos = vp_append_str(g_vp.status_text, 0u, sizeof(g_vp.status_text), "连不上 ");
        pos = vp_append_str(g_vp.status_text, pos, sizeof(g_vp.status_text), g_vp.server_ip);
        pos = vp_append_str(g_vp.status_text, pos, sizeof(g_vp.status_text), ":");
        (void)vp_append_u32(g_vp.status_text, pos, sizeof(g_vp.status_text), g_vp.server_port);
        refresh_ui_now();
        return;
    }

    /* Short 80 ms recv timeout so each LVGL tick stays non-blocking */
    tv.tv_sec = 0;
    tv.tv_usec = 80000;
    (void)CALL_FW(fn_setsockopt_t, FW_NUTTX_SETSOCKOPT)(sock, VP_SOL_SOCKET, VP_SO_RCVTIMEO, &tv, (uint32_t)sizeof(tv));

    pos = vp_append_str(req, 0u, sizeof(req), "GET /video_demo_15s.mp4 HTTP/1.0\r\nHost: ");
    pos = vp_append_str(req, pos, sizeof(req), g_vp.server_ip);
    pos = vp_append_str(req, pos, sizeof(req), "\r\nConnection: close\r\n\r\n");

    sent = CALL_FW(fn_send_t, FW_NUTTX_SEND)(sock, req, pos, 0);
    if (sent <= 0) {
        CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(sock);
        (void)vp_append_str(g_vp.status_text, 0u, sizeof(g_vp.status_text), "HTTP 请求发送失败");
        refresh_ui_now();
        return;
    }

    fd = CALL_FW(fn_open_t, FW_NUTTX_OPEN)(VP_DOWNLOAD_PATH,
                                           VP_O_WRONLY | VP_O_CREAT | VP_O_TRUNC, 0644);
    if (fd < 0) {
        CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(sock);
        (void)vp_append_str(g_vp.status_text, 0u, sizeof(g_vp.status_text), "无法创建 /data/video_demo.mp4");
        refresh_ui_now();
        return;
    }

    g_vp.dl_sock = sock;
    g_vp.dl_fd = fd;
    g_vp.dl_active = 1;
    g_vp.dl_hdr_done = 0;
    g_vp.dl_hdr_len = 0u;
    g_vp.dl_total = 0u;
    g_vp.dl_written = 0u;
    g_vp.dl_last_ui_bytes = 0u;
    g_vp.dl_stalls = 0u;
    vp_acquire_wakelock();

    (void)vp_append_str(g_vp.status_text, 0u, sizeof(g_vp.status_text), "已连接 · 开始拉取...");
    g_vp.dl_timer = CALL_FW(fn_lv_timer_create_t, FW_LV_TIMER_CREATE)(download_tick_cb, 30u, 0);
    refresh_ui_now();
}

/* --------------------------------------------------------------------------
 * LVGL styling & fullscreen overlay
 * -------------------------------------------------------------------------- */
static void style_prop(void *obj, uint32_t prop, uint32_t val)
{
    CALL_FW(fn_lv_obj_set_local_style_prop_t, FW_LV_OBJ_SET_LOCAL_STYLE_PROP)(obj, prop, val, 0u);
}

static void *make_pill_button(void *parent, int32_t w, int32_t h,
                              uint32_t bg_rgb, const char *text,
                              void *btn_id, void *cb, void **out_label)
{
    void *btn = CALL_FW(fn_lv_obj_create_t, FW_LV_OBJ_CREATE)(parent, 0);
    if (!btn) return 0;

    CALL_FW(fn_lv_obj_remove_style_all_t, FW_LV_OBJ_REMOVE_STYLE_ALL)(btn);
    CALL_FW(fn_lv_obj_set_size_t, FW_LV_OBJ_SET_SIZE)(btn, w, h);
    CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_CLEAR_FLAG)(btn, VP_FLAG_SCROLLABLE);
    CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_ADD_FLAG)(btn, VP_FLAG_CLICKABLE);
    style_prop(btn, VP_STYLE_BG_COLOR, bg_rgb);
    style_prop(btn, VP_STYLE_BG_OPA, 220u);
    style_prop(btn, VP_STYLE_RADIUS, 24u);
    style_prop(btn, VP_STYLE_BORDER_W, 0u);

    CALL_FW(fn_lv_obj_add_event_cb_t, FW_LV_OBJ_ADD_EVENT_CB)(btn, cb, VP_EVENT_CLICKED, btn_id);

    {
        void *lbl = CALL_FW(fn_lv_label_create_t, FW_LV_LABEL_CREATE)(btn);
        if (lbl) {
            CALL_FW(fn_lvx_style_apply_t, FW_LVX_STYLE_APPLY)(
                lbl, (const void *)(uintptr_t)FW_STYLE_MISANS_MEDIUM_24, 255u, 0u);
            style_prop(lbl, VP_STYLE_TEXT_COLOR, 0xFFFFFFu);
            CALL_FW(fn_lv_label_set_text_t, FW_LV_LABEL_SET_TEXT)(lbl, text);
            CALL_FW(fn_lv_obj_align_t, FW_LV_OBJ_ALIGN)(lbl, VP_ALIGN_CENTER, 0, 0);
        }
        if (out_label) *out_label = lbl;
    }
    return btn;
}

static int32_t g_last_stop_rc = 99;
static void *g_async_exit_timer = 0;
static void vp_restore_mpu_cacheable(void);
static __attribute__((unused)) void vp_push_exit_diag_to_mac(void);
static void on_async_exit_timer(void *t);

static int32_t vp_flush_display_vtun(void)
{
    /* Pass res=NULL, res_len=0: stock media_proxy_once (0x60d90cf8) blindly
     * calls strlcpy(res, resp_str, res_len) when res_len > 0 even if
     * resp_str is NULL (as for "flush"), causing BusFault at 0x60606308. */
    return (int32_t)CALL_FW(fn_media_graph_send_cmd_t, FW_MEDIA_GRAPH_SEND_CMD)(
        "devsink@display", "flush", "eos", 0, 0);
}

static void close_video_overlay(void)
{
    if (g_async_exit_timer) {
        CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(g_async_exit_timer);
        g_async_exit_timer = 0;
    }
    if (g_vp.diag_timer) {
        CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(g_vp.diag_timer);
        g_vp.diag_timer = 0;
    }
    if (g_vp.pump_timer) {
        CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(g_vp.pump_timer);
        g_vp.pump_timer = 0;
    }
    if (g_vp.video_obj) {
        if (g_vp.media_started && !g_vp.is_paused) {
            (void)CALL_FW(fn_lvx_video_op_t, FW_LVX_VIDEO_PAUSE)(g_vp.video_obj);
            g_vp.is_paused = 1u;
        }
        if (g_vp.media_started) {
            (void)vp_flush_display_vtun();
        }
        g_last_stop_rc = CALL_FW(fn_lvx_video_op_t, FW_LVX_VIDEO_STOP)(g_vp.video_obj);
        g_vp.video_obj = 0;
    }
    if (g_vp.overlay) {
        CALL_FW(fn_lv_obj_delete_t, FW_LV_OBJ_DELETE)(g_vp.overlay);
        g_vp.overlay = 0;
    }
    g_vp.hud_top = 0;
    g_vp.hud_bottom = 0;
    g_vp.lbl_play_pause = 0;
    g_vp.lbl_hud_top = 0;
    g_vp.hud_diag = 0;
    g_vp.lbl_diag = 0;
    g_vp.exiting = 0u;
    g_vp.media_started = 0u;
    g_vp.is_playing = 0u;
    g_vp.is_paused = 0u;
    g_vp.hud_visible = 0u;
    vp_restore_mpu_cacheable();
    vp_log("video_player: overlay closed & Vtun_Video released");
}

static void request_graceful_exit(void)
{
    uint32_t delay_ms = 30u;

    if (!g_vp.overlay || g_vp.exiting) return;
    g_vp.exiting = 1u;

    if (g_vp.diag_timer) {
        CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(g_vp.diag_timer);
        g_vp.diag_timer = 0;
    }
    if (g_vp.pump_timer) {
        CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(g_vp.pump_timer);
        g_vp.pump_timer = 0;
    }
    if (g_vp.lbl_hud_top) {
        CALL_FW(fn_lv_label_set_text_t, FW_LV_LABEL_SET_TEXT)(g_vp.lbl_hud_top, "正在退出...");
    }

    if (g_vp.video_obj && g_vp.media_started && !g_vp.is_paused) {
        (void)CALL_FW(fn_lvx_video_op_t, FW_LVX_VIDEO_PAUSE)(g_vp.video_obj);
        g_vp.is_paused = 1u;
        delay_ms = 250u;
    }

    if (!g_async_exit_timer) {
        g_async_exit_timer = CALL_FW(fn_lv_timer_create_t, FW_LV_TIMER_CREATE)(on_async_exit_timer, delay_ms, 0);
        if (!g_async_exit_timer) {
            close_video_overlay();
        }
    }
}

static void set_hud_visible(uint32_t show)
{
    g_vp.hud_visible = show;
    if (g_vp.hud_top) {
        if (show) CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_CLEAR_FLAG)(g_vp.hud_top, VP_FLAG_HIDDEN);
        else      CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_ADD_FLAG)(g_vp.hud_top, VP_FLAG_HIDDEN);
    }
    if (g_vp.hud_bottom) {
        if (show) CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_CLEAR_FLAG)(g_vp.hud_bottom, VP_FLAG_HIDDEN);
        else      CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_ADD_FLAG)(g_vp.hud_bottom, VP_FLAG_HIDDEN);
    }
    if (g_vp.hud_diag) {
        if (show) CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_CLEAR_FLAG)(g_vp.hud_diag, VP_FLAG_HIDDEN);
        else      CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_ADD_FLAG)(g_vp.hud_diag, VP_FLAG_HIDDEN);
    }
}

static void on_async_exit_timer(void *t)
{
    CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(t);
    if (g_async_exit_timer == t) {
        g_async_exit_timer = 0;
    }
    close_video_overlay();
}

static void on_overlay_click(void *event)
{
    uint32_t code = CALL_FW(fn_lv_event_get_code_t, FW_LV_EVENT_GET_CODE)(event);
    void *ud = CALL_FW(fn_lv_event_get_user_data_t, FW_LV_EVENT_GET_USER_DATA)(event);
    if (code != VP_EVENT_CLICKED) return;
    if (g_vp.exiting) return;

    if (ud == BTN_ID_TOGGLE_HUD) {
        set_hud_visible(g_vp.hud_visible ? 0u : 1u);
        return;
    }
    if (ud == BTN_ID_PLAY_PAUSE && g_vp.video_obj) {
        if (g_vp.is_paused) {
            if (CALL_FW(fn_lvx_video_op_t, FW_LVX_VIDEO_RESUME)(g_vp.video_obj) == 0) {
                g_vp.is_paused = 0u;
                if (g_vp.lbl_play_pause) {
                    CALL_FW(fn_lv_label_set_text_t, FW_LV_LABEL_SET_TEXT)(g_vp.lbl_play_pause, "暂停");
                }
            }
        } else {
            if (CALL_FW(fn_lvx_video_op_t, FW_LVX_VIDEO_PAUSE)(g_vp.video_obj) == 0) {
                g_vp.is_paused = 1u;
                if (g_vp.lbl_play_pause) {
                    CALL_FW(fn_lv_label_set_text_t, FW_LV_LABEL_SET_TEXT)(g_vp.lbl_play_pause, "继续");
                }
            }
        }
        return;
    }
    if (ud == BTN_ID_REPLAY && g_vp.video_obj) {
        (void)CALL_FW(fn_lvx_video_u32_t, FW_LVX_VIDEO_SEEK)(g_vp.video_obj, 0u);
        if (g_vp.is_paused) {
            (void)CALL_FW(fn_lvx_video_op_t, FW_LVX_VIDEO_RESUME)(g_vp.video_obj);
            g_vp.is_paused = 0u;
            if (g_vp.lbl_play_pause) {
                CALL_FW(fn_lv_label_set_text_t, FW_LV_LABEL_SET_TEXT)(g_vp.lbl_play_pause, "暂停");
            }
        }
        return;
    }
    if (ud == BTN_ID_EXIT) {
        request_graceful_exit();
        return;
    }
}

static __attribute__((unused)) void vp_append_hex8(char *dst, uint32_t *pos, uint32_t cap, uint8_t b)
{
    static const char hex[] = "0123456789ABCDEF";
    if (*pos + 2u < cap) {
        dst[(*pos)++] = hex[(b >> 4) & 0xFu];
        dst[(*pos)++] = hex[b & 0xFu];
        dst[*pos] = '\0';
    }
}

static uint32_t vp_append_i32(char *dst, uint32_t pos, uint32_t cap, int32_t v)
{
    if (v < 0) {
        pos = vp_append_str(dst, pos, cap, "-");
        return vp_append_u32(dst, pos, cap, (uint32_t)(-(int64_t)v));
    }
    return vp_append_u32(dst, pos, cap, (uint32_t)v);
}

static __attribute__((unused)) uint32_t vp_append_hex32(char *dst, uint32_t pos, uint32_t cap, uint32_t v)
{
    vp_append_hex8(dst, &pos, cap, (uint8_t)((v >> 24) & 0xFFu));
    vp_append_hex8(dst, &pos, cap, (uint8_t)((v >> 16) & 0xFFu));
    vp_append_hex8(dst, &pos, cap, (uint8_t)((v >> 8) & 0xFFu));
    vp_append_hex8(dst, &pos, cap, (uint8_t)(v & 0xFFu));
    return pos;
}

static __attribute__((unused)) int vp_push_log_to_mac(const char *body)
{
    uint32_t ip_net = vp_parse_ipv4(g_vp.server_ip);
    uint32_t blen = vp_strlen(body);
    int sock;
    struct vp_timeval tv;
    struct vp_sockaddr_in sa;
    char hdr[192];
    uint32_t pos = 0u;

    if (ip_net == 0u || blen == 0u) return -1;
    sock = CALL_FW(fn_socket_t, FW_NUTTX_SOCKET)(VP_AF_INET, VP_SOCK_STREAM, 0);
    if (sock < 0) return -2;

    tv.tv_sec = 0;
    tv.tv_usec = 350000;
    (void)CALL_FW(fn_setsockopt_t, FW_NUTTX_SETSOCKOPT)(sock, VP_SOL_SOCKET, VP_SO_SNDTIMEO, &tv, (uint32_t)sizeof(tv));
    (void)CALL_FW(fn_setsockopt_t, FW_NUTTX_SETSOCKOPT)(sock, VP_SOL_SOCKET, VP_SO_RCVTIMEO, &tv, (uint32_t)sizeof(tv));

    vp_zero(&sa, (uint32_t)sizeof(sa));
    sa.sin_family = VP_AF_INET;
    sa.sin_port = (uint16_t)((g_vp.server_port >> 8) | (g_vp.server_port << 8));
    sa.sin_addr = ip_net;

    if (CALL_FW(fn_connect_t, FW_NUTTX_CONNECT)(sock, &sa, (uint32_t)sizeof(sa)) < 0) {
        CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(sock);
        return -3;
    }

    pos = vp_append_str(hdr, pos, sizeof(hdr), "POST /log HTTP/1.0\r\nHost: ");
    pos = vp_append_str(hdr, pos, sizeof(hdr), g_vp.server_ip);
    pos = vp_append_str(hdr, pos, sizeof(hdr), "\r\nContent-Length: ");
    pos = vp_append_u32(hdr, pos, sizeof(hdr), blen);
    pos = vp_append_str(hdr, pos, sizeof(hdr), "\r\nConnection: close\r\n\r\n");

    (void)CALL_FW(fn_send_t, FW_NUTTX_SEND)(sock, hdr, pos, 0);
    (void)CALL_FW(fn_send_t, FW_NUTTX_SEND)(sock, body, blen, 0);
    CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(sock);
    return 0;
}

static char s_kmsg_tail[3072];

static uint32_t g_patch_a_status = 0u;

static __attribute__((unused)) uintptr_t vp_mcvdec_opt_base(void)
{
    volatile uint32_t hi = 0x60000000u;
    return (uintptr_t)(hi + 0x017e2610u);
}

static void *g_vpu_buf = 0;
static void *g_vpu_heap = 0;
static void *g_orig_uncache_heap = 0;
static uint32_t g_vpu_b0 = 0u;
static uint32_t g_vpu_b1 = 0u;
static void *g_mpu_restore_timer = 0;

static uint32_t g_saved_r1_rbar = 0u;
static uint32_t g_saved_r1_rlar = 0u;
static uint32_t g_saved_r7_rbar = 0u;
static uint32_t g_saved_r7_rlar = 0u;
static uint32_t g_saved_r8_rbar = 0u;
static uint32_t g_saved_r8_rlar = 0u;

static uintptr_t vp_fw_addr(uint32_t off)
{
    volatile uint32_t hi = 0x60000000u;
    return (uintptr_t)(hi + off);
}

static uint32_t g_mpu_nc_active = 0u;

static int vp_map_exact_slice_noncacheable(uint32_t b0, uint32_t b1)
{
    volatile uint32_t *mpu_ctrl = (volatile uint32_t *)(uintptr_t)0xE000ED94u;
    volatile uint32_t *mpu_rnr  = (volatile uint32_t *)(uintptr_t)0xE000ED98u;
    volatile uint32_t *mpu_rbar = (volatile uint32_t *)(uintptr_t)0xE000ED9Cu;
    volatile uint32_t *mpu_rlar = (volatile uint32_t *)(uintptr_t)0xE000EDA0u;
    volatile uint32_t *dccimvac = (volatile uint32_t *)(uintptr_t)0xE000EF70u;
    uint32_t saved_ctrl, saved_rnr;
    uint32_t r1_rbar, r1_rlar, r2_rlar, r7_rbar, r7_rlar, r8_rbar, r8_rlar, r15_rlar;
    uint32_t a;

    if (g_mpu_nc_active) return 0;
    if ((b0 & 31u) != 0u || (b1 & 31u) != 0u) return -1;
    if (b0 <= (uint32_t)vp_fw_addr(0x01A60000u) || b1 >= 0x63D73000u || b1 <= b0) return -2;

    /* Clean & invalidate D-Cache for our private [b0, b1) buffer WITH IRQs ENABLED */
    __asm__ volatile ("dsb sy" ::: "memory");
    for (a = b0; a < b1; a += 32u) {
        *dccimvac = a;
    }
    __asm__ volatile ("dsb sy\n\tisb" ::: "memory");

    __asm__ volatile ("cpsid i" ::: "memory");
    saved_rnr = *mpu_rnr;
    *mpu_rnr = 1u;  r1_rbar  = *mpu_rbar; r1_rlar  = *mpu_rlar;
    *mpu_rnr = 2u;  r2_rlar  = *mpu_rlar;
    *mpu_rnr = 7u;  r7_rbar  = *mpu_rbar; r7_rlar  = *mpu_rlar;
    *mpu_rnr = 8u;  r8_rbar  = *mpu_rbar; r8_rlar  = *mpu_rlar;
    *mpu_rnr = 15u; r15_rlar = *mpu_rlar;

    /* Sanity check: R7 & R8 adjacent with identical attrs, R15 free */
    if (r7_rbar != 0x63E00007u || r8_rbar != 0x64000007u || r15_rlar != 0u) {
        *mpu_rnr = saved_rnr;
        __asm__ volatile ("cpsie i" ::: "memory");
        return -3;
    }

    g_saved_r1_rbar = r1_rbar; g_saved_r1_rlar = r1_rlar;
    g_saved_r7_rbar = r7_rbar; g_saved_r7_rlar = r7_rlar;
    g_saved_r8_rbar = r8_rbar; g_saved_r8_rlar = r8_rlar;

    /* D-Cache already cleaned above with IRQs enabled */

    saved_ctrl = *mpu_ctrl;
    *mpu_ctrl = 0u;
    __asm__ volatile ("dsb sy\n\tisb" ::: "memory");

    /* 1. Merge adjacent identical R7 (63E00000..63FFFFFF) + R8 (64000000..64D6FFFF) into R7 */
    *mpu_rnr  = 7u;
    *mpu_rlar = r8_rlar;

    /* 2. Shrink R1 to [0x61A5F8C0 .. b0 - 1] (Write-Back Cacheable) */
    *mpu_rnr  = 1u;
    *mpu_rlar = ((b0 - 1u) & ~31u) | (r1_rlar & 0x1Fu);

    /* 3. Map ONLY our private [b0 .. b1 - 1] in R15 as Non-Cacheable (exact R2 attrs) */
    *mpu_rnr  = 15u;
    *mpu_rbar = b0 | 0x1Bu;
    *mpu_rlar = ((b1 - 1u) & ~31u) | (r2_rlar & 0x1Fu);

    /* 4. Keep [b1 .. 0x63D73FFF] in R8 as Write-Back Cacheable (exact R1 attrs!) */
    *mpu_rnr  = 8u;
    *mpu_rbar = b1 | (r1_rbar & 0x1Fu);
    *mpu_rlar = r1_rlar;

    *mpu_rnr  = saved_rnr;
    *mpu_ctrl = saved_ctrl;
    g_mpu_nc_active = 1u;
    __asm__ volatile ("dsb sy\n\tisb" ::: "memory");
    __asm__ volatile ("cpsie i" ::: "memory");
    return 0;
}

static void vp_do_restore_mpu_now(void)
{
    volatile uint32_t *mpu_ctrl = (volatile uint32_t *)(uintptr_t)0xE000ED94u;
    volatile uint32_t *mpu_rnr  = (volatile uint32_t *)(uintptr_t)0xE000ED98u;
    volatile uint32_t *mpu_rbar = (volatile uint32_t *)(uintptr_t)0xE000ED9Cu;
    volatile uint32_t *mpu_rlar = (volatile uint32_t *)(uintptr_t)0xE000EDA0u;
    uint32_t saved_ctrl, saved_rnr;

    if (!g_mpu_nc_active) return;

    __asm__ volatile ("cpsid i" ::: "memory");
    if (g_orig_uncache_heap) {
        *(void *volatile *)(uintptr_t)0x61be288cu = g_orig_uncache_heap;
    }

    saved_rnr = *mpu_rnr;
    saved_ctrl = *mpu_ctrl;
    *mpu_ctrl = 0u;
    __asm__ volatile ("dsb sy\n\tisb" ::: "memory");

    /* Disable R15 first so sleep-resume mpu_init() can never hit R1/R15 overlap */
    *mpu_rnr  = 15u;
    *mpu_rlar = 0u;
    *mpu_rbar = 0u;

    /* Restore R1, R7, R8 to exact boot values */
    *mpu_rnr  = 1u;
    *mpu_rbar = g_saved_r1_rbar;
    *mpu_rlar = g_saved_r1_rlar;

    *mpu_rnr  = 7u;
    *mpu_rbar = g_saved_r7_rbar;
    *mpu_rlar = g_saved_r7_rlar;

    *mpu_rnr  = 8u;
    *mpu_rbar = g_saved_r8_rbar;
    *mpu_rlar = g_saved_r8_rlar;

    *mpu_rnr  = saved_rnr;
    *mpu_ctrl = saved_ctrl;
    __asm__ volatile ("dsb sy\n\tisb" ::: "memory");



    g_mpu_nc_active = 0u;
    __asm__ volatile ("cpsie i" ::: "memory");
}

static __attribute__((unused)) void vp_push_exit_diag_to_mac(void)
{
    volatile uint32_t *mpu_rnr  = (volatile uint32_t *)(uintptr_t)0xE000ED98u;
    volatile uint32_t *mpu_rbar = (volatile uint32_t *)(uintptr_t)0xE000ED9Cu;
    volatile uint32_t *mpu_rlar = (volatile uint32_t *)(uintptr_t)0xE000EDA0u;
    uint32_t saved_rnr, r1b, r1l, r7b, r7l, r8b, r8l, r15b, r15l;
    uint32_t hptr = *(const volatile uint32_t *)(uintptr_t)0x61be288cu;
    char buf[384];
    uint32_t p = 0u;
    int fd;

    __asm__ volatile ("cpsid i" ::: "memory");
    saved_rnr = *mpu_rnr;
    *mpu_rnr = 1u;  r1b  = *mpu_rbar; r1l  = *mpu_rlar;
    *mpu_rnr = 7u;  r7b  = *mpu_rbar; r7l  = *mpu_rlar;
    *mpu_rnr = 8u;  r8b  = *mpu_rbar; r8l  = *mpu_rlar;
    *mpu_rnr = 15u; r15b = *mpu_rbar; r15l = *mpu_rlar;
    *mpu_rnr = saved_rnr;
    __asm__ volatile ("cpsie i" ::: "memory");

    p = vp_append_str(buf, p, sizeof(buf), "[EXIT_DIAG] stop_rc=");
    p = vp_append_i32(buf, p, sizeof(buf), g_last_stop_rc);
    p = vp_append_str(buf, p, sizeof(buf), " nc=");
    p = vp_append_u32(buf, p, sizeof(buf), g_mpu_nc_active);
    p = vp_append_str(buf, p, sizeof(buf), " heap=");
    p = vp_append_hex32(buf, p, sizeof(buf), hptr);
    p = vp_append_str(buf, p, sizeof(buf), "\n R1=");
    p = vp_append_hex32(buf, p, sizeof(buf), r1b);
    p = vp_append_str(buf, p, sizeof(buf), "-");
    p = vp_append_hex32(buf, p, sizeof(buf), r1l);
    p = vp_append_str(buf, p, sizeof(buf), " R7=");
    p = vp_append_hex32(buf, p, sizeof(buf), r7b);
    p = vp_append_str(buf, p, sizeof(buf), "-");
    p = vp_append_hex32(buf, p, sizeof(buf), r7l);
    p = vp_append_str(buf, p, sizeof(buf), "\n R8=");
    p = vp_append_hex32(buf, p, sizeof(buf), r8b);
    p = vp_append_str(buf, p, sizeof(buf), "-");
    p = vp_append_hex32(buf, p, sizeof(buf), r8l);
    p = vp_append_str(buf, p, sizeof(buf), " R15=");
    p = vp_append_hex32(buf, p, sizeof(buf), r15b);
    p = vp_append_str(buf, p, sizeof(buf), "-");
    p = vp_append_hex32(buf, p, sizeof(buf), r15l);
    p = vp_append_str(buf, p, sizeof(buf), "\n");
    (void)vp_push_log_to_mac(buf);

    fd = CALL_FW(fn_open_t, FW_NUTTX_OPEN)("/dev/kmsg", VP_O_RDONLY | VP_O_NONBLOCK);
    if (fd >= 0) {
        uint32_t tail_len = 0u;
        uint32_t it;
        for (it = 0u; it < 32u; it++) {
            int n = CALL_FW(fn_read_t, FW_NUTTX_READ)(fd, s_kmsg_tail, (uint32_t)(sizeof(s_kmsg_tail) - 1u));
            if (n <= 0) break;
            tail_len = (uint32_t)n;
        }
        CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(fd);
        if (tail_len > 0u) {
            s_kmsg_tail[tail_len] = '\0';
            (void)vp_push_log_to_mac(s_kmsg_tail);
        }
    }
}

static void on_mpu_restore_timer(void *t)
{
    CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(t);
    if (g_mpu_restore_timer == t) {
        g_mpu_restore_timer = 0;
    }
    if (g_vp.overlay) {
        return;
    }
    vp_do_restore_mpu_now();
    vp_release_wakelock();
}

static void vp_restore_mpu_cacheable(void)
{
    if (!g_mpu_nc_active) {
        vp_release_wakelock();
        return;
    }
    if (g_mpu_restore_timer) {
        CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(g_mpu_restore_timer);
        g_mpu_restore_timer = 0;
    }
    /* Keep wakelock held for 1500ms so mediad finishes async VPU free before MPU restore */
    g_mpu_restore_timer = CALL_FW(fn_lv_timer_create_t, FW_LV_TIMER_CREATE)(on_mpu_restore_timer, 1500u, 0);
    if (!g_mpu_restore_timer) {
        vp_do_restore_mpu_now();
        vp_release_wakelock();
    }
}

static void vp_apply_route_a_patch(void)
{
    typedef void *(*fn_malloc_t)(uint32_t);
    typedef void *(*fn_mm_init_t)(const char *, void *, uint32_t);

    if (g_mpu_restore_timer) {
        CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(g_mpu_restore_timer);
        g_mpu_restore_timer = 0;
    }

    if (!g_orig_uncache_heap) {
        g_orig_uncache_heap = *(void *volatile *)(uintptr_t)0x61be288cu;
    }

    if (g_vpu_heap && g_vpu_buf) {
        if (!g_mpu_nc_active) {
            if (vp_map_exact_slice_noncacheable(g_vpu_b0, g_vpu_b1) != 0) {
                g_patch_a_status = 998u;
                return;
            }
        }
        *(void *volatile *)(uintptr_t)0x61be288cu = g_vpu_heap;
        g_patch_a_status = g_vpu_b1 - g_vpu_b0;
        return;
    }

    {
        fn_malloc_t fw_malloc = (fn_malloc_t)vp_fw_addr(0x0060df05u);
        fn_mm_init_t fw_mm_init = (fn_mm_init_t)vp_fw_addr(0x0060cd09u);
        uint32_t sz = 5u * 1024u * 1024u;
        void *buf = fw_malloc(sz);
        if (!buf) {
            sz = 4u * 1024u * 1024u;
            buf = fw_malloc(sz);
        }
        if (!buf) {
            sz = 3u * 1024u * 1024u;
            buf = fw_malloc(sz);
        }
        if (buf) {
            uint32_t b0 = ((uint32_t)(uintptr_t)buf + 31u) & ~31u;
            uint32_t b1 = ((uint32_t)(uintptr_t)buf + sz) & ~31u;
            if (vp_map_exact_slice_noncacheable(b0, b1) == 0) {
                void *h = fw_mm_init("vpu5m", (void *)(uintptr_t)b0, b1 - b0);
                if (h) {
                    g_vpu_buf = buf;
                    g_vpu_b0 = b0;
                    g_vpu_b1 = b1;
                    g_vpu_heap = h;
                    *(void *volatile *)(uintptr_t)0x61be288cu = h;
                    g_patch_a_status = b1 - b0;
                    return;
                }
            }
        }
        g_patch_a_status = 999u;
    }
}

static __attribute__((unused)) void vp_push_kmsg_to_mac(void)
{
    int fd = CALL_FW(fn_open_t, FW_NUTTX_OPEN)("/dev/kmsg", VP_O_RDONLY | VP_O_NONBLOCK);
    char meta[384];
    uint32_t mpos = 0u;
    {
        const uint8_t *tbl = (const uint8_t *)(uintptr_t)0x60000000u;
        uint32_t idx, ua = 0u, us = 0u;
        for (idx = 0u; idx < 32u; idx++) {
            const uint8_t *e = tbl + idx * 32u;
            if (e[0] == 0u) break;
            if (e[0] == 'a' && e[1] == 'p' && e[2] == '_' && e[3] == 'u' && e[4] == 'n') {
                ua = *(const uint32_t *)(e + 0x14);
                us = *(const uint32_t *)(e + 0x18);
                break;
            }
        }
        {
            uint32_t hptr = *(const uint32_t *)(uintptr_t)0x61be288cu;
            {
                uint32_t mi;
                uint32_t mpu_type = *(const volatile uint32_t *)(uintptr_t)0xE000ED90u;
                char mbuf[768];
                uint32_t mp = 0u;
                mp = vp_append_str(mbuf, mp, sizeof(mbuf), "[routeA] status=");
                mp = vp_append_u32(mbuf, mp, sizeof(mbuf), g_patch_a_status);
                mp = vp_append_str(mbuf, mp, sizeof(mbuf), " ow=");
                mp = vp_append_u32(mbuf, mp, sizeof(mbuf), *(const volatile uint32_t *)(vp_mcvdec_opt_base() + 0x10u));
                mp = vp_append_str(mbuf, mp, sizeof(mbuf), " oh=");
                mp = vp_append_u32(mbuf, mp, sizeof(mbuf), *(const volatile uint32_t *)(vp_mcvdec_opt_base() + 0x40u));
                mp = vp_append_str(mbuf, mp, sizeof(mbuf), " ext=");
                mp = vp_append_u32(mbuf, mp, sizeof(mbuf), *(const volatile uint32_t *)(vp_mcvdec_opt_base() + 0xa0u));
                mp = vp_append_str(mbuf, mp, sizeof(mbuf), " mpu_type=");
                mp = vp_append_hex32(mbuf, mp, sizeof(mbuf), mpu_type);
                mp = vp_append_str(mbuf, mp, sizeof(mbuf), "\n[memmap]\n");
                for (mi = 0u; mi < 20u; mi++) {
                    const uint8_t *e = tbl + mi * 32u;
                    if (e[0] == 0u) break;
                    mp = vp_append_str(mbuf, mp, sizeof(mbuf), " ");
                    {
                        uint32_t ci;
                        for (ci = 0u; ci < 16u && e[ci] != 0u; ci++) {
                            if (mp + 1u < sizeof(mbuf)) mbuf[mp++] = (char)e[ci];
                        }
                        if (mp < sizeof(mbuf)) mbuf[mp] = '\0';
                    }
                    mp = vp_append_str(mbuf, mp, sizeof(mbuf), "=");
                    mp = vp_append_hex32(mbuf, mp, sizeof(mbuf), *(const uint32_t *)(e + 0x14));
                    mp = vp_append_str(mbuf, mp, sizeof(mbuf), "+");
                    mp = vp_append_hex32(mbuf, mp, sizeof(mbuf), *(const uint32_t *)(e + 0x18));
                    mp = vp_append_str(mbuf, mp, sizeof(mbuf), "\n");
                }
                (void)vp_push_log_to_mac(mbuf);
                {
                    char mpubuf[768];
                    uint32_t pp = 0u;
                    volatile uint32_t *rnr  = (volatile uint32_t *)(uintptr_t)0xE000ED98u;
                    volatile uint32_t *rbar = (volatile uint32_t *)(uintptr_t)0xE000ED9Cu;
                    volatile uint32_t *rlar = (volatile uint32_t *)(uintptr_t)0xE000EDA0u;
                    uint32_t mair0 = *(const volatile uint32_t *)(uintptr_t)0xE000EDC0u;
                    uint32_t mair1 = *(const volatile uint32_t *)(uintptr_t)0xE000EDC4u;
                    uint32_t nreg  = (mpu_type >> 8) & 0xFFu;
                    uint32_t ri;
                    uint32_t saved_rnr = *rnr;
                    if (nreg > 16u) nreg = 16u;
                    pp = vp_append_str(mpubuf, pp, sizeof(mpubuf), "[mpu] mair0=");
                    pp = vp_append_hex32(mpubuf, pp, sizeof(mpubuf), mair0);
                    pp = vp_append_str(mpubuf, pp, sizeof(mpubuf), " mair1=");
                    pp = vp_append_hex32(mpubuf, pp, sizeof(mpubuf), mair1);
                    pp = vp_append_str(mpubuf, pp, sizeof(mpubuf), "\n");
                    for (ri = 0u; ri < nreg; ri++) {
                        uint32_t rb, rl;
                        *rnr = ri;
                        __asm__ volatile ("dsb sy" ::: "memory");
                        rb = *rbar;
                        rl = *rlar;
                        pp = vp_append_str(mpubuf, pp, sizeof(mpubuf), " R");
                        pp = vp_append_u32(mpubuf, pp, sizeof(mpubuf), ri);
                        pp = vp_append_str(mpubuf, pp, sizeof(mpubuf), ":");
                        pp = vp_append_hex32(mpubuf, pp, sizeof(mpubuf), rb);
                        pp = vp_append_str(mpubuf, pp, sizeof(mpubuf), "-");
                        pp = vp_append_hex32(mpubuf, pp, sizeof(mpubuf), rl);
                        pp = vp_append_str(mpubuf, pp, sizeof(mpubuf), "\n");
                    }
                    *rnr = saved_rnr;
                    (void)vp_push_log_to_mac(mpubuf);
                }
            }
            mpos = vp_append_str(meta, mpos, sizeof(meta), "[mem] ap_uncache=");
            mpos = vp_append_hex32(meta, mpos, sizeof(meta), ua);
            mpos = vp_append_str(meta, mpos, sizeof(meta), " sz=");
            mpos = vp_append_u32(meta, mpos, sizeof(meta), us);
            mpos = vp_append_str(meta, mpos, sizeof(meta), " heap=");
            mpos = vp_append_hex32(meta, mpos, sizeof(meta), hptr);
            if (hptr >= 0x60000000u && hptr < 0x64000000u) {
                const uint32_t *hw = (const uint32_t *)(uintptr_t)hptr;
                uint32_t wi;
                mpos = vp_append_str(meta, mpos, sizeof(meta), " hdr:");
                for (wi = 0u; wi < 6u; wi++) {
                    mpos = vp_append_str(meta, mpos, sizeof(meta), " ");
                    mpos = vp_append_hex32(meta, mpos, sizeof(meta), hw[wi]);
                }
            }
            mpos = vp_append_str(meta, mpos, sizeof(meta), "\n");
        }
    }
    if (fd < 0) {
        mpos = vp_append_str(meta, mpos, sizeof(meta), "[kmsg] open failed: ");
        mpos = vp_append_i32(meta, mpos, sizeof(meta), fd);
        (void)vp_append_str(meta, mpos, sizeof(meta), "\n");
        (void)vp_push_log_to_mac(meta);
        return;
    }
    {
        uint32_t total = 0u, tail_len = 0u;
        int iter;
        const uint32_t max_tail = 2600u;
        for (iter = 0; iter < 512; iter++) {
            int n = CALL_FW(fn_read_t, FW_NUTTX_READ)(fd, s_dl_buf, (uint32_t)sizeof(s_dl_buf));
            if (n <= 0) break;
            total += (uint32_t)n;
            if ((uint32_t)n >= max_tail) {
                uint32_t off = (uint32_t)n - max_tail, k;
                for (k = 0u; k < max_tail; k++) s_kmsg_tail[k] = (char)s_dl_buf[off + k];
                tail_len = max_tail;
            } else {
                uint32_t keep = max_tail - (uint32_t)n;
                if (tail_len > keep) {
                    uint32_t shift = tail_len - keep, k;
                    for (k = 0u; k < keep; k++) s_kmsg_tail[k] = s_kmsg_tail[k + shift];
                    tail_len = keep;
                }
                {
                    uint32_t k;
                    for (k = 0u; k < (uint32_t)n; k++) s_kmsg_tail[tail_len + k] = (char)s_dl_buf[k];
                    tail_len += (uint32_t)n;
                }
            }
        }
        CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(fd);
        mpos = vp_append_str(meta, mpos, sizeof(meta), "[kmsg] drained=");
        mpos = vp_append_u32(meta, mpos, sizeof(meta), total);
        mpos = vp_append_str(meta, mpos, sizeof(meta), "B iters=");
        mpos = vp_append_i32(meta, mpos, sizeof(meta), iter);
        mpos = vp_append_str(meta, mpos, sizeof(meta), "\n");
        (void)vp_push_log_to_mac(meta);
        s_kmsg_tail[tail_len] = '\0';
        if (tail_len > 0u) (void)vp_push_log_to_mac(s_kmsg_tail);
    }
}

static void vp_pump_tick_cb(void *timer)
{
    void *fake_ev[4];
    (void)timer;
    if (!g_vp.video_obj || !g_vp.media_started || g_vp.is_paused) return;
    fake_ev[0] = 0; fake_ev[1] = 0; fake_ev[2] = 0; fake_ev[3] = g_vp.video_obj;
    CALL_FW(fn_lvx_video_frame_cb_t, FW_LVX_VIDEO_FRAME_CB)(fake_ev);
}


static void on_media_ev_1(void *ud)
{
    (void)ud;
    g_vp.media_ev_mask |= (1u << 1);
    if (g_vp.video_obj && !g_vp.media_started && !g_vp.exiting) {
        g_vp.media_started = 1u;
        g_vp.start_rc = CALL_FW(fn_lvx_video_op_t, FW_LVX_VIDEO_START)(g_vp.video_obj);
    }
}
static void on_media_ev_2(void *ud) { (void)ud; g_vp.media_ev_mask |= (1u << 2); }
static void on_media_ev_3(void *ud) { (void)ud; g_vp.media_ev_mask |= (1u << 3); }
static void on_media_ev_4(void *ud) { (void)ud; g_vp.media_ev_mask |= (1u << 4); }
static void on_media_ev_6(void *ud) { (void)ud; g_vp.media_ev_mask |= (1u << 6); }

static void vp_diag_tick_cb(void *timer)
{
    (void)timer;
    if (!g_vp.video_obj) return;
    g_vp.diag_ticks++;

    {
        const uint8_t *v = (const uint8_t *)g_vp.video_obj;
        uint32_t dptr, pts;

        if (g_vp.media_started && !g_vp.is_paused) {
            void *fake_ev[4] = {0, 0, 0, g_vp.video_obj};
            CALL_FW(fn_lvx_video_frame_cb_t, FW_LVX_VIDEO_FRAME_CB)(fake_ev);
            dptr = *(const uint32_t *)(v + 0x74);
            if (dptr && !g_vp.pump_timer) {
                g_vp.pump_timer = CALL_FW(fn_lv_timer_create_t, FW_LV_TIMER_CREATE)(vp_pump_tick_cb, 33u, 0);
            }
        }

        dptr = *(const uint32_t *)(v + 0x74);
        pts  = *(const uint32_t *)(v + 0x7c);

        if (dptr && g_vp.diag_ticks == 6u && g_vp.hud_visible) {
            set_hud_visible(0u);
        }

        if (g_vp.lbl_hud_top) {
            char top[48];
            uint32_t tp = 0u;
            uint32_t mm = pts / 60u;
            uint32_t ss = pts % 60u;
            if (!dptr) {
                tp = vp_append_str(top, tp, sizeof(top), "正在加载视频...");
            } else {
                tp = vp_append_str(top, tp, sizeof(top), g_vp.is_paused ? "已暂停 " : "正在播放 ");
                if (mm < 10u) tp = vp_append_str(top, tp, sizeof(top), "0");
                tp = vp_append_u32(top, tp, sizeof(top), mm);
                tp = vp_append_str(top, tp, sizeof(top), ":");
                if (ss < 10u) tp = vp_append_str(top, tp, sizeof(top), "0");
                tp = vp_append_u32(top, tp, sizeof(top), ss);
            }
            CALL_FW(fn_lv_label_set_text_t, FW_LV_LABEL_SET_TEXT)(g_vp.lbl_hud_top, top);
        }
    }
}

static int32_t open_video_overlay(const char *path)
{
    void *top_layer;
    void *overlay;
    void *vid;
    void *src_ctx;

    if (!path) return -1;
    if (g_vp.exiting) return -2;
    if (g_vp.overlay) close_video_overlay();
    g_vp.exiting = 0u;

    top_layer = CALL_FW(fn_lv_layer_top_t, FW_LV_LAYER_TOP)(0);
    if (!top_layer) return -1;

    overlay = CALL_FW(fn_lv_obj_create_t, FW_LV_OBJ_CREATE)(top_layer, 0);
    if (!overlay) return -1;
    CALL_FW(fn_lv_obj_remove_style_all_t, FW_LV_OBJ_REMOVE_STYLE_ALL)(overlay);
    CALL_FW(fn_lv_obj_set_size_t, FW_LV_OBJ_SET_SIZE)(overlay, VP_SCREEN_W, VP_SCREEN_H);
    CALL_FW(fn_lv_obj_align_t, FW_LV_OBJ_ALIGN)(overlay, VP_ALIGN_CENTER, 0, 0);
    CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_CLEAR_FLAG)(overlay, VP_FLAG_SCROLLABLE);
    CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_ADD_FLAG)(overlay, VP_FLAG_CLICKABLE);
    style_prop(overlay, VP_STYLE_BG_COLOR, 0x000000u);
    style_prop(overlay, VP_STYLE_BG_OPA, 255u);
    style_prop(overlay, VP_STYLE_RADIUS, 0u);
    CALL_FW(fn_lv_obj_add_event_cb_t, FW_LV_OBJ_ADD_EVENT_CB)(
        overlay, (void *)(uintptr_t)on_overlay_click, VP_EVENT_CLICKED, BTN_ID_TOGGLE_HUD);
    g_vp.overlay = overlay;

    vid = CALL_FW(fn_lvx_video_create_t, FW_LVX_VIDEO_CREATE)(overlay);
    if (!vid) {
        close_video_overlay();
        return -1;
    }
    g_vp.video_obj = vid;
    vp_zero(g_vp.magic12, 12u);
    {
        int mfd = CALL_FW(fn_open_t, FW_NUTTX_OPEN)(path, VP_O_RDONLY);
        if (mfd >= 0) {
            (void)CALL_FW(fn_read_t, FW_NUTTX_READ)(mfd, g_vp.magic12, 12u);
            CALL_FW(fn_close_t, FW_NUTTX_CLOSE)(mfd);
        }
    }

    vp_apply_route_a_patch(); src_ctx = CALL_FW(fn_lvx_video_set_src_t, FW_LVX_VIDEO_SET_SRC)(vid, path);
    if (!src_ctx) {
        close_video_overlay();
        return -2;
    }

    g_vp.media_ev_mask = 0u;
    g_vp.media_started = 0u;
    g_vp.start_rc = 99;
    g_vp.last_gf_rc = 99;
    g_vp.last_gf_errno = 0;
    g_vp.diag_ticks = 0u;
    g_vp.last_pushed_sig = 0xFFFFFFFFu;
    g_vp.log_ok = 99;
    (void)CALL_FW(fn_lvx_video_set_cb_t, FW_LVX_VIDEO_SET_EVENT_CB)(vid, 1u, vid, on_media_ev_1);
    (void)CALL_FW(fn_lvx_video_set_cb_t, FW_LVX_VIDEO_SET_EVENT_CB)(vid, 2u, vid, on_media_ev_2);
    (void)CALL_FW(fn_lvx_video_set_cb_t, FW_LVX_VIDEO_SET_EVENT_CB)(vid, 3u, vid, on_media_ev_3);
    (void)CALL_FW(fn_lvx_video_set_cb_t, FW_LVX_VIDEO_SET_EVENT_CB)(vid, 4u, vid, on_media_ev_4);
    (void)CALL_FW(fn_lvx_video_set_cb_t, FW_LVX_VIDEO_SET_EVENT_CB)(vid, 6u, vid, on_media_ev_6);

    (void)CALL_FW(fn_lvx_video_i32_t, FW_LVX_VIDEO_SET_LOOP)(vid, g_vp.loop_enabled ? -1 : 0);
    CALL_FW(fn_lv_obj_align_t, FW_LV_OBJ_ALIGN)(vid, VP_ALIGN_CENTER, 0, 0);
    CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_ADD_FLAG)(vid, VP_FLAG_CLICKABLE);
    CALL_FW(fn_lv_obj_add_event_cb_t, FW_LV_OBJ_ADD_EVENT_CB)(
        vid, (void *)(uintptr_t)on_overlay_click, VP_EVENT_CLICKED, BTN_ID_TOGGLE_HUD);

    g_vp.hud_top = CALL_FW(fn_lv_obj_create_t, FW_LV_OBJ_CREATE)(overlay, 0);
    if (g_vp.hud_top) {
        void *lbl;
        CALL_FW(fn_lv_obj_remove_style_all_t, FW_LV_OBJ_REMOVE_STYLE_ALL)(g_vp.hud_top);
        CALL_FW(fn_lv_obj_set_size_t, FW_LV_OBJ_SET_SIZE)(g_vp.hud_top, 360, 44);
        CALL_FW(fn_lv_obj_align_t, FW_LV_OBJ_ALIGN)(g_vp.hud_top, VP_ALIGN_TOP_MID, 0, 18);
        style_prop(g_vp.hud_top, VP_STYLE_BG_COLOR, 0x141820u);
        style_prop(g_vp.hud_top, VP_STYLE_BG_OPA, 180u);
        style_prop(g_vp.hud_top, VP_STYLE_RADIUS, 22u);

        lbl = CALL_FW(fn_lv_label_create_t, FW_LV_LABEL_CREATE)(g_vp.hud_top);
        if (lbl) {
            CALL_FW(fn_lvx_style_apply_t, FW_LVX_STYLE_APPLY)(
                lbl, (const void *)(uintptr_t)FW_STYLE_MISANS_MEDIUM_24, 255u, 0u);
            style_prop(lbl, VP_STYLE_TEXT_COLOR, 0xFFFFFFu);
            CALL_FW(fn_lv_label_set_text_t, FW_LV_LABEL_SET_TEXT)(lbl, "HW H.264 播放中");
            CALL_FW(fn_lv_obj_align_t, FW_LV_OBJ_ALIGN)(lbl, VP_ALIGN_CENTER, 0, 0);
            g_vp.lbl_hud_top = lbl;
        }
    }

    g_vp.hud_diag = 0;
    g_vp.lbl_diag = 0;

    g_vp.hud_bottom = CALL_FW(fn_lv_obj_create_t, FW_LV_OBJ_CREATE)(overlay, 0);
    if (g_vp.hud_bottom) {
        void *b_pp, *b_rp, *b_ex;
        CALL_FW(fn_lv_obj_remove_style_all_t, FW_LV_OBJ_REMOVE_STYLE_ALL)(g_vp.hud_bottom);
        CALL_FW(fn_lv_obj_set_size_t, FW_LV_OBJ_SET_SIZE)(g_vp.hud_bottom, 396, 84);
        CALL_FW(fn_lv_obj_align_t, FW_LV_OBJ_ALIGN)(g_vp.hud_bottom, VP_ALIGN_BOTTOM_MID, 0, -24);
        CALL_FW(fn_lv_obj_flag_t, FW_LV_OBJ_CLEAR_FLAG)(g_vp.hud_bottom, VP_FLAG_SCROLLABLE);
        style_prop(g_vp.hud_bottom, VP_STYLE_BG_COLOR, 0x10141Au);
        style_prop(g_vp.hud_bottom, VP_STYLE_BG_OPA, 190u);
        style_prop(g_vp.hud_bottom, VP_STYLE_RADIUS, 32u);

        b_pp = make_pill_button(g_vp.hud_bottom, 114, 60, 0x1E88E5u, "暂停",
                                BTN_ID_PLAY_PAUSE, (void *)(uintptr_t)on_overlay_click,
                                &g_vp.lbl_play_pause);
        if (b_pp) CALL_FW(fn_lv_obj_align_t, FW_LV_OBJ_ALIGN)(b_pp, VP_ALIGN_BOTTOM_LEFT, 12, -12);

        b_rp = make_pill_button(g_vp.hud_bottom, 114, 60, 0x37474Fu, "重播",
                                BTN_ID_REPLAY, (void *)(uintptr_t)on_overlay_click, 0);
        if (b_rp) CALL_FW(fn_lv_obj_align_t, FW_LV_OBJ_ALIGN)(b_rp, VP_ALIGN_BOTTOM_MID, 0, -12);

        b_ex = make_pill_button(g_vp.hud_bottom, 114, 60, 0xD32F2Fu, "退出",
                                BTN_ID_EXIT, (void *)(uintptr_t)on_overlay_click, 0);
        if (b_ex) CALL_FW(fn_lv_obj_align_t, FW_LV_OBJ_ALIGN)(b_ex, VP_ALIGN_BOTTOM_RIGHT, -12, -12);
    }

    g_vp.is_playing = 1u;
    g_vp.is_paused = 0u;
    g_vp.hud_visible = 1u;
    vp_acquire_wakelock();
    g_vp.diag_timer = CALL_FW(fn_lv_timer_create_t, FW_LV_TIMER_CREATE)(vp_diag_tick_cb, 500u, 0);
    return 0;
}

/* --------------------------------------------------------------------------
 * Canopus UI page
 * -------------------------------------------------------------------------- */
static int32_t render_ui(const struct canopus_context_v1 *ctx, struct canopus_ui_context_v1 *ui)
{
    struct canopus_ui_tree_v1 *tree = 0;
    int32_t rc;
    char srv_detail[48];
    uint32_t pos = 0u;

    if (!ctx || !ctx->ui || !ui) return CANOPUS_UI_ERR_STATE;
    rc = ctx->ui->tree_begin(ui, &tree);
    if (rc != CANOPUS_UI_OK || !tree) return rc;

    pos = vp_append_str(srv_detail, pos, sizeof(srv_detail), "http://");
    pos = vp_append_str(srv_detail, pos, sizeof(srv_detail), g_vp.server_ip);
    pos = vp_append_str(srv_detail, pos, sizeof(srv_detail), ":");
    (void)vp_append_u32(srv_detail, pos, sizeof(srv_detail), g_vp.server_port);

    {
        struct canopus_ui_navigation_page_props_v1 page = {
            sizeof(page), "视频播放器", vp_strlen("视频播放器")
        };
        rc = ctx->ui->navigation_page(tree, 1u, &page);
    }
    if (rc == CANOPUS_UI_OK) {
        struct canopus_ui_section_props_v1 sec = {
            sizeof(sec), "硬解视频播放器 v0.2", vp_strlen("硬解视频播放器 v0.2")
        };
        rc = ctx->ui->section(tree, 10u, &sec);
    }
    if (rc == CANOPUS_UI_OK) {
        struct canopus_ui_status_row_props_v1 st = {
            sizeof(st),
            "当前状态", vp_strlen("当前状态"),
            g_vp.status_text, vp_strlen(g_vp.status_text)
        };
        rc = ctx->ui->status_row(tree, 11u, &st);
    }
    if (rc == CANOPUS_UI_OK) {
        const char *detail = g_vp.active_path
            ? "H.264 VPU + AAC 音画同步"
            : "请先点下方从 Mac 拉取测试视频";
        struct canopus_ui_action_row_props_v1 play_row = {
            sizeof(play_row),
            "全屏硬解播放", vp_strlen("全屏硬解播放"),
            detail, vp_strlen(detail),
            EV_PLAY,
            (g_vp.active_path && !g_vp.dl_active) ? 1u : 0u
        };
        rc = ctx->ui->action_row(tree, 12u, &play_row);
    }
    if (rc == CANOPUS_UI_OK) {
        const char *lbl = g_vp.dl_active ? "取消拉取" : "从 Mac 网络拉取视频";
        struct canopus_ui_action_row_props_v1 pull_row = {
            sizeof(pull_row),
            lbl, vp_strlen(lbl),
            srv_detail, vp_strlen(srv_detail),
            EV_PULL_HTTP,
            1u
        };
        rc = ctx->ui->action_row(tree, 13u, &pull_row);
    }
    if (rc == CANOPUS_UI_OK) {
        struct canopus_ui_switch_row_props_v1 sw = {
            sizeof(sw),
            "循环播放", vp_strlen("循环播放"),
            "点击画面可隐藏/显示控制栏", vp_strlen("点击画面可隐藏/显示控制栏"),
            EV_TOGGLE_LOOP,
            g_vp.loop_enabled ? 1u : 0u,
            1u
        };
        rc = ctx->ui->switch_row(tree, 14u, &sw);
    }
    if (rc == CANOPUS_UI_OK) {
        struct canopus_ui_action_row_props_v1 scan_row = {
            sizeof(scan_row),
            "重新扫描本地片源", vp_strlen("重新扫描本地片源"),
            "/data/video_demo.mp4", vp_strlen("/data/video_demo.mp4"),
            EV_RESCAN,
            1u
        };
        rc = ctx->ui->action_row(tree, 15u, &scan_row);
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
    g_vp.ctx = ctx;
    g_vp.ui_ctx = ui;
    g_vp.ui_open = 1;
    vp_load_server_config();
    if (!g_vp.dl_active) scan_video_files();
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

    g_vp.ui_ctx = ui;

    if (event->event_id == EV_PLAY) {
        if (!g_vp.active_path) scan_video_files();
        if (g_vp.active_path) {
            int32_t rc = open_video_overlay(g_vp.active_path);
            if (rc != 0) {
                (void)vp_append_str(g_vp.status_text, 0u, sizeof(g_vp.status_text),
                                    rc == -2 ? "打开失败: Vtun_Video 被占用或格式不支持"
                                             : "启动失败: mediad/VPU 异常");
                return render_ui(ctx, ui);
            }
        }
        return CANOPUS_UI_OK;
    }
    if (event->event_id == EV_PULL_HTTP) {
        start_http_download();
        return CANOPUS_UI_OK;
    }
    if (event->event_id == EV_TOGGLE_LOOP) {
        g_vp.loop_enabled = g_vp.loop_enabled ? 0u : 1u;
        return render_ui(ctx, ui);
    }
    if (event->event_id == EV_RESCAN) {
        scan_video_files();
        return render_ui(ctx, ui);
    }
    return CANOPUS_UI_ERR_ARGUMENT;
}

static int32_t ui_on_back(const struct canopus_context_v1 *ctx,
                          struct canopus_ui_context_v1 *ui, void *user_data)
{
    (void)ctx;
    (void)ui;
    (void)user_data;
    if (g_vp.overlay) {
        request_graceful_exit();
        return 0;
    }
    return 1;
}

static void ui_on_close(const struct canopus_context_v1 *ctx, void *user_data)
{
    (void)ctx;
    (void)user_data;
    close_video_overlay();
    g_vp.ui_open = 0;
    g_vp.ui_ctx = 0;
}

static const struct canopus_ui_entry_v1 s_ui_entry = {
    sizeof(struct canopus_ui_entry_v1),
    "视频播放器",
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
static int32_t vp_prepare(const struct canopus_context_v1 *ctx)
{
    vp_zero(&g_vp, (uint32_t)sizeof(g_vp));
    g_vp.ctx = ctx;
    g_vp.loop_enabled = 1u;
    g_vp.dl_sock = -1;
    g_vp.dl_fd = -1;
    vp_set_server_from_text(VP_DEFAULT_SERVER_IP, VP_DEFAULT_SERVER_PORT);
    (void)vp_append_str(g_vp.status_text, 0u, sizeof(g_vp.status_text), "待机就绪");
    return 0;
}

static int32_t vp_activate(const struct canopus_context_v1 *ctx)
{
    /* Supervisor validates prepare != NULL but only invokes activate() */
    (void)vp_prepare(ctx);
    if (ctx != 0 && ctx->ui != 0 && ctx->ui->set_entry != 0) {
        (void)ctx->ui->set_entry(ctx, &s_ui_entry);
    }
    return 0;
}

static int32_t vp_deactivate(const struct canopus_context_v1 *ctx)
{
    if (g_vp.dl_active) stop_http_download(0, 0);
    close_video_overlay();
    if (ctx != 0 && ctx->ui != 0 && ctx->ui->set_entry != 0) {
        (void)ctx->ui->set_entry(ctx, 0);
    }
    if (g_mpu_restore_timer) {
        CALL_FW(fn_lv_timer_del_t, FW_LV_TIMER_DEL)(g_mpu_restore_timer);
        g_mpu_restore_timer = 0;
    }
    vp_do_restore_mpu_now();
    vp_release_wakelock();
    g_vp.ui_open = 0;
    g_vp.ui_ctx = 0;
    return 0;
}

static int32_t vp_stop(const struct canopus_context_v1 *ctx)
{
    return vp_deactivate(ctx);
}

static int32_t vp_query(struct canopus_status_writer_v1 *writer)
{
    (void)writer;
    return 0;
}

static struct canopus_module_descriptor_v1 s_descriptor = {
    sizeof(struct canopus_module_descriptor_v1),
    CANOPUS_ABI_MAJOR,
    CANOPUS_ABI_MINOR,
    0u,
    VP_MODULE_ID,
    VP_MODULE_VERSION,
    "video-player-o65m",
    "",
    vp_prepare,
    vp_activate,
    vp_deactivate,
    vp_stop,
    vp_query,
    0,
    0,
};

static int vp_register_self(const struct canopus_context_v1 *ctx)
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
    (void)vp_register_self(ctx);
}

#ifdef CANOPUS_SUP_ET_REL_ENTRY
int module_initialize(void *modinfo);
int __attribute__((used)) module_initialize(void *modinfo)
{
    (void)modinfo;
    return vp_register_self(0);
}
#endif
