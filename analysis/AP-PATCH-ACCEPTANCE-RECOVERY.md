# AP patch acceptance and recovery: o65m 3.110.078

Investigated 2026-12-09 without an emulator, watch connection, installation,
reset or boot-mode change. Stock images remain unchanged. Cryptographic checks
used standard-library Python hashing and integer arithmetic; disassembly used
LLVM without executing any firmware.

## Finding

**The current 80-byte AP candidate is not ready for installation.** The stock
AP has a valid signed AVB payload hash. Our candidate changes bytes covered by
that hash, so it fails payload verification. Recalculating the content hash
and metadata checksum does not solve this: it invalidates the RSA signature.

The secondary bootloader contains a real verification failure loop, not merely
an error message. Whether this watch takes that path depends on its live
security/lifecycle state and verification configuration, which the supplied
OTA does not establish. A modified package being transferred or written by
Notify would not establish that its AP can subsequently boot.

Recovery mechanisms exist in the firmware, but **no reliable user-accessible
recovery procedure for this particular watch has been verified**. There is a
conditional abnormal-reset fallback to factory boot, a staged OTA retry path,
and bootloader fastboot/YMODEM support. Each has important dependencies below.

## AP acceptance checks

The AP footer is `AVBf` version 1.0. Its signed metadata uses
`SHA256_RSA2048`, with a hash descriptor for `/dev/ap`.

| Field | Stock AP value |
| --- | --- |
| AP SHA-256 | `5854008a0df5e2d2a04e0dc1187403bcbf56c7b0254d6c5d589cbb311457f400` |
| Complete image length | 21,979,136 bytes |
| Payload covered by hash | First `0x14F2540` bytes |
| VBMeta offset / length | `0x14F4000` / `0x540` |
| Metadata flags | 0; no verification-disable flag |
| Rollback index | 0; does not establish the device's stored rollback state |
| Candidate offset / length | `0x34256C` / 80 bytes, inside covered payload |
| Public-key SHA-256 | `f1b00f9e0c4d74798f64b401becb120ad1acf06ecc4e040ef3715fac34a79bac` |

The public key embedded in AP metadata exactly matches the bootloader's
`ssl/curl/key.avb`. The factory AP and OTA executable also validate with that
key. Verification results are saved in
[ap-acceptance-recovery-audit.json](ap-acceptance-recovery-audit.json).

| Offline fixture | Payload hash | Metadata hash | RSA signature |
| --- | --- | --- | --- |
| Original AP | Pass | Pass | Pass |
| AP with startup candidate, original metadata | **Fail** | Pass | Pass |
| Candidate with both unkeyed hashes recalculated | Pass | Pass | **Fail** |

The last two fixtures were created only in memory and never written as images.
A public verification key cannot produce a new trusted signature. No matching
signing capability or documented user unlock procedure has been established.
ZIP CRC repair, keeping the filename/version, and preserving the image length
do not address this signed-payload requirement.

The interpretation follows AOSP's [VBMeta layout](https://android.googlesource.com/platform/external/avb/+/refs/heads/main/libavb/avb_vbmeta_image.h),
[hash descriptor](https://android.googlesource.com/platform/external/avb/+/refs/heads/main/libavb/avb_hash_descriptor.h),
and [RSA format](https://android.googlesource.com/platform/external/avb/+/master/libavb/avb_crypto.h).
These sources define the format; enforcement conclusions below come from the
actual supplied Xring bootloader, not generic Android behavior.

## Bootloader enforcement is conditional, but failure can stop boot

The stock SBL SHA-256 is
`7900684471665921852aee8174f0e9f00651589c0c5d9fe2f5b4d17746c2224d`.
`vela_sbl_bak.bin` is identical. Its container has a 0x1000-byte header;
reviewed pointers establish `virtual address = file offset + 0x60001000`.

The extracted [start_boot.sh](boot-evidence/vela_sbl/sh/start_boot.sh) loads
the selected TEE/AP pair and invokes `xr_avb_verify` on each. Although the
shell script prints failure and appears to continue, the called verifier can
halt internally:

1. Builtin `xr_avb_verify` resolves to `0x60065D98`, which calls `0x60065CA4`.
2. That verifier calls policy function `0x60065BDC`. If policy returns zero,
   it returns without performing the AVB check.
3. Enabled verification calls the AVB slot verifier at `0x60016E68`, then an
   additional check at `0x60065B4C` on the success path.
4. On nonzero failure, it logs signing/version diagnostics and reaches the
   unconditional self-loop at **`0x60065D48`**.

The policy reads a hardware security status bit, efuse/lifecycle information,
and `verify_enable_flag` through a persistent configuration reader. Diagnostics
include `verify_enable_flag is %s!` and `Life Cycle is %s! Secure Boot is %s!`.
There is no live dump here of the register/efuse state or `/ppt` configuration.
Consequently this analysis proves the rejection path exists, **not** that
verification is enabled or disabled on this individual device. Disabling it
is not part of this investigation.

Reviewed evidence: [verifier](disassembly/sbl-avb-verify.txt),
[policy](disassembly/sbl-verification-policy.txt),
[hardware-status helpers](disassembly/sbl-security-status.txt).

## Update transfer and installation are separate stages

The supplied full package is a ZIP with 33 members. It includes the normal AP,
factory AP, TEE variants, SBL and its backup, radio/sensor images and resources.
The unchanged [ota.sh](../fwbins/unpacked/ota.sh) directly writes `/dev/ap`,
then `/dev/ap_f`, and later both SBL copies. It is not an AP-only transaction.
Messages about returning to the old system do not undo bytes already written.

The SBL [ota_recovery.sh](boot-evidence/vela_sbl/sh/ota_recovery.sh) finds an
already-staged `/data/ota/ota.zip`, mounts it, loads `vela_ota.bin`, verifies
that executable, then boots it. The OTA executable's extracted
[rcS](boot-evidence/vela_ota/init.d/rcS) invokes `zip_verify` before running
the package's `ota.sh`. Its visible nonzero branch only prints an error;
the verifier's internal behavior has not been fully traced. Also, the visible
`zip_verify` argument is `data/ota.zip`, whereas the staged archive path is
`/data/ota/ota.zip`. Do not silently normalize that discrepancy or infer that
package authentication is absent.

The community resource-editing method reports successful installation of
3.110.029 with changed bundled apps/fonts. It does not establish acceptance
of a modified signed AP on 3.110.078. Its old AI-generated AP modification
discussion is now struck through, and the author says that investigation was
unsuccessful. [Community report](https://www.luming.cool/posts/2026/02/redmi-watch-5-esim-quickapp-limit-crack-continue/)

## Recovery paths and what they actually establish

| Path | Evidence | What prevents treating it as guaranteed recovery |
| --- | --- | --- |
| Reinstall stock through Notify | Existing normal OTA workflow and stock archive available | Requires a functioning connection/update receiver; unverified after AP boot failure. |
| Staged OTA retry in SBL | `ota_recovery.sh` runs before normal AP boot when `/data/ota/ota.zip` exists | Needs readable `/data`, a valid staged archive, and working SBL/OTA executable. It retries that archive, which could contain the same bad AP. |
| Abnormal-reset factory fallback | `xr_bl` conditionally increments a counter; after it exceeds 5, changes boot state and writes `resetcause_flag=0` | Only qualifying reset/state combinations count; persistent writes must succeed. Runtime entry and ability to restore the AP from factory software are untested. |
| Bootloader fastboot/YMODEM | `fast_boot.sh` starts `fastbootd` and `rb` on bootloader-reset cause, or briefly if `/data/fastboot` exists | No verified way to enter it from a nonbooting watch, data-capable connection, host transport, or restore procedure. No demonstrated Bluetooth fastboot. |
| Factory reset | SBL reset path reformats `/dev/user_data` and cleans RPMB state | Does not restore `/dev/ap`; deletes data and may remove the staged OTA needed by the retry path. |
| Low-level download/erasure path | `fbl_erasure` handles a button condition or a persistent flag | It invokes a boot-storage erasure operation. It is not a harmless recovery menu and must not be tried as a speculative button recipe. |

### Conditional fallback: a useful lead, not ordinary A/B rollback

`xr_bl` at `0x6001CE6C` runs before `start_boot.sh`. It reads a hardware boot
register and a persistent 16-byte state record. In the reviewed branch,
register value 1 and state byte 1 cause its abnormal-reset byte to increment.
When that byte exceeds 5, it sets state bytes to 2 and 3, clears the counter,
and attempts to write `resetcause_flag=0` via `0x600680E4`. The latter accesses
`/ppt/boot_flag.txt`. Other branches can clear the counter.

`start_boot.sh` interprets a zero result for `resetcause_flag` as factory boot
and selects `tee_f` plus `ap_f`. The factory AP's
[rcS](boot-evidence/vela_ap_f/init.d/rcS) starts `adbd`, `factory`, and Bluetooth
connection services. These are concrete static recovery leads. They are not
evidence that six manual restarts will recover the device, or that the factory
environment provides an accessible stock-AP installer. The original factory
AP also has its own valid AVB signature.

Thus `ap_f` is not simply the previous normal system slot. No transactional
normal-AP A/B rollback was established. The hardware reset cause, initial
state record, successful flag write, and factory transport still need proof.
See [reset counter](disassembly/sbl-bootloader-entry.txt),
[state I/O](disassembly/sbl-boot-state-io.txt), and
[flag writer](disassembly/sbl-boot-flag-write.txt).

### The erasure path deserves particular care

The `buttons_check` handler requires mask `0x6` from `/dev/buttons` across
multiple samples. Diagnostics refer to FUNCTION and PMICGPIO buttons; the
mapping to retail controls is not established. On success, `fbl_erasure`
calls `0x6006830C`, which opens `/dev/mmcsd0` and issues ioctl `0x1B` with an
erasure-related argument structure, then reboots. The diagnostic explicitly
names boot-part erasure. The exact erased layout and ROM download recovery
requirements remain unresolved.

The OTA archive has no separate FBL or PPT member. It must not be assumed to
contain everything a low-level full-device restore would require. No erasure,
force-download flag, security-configuration change, button experiment or
fastboot command was performed. [Disassembly](disassembly/sbl-download-entry.txt)

## Next evidence needed before an AP installation is defensible

The most useful next step is a **read-only boot/security diagnostic** from the
watch: the verifier's enabled/disabled and lifecycle log lines, plus boot-state
information if available. A confirmed debug/log export route is still missing;
the supplied OTA cannot substitute for these device-specific values.

Separately, establish a recovery transport while the stock system still works:
an observed, non-destructive bootloader connection and documented method to
restore the exact stock AP. An entry path that erases boot storage does not
meet that requirement. If no such user-accessible route can be established,
manufacturer/service recovery remains the practical option to investigate,
not something this analysis guarantees is available.

Until those two questions are resolved, keep the candidate offline. A native
runtime bridge reached without persistent AP modification remains preferable
for further sensor research; no such bridge has yet been demonstrated here.

## Reproduction

```sh
python3 scripts/audit_ap_acceptance_recovery.py
python3 scripts/disassemble_o65m_sbl.py 0x60065ca4 0xf4
```

The audit validates stock signatures/hashes, checks the candidate and repaired
hash counterexample entirely in memory, verifies key SBL instructions, extracts
stock scripts with offsets and hashes, and confirms the input images remain
unchanged. It does not import Unicorn or execute extracted shell scripts.
