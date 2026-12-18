//! Wire protocol codec for the watch-side `rec_export` Canopus module.
//!
//! Strict 1-request = 1-response framing over CanopusConnect (max 480 B/frame):
//!   Phone -> Watch (TEXT):
//!     PING
//!     LIST [start]
//!     OPEN <filename>
//!     GET <offset> <len>
//!     CLOSE
//!     DEL <filename>
//!
//!   Watch -> Phone:
//!     TEXT   "PONG rec_export <ver>"
//!     TEXT   "LIST <total> <start> <returned>\n<idx> <size> <name>\n..."
//!     TEXT   "OK <size> <filename>" | "OK CLOSED" | "OK DEL <filename>" | "ERR <reason>"
//!     BINARY 12B LE header + payload (<= 464B):
//!            [0..1]='R','E'  [2..3]=flags(bit0=EOF)  [4..7]=offset
//!            [8..9]=data_len [10..11]=crc16_ccitt_false

pub const MODULE_ID: &str = "rec_export";
pub const MAX_CHUNK_LEN: u32 = 464;
pub const CHUNK_HDR_SIZE: usize = 12;
pub const FLAG_EOF: u16 = 0x0001;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RecordingEntry {
    pub index: u32,
    pub size: u32,
    pub name: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ListPage {
    pub total: u32,
    pub start: u32,
    pub returned: u32,
    pub entries: Vec<RecordingEntry>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ChunkFrame<'a> {
    pub eof: bool,
    pub offset: u32,
    pub data: &'a [u8],
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TextResponse {
    Pong { module: String, version: String },
    List(ListPage),
    OkOpen { size: u32, name: String },
    OkClosed,
    OkDeleted { name: String },
    Err(String),
    Unknown(String),
}

pub fn crc16_ccitt_false(data: &[u8]) -> u16 {
    let mut crc: u16 = 0xFFFF;
    for &byte in data {
        crc ^= (byte as u16) << 8;
        for _ in 0..8 {
            if (crc & 0x8000) != 0 {
                crc = (crc << 1) ^ 0x1021;
            } else {
                crc <<= 1;
            }
        }
    }
    crc
}

pub fn cmd_ping() -> String {
    "PING".to_string()
}

pub fn cmd_list(start: u32) -> String {
    format!("LIST {start}")
}

pub fn cmd_open(name: &str) -> String {
    format!("OPEN {name}")
}

pub fn cmd_get(offset: u32, len: u32) -> String {
    let clamped = len.clamp(1, MAX_CHUNK_LEN);
    format!("GET {offset} {clamped}")
}

pub fn cmd_close() -> String {
    "CLOSE".to_string()
}

pub fn cmd_del(name: &str) -> String {
    format!("DEL {name}")
}

pub fn parse_text_response(text: &str) -> TextResponse {
    let trimmed = text.trim();
    if let Some(rest) = trimmed.strip_prefix("PONG ") {
        let mut parts = rest.split_whitespace();
        let module = parts.next().unwrap_or("").to_string();
        let version = parts.next().unwrap_or("").to_string();
        return TextResponse::Pong { module, version };
    }
    if let Some(rest) = trimmed.strip_prefix("ERR ") {
        return TextResponse::Err(rest.trim().to_string());
    }
    if trimmed == "OK CLOSED" {
        return TextResponse::OkClosed;
    }
    if let Some(name) = trimmed.strip_prefix("OK DEL ") {
        return TextResponse::OkDeleted {
            name: name.trim().to_string(),
        };
    }
    if let Some(rest) = trimmed.strip_prefix("OK ") {
        let mut parts = rest.splitn(2, ' ');
        if let (Some(sz_str), Some(name)) = (parts.next(), parts.next()) {
            if let Ok(size) = sz_str.parse::<u32>() {
                return TextResponse::OkOpen {
                    size,
                    name: name.trim().to_string(),
                };
            }
        }
    }
    if trimmed.starts_with("LIST ") {
        let mut lines = trimmed.lines();
        if let Some(header) = lines.next() {
            let h: Vec<&str> = header.split_whitespace().collect();
            if h.len() >= 4 {
                if let (Ok(total), Ok(start), Ok(returned)) = (
                    h[1].parse::<u32>(),
                    h[2].parse::<u32>(),
                    h[3].parse::<u32>(),
                ) {
                    let mut entries = Vec::new();
                    for line in lines {
                        let cols: Vec<&str> = line.splitn(3, ' ').collect();
                        if cols.len() == 3 {
                            if let (Ok(index), Ok(size)) =
                                (cols[0].parse::<u32>(), cols[1].parse::<u32>())
                            {
                                entries.push(RecordingEntry {
                                    index,
                                    size,
                                    name: cols[2].trim().to_string(),
                                });
                            }
                        }
                    }
                    return TextResponse::List(ListPage {
                        total,
                        start,
                        returned,
                        entries,
                    });
                }
            }
        }
    }
    TextResponse::Unknown(trimmed.to_string())
}

pub fn parse_chunk_frame(raw: &[u8]) -> Result<ChunkFrame<'_>, String> {
    if raw.len() < CHUNK_HDR_SIZE {
        return Err(format!("chunk too short: {} bytes", raw.len()));
    }
    if raw[0] != b'R' || raw[1] != b'E' {
        return Err(format!("bad magic: {:02x} {:02x}", raw[0], raw[1]));
    }
    let flags = u16::from_le_bytes([raw[2], raw[3]]);
    let offset = u32::from_le_bytes([raw[4], raw[5], raw[6], raw[7]]);
    let data_len = u16::from_le_bytes([raw[8], raw[9]]) as usize;
    let rx_crc = u16::from_le_bytes([raw[10], raw[11]]);

    if raw.len() != CHUNK_HDR_SIZE + data_len {
        return Err(format!(
            "length mismatch: header says {}, frame has {}",
            data_len,
            raw.len() - CHUNK_HDR_SIZE
        ));
    }
    let data = &raw[CHUNK_HDR_SIZE..];
    let calc_crc = crc16_ccitt_false(data);
    if calc_crc != rx_crc {
        return Err(format!(
            "crc16 mismatch at offset {}: expected {:04x}, got {:04x}",
            offset, rx_crc, calc_crc
        ));
    }
    Ok(ChunkFrame {
        eof: (flags & FLAG_EOF) != 0,
        offset,
        data,
    })
}

pub fn format_size(bytes: u32) -> String {
    if bytes >= 1024 * 1024 {
        format!("{:.2} MB", (bytes as f64) / (1024.0 * 1024.0))
    } else if bytes >= 1024 {
        format!("{:.1} KB", (bytes as f64) / 1024.0)
    } else {
        format!("{} B", bytes)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_crc16_standard_vector() {
        assert_eq!(crc16_ccitt_false(b"123456789"), 0x29B1);
    }

    #[test]
    fn test_parse_list() {
        let msg = "LIST 2 0 2\n0 12345 rec_20261218_100000.opus\n1 67890 rec_20261218_101500.opus";
        match parse_text_response(msg) {
            TextResponse::List(p) => {
                assert_eq!(p.total, 2);
                assert_eq!(p.start, 0);
                assert_eq!(p.returned, 2);
                assert_eq!(p.entries.len(), 2);
                assert_eq!(p.entries[0].size, 12345);
                assert_eq!(p.entries[1].name, "rec_20261218_101500.opus");
            }
            other => panic!("unexpected: {:?}", other),
        }
    }

    #[test]
    fn test_parse_chunk_roundtrip() {
        let payload = b"OggS\x00\x02hello-opus";
        let crc = crc16_ccitt_false(payload);
        let mut frame = Vec::new();
        frame.extend_from_slice(b"RE");
        frame.extend_from_slice(&FLAG_EOF.to_le_bytes());
        frame.extend_from_slice(&464u32.to_le_bytes());
        frame.extend_from_slice(&(payload.len() as u16).to_le_bytes());
        frame.extend_from_slice(&crc.to_le_bytes());
        frame.extend_from_slice(payload);

        let parsed = parse_chunk_frame(&frame).expect("valid frame");
        assert!(parsed.eof);
        assert_eq!(parsed.offset, 464);
        assert_eq!(parsed.data, payload);

        // Corrupt 1 byte and verify CRC catches it
        frame[12] ^= 0x01;
        assert!(parse_chunk_frame(&frame).is_err());
    }
}
