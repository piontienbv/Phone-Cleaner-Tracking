"""Bộ phân tích dòng Logcat `TESTERCHECKTRACKING` của ứng dụng Phone Cleaner.

Hỗ trợ tất cả định dạng thực tế Tester thường gặp:
- Luồng trực tiếp `adb logcat -v time -s TESTERCHECKTRACKING:D`
- `adb logcat -v threadtime`
- Bảng Logcat mới của Android Studio (Koala / Ladybug / Meerkat) khi copy-paste
- Dòng rút gọn bắt đầu trực tiếp bằng `logEvent:`, `setUserProperty:` hoặc `logScreen:`
- Dòng chứa mã màu ANSI từ terminal và giá trị tham số có chứa dấu ngoặc đơn `(...)`
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")

# Bắt tiền tố thời gian: tùy chọn YYYY-MM-DD hoặc MM-DD, theo sau bởi HH:MM:SS.mmm
_TIMESTAMP_RE = re.compile(
    r"(?:(?P<year>\d{4})-)?(?:(?P<month>\d{2})-(?P<day>\d{2})\s+)?"
    r"(?P<hour>\d{2}):(?P<minute>\d{2}):(?P<second>\d{2})(?:[.,](?P<millis>\d{1,6}))?"
)

# Bắt PID của tiến trình Android để nhận biết khi Tester Force Stop / mở lại app (Cold Start)
_PID_PAREN_RE = re.compile(r"TESTERCHECKTRACKING\(\s*(?P<pid>\d+)\s*\)")
_PID_THREADTIME_RE = re.compile(r"\b(?P<pid>\d+)-\d+\s+(?:[A-Za-z0-9_.]+\s+)?(?:[DIWEFV]\s+)?TESTERCHECKTRACKING\b")

# Bắt phần nội dung sau logEvent: / setUserProperty: / logScreen:
_PAYLOAD_RE = re.compile(
    r"(?:TESTERCHECKTRACKING[^\n]*?(?::|\s[DIWEFV]\s)\s*|\b)"
    r"(?P<kind>logEvent|setUserProperty|logScreen):\s*(?P<body>.+)$"
)

# Bắt từng cặp (key : value) theo định dạng của FirebaseAnalyticsLoggerImpl.kt,
# kể cả khi value bên trong chứa dấu ngoặc đơn như `(note : photo (1).jpg) (count : 2)`
_PARAM_PAIR_RE = re.compile(
    r"\(\s*([A-Za-z0-9_.-]+)\s*:\s*(.*?)\s*\)(?=\s*\(\s*[A-Za-z0-9_.-]+\s*:|\s*$)"
)


@dataclass
class ParsedLogRecord:
    """Một bản ghi tracking đã được bóc tách từ dòng Logcat."""

    seq_id: int
    raw_line: str
    timestamp_text: str | None
    epoch_hint_sec: float | None
    record_type: str  # "event" | "user_property" | "screen"
    name: str
    params: dict[str, str] = field(default_factory=dict)
    property_value: str | None = None
    pid: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Chuyển đổi bản ghi sang dict tuần tự hóa JSON."""
        return asdict(self)


def _extract_timestamp(clean_line: str) -> tuple[str | None, float | None]:
    """Trích xuất chuỗi giờ HH:MM:SS.mmm và mốc giây đồng nhất trong ngày (an toàn cả ngày 29/02 và trộn định dạng)."""
    match = _TIMESTAMP_RE.search(clean_line[:45])
    if not match:
        return None, None

    hour = int(match.group("hour"))
    minute = int(match.group("minute"))
    second = int(match.group("second"))
    millis_raw = match.group("millis") or "0"
    millis_norm = (millis_raw + "000")[:3]
    frac = int(millis_norm) / 1000.0

    ts_text = f"{hour:02d}:{minute:02d}:{second:02d}.{millis_norm}"
    seconds_in_day = hour * 3600 + minute * 60 + second + frac
    return ts_text, float(seconds_in_day)


def _extract_pid(clean_line: str) -> str | None:
    """Trích xuất PID của tiến trình ứng dụng từ dòng Logcat nếu có."""
    m1 = _PID_PAREN_RE.search(clean_line)
    if m1:
        return m1.group("pid")
    m2 = _PID_THREADTIME_RE.search(clean_line)
    if m2:
        return m2.group("pid")
    return None


def parse_log_line(line: str, seq_id: int = 0) -> ParsedLogRecord | None:
    """Phân tích một dòng Logcat đơn lẻ; trả về `None` nếu không phải log tracking của app."""
    if not line:
        return None

    clean = _ANSI_ESCAPE_RE.sub("", line).strip()
    if not clean:
        return None

    has_tag = "TESTERCHECKTRACKING" in clean
    stripped_start = clean.lstrip()
    is_bare_tracking = stripped_start.startswith(
        ("logEvent:", "setUserProperty:", "logScreen:")
    )
    if not has_tag and not is_bare_tracking:
        return None

    payload_match = _PAYLOAD_RE.search(clean)
    if not payload_match:
        return None

    kind = payload_match.group("kind")
    body = payload_match.group("body").strip()
    if not body:
        return None

    ts_text, epoch_hint = _extract_timestamp(clean)
    pid = _extract_pid(clean)

    if kind == "setUserProperty":
        if "=" not in body:
            return None
        prop_name, prop_val = body.split("=", 1)
        prop_name = prop_name.strip()
        prop_val = prop_val.strip()
        if not prop_name:
            return None
        return ParsedLogRecord(
            seq_id=seq_id,
            raw_line=clean,
            timestamp_text=ts_text,
            epoch_hint_sec=epoch_hint,
            record_type="user_property",
            name=prop_name,
            params={},
            property_value=prop_val,
            pid=pid,
        )

    if kind == "logScreen":
        return ParsedLogRecord(
            seq_id=seq_id,
            raw_line=clean,
            timestamp_text=ts_text,
            epoch_hint_sec=epoch_hint,
            record_type="screen",
            name=body.strip(),
            params={},
            property_value=None,
            pid=pid,
        )

    # kind == "logEvent"
    first_paren = body.find("(")
    if first_paren == -1:
        event_name = body.strip()
        param_region = ""
    else:
        event_name = body[:first_paren].strip()
        param_region = body[first_paren:]

    if not event_name:
        return None

    params: dict[str, str] = {}
    for key, val in _PARAM_PAIR_RE.findall(param_region):
        params[key.strip()] = val.strip()

    return ParsedLogRecord(
        seq_id=seq_id,
        raw_line=clean,
        timestamp_text=ts_text,
        epoch_hint_sec=epoch_hint,
        record_type="event",
        name=event_name,
        params=params,
        property_value=None,
        pid=pid,
    )


def parse_log_text(text: str, start_seq: int = 1) -> list[ParsedLogRecord]:
    """Phân tích khối văn bản Logcat nhiều dòng và đánh số thứ tự tăng dần từ `start_seq`."""
    if not text:
        return []
    results: list[ParsedLogRecord] = []
    seq = start_seq
    for raw_line in text.splitlines():
        parsed = parse_log_line(raw_line, seq_id=seq)
        if parsed is not None:
            results.append(parsed)
            seq += 1
    return results
