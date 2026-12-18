# rec_export (o65m 3.110.078)

Export stock REDMI Watch 5 eSIM voice recordings (`/data/app/recorder/*.opus`, 16 kHz mono Opus, unencrypted) over CanopusConnect (BLE L2 channel `0x43`) to a phone-side AstroBox / OronBox plugin.

## Protocol (`module_id = "rec_export"`)

Strict 1-request = 1-response framing to fit Canopus Supervisor's 2-slot outgoing event queue (`CANOPUS_CONNECT_DATA_MAX = 480`).

- `PING` -> TEXT `PONG rec_export 1.0.0`
- `LIST [start]` -> TEXT `LIST <total> <start> <returned>\n<idx> <size> <name>\n...`
- `OPEN <filename>` -> TEXT `OK <size> <filename>` or `ERR <reason>`
- `GET <offset> <len>` -> BINARY 12-byte little-endian header + up to 464 bytes of payload:
  - `[0..1]`: `'R'`, `'E'`
  - `[2..3]`: `flags` (`u16` LE, bit 0 = EOF)
  - `[4..7]`: `offset` (`u32` LE)
  - `[8..9]`: `data_len` (`u16` LE)
  - `[10..11]`: `crc16` (`u16` LE, CRC-16/CCITT-FALSE, poly `0x1021`, init `0xFFFF`)
- `CLOSE` -> TEXT `OK CLOSED`
- `DEL <filename>` -> TEXT `OK DEL <filename>` or `ERR <reason>`

## Build

```bash
export CANOPUS_ROOT=/Users/vvvv/redmiwatch5esim/Canopus
"$CANOPUS_ROOT/target/release/canopus" build --manifest canopus/modules/rec-export-o65m/Canopus.toml
"$CANOPUS_ROOT/target/release/canopus" package --manifest canopus/modules/rec-export-o65m/Canopus.toml --output out_canopus/rec_export-1.0.0.canopus
```
