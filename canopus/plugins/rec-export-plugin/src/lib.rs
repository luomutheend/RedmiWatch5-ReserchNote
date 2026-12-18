mod protocol;

use std::sync::{Mutex, OnceLock};

use protocol::{
    cmd_close, cmd_del, cmd_get, cmd_list, cmd_open, cmd_ping, format_size, parse_chunk_frame,
    parse_text_response, RecordingEntry, TextResponse, MAX_CHUNK_LEN, MODULE_ID,
};

wit_bindgen::generate!({
    path: "wit",
    world: "psys-world-v4-canopusconnect",
    generate_all,
});

use crate::astrobox::psys_host_v4::canopusconnect::{self, Payload};
use crate::astrobox::psys_host_v4::device;
use crate::astrobox::psys_host_v4::dialog::{
    self, DialogButton, DialogInfo, DialogStyle, DialogType, FilterConfig,
};
use crate::astrobox::psys_host_v4::ui::{self, Element, ElementType, Event as UiEvent, FlexDirection};
use crate::exports::astrobox::psys_plugin_v4::canopusconnect as plugin_connect;
use crate::exports::astrobox::psys_plugin_v4::event as plugin_event;
use crate::exports::astrobox::psys_plugin_v4::lifecycle as plugin_lifecycle;

const MAX_RETRIES: u8 = 3;
const UI_PROGRESS_STEP_BYTES: u32 = 16 * 1024;

#[derive(Debug, Clone)]
struct TransferState {
    session_id: u64,
    file_name: String,
    total_size: u32,
    offset: u32,
    last_rendered_offset: u32,
    retries: u8,
}

#[derive(Debug, Default)]
struct PluginState {
    root_element_id: Option<String>,
    device_addr: Option<String>,
    device_name: Option<String>,
    listening: bool,
    module_version: Option<String>,
    status: String,
    recordings: Vec<RecordingEntry>,
    list_loading: bool,
    transfer: Option<TransferState>,
}

static STATE: OnceLock<Mutex<PluginState>> = OnceLock::new();

fn state() -> &'static Mutex<PluginState> {
    STATE.get_or_init(|| {
        Mutex::new(PluginState {
            status: "点击「刷新列表」连接手表 rec_export 模块".to_string(),
            ..Default::default()
        })
    })
}

async fn send_cmd(addr: &str, cmd: String) -> Result<(), String> {
    canopusconnect::send(addr.to_string(), MODULE_ID.to_string(), Payload::Text(cmd)).await
}

fn rerender_current() {
    let element_id = {
        let guard = state().lock().unwrap();
        guard.root_element_id.clone()
    };
    if let Some(id) = element_id {
        render_ui(&id);
    }
}

fn render_ui(element_id: &str) {
    let guard = state().lock().unwrap();

    let mut root = Element::new(ElementType::Div, None)
        .flex()
        .flex_direction(FlexDirection::Column)
        .padding(16)
        .width_full();

    // Header
    let title = Element::new(ElementType::P, Some("手表录音导出 (o65m CanopusConnect)"))
        .size(18)
        .margin_bottom(6);

    let dev_label = match (&guard.device_name, &guard.device_addr, &guard.module_version) {
        (Some(name), Some(addr), Some(ver)) => {
            format!("已连接: {name} ({addr}) · rec_export v{ver}")
        }
        (Some(name), Some(addr), None) => format!("设备: {name} ({addr})"),
        _ => "未检测到已连接手表，请先在 AstroBox / OronBox 连接设备".to_string(),
    };
    let dev_el = Element::new(ElementType::P, Some(&dev_label))
        .size(13)
        .text_color("#8892A0")
        .margin_bottom(10);

    // Action bar
    let mut bar = Element::new(ElementType::Div, None)
        .flex()
        .flex_direction(FlexDirection::Row)
        .margin_bottom(12);

    let mut refresh_btn = Element::new(
        ElementType::Button,
        Some(if guard.list_loading {
            "正在扫描..."
        } else {
            "刷新列表"
        }),
    )
    .padding(10)
    .radius(8)
    .bg("#2B5BE8")
    .text_color("#FFFFFF")
    .margin_right(8)
    .on(UiEvent::Click, "refresh");

    if guard.transfer.is_some() || guard.list_loading {
        refresh_btn = refresh_btn.disabled();
    }
    bar = bar.child(refresh_btn);

    if guard.transfer.is_some() {
        let cancel_btn = Element::new(ElementType::Button, Some("取消导出"))
            .padding(10)
            .radius(8)
            .bg("#C93B3B")
            .text_color("#FFFFFF")
            .on(UiEvent::Click, "cancel-export");
        bar = bar.child(cancel_btn);
    }

    // Status banner
    let status_text = if let Some(tx) = &guard.transfer {
        let pct = if tx.total_size > 0 {
            ((tx.offset as u64) * 100 / (tx.total_size as u64)).min(100)
        } else {
            0
        };
        format!(
            "正在导出 {} · {} / {} ({}%)",
            tx.file_name,
            format_size(tx.offset),
            format_size(tx.total_size),
            pct
        )
    } else {
        guard.status.clone()
    };

    let status_box = Element::new(ElementType::Div, None)
        .padding(10)
        .radius(8)
        .bg("#1E2430")
        .margin_bottom(12)
        .child(
            Element::new(ElementType::P, Some(&status_text))
                .size(13)
                .text_color("#D8E2F0"),
        );

    root = root
        .child(title)
        .child(dev_el)
        .child(bar)
        .child(status_box);

    // Recordings list
    if guard.recordings.is_empty() {
        let empty = Element::new(
            ElementType::P,
            Some("暂无录音文件（确认手表已启用 rec_export 模块并录有音频）"),
        )
        .size(13)
        .text_color("#8892A0");
        root = root.child(empty);
    } else {
        let busy = guard.transfer.is_some();
        for (i, rec) in guard.recordings.iter().enumerate() {
            let est_sec = (rec.size / 2000).max(1);
            let meta = format!("{} · 约 {} 秒 (16kHz Opus)", format_size(rec.size), est_sec);

            let info_col = Element::new(ElementType::Div, None)
                .flex()
                .flex_direction(FlexDirection::Column)
                .child(
                    Element::new(ElementType::P, Some(&rec.name))
                        .size(14)
                        .text_color("#F2F5FA"),
                )
                .child(
                    Element::new(ElementType::P, Some(&meta))
                        .size(12)
                        .text_color("#8892A0"),
                );

            let mut export_btn = Element::new(ElementType::Button, Some("导出"))
                .padding(8)
                .radius(6)
                .bg("#1F8A4C")
                .text_color("#FFFFFF")
                .margin_right(6)
                .on(UiEvent::Click, &format!("export:{i}"));

            let mut del_btn = Element::new(ElementType::Button, Some("删除"))
                .padding(8)
                .radius(6)
                .bg("#6B2737")
                .text_color("#FFFFFF")
                .on(UiEvent::Click, &format!("del:{i}"));

            if busy {
                export_btn = export_btn.disabled();
                del_btn = del_btn.disabled();
            }

            let btn_row = Element::new(ElementType::Div, None)
                .flex()
                .flex_direction(FlexDirection::Row)
                .margin_top(6)
                .child(export_btn)
                .child(del_btn);

            let card = Element::new(ElementType::Div, None)
                .flex()
                .flex_direction(FlexDirection::Column)
                .padding(10)
                .radius(8)
                .bg("#161B24")
                .margin_bottom(8)
                .child(info_col)
                .child(btn_row);

            root = root.child(card);
        }
    }

    ui::render(element_id, root);
}

async fn ensure_connected_and_refresh() {
    let devices = device::get_connected_device_list().await;
    let Some(dev) = devices.into_iter().next() else {
        {
            let mut g = state().lock().unwrap();
            g.device_addr = None;
            g.device_name = None;
            g.listening = false;
            g.list_loading = false;
            g.status = "未找到已连接的手表，请先连接 REDMI Watch 5 eSIM".to_string();
        }
        rerender_current();
        return;
    };

    let need_listen = {
        let mut g = state().lock().unwrap();
        let changed = g.device_addr.as_deref() != Some(dev.addr.as_str()) || !g.listening;
        g.device_addr = Some(dev.addr.clone());
        g.device_name = Some(dev.name.clone());
        g.recordings.clear();
        g.list_loading = true;
        g.status = "正在建立 CanopusConnect 通道并获取录音列表...".to_string();
        changed
    };
    rerender_current();

    if need_listen {
        if let Err(err) = canopusconnect::listen(dev.addr.clone(), MODULE_ID.to_string()).await {
            {
                let mut g = state().lock().unwrap();
                g.listening = false;
                g.list_loading = false;
                g.status = format!("订阅 rec_export 失败: {err}");
            }
            rerender_current();
            return;
        }
        state().lock().unwrap().listening = true;
    }

    if let Err(err) = send_cmd(&dev.addr, cmd_ping()).await {
        {
            let mut g = state().lock().unwrap();
            g.list_loading = false;
            g.status = format!("发送 PING 失败（请检查手表端 rec_export 模块是否已激活）: {err}");
        }
        rerender_current();
    }
}

async fn start_export(idx: usize) {
    let (addr, entry) = {
        let g = state().lock().unwrap();
        if g.transfer.is_some() {
            return;
        }
        let Some(addr) = g.device_addr.clone() else {
            return;
        };
        let Some(entry) = g.recordings.get(idx).cloned() else {
            return;
        };
        (addr, entry)
    };

    let session = match dialog::save_file_start(FilterConfig {
        multiple: false,
        extensions: vec!["opus".to_string()],
        default_directory: String::new(),
        default_file_name: entry.name.clone(),
    })
    .await
    {
        Ok(s) => s,
        Err(_) => {
            state().lock().unwrap().status = "已取消保存".to_string();
            rerender_current();
            return;
        }
    };

    {
        let mut g = state().lock().unwrap();
        g.transfer = Some(TransferState {
            session_id: session.session_id,
            file_name: entry.name.clone(),
            total_size: entry.size,
            offset: 0,
            last_rendered_offset: 0,
            retries: 0,
        });
        g.status = format!("正在打开 {} ...", entry.name);
    }
    rerender_current();

    if let Err(err) = send_cmd(&addr, cmd_open(&entry.name)).await {
        dialog::save_file_abort(session.session_id).await;
        {
            let mut g = state().lock().unwrap();
            g.transfer = None;
            g.status = format!("打开文件失败: {err}");
        }
        rerender_current();
    }
}

async fn cancel_export() {
    let (addr, tx) = {
        let mut g = state().lock().unwrap();
        let tx = g.transfer.take();
        g.status = "已取消导出".to_string();
        (g.device_addr.clone(), tx)
    };
    if let Some(tx) = tx {
        dialog::save_file_abort(tx.session_id).await;
    }
    if let Some(addr) = addr {
        let _ = send_cmd(&addr, cmd_close()).await;
    }
    rerender_current();
}

async fn confirm_and_delete(idx: usize) {
    let (addr, entry) = {
        let g = state().lock().unwrap();
        if g.transfer.is_some() {
            return;
        }
        let Some(addr) = g.device_addr.clone() else {
            return;
        };
        let Some(entry) = g.recordings.get(idx).cloned() else {
            return;
        };
        (addr, entry)
    };

    let res = dialog::show_dialog(
        DialogType::Alert,
        DialogStyle::Website,
        DialogInfo {
            title: "删除手表录音".to_string(),
            content: format!(
                "确定删除手表上的 {} ({}) 吗？此操作不可恢复。",
                entry.name,
                format_size(entry.size)
            ),
            buttons: vec![
                DialogButton {
                    id: "confirm".to_string(),
                    primary: true,
                    content: "确认删除".to_string(),
                },
                DialogButton {
                    id: "cancel".to_string(),
                    primary: false,
                    content: "取消".to_string(),
                },
            ],
        },
    )
    .await;

    if res.clicked_btn_id != "confirm" {
        return;
    }

    if let Err(err) = send_cmd(&addr, cmd_del(&entry.name)).await {
        state().lock().unwrap().status = format!("删除请求发送失败: {err}");
        rerender_current();
    }
}

async fn handle_text_message(device_addr: &str, text: &str) {
    match parse_text_response(text) {
        TextResponse::Pong { version, .. } => {
            {
                let mut g = state().lock().unwrap();
                g.module_version = Some(version);
                g.recordings.clear();
            }
            let _ = send_cmd(device_addr, cmd_list(0)).await;
        }
        TextResponse::List(page) => {
            let next_start = {
                let mut g = state().lock().unwrap();
                g.recordings.extend(page.entries);
                let loaded = g.recordings.len() as u32;
                if page.returned > 0 && loaded < page.total {
                    Some(loaded)
                } else {
                    g.list_loading = false;
                    g.status = format!("已发现 {} 条录音", g.recordings.len());
                    None
                }
            };
            rerender_current();
            if let Some(start) = next_start {
                let _ = send_cmd(device_addr, cmd_list(start)).await;
            }
        }
        TextResponse::OkOpen { size, name } => {
            let should_get = {
                let mut g = state().lock().unwrap();
                if let Some(tx) = g.transfer.as_mut() {
                    tx.total_size = size;
                    tx.file_name = name;
                    tx.offset = 0;
                    tx.retries = 0;
                    true
                } else {
                    false
                }
            };
            rerender_current();
            if should_get {
                let _ = send_cmd(device_addr, cmd_get(0, MAX_CHUNK_LEN)).await;
            }
        }
        TextResponse::OkDeleted { name } => {
            {
                let mut g = state().lock().unwrap();
                g.recordings.retain(|r| r.name != name);
                g.status = format!("已删除手表录音: {name}");
            }
            rerender_current();
        }
        TextResponse::OkClosed => {}
        TextResponse::Err(reason) => {
            let aborted = {
                let mut g = state().lock().unwrap();
                g.list_loading = false;
                g.status = format!("手表返回错误: {reason}");
                g.transfer.take()
            };
            if let Some(tx) = aborted {
                dialog::save_file_abort(tx.session_id).await;
            }
            rerender_current();
        }
        TextResponse::Unknown(raw) => {
            state().lock().unwrap().status = format!("收到未知消息: {raw}");
            rerender_current();
        }
    }
}

async fn handle_binary_message(device_addr: &str, bytes: &[u8]) {
    let active = { state().lock().unwrap().transfer.clone() };
    let Some(mut tx) = active else {
        return;
    };

    let parsed = match parse_chunk_frame(bytes) {
        Ok(frame) if frame.offset == tx.offset => frame,
        Ok(frame) => {
            if tx.retries < MAX_RETRIES {
                tx.retries += 1;
                state().lock().unwrap().transfer = Some(tx.clone());
                let _ = send_cmd(device_addr, cmd_get(tx.offset, MAX_CHUNK_LEN)).await;
            } else {
                dialog::save_file_abort(tx.session_id).await;
                {
                    let mut g = state().lock().unwrap();
                    g.transfer = None;
                    g.status = format!(
                        "偏移量不匹配（期望 {} 收到 {}），导出中止",
                        tx.offset, frame.offset
                    );
                }
                let _ = send_cmd(device_addr, cmd_close()).await;
                rerender_current();
            }
            return;
        }
        Err(err) => {
            if tx.retries < MAX_RETRIES {
                tx.retries += 1;
                state().lock().unwrap().transfer = Some(tx.clone());
                let _ = send_cmd(device_addr, cmd_get(tx.offset, MAX_CHUNK_LEN)).await;
            } else {
                dialog::save_file_abort(tx.session_id).await;
                {
                    let mut g = state().lock().unwrap();
                    g.transfer = None;
                    g.status = format!("校验失败超过重试上限: {err}");
                }
                let _ = send_cmd(device_addr, cmd_close()).await;
                rerender_current();
            }
            return;
        }
    };

    if !parsed.data.is_empty() {
        if let Err(err) = dialog::save_file_write_chunk(tx.session_id, parsed.data.to_vec()).await {
            dialog::save_file_abort(tx.session_id).await;
            {
                let mut g = state().lock().unwrap();
                g.transfer = None;
                g.status = format!("写入本地文件失败: {err:?}");
            }
            let _ = send_cmd(device_addr, cmd_close()).await;
            rerender_current();
            return;
        }
    }

    tx.offset += parsed.data.len() as u32;
    tx.retries = 0;

    if parsed.eof || tx.offset >= tx.total_size {
        let finish_res = dialog::save_file_finish(tx.session_id).await;
        let _ = send_cmd(device_addr, cmd_close()).await;
        {
            let mut g = state().lock().unwrap();
            g.transfer = None;
            g.status = match finish_res {
                Ok(()) => format!("导出完成: {} ({})", tx.file_name, format_size(tx.offset)),
                Err(e) => format!("保存收尾失败: {e:?}"),
            };
        }
        rerender_current();
        return;
    }

    let should_redraw = tx.offset.saturating_sub(tx.last_rendered_offset) >= UI_PROGRESS_STEP_BYTES;
    if should_redraw {
        tx.last_rendered_offset = tx.offset;
    }
    state().lock().unwrap().transfer = Some(tx.clone());
    if should_redraw {
        rerender_current();
    }

    let _ = send_cmd(device_addr, cmd_get(tx.offset, MAX_CHUNK_LEN)).await;
}

struct RecExportPlugin;

impl plugin_lifecycle::Guest for RecExportPlugin {
    async fn on_load() {
        ensure_connected_and_refresh().await;
    }
}

impl plugin_event::Guest for RecExportPlugin {
    async fn on_event(_event_type: plugin_event::EventType, _event_payload: String) -> String {
        String::new()
    }

    async fn on_ui_event(
        event_id: String,
        _ui_event: UiEvent,
        _event_payload: String,
    ) -> String {
        if event_id == "refresh" {
            ensure_connected_and_refresh().await;
        } else if event_id == "cancel-export" {
            cancel_export().await;
        } else if let Some(idx_str) = event_id.strip_prefix("export:") {
            if let Ok(idx) = idx_str.parse::<usize>() {
                start_export(idx).await;
            }
        } else if let Some(idx_str) = event_id.strip_prefix("del:") {
            if let Ok(idx) = idx_str.parse::<usize>() {
                confirm_and_delete(idx).await;
            }
        }
        String::new()
    }

    async fn on_ui_render(element_id: String) {
        {
            let mut g = state().lock().unwrap();
            g.root_element_id = Some(element_id.clone());
        }
        render_ui(&element_id);
    }

    async fn on_card_render(_card_id: String) {}
}

impl plugin_connect::Guest for RecExportPlugin {
    async fn on_message(device_addr: String, module: String, payload: Payload) {
        if module != MODULE_ID {
            return;
        }
        match payload {
            Payload::Text(text) => handle_text_message(&device_addr, &text).await,
            Payload::Binary(bytes) => handle_binary_message(&device_addr, &bytes).await,
        }
    }
}

export!(RecExportPlugin);
