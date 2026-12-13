# Health, sensor and Notify investigation — 2026-12-09

Target: REDMI Watch 5 eSIM / o65m, firmware 3.110.078. This follow-up
traces the supplied AP image itself, rather than assuming the public OpenVela
implementation is identical. No watch commands or firmware writes were made.

## Result

The reviewed Quick App health/sensor interfaces do not expose raw PPG or
beat intervals. Native PPG infrastructure exists, but an accessible acquisition
path from a retail app or phone remains unverified. Thus there is still no
working on-watch HRV integration to install.

Follow-up: [normal-mode capture investigation](CAPTURE-NORMAL-MODE.md)
traces the boot gate, listener dependency and exact PPG worker mapping. It also
resolves the old callback byte 10 as an internal MIWEAR_PB transport tag.

## Exact-firmware health interface

The native Health method table at `0x618742B0` exports `get`, `get_hr`,
`get_today_calories`, `subscribe`, `unsubscribe`, `init`, and `uninit`.

* `subscribe` (`0x60D58308`) passes the `algo_heartrate` metadata at
  `0x61224560` into the topic subscription. Its method arguments are validated
  separately; this is not an arbitrary uORB-name subscription interface.
* `get_hr` (`0x60D584E0`) uses the same topic.
* Their topic callback (`0x60D58568`) reads the 32-bit field at record offset
  8 and creates a JavaScript integer. The downstream callback logs it as
  `bmp` (firmware spelling). It does not forward the record timestamp or
  optical channels through this callback.
* The `get` path (`0x60D588C0`) reads the same topic for heart-rate type 0
  and puts that field in `data.value`. Its reviewed serialization does not
  provide RR intervals or a PPG waveform.

This is an older `jse_health.cpp` implementation, not the public JIDL
`health_impl.cpp` previously reviewed. In particular, the newer upstream
`timeStamp` output should not be assumed for this firmware.

## Exact-firmware sensor interface

Method table `0x6187A2D8`; topic/callback table `0x6187A418`:

| Method index | Native subscribe method | Compiled topic |
| --- | --- | --- |
| 0 | subscribeAccelerometer | sensor_accel |
| 1 | subscribeCompass | null |
| 2 | subscribeProximity | sensor_prox |
| 3 | subscribeLight | null |
| 4 | subscribeStepCounter | null |
| 5 | subscribeBaromteter (firmware spelling) | sensor_baro |
| 6 | subscribeGPS | miwear_gnss |
| 7 | subscribeAmbientTemperature | sensor_temp |
| 8 | subscribeHumidity | sensor_humi |

The shared native subscriber (`0x60D69E68`) checks its method index against 8
at `0x60D69E98`, branching to an error for unsigned higher values. There is no
PPG entry in this table. Null entries are not proof that the physical watch
lacks those sensors; conversely, a compiled topic is not proof of a live device.
Passing guessed sensor numbers is not an established way to select PPG.

## Native PPG and the misleading hbeat name

`sensor_ppgq` has a 40-byte record and four optical channels. The capture
service includes a CSV format with event time, `ppg0` through `ppg3`, LED
current, and four gains. The earlier [capture investigation](CURRENT-FIRMWARE-SENSOR-ACCESS.md)
documents its startup gate and Bluetooth callback.

`sensor_hbeat` has a 16-byte record. Its printer at `0x608D2E78` loads a
timestamp and one float at offset 8, using a `heart beat: %.4f` format.
The matching [upstream NuttX structure](https://github.com/apache/nuttx/blob/nuttx-12.0.0/include/nuttx/sensors/sensor.h#L460)
defines `beat` in times/minute, not interval milliseconds. This supports a
rate interpretation; a live publisher and exact semantics on this watch
remain unverified. It must not be treated as a discovered RR stream.

## Notify and the separate factory protocol

[Notify's own documentation](https://www.mibandnotify.com/features/device-customization.php)
describes its sensor test as motion-axis graphs with CSV export on compatible
devices. Its [Tasker documentation](https://www.mibandnotify.com/help/tasker_send_intent.php)
also distinguishes sensor-test events from heart-rate integer events.
This is general documentation, not confirmation of what the user's particular
screen is displaying. The exact screen labels/sample values are still pending.

Two public Xiaomi protocol definitions provide useful comparison evidence:

* `Fitness.WEAR_SENSOR_DATA` (53) carries `WearSensorData`: repeated
  accelerometer and gyroscope samples, each with timestamp/x/y/z. That message
  has no PPG or RR fields. It is a candidate explanation for Notify's display,
  not a verified identification of Notify's traffic.
* The separate `Factory` protocol defines `SENSOR_CAPTURE_REQUEST` (10),
  with start/stop/sync/configure states and online/offline/realtime modes.
  It requires `setting_info` bytes; sensor items contain a numeric type and
  frequency. The schema does not define those setting bytes or sensor IDs.
  It also separately defines a PPG self-check, which is not by itself a raw
  waveform export interface.

These schemas are saved as `upstream/astro-wear_factory.proto` and
`upstream/astro-wear_fitness.proto`, from
[AstroBox's protocol repository](https://github.com/AstralSightStudios/AstroBox-NG-Module-Pb/tree/03a92010056dd41af114f6f46fd612104b27bd7b/protos/xiaomi),
commit `03a92010056dd41af114f6f46fd612104b27bd7b`.
Neither the names nor the matching number 10 in a firmware callback prove a
complete, working command format for o65m. No guessed packets or mode changes
were sent. The startup gate still requires resolving normal-mode reachability.

## Next evidence needed

Obtain the Notify test's labels and a short CSV export, if available. X/Y/Z
data that changes with wrist movement identifies a motion stream. A lone BPM
value is processed heart rate. Optical channel counts with sample timestamps,
or explicit per-beat intervals with documented units, would justify deeper
capture analysis. Packet arrival timing and `60000 / BPM` do not recover the
underlying beat-to-beat variation.

If Notify only exposes motion, the remaining promising route is to establish
the native capture service's configuration format, sensor mapping, transport
and retail-mode accessibility. Phone extraction would validate acquisition;
computing HRV locally still requires a watch-side interface to the samples.

## Reproduction

`python3 scripts/audit_health_sensor_interfaces.py` verifies the AP SHA-256,
extracts the reviewed tables and writes `health-sensor-interface-audit.json`.
It is a static evidence extractor, not a device test. Disassembly reproduction
commands are listed in [disassembly/README.md](disassembly/README.md).
