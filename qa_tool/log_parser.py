"""Bộ phân tích dòng Logcat `TESTERCHECKTRACKING` của ứng dụng Phone Cleaner.

Hỗ trợ tất cả định dạng thực tế Tester thường gặp:
- Luồng trực tiếp `adb logcat -v time -s TESTERCHECKTRACKING:D`
- `adb logcat -v threadtime`
- Bảng Logcat mới của Android Studio (Koala / Ladybug / Meerkat) khi copy-paste
- Dòng rút gọn bắt đầu trực tiếp bằng `logEvent:`, `setUserProperty:` hoặc `logScreen:`
- Dòng chứa mã màu ANSI từ terminal
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import re
from typing import Any

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")

# Bắt tiền tố thời gian: tùy chọn YYYY-MM-DD hoặc MM-DD, theo sau bởi HH:MM:SS.mmm
_TIMESTAMP_RE = re.compile(
    r"(?:(?P<year>\d{4})-)?(?:(?P<month>\d{2})-(?P<day>\d{2})\s+)?"
    r"(?P<hour>\d{2}):(?P<minute>\d{2}):(?P<second>\d{2})(?:[.,](?P<millis>\d{1,6}))?"
)

# Bắt phần nội dung sau logEvent: / setUserProperty: / logScreen:
_PAYLOAD_RE = re.compile(
    r"(?:TESTERCHECKTRACKING[^\n]*?(?::|\s[DIWEFV]\s)\s*|\b)"
    r"(?P<kind>logEvent|setUserProperty|logScreen):\s*(?P<body>.+)$"
)

# Bắt từng cặp (key : value) theo định dạng của FirebaseAnalyticsLoggerImpl.kt
_PARAM_PAIR_RE = re.compile(r"\(\s*([A-Za-z0-9_.-]+)\s*:\s*([^()]*?)\s*\)")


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

    def to_dict(self) -> dict[str, Any]:
        """Chuyển đổi bản ghi sang dict tuần tự hóa JSON."""
        return asdict(self)


def _extract_timestamp(clean_line: str) -> tuple[str | None, float | None]:
    """Trích xuất chuỗi giờ HH:MM:SS.mmm và mốc giây tương đối phục vụ phát hiện bắn trùng."""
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

    month = match.group("month")
    day = match.group("day")
    year = int(match.group("year")) if match.group("year") else 2026
    if month and day:
        try:
            dt = datetime(year, int(month), int(day), hour, minute, second)
            return ts_text, dt.timestamp() + frac
        except ValueError:
            pass

    seconds_in_day = hour * 3600 + minute * 60 + second + frac
    return ts_text, float(seconds_in_day)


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
        )

    if kind == "logScreen":
        return ParsedLogRecord(
            seq_id=seq_id,
            raw_line=clean,
            timestamp_text=ts_text,
            epoch_hint_sec=epoch_hint,
            record_type="screen",
            name=body.split()[0].strip(),
            params={},
            property_value=None,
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
