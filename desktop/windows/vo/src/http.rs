// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! The few requests the window makes to Eve's server: one connection each, to 127.0.0.1 only.

use std::io::{self, Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::time::Duration;

/// Longest answer that is read: events are short.
const LONGEST: u64 = 1024 * 1024;

/// Where the running server listens and the key it knows this window by.
#[derive(Clone)]
pub struct Address {
    pub port: u16,
    pub key: String,
}

pub struct Answer {
    pub status: u16,
    pub body: serde_json::Value,
}

impl Address {
    pub fn get(&self, path: &str, wait: Duration) -> io::Result<Answer> {
        self.send("GET", path, None, wait)
    }

    pub fn post(&self, path: &str, body: serde_json::Value) -> io::Result<Answer> {
        self.send("POST", path, Some(body.to_string()), Duration::from_secs(10))
    }

    fn send(&self, method: &str, path: &str, body: Option<String>, wait: Duration) -> io::Result<Answer> {
        let address = SocketAddr::from((Ipv4Addr::LOCALHOST, self.port));
        let mut stream = TcpStream::connect_timeout(&address, Duration::from_secs(1))?;
        stream.set_read_timeout(Some(wait))?;
        stream.set_write_timeout(Some(Duration::from_secs(5)))?;
        let body = body.unwrap_or_default();
        write!(
            stream,
            "{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://127.0.0.1:{port}\r\n\
             X-Eve-Desktop: {key}\r\nContent-Type: application/json\r\nContent-Length: {length}\r\n\r\n{body}",
            port = self.port,
            key = self.key,
            length = body.len(),
        )?;
        let mut text = Vec::new();
        stream.take(LONGEST).read_to_end(&mut text)?;
        parse(&text).ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "not an answer"))
    }
}

/// HTTP/1.0: the answer ends where the connection ends.
fn parse(text: &[u8]) -> Option<Answer> {
    let end = text.windows(4).position(|w| w == b"\r\n\r\n")?;
    let head = std::str::from_utf8(&text[..end]).ok()?;
    let status = head.split(' ').nth(1)?.parse().ok()?;
    let body = serde_json::from_slice(&text[end + 4..]).unwrap_or(serde_json::Value::Null);
    Some(Answer { status, body })
}

#[cfg(test)]
mod tests {
    use super::parse;

    #[test]
    fn reads_status_and_json() {
        let answer = parse(b"HTTP/1.1 200 OK\r\ncontent-length: 12\r\n\r\n{\"last\": 7}").unwrap();
        assert_eq!((answer.status, answer.body["last"].as_u64()), (200, Some(7)));
        let empty = parse(b"HTTP/1.1 204 No Content\r\n\r\n").unwrap();
        assert_eq!((empty.status, empty.body.is_null()), (204, true));
        assert!(parse(b"half an ans").is_none());
    }
}
