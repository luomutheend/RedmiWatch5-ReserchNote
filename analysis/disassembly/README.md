# Reproducing the additional 2026-12-09 slices

Run from the project root, for example:

```sh
python3 scripts/disassemble_o65m.py 0x6090256c 0x50
```

| Output | Address | Length |
| --- | --- | --- |
| capture-start-gate.txt | 0x6090256c | 0x50 |
| capture-main.txt | 0x6091ea1c | 0xb0 |
| capture-bt-receive.txt | 0x60919620 | 0xb8 |
| quickapp-module-loader.txt | 0x60da3b40 | 0x340 |
| quickapp-file-load.txt | 0x60d5e7b0 | 0x310 |
| quickapp-health-native.txt | 0x60d58178 | 0x970 |
| quickapp-sensor-subscribe.txt | 0x60d69e68 | 0x434 |
| hbeat-printer.txt | 0x608d2e78 | 0x44 |
| capture-boot-caller.txt | 0x60b4d010 | 0x80 |
| capture-listener-registration.txt | 0x60919620 | 0x98 |
| capture-command-dispatch.txt | 0x6091e210 | 0x120 |
| capture-protobuf-decode.txt | 0x6091e3c4 | 0xc0 |
| capture-sensor-mapping.txt | 0x6091f034 | 0x68 |
| capture-ppgq-worker.txt | 0x6091d7bc | 0xc4 |
| capture-settings-dispatch.txt | 0x6091e584 | 0x188 |
| capture-start-request.txt | 0x6091e730 | 0xb4 |
| capture-recording-start.txt | 0x6091c368 | 0x290 |
| factory-mode-change.txt | 0x60b4fe04 | 0x124 |
| quickapp-jump-native.txt | 0x60d58b54 | 0xec |
| quickapp-native-launch.txt | 0x60a4a218 | 0x78 |
| quickapp-native-launch-callback.txt | 0x60a49d68 | 0x30 |
| quickapp-native-navigate.txt | 0x60ea6540 | 0xb0 |
| quickapp-native-lookup.txt | 0x60f031d4 | 0xac |
| capture-command-runner.txt | 0x608d0b0c | 0xb0 |
| capture-next-boot-function.txt | 0x60b52828 | 0x18 |

The tool pins the AP SHA-256. Literal pools and jump tables are data even when
objdump renders them as instructions. These slices are static evidence only.

`quickapp-loadLibrary.txt` is JavaScript bytecode, not Thumb code. Regenerate
that file with `python3 scripts/audit_quickapp_bridge.py`.

## SBL acceptance and recovery investigation

These slices use `python3 scripts/disassemble_o65m_sbl.py ADDRESS LENGTH`,
which pins the supplied SBL hash and uses file offset + `0x60001000`.
This is static LLVM disassembly, with no emulator or firmware execution.

| Output | Address | Length |
| --- | --- | --- |
| sbl-avb-command.txt | 0x60065d98 | 0x160 |
| sbl-avb-verify.txt | 0x60065ca4 | 0xf4 |
| sbl-verification-policy.txt | 0x60065bdc | 0xc8 |
| sbl-security-status.txt | 0x60061f14 | 0xe0 |
| sbl-bootloader-entry.txt | 0x6001ce6c | 0xc0 |
| sbl-boot-state-io.txt | 0x6001d22c | 0x8c |
| sbl-boot-flag-write.txt | 0x600680e4 | 0x14c |
| sbl-fbl-erasure.txt | 0x60064900 | 0x170 |
| sbl-download-entry.txt | 0x60068234 | 0x210 |
