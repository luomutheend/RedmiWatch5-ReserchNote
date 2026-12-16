//! rust_demo - no_std Rust Canopus UI module template for REDMI Watch 5 eSIM (o65m 3.110.078).
//!
//! `canopus build` compiles this crate as a `staticlib` for `thumbv8m.main-none-eabi`
//! and links it with `sdk/rust/c_shim/canopus_ctor.c` + `module.ld` into an `ET_REL` ELF.
//!
//! Notes for o65m:
//! - Keep `ENTRY.label` <= 24 bytes (`CANOPUS_UI_ENTRY_LABEL_MAX`).
//! - Do NOT pass `f32`/`f64` across `extern "C"` firmware boundaries (Rust target is soft-float
//!   while o65m firmware is hard-float; integer/pointer Canopus Service ABI is safe).
#![no_std]

use canopus_abi::*;
use canopus_runtime::*;
use core::ffi::{c_char, c_void};
use core::mem::size_of;
use core::sync::atomic::{AtomicU32, Ordering};

const EV_INCREMENT: u32 = 1;
const EV_TOGGLE: u32 = 2;
const STATUS_MAGIC: u32 = 0x52555354; // "RUST"

static CLICKS: AtomicU32 = AtomicU32::new(0);
static ENABLED: AtomicU32 = AtomicU32::new(1);

fn context<'a>(ctx: *const ContextV1) -> Option<&'a CanopusContext> {
    unsafe { (ctx as *const CanopusContext).as_ref() }
}

fn text(s: &'static [u8]) -> (*const c_char, u32) {
    (s.as_ptr() as *const c_char, s.len() as u32 - 1)
}

fn format_u32(out: &mut [u8; 12], mut value: u32) -> u32 {
    let mut digits = [0u8; 10];
    let mut n = 0usize;
    loop {
        digits[n] = b'0' + (value % 10) as u8;
        n += 1;
        value /= 10;
        if value == 0 {
            break;
        }
    }
    for i in 0..n {
        out[i] = digits[n - 1 - i];
    }
    out[n] = 0;
    n as u32
}

fn props<T>(p: &T) -> *const c_void {
    p as *const T as *const c_void
}

unsafe fn render(ui_api: &CanopusUiObj, ui: *mut c_void) -> i32 {
    let mut tree: *mut c_void = core::ptr::null_mut();
    let rc = unsafe { (ui_api.tree_begin)(ui, &mut tree) };
    if rc != UI_OK {
        return rc;
    }

    let mut count_buf = [0u8; 12];
    let count_len = format_u32(&mut count_buf, CLICKS.load(Ordering::Relaxed));

    let (title, title_len) = text(b"Rust Demo\0");
    let page = UiNavigationPagePropsV1 {
        struct_size: size_of::<UiNavigationPagePropsV1>() as u32,
        title,
        title_len,
    };

    let (st_label, st_label_len) = text("计数\0".as_bytes());
    let status = UiStatusRowPropsV1 {
        struct_size: size_of::<UiStatusRowPropsV1>() as u32,
        label: st_label,
        label_len: st_label_len,
        value: count_buf.as_ptr() as *const c_char,
        value_len: count_len,
    };

    let (act_label, act_label_len) = text("点击加一\0".as_bytes());
    let (act_detail, act_detail_len) = text("o65m Rust 模板\0".as_bytes());
    let action = UiActionRowPropsV1 {
        struct_size: size_of::<UiActionRowPropsV1>() as u32,
        label: act_label,
        label_len: act_label_len,
        detail: act_detail,
        detail_len: act_detail_len,
        event_id: EV_INCREMENT,
        enabled: 1,
    };

    let (sw_label, sw_label_len) = text("功能开关\0".as_bytes());
    let (sw_detail, sw_detail_len) = text(b"\0");
    let toggle = UiSwitchRowPropsV1 {
        struct_size: size_of::<UiSwitchRowPropsV1>() as u32,
        label: sw_label,
        label_len: sw_label_len,
        detail: sw_detail,
        detail_len: sw_detail_len,
        event_id: EV_TOGGLE,
        checked: ENABLED.load(Ordering::Relaxed),
        enabled: 1,
    };

    unsafe {
        let mut rc = (ui_api.navigation_page)(tree, 1, props(&page));
        if rc == UI_OK {
            rc = (ui_api.status_row)(tree, 2, props(&status));
        }
        if rc == UI_OK {
            rc = (ui_api.action_row)(tree, 3, props(&action));
        }
        if rc == UI_OK {
            rc = (ui_api.switch_row)(tree, 4, props(&toggle));
        }
        if rc == UI_OK {
            rc = (ui_api.end)(tree);
        }
        if rc == UI_OK {
            return (ui_api.tree_commit)(tree);
        }
        (ui_api.tree_abort)(tree);
        rc
    }
}

unsafe extern "C" fn on_open(
    ctx: *const ContextV1,
    ui: *mut c_void,
    _user_data: *mut c_void,
) -> i32 {
    match context(ctx) {
        Some(c) if !c.ui.is_null() => unsafe { render(&*c.ui, ui) },
        _ => UI_ERR_STATE,
    }
}

unsafe extern "C" fn on_event(
    ctx: *const ContextV1,
    ui: *mut c_void,
    event: *const UiEventV1,
    _user_data: *mut c_void,
) -> i32 {
    let (Some(c), Some(ev)) = (context(ctx), unsafe { event.as_ref() }) else {
        return UI_ERR_ARGUMENT;
    };
    if ev.type_ != UI_EVENT_ACTIVATE && ev.type_ != UI_EVENT_VALUE_CHANGED {
        return UI_OK;
    }
    match ev.event_id {
        EV_INCREMENT => {
            CLICKS.fetch_add(1, Ordering::Relaxed);
        }
        EV_TOGGLE => {
            ENABLED.fetch_xor(1, Ordering::Relaxed);
        }
        _ => return UI_ERR_ARGUMENT,
    }
    unsafe { render(&*c.ui, ui) }
}

static ENTRY: UiEntryV1 = UiEntryV1 {
    struct_size: size_of::<UiEntryV1>() as u32,
    label: b"Rust Demo\0".as_ptr() as *const c_char, // <= 24 bytes
    on_open: Some(on_open),
    on_event: Some(on_event),
    on_back: None,
    on_close: None,
    user_data: core::ptr::null_mut(),
    page_count: 0,
    on_resume: None,
    on_pause: None,
};

#[no_mangle]
pub extern "C" fn canopus_mod_prepare(_ctx: *const ContextV1) -> i32 {
    0
}

extern "C" fn activate(ctx: *const ContextV1) -> i32 {
    let Some(c) = context(ctx) else {
        return -1;
    };
    if unsafe { services_has(ctx, SVC_LOG, 1) } && !c.log.is_null() {
        unsafe { ((*c.log).info)(ctx, b"rust_demo active\0".as_ptr() as *const c_char) };
    }
    if !c.ui.is_null() {
        return unsafe { ((*c.ui).set_entry)(ctx, &ENTRY) };
    }
    0
}

extern "C" fn deactivate(ctx: *const ContextV1) -> i32 {
    if let Some(c) = context(ctx) {
        if !c.ui.is_null() {
            unsafe { ((*c.ui).set_entry)(ctx, core::ptr::null()) };
        }
    }
    0
}

#[no_mangle]
pub extern "C" fn canopus_mod_stop(ctx: *const ContextV1) -> i32 {
    deactivate(ctx)
}

extern "C" fn query(w: *mut StatusWriterV1) -> i32 {
    let Some(w) = (unsafe { w.as_mut() }) else {
        return -1;
    };
    if !unsafe { status_put_u32(w, STATUS_MAGIC) } {
        return -1;
    }
    status_writer_publish(w);
    0
}

const fn pack<const N: usize>(s: &[u8]) -> [u8; N] {
    let mut out = [0u8; N];
    let mut i = 0;
    while i < s.len() && i < N {
        out[i] = s[i];
        i += 1;
    }
    out
}

#[no_mangle]
pub static canopus_module_descriptor: ModuleDescriptorV1 = ModuleDescriptorV1 {
    struct_size: size_of::<ModuleDescriptorV1>() as u32,
    abi_major: ABI_MAJOR,
    abi_minor: ABI_MINOR,
    flags: 0,
    module_id: pack(b"rust_demo"),
    module_version: pack(b"0.1.0"),
    build_id: pack(b"rust_demo-0.1.0"),
    target_id: pack(env!("CANOPUS_TARGET_ID").as_bytes()),
    prepare: Some(canopus_mod_prepare),
    activate: Some(activate),
    deactivate: Some(deactivate),
    stop: Some(canopus_mod_stop),
    query: Some(query),
    publish_native_app: None,
    publish_native_app_stage: None,
};

#[panic_handler]
fn panic(_info: &core::panic::PanicInfo) -> ! {
    loop {}
}
