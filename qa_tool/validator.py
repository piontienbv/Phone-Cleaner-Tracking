"""Bộ chấm hợp lệ đặc tả Ver 1.0.4, phát hiện bắn trùng, ma trận độ phủ và tự chấm kịch bản QA."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, field
from datetime import datetime
import io
import re
import threading
import time
from typing import Any

from qa_tool.log_parser import ParsedLogRecord, parse_log_line, parse_log_text
from qa_tool.spec_v104 import (
    CATEGORY_CATALOG,
    CATEGORY_CLEANER_TYPES,
    DUAL_EMISSION_FEATURES,
    EVENTS_SPEC,
    FEATURE_CATALOG,
    FEATURE_FUNNEL_NAMES,
    MEDIA_COMPRESS_FEATURES,
    NEWLY_ADDED_FUNNEL_FEATURES,
    QA_SCENARIOS,
    QUOTA_FEATURES,
    USER_PROPERTIES_SPEC,
    ZIP_COMPRESS_FEATURES,
    build_feature_simulation,
)

_INT_RE = re.compile(r"^\d+$")
_DOUBLE_RE = re.compile(r"^(?:\d+(?:\.\d{1,2})?|\d+(?:\.\d+)?[eE]\+?\d+)$")


@dataclass
class ValidationIssue:
    """Chi tiết một lỗi hoặc cảnh báo khi đối chiếu bản ghi với đặc tả Ver 1.0.4."""

    severity: str  # "error" | "warning"
    field: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvaluatedRecord:
    """Bản ghi Logcat kèm kết quả chấm điểm (`PASS` / `FAIL` / `DUPLICATE` / `INFO`)."""

    record: ParsedLogRecord
    is_v104_target: bool
    status: str  # "PASS" | "FAIL" | "DUPLICATE" | "INFO"
    issues: list[ValidationIssue] = field(default_factory=list)
    received_at_sec: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.record.to_dict(),
            "is_v104_target": self.is_v104_target,
            "status": self.status,
            "issues": [issue.to_dict() for issue in self.issues],
            "received_at_sec": self.received_at_sec,
        }


def validate_single_record(record: ParsedLogRecord) -> tuple[bool, list[ValidationIssue]]:
    """Kiểm tra tính hợp lệ tĩnh (schema, kiểu dữ liệu, enum, ràng buộc chéo) cho 1 bản ghi."""
    issues: list[ValidationIssue] = []

    if record.record_type == "user_property":
        spec = USER_PROPERTIES_SPEC.get(record.name)
        if spec is None:
            issues.append(
                ValidationIssue(
                    severity="error",
                    field=record.name,
                    message=(
                        f"User Property `{record.name}` không thuộc danh sách 7 thuộc tính chuẩn của Ver 1.0.4."
                    ),
                )
            )
            return True, issues

        allowed = spec["allowed_values"]
        val = record.property_value if record.property_value is not None else ""
        if val not in allowed:
            issues.append(
                ValidationIssue(
                    severity="error",
                    field=record.name,
                    message=(
                        f"Giá trị `{val}` không hợp lệ cho `{record.name}`. "
                        f"Tập hợp lệ: {', '.join(allowed)}."
                    ),
                )
            )
        return True, issues

    if record.record_type != "event":
        return False, issues

    event_spec = EVENTS_SPEC.get(record.name)
    if event_spec is None:
        return False, issues

    expected_params: dict[str, dict[str, Any]] = event_spec["params"]
    actual_params = record.params

    # 1. Kiểm tra thiếu tham số bắt buộc
    for param_name in expected_params:
        if param_name not in actual_params:
            issues.append(
                ValidationIssue(
                    severity="error",
                    field=param_name,
                    message=f"Thiếu tham số bắt buộc `{param_name}` trên sự kiện `{record.name}`.",
                )
            )

    # 2. Kiểm tra thừa tham số lạ ngoài đặc tả
    for actual_key in actual_params:
        if actual_key not in expected_params:
            issues.append(
                ValidationIssue(
                    severity="error",
                    field=actual_key,
                    message=f"Thừa tham số không có trong đặc tả `{actual_key}` trên sự kiện `{record.name}`.",
                )
            )

    parsed_ints: dict[str, int] = {}
    parsed_doubles: dict[str, float] = {}

    # 3. Kiểm tra kiểu dữ liệu & tập enum cho từng tham số có mặt
    for param_name, rule in expected_params.items():
        if param_name not in actual_params:
            continue
        raw_val = actual_params[param_name]
        ptype = rule["type"]

        if ptype == "string":
            allowed_vals = rule.get("allowed_values", [])
            if allowed_vals and raw_val not in allowed_vals:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field=param_name,
                        message=(
                            f"Giá trị `{raw_val}` của `{param_name}` không nằm trong danh sách chuẩn: "
                            f"{', '.join(allowed_vals)}."
                        ),
                    )
                )
        elif ptype == "int":
            if not _INT_RE.match(raw_val):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field=param_name,
                        message=(
                            f"`{param_name}` phải là số nguyên không âm (Int), nhưng nhận được `{raw_val}`."
                        ),
                    )
                )
            else:
                parsed_ints[param_name] = int(raw_val)
        elif ptype == "double":
            if "," in raw_val:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field=param_name,
                        message=f"`{param_name}` chứa dấu phẩy `{raw_val}` — chuẩn Firebase Double phải dùng dấu chấm `.`.",
                    )
                )
            elif not _DOUBLE_RE.match(raw_val):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field=param_name,
                        message=(
                            f"`{param_name}` phải là số thực không âm tối đa 2 chữ số thập phân (Double), "
                            f"nhưng nhận được `{raw_val}`."
                        ),
                    )
                )
            else:
                parsed_doubles[param_name] = float(raw_val)

    # 4. Kiểm tra các ràng buộc chéo giữa các tham số (Cross-parameter business rules)
    if record.name == "quota_limit_reached":
        feat = actual_params.get("feature")
        sel = parsed_ints.get("selected_count")
        rem = parsed_ints.get("remaining_quota")
        if feat == "video_max_quality" and rem is not None and rem != 0:
            issues.append(
                ValidationIssue(
                    severity="error",
                    field="remaining_quota",
                    message="Khi `feature = video_max_quality`, `remaining_quota` bắt buộc phải bằng `0`.",
                )
            )
        if (
            feat is not None
            and feat != "video_max_quality"
            and sel is not None
            and rem is not None
            and sel <= rem
        ):
            issues.append(
                ValidationIssue(
                    severity="error",
                    field="selected_count",
                    message=(
                        f"Hộp thoại Quota chỉ được bật khi `selected_count` ({sel}) > `remaining_quota` ({rem})."
                    ),
                )
            )

    elif record.name == "quota_dialog_action":
        feat = actual_params.get("feature")
        rem = parsed_ints.get("remaining_quota")
        if feat == "video_max_quality" and rem is not None and rem != 0:
            issues.append(
                ValidationIssue(
                    severity="error",
                    field="remaining_quota",
                    message="Khi `feature = video_max_quality`, `remaining_quota` bắt buộc phải bằng `0`.",
                )
            )

    elif record.name == "feature_scan_complete":
        items = parsed_ints.get("items_found")
        size_mb = parsed_doubles.get("size_found_mb")
        if items == 0 and size_mb is not None and size_mb != 0.0:
            issues.append(
                ValidationIssue(
                    severity="error",
                    field="size_found_mb",
                    message=f"Khi `items_found = 0`, `size_found_mb` bắt buộc bằng `0.0` (nhận được `{size_mb}`).",
                )
            )

    elif record.name == "feature_action_complete":
        feat = actual_params.get("feature_name", "")
        act = actual_params.get("action_type", "")
        qual = actual_params.get("compress_quality", "")

        if feat in FEATURE_CATALOG and act:
            supported_acts = [
                a
                for a in FEATURE_CATALOG[feat]["actions"]
                if a not in {"scan_has_items", "scan_empty"}
            ]
            if act not in supported_acts:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field="action_type",
                        message=(
                            f"Tính năng `{feat}` không hỗ trợ `action_type = {act}` "
                            f"(hỗ trợ: {', '.join(supported_acts)})."
                        ),
                    )
                )

        if act in {"delete", "move_to_trash", "uninstall"} and qual and qual != "none":
            issues.append(
                ValidationIssue(
                    severity="error",
                    field="compress_quality",
                    message=f"Khi `action_type = {act}`, `compress_quality` bắt buộc phải là `none` (nhận được `{qual}`).",
                )
            )
        elif act == "compress":
            if feat in ZIP_COMPRESS_FEATURES and qual != "none":
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field="compress_quality",
                        message=(
                            f"`{feat}` nén tệp ZIP không có mức chất lượng media nên `compress_quality` bắt buộc là `none` "
                            f"(nhận được `{qual}`)."
                        ),
                    )
                )
            elif feat in MEDIA_COMPRESS_FEATURES and qual not in {"light", "balanced", "maximum"}:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field="compress_quality",
                        message=(
                            f"`{feat}` nén ảnh/video nên `compress_quality` bắt buộc thuộc {{light, balanced, maximum}} "
                            f"(nhận được `{qual}`)."
                        ),
                    )
                )

    elif record.name == "category_cleaner_action":
        cat = actual_params.get("category_type", "")
        step = actual_params.get("step", "")
        cnt = parsed_ints.get("items_count")
        sz = parsed_doubles.get("size_mb")

        if cat in CATEGORY_CATALOG and step:
            supported_steps = CATEGORY_CATALOG[cat]["supported_steps"]
            if step not in supported_steps:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field="step",
                        message=(
                            f"Nhóm `{cat}` không hỗ trợ `step = {step}` "
                            f"(hỗ trợ: {', '.join(supported_steps)})."
                        ),
                    )
                )

        if step in {"scan_start", "empty_show"} or cat == "device_status":
            reason = f"step = {step}" if step in {"scan_start", "empty_show"} else "category_type = device_status"
            if cnt is not None and cnt != 0:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field="items_count",
                        message=f"Khi `{reason}`, `items_count` bắt buộc bằng `0` (nhận được `{cnt}`).",
                    )
                )
            if sz is not None and sz != 0.0:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field="size_mb",
                        message=f"Khi `{reason}`, `size_mb` bắt buộc bằng `0.0` (nhận được `{sz}`).",
                    )
                )

    elif record.name == "scan_result_param":
        items = parsed_ints.get("item_count")
        found_mb = parsed_doubles.get("found_mb")
        if items == 0 and found_mb is not None and found_mb != 0.0:
            issues.append(
                ValidationIssue(
                    severity="error",
                    field="found_mb",
                    message=f"Khi `item_count = 0`, `found_mb` bắt buộc bằng `0.0` (nhận được `{found_mb}`).",
                )
            )

    elif record.name == "clean_success_param":
        feat = actual_params.get("feature_name", "")
        if feat in FEATURE_CATALOG:
            clean_acts = [
                a
                for a in FEATURE_CATALOG[feat]["actions"]
                if a in {"delete", "move_to_trash", "uninstall"}
            ]
            if not clean_acts:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        field="feature_name",
                        message=(
                            f"Tính năng `{feat}` chỉ hỗ trợ nén (không có nhánh xóa/chuyển thùng rác/gỡ app), "
                            "không được bắn `clean_success_param`."
                        ),
                    )
                )

    elif record.name == "compress_success_param":
        feat = actual_params.get("feature_name", "")
        qual = actual_params.get("quality", "")
        if feat in FEATURE_CATALOG and "compress" not in FEATURE_CATALOG[feat]["actions"]:
            issues.append(
                ValidationIssue(
                    severity="error",
                    field="feature_name",
                    message=(
                        f"Tính năng `{feat}` không hỗ trợ nén, không được bắn `compress_success_param`."
                    ),
                )
            )
        elif feat in ZIP_COMPRESS_FEATURES and qual and qual != "none":
            issues.append(
                ValidationIssue(
                    severity="error",
                    field="quality",
                    message=(
                        f"`{feat}` nén tệp ZIP nên `quality` trên `compress_success_param` bắt buộc là `none` "
                        f"(nhận được `{qual}`)."
                    ),
                )
            )
        elif feat in MEDIA_COMPRESS_FEATURES and qual and qual not in {"light", "balanced", "maximum"}:
            issues.append(
                ValidationIssue(
                    severity="error",
                    field="quality",
                    message=(
                        f"`{feat}` nén ảnh/video nên `quality` bắt buộc thuộc {{light, balanced, maximum}} "
                        f"(nhận được `{qual}`)."
                    ),
                )
            )

    return True, issues


class TrackingQaSession:
    """Quản lý phiên kiểm thử tracking: lưu trữ log, phát hiện bắn trùng, tính độ phủ và chấm kịch bản."""

    def __init__(self, duplicate_window_sec: float = 3.0) -> None:
        self._lock = threading.RLock()
        self.duplicate_window_sec = duplicate_window_sec
        self._manual_verdicts: dict[str, dict[str, str]] = {}
        self.reset_logs(keep_verdicts=True)

    def reset_logs(self, keep_verdicts: bool = True) -> None:
        """Làm sạch danh sách log, bảng User Properties và bộ đếm bắn trùng của phiên hiện tại."""
        with self._lock:
            self._records: list[EvaluatedRecord] = []
            self._next_seq: int = 1
            self._checkpoint_seq: int = 1
            self._last_pid: str | None = None
            self._last_event_seen: dict[tuple[Any, ...], tuple[float | None, float | None, int]] = {}
            self._dedup_prop_values: dict[str, str | None] = {}
            self._user_properties: dict[str, dict[str, Any]] = {
                prop_name: {
                    "name": prop_name,
                    "current_value": None,
                    "previous_value": None,
                    "update_count": 0,
                    "duplicate_count": 0,
                    "ever_passed": False,
                    "last_timestamp": None,
                    "status": "WAITING",
                    "history": [],
                }
                for prop_name in USER_PROPERTIES_SPEC
            }
            if not keep_verdicts:
                self._manual_verdicts.clear()

    def mark_checkpoint(self) -> int:
        """Đánh dấu mốc thứ tự log bắt đầu một lượt kiểm thử mới và làm mới baseline phát hiện bắn trùng."""
        with self._lock:
            self._checkpoint_seq = self._next_seq
            self._last_event_seen.clear()
            self._dedup_prop_values.clear()
            return self._checkpoint_seq

    def get_checkpoint(self) -> int:
        with self._lock:
            return self._checkpoint_seq

    def set_manual_verdict(self, item_id: str, verdict: str, note: str = "") -> dict[str, str]:
        """Lưu xác nhận thủ công (PASS / FAIL / SKIP) và ghi chú của Tester cho một kịch bản."""
        normalized = verdict.strip().upper()
        if normalized not in {"PASS", "FAIL", "SKIP", "RESET"}:
            raise ValueError(f"Trạng thái verdict không hợp lệ: {verdict}")
        with self._lock:
            if normalized == "RESET":
                self._manual_verdicts.pop(item_id, None)
                return {"item_id": item_id, "verdict": "AUTO", "note": ""}
            entry = {
                "verdict": normalized,
                "note": note.strip(),
                "updated_at": datetime.now().strftime("%H:%M:%S"),
            }
            self._manual_verdicts[item_id] = entry
            return {"item_id": item_id, **entry}

    def ingest_line(self, line: str, received_at_sec: float | None = None) -> EvaluatedRecord | None:
        """Phân tích và chấm điểm một dòng Logcat đơn lẻ (dùng cho luồng Live ADB)."""
        with self._lock:
            parsed = parse_log_line(line, seq_id=self._next_seq)
            if parsed is None:
                return None
            return self._ingest_single_unlocked(
                parsed,
                received_at_sec if received_at_sec is not None else time.time(),
                is_batch_paste=False,
            )

    def ingest_text(self, text: str, received_at_sec: float | None = None) -> list[EvaluatedRecord]:
        """Phân tích và chấm điểm một đoạn văn bản Logcat nhiều dòng (dùng cho Paste Logcat)."""
        with self._lock:
            raw_records = parse_log_text(text, start_seq=self._next_seq)
            now = received_at_sec if received_at_sec is not None else time.time()
            return [
                self._ingest_single_unlocked(rec, now, is_batch_paste=True)
                for rec in raw_records
            ]

    def ingest_records(
        self,
        records: list[ParsedLogRecord],
        received_at_sec: float | None = None,
    ) -> list[EvaluatedRecord]:
        """Chấm điểm danh sách `ParsedLogRecord` đã được bóc tách sẵn."""
        with self._lock:
            now = received_at_sec if received_at_sec is not None else time.time()
            out: list[EvaluatedRecord] = []
            for rec in records:
                rec.seq_id = self._next_seq
                out.append(self._ingest_single_unlocked(rec, now, is_batch_paste=True))
            return out

    def _event_dedup_key(self, record: ParsedLogRecord) -> tuple[Any, ...]:
        """Tạo khóa nhận diện sự kiện giống hệt để phát hiện lỗi bắn trùng trong cửa sổ ngắn."""
        if record.name == "feature_scan_complete":
            return (
                record.name,
                record.params.get("feature_name", ""),
                record.params.get("items_found", ""),
            )
        if record.name == "scan_result_param":
            return (
                record.name,
                record.params.get("feature_name", ""),
                record.params.get("item_count", ""),
            )
        return (record.name, tuple(sorted(record.params.items())))

    def _ingest_single_unlocked(
        self,
        record: ParsedLogRecord,
        received_at_sec: float,
        is_batch_paste: bool = False,
    ) -> EvaluatedRecord:
        self._next_seq = max(self._next_seq, record.seq_id + 1)

        # Nếu tiến trình ứng dụng khởi động mới (PID đổi sau Force Stop / Cold Start),
        # AppAnalytics.lastSentUserProperties trong bộ nhớ app là mới tinh -> làm mới baseline dedup
        if record.pid is not None:
            if self._last_pid is not None and record.pid != self._last_pid:
                self._dedup_prop_values.clear()
                self._last_event_seen.clear()
            self._last_pid = record.pid

        is_target, issues = validate_single_record(record)

        if not is_target:
            evaluated = EvaluatedRecord(
                record=record,
                is_v104_target=False,
                status="INFO",
                issues=[],
                received_at_sec=received_at_sec,
            )
            self._records.append(evaluated)
            return evaluated

        status = "FAIL" if issues else "PASS"

        # Kiểm tra bắn trùng User Property trong cùng phiên tiến trình / cùng mốc checkpoint
        if record.record_type == "user_property" and record.name in self._user_properties:
            prop_state = self._user_properties[record.name]
            prev_display_val = prop_state["current_value"]
            prev_dedup_val = self._dedup_prop_values.get(record.name)
            if status == "PASS":
                prop_state["ever_passed"] = True
                if prev_dedup_val is not None and prev_dedup_val == record.property_value:
                    status = "DUPLICATE"
                    prop_state["duplicate_count"] += 1
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            field=record.name,
                            message=(
                                f"Bắn trùng User Property `{record.name} = {record.property_value}` liên tiếp "
                                "(giá trị không đổi nhưng vẫn gọi setUserProperty lần nữa trong cùng phiên)."
                            ),
                        )
                    )
                self._dedup_prop_values[record.name] = record.property_value

            prop_state["previous_value"] = prev_display_val
            prop_state["current_value"] = record.property_value
            prop_state["update_count"] += 1
            prop_state["last_timestamp"] = record.timestamp_text
            prop_state["status"] = status
            prop_state["history"].append(
                {
                    "seq_id": record.seq_id,
                    "value": record.property_value,
                    "timestamp": record.timestamp_text,
                    "status": status,
                }
            )

        # Kiểm tra bắn trùng Event Ver 1.0.4 trong cửa sổ ngắn (<= duplicate_window_sec)
        elif record.record_type == "event" and status == "PASS":
            dedup_key = self._event_dedup_key(record)
            wall_clock_for_dedup = None if is_batch_paste else received_at_sec
            prev = self._last_event_seen.get(dedup_key)
            if prev is not None:
                prev_epoch_hint, prev_wall, prev_seq = prev
                delta: float | None = None
                if record.epoch_hint_sec is not None and prev_epoch_hint is not None:
                    raw_delta = record.epoch_hint_sec - prev_epoch_hint
                    if raw_delta < -43200:
                        # Qua nửa đêm (23:59:59 -> 00:00:01)
                        raw_delta += 86400.0
                    if raw_delta >= 0:
                        delta = raw_delta
                elif (
                    record.epoch_hint_sec is None
                    and prev_epoch_hint is None
                    and wall_clock_for_dedup is not None
                    and prev_wall is not None
                ):
                    delta = max(0.0, wall_clock_for_dedup - prev_wall)

                if delta is not None and delta <= self.duplicate_window_sec:
                    status = "DUPLICATE"
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            field=record.name,
                            message=(
                                f"Phát hiện BẮN TRÙNG `{record.name}` chỉ sau {delta:.2f}s kể từ dòng #{prev_seq} "
                                f"(ngưỡng cảnh báo <= {self.duplicate_window_sec:.1f}s)."
                            ),
                        )
                    )
            self._last_event_seen[dedup_key] = (
                record.epoch_hint_sec,
                wall_clock_for_dedup,
                record.seq_id,
            )

        evaluated = EvaluatedRecord(
            record=record,
            is_v104_target=True,
            status=status,
            issues=issues,
            received_at_sec=received_at_sec,
        )
        self._records.append(evaluated)
        return evaluated

    def _compute_coverage_unlocked(self) -> dict[str, Any]:
        user_props_cov: dict[str, Any] = {}
        for prop_name, state in self._user_properties.items():
            user_props_cov[prop_name] = {
                "seen": state["update_count"] > 0,
                "passed": bool(state["ever_passed"]),
                "current_value": state["current_value"],
                "duplicate_count": state["duplicate_count"],
            }

        quota_cov: dict[str, Any] = {
            qf: {"limit_reached": False, "actions_seen": []} for qf in QUOTA_FEATURES
        }
        funnel_cov: dict[str, Any] = {
            fn: {
                "label": FEATURE_CATALOG[fn]["label"],
                "is_newly_added": fn in NEWLY_ADDED_FUNNEL_FEATURES,
                "is_dual_emission": fn in DUAL_EMISSION_FEATURES,
                "supported_actions": FEATURE_CATALOG[fn]["actions"],
                "supports_clean": any(
                    a in {"delete", "move_to_trash", "uninstall"} for a in FEATURE_CATALOG[fn]["actions"]
                ),
                "supports_compress": "compress" in FEATURE_CATALOG[fn]["actions"],
                "scan_passed": False,
                "action_passed": False,
                "scan_param_passed": False,
                "clean_param_passed": False,
                "compress_param_passed": False,
                "actions_seen": [],
                "fail_or_dup_count": 0,
            }
            for fn in FEATURE_FUNNEL_NAMES
        }
        category_cov: dict[str, Any] = {
            ct: {
                "label": CATEGORY_CATALOG[ct]["label"],
                "supported_steps": CATEGORY_CATALOG[ct]["supported_steps"],
                "steps_passed": [],
                "fail_or_dup_count": 0,
            }
            for ct in CATEGORY_CLEANER_TYPES
        }

        for ev in self._records:
            if not ev.is_v104_target or ev.record.record_type != "event":
                continue
            r = ev.record
            if r.name == "quota_limit_reached":
                qf = r.params.get("feature", "")
                if qf in quota_cov and ev.status == "PASS":
                    quota_cov[qf]["limit_reached"] = True
            elif r.name == "quota_dialog_action":
                qf = r.params.get("feature", "")
                act = r.params.get("action", "")
                if qf in quota_cov and ev.status == "PASS" and act not in quota_cov[qf]["actions_seen"]:
                    quota_cov[qf]["actions_seen"].append(act)
            elif r.name == "feature_scan_complete":
                fn = r.params.get("feature_name", "")
                if fn in funnel_cov:
                    if ev.status == "PASS":
                        funnel_cov[fn]["scan_passed"] = True
                    else:
                        funnel_cov[fn]["fail_or_dup_count"] += 1
            elif r.name == "feature_action_complete":
                fn = r.params.get("feature_name", "")
                act = r.params.get("action_type", "")
                if fn in funnel_cov:
                    if ev.status == "PASS":
                        funnel_cov[fn]["action_passed"] = True
                        if act and act not in funnel_cov[fn]["actions_seen"]:
                            funnel_cov[fn]["actions_seen"].append(act)
                    else:
                        funnel_cov[fn]["fail_or_dup_count"] += 1
            elif r.name == "scan_result_param":
                fn = r.params.get("feature_name", "")
                if fn in funnel_cov:
                    if ev.status == "PASS":
                        funnel_cov[fn]["scan_param_passed"] = True
                    else:
                        funnel_cov[fn]["fail_or_dup_count"] += 1
            elif r.name == "clean_success_param":
                fn = r.params.get("feature_name", "")
                if fn in funnel_cov:
                    if ev.status == "PASS":
                        funnel_cov[fn]["clean_param_passed"] = True
                    else:
                        funnel_cov[fn]["fail_or_dup_count"] += 1
            elif r.name == "compress_success_param":
                fn = r.params.get("feature_name", "")
                if fn in funnel_cov:
                    if ev.status == "PASS":
                        funnel_cov[fn]["compress_param_passed"] = True
                    else:
                        funnel_cov[fn]["fail_or_dup_count"] += 1
            elif r.name == "category_cleaner_action":
                ct = r.params.get("category_type", "")
                st = r.params.get("step", "")
                if ct in category_cov:
                    if ev.status == "PASS":
                        if st and st not in category_cov[ct]["steps_passed"]:
                            category_cov[ct]["steps_passed"].append(st)
                    else:
                        category_cov[ct]["fail_or_dup_count"] += 1

        return {
            "user_properties": user_props_cov,
            "quota_features": quota_cov,
            "funnel_features": funnel_cov,
            "category_types": category_cov,
            "summary": {
                "user_properties_passed": sum(1 for v in user_props_cov.values() if v["passed"]),
                "user_properties_total": len(USER_PROPERTIES_SPEC),
                "funnel_scan_passed": sum(1 for v in funnel_cov.values() if v["scan_passed"]),
                "funnel_action_passed": sum(1 for v in funnel_cov.values() if v["action_passed"]),
                "scan_param_passed": sum(1 for v in funnel_cov.values() if v["scan_param_passed"]),
                "clean_param_passed": sum(1 for v in funnel_cov.values() if v["clean_param_passed"]),
                "compress_param_passed": sum(1 for v in funnel_cov.values() if v["compress_param_passed"]),
                "funnel_total": len(FEATURE_FUNNEL_NAMES),
                "category_covered": sum(1 for v in category_cov.values() if len(v["steps_passed"]) > 0),
                "category_total": len(CATEGORY_CLEANER_TYPES),
                "quota_covered": sum(
                    1 for v in quota_cov.values() if v["limit_reached"] or len(v["actions_seen"]) > 0
                ),
                "quota_total": len(QUOTA_FEATURES),
            },
        }

    def _record_matches_rule(self, ev: EvaluatedRecord, rule: dict[str, Any]) -> bool:
        r = ev.record
        expected_type = rule.get("record_type")
        if expected_type and r.record_type != expected_type:
            return False

        if "name" in rule and r.name != rule["name"]:
            return False
        if "name_in" in rule and r.name not in rule["name_in"]:
            return False

        if r.record_type == "user_property":
            if "value_in" in rule and r.property_value not in rule["value_in"]:
                return False
            if "value_equals" in rule and r.property_value != rule["value_equals"]:
                return False
            return True

        for key, expected_val in rule.get("equals", {}).items():
            if r.params.get(key) != expected_val:
                return False

        for key, allowed_set in rule.get("in_set", {}).items():
            if r.params.get(key) not in allowed_set:
                return False

        for key, min_val in rule.get("int_min", {}).items():
            raw = r.params.get(key, "")
            if not _INT_RE.match(raw) or int(raw) < int(min_val):
                return False

        return True

    def _failed_record_belongs_to_rule(self, ev: EvaluatedRecord, rule: dict[str, Any]) -> bool:
        """Kiểm tra một bản ghi bị FAIL có thực sự thuộc đúng tính năng/bước mà `rule` đang chờ hay không."""
        if ev.status != "FAIL":
            return False
        r = ev.record
        if "record_type" in rule and r.record_type != rule["record_type"]:
            return False
        if "name" in rule and r.name != rule["name"]:
            return False
        if "name_in" in rule and r.name not in rule["name_in"]:
            return False

        # Đối chiếu các khóa phân biệt tính năng (nếu khóa đó không phải chính trường đang bị sai)
        discriminator_keys = ("feature_name", "category_type", "feature", "action_type", "step")
        error_fields = {iss.field for iss in ev.issues}
        for key, expected_val in rule.get("equals", {}).items():
            if key in discriminator_keys and key not in error_fields:
                if key in r.params and r.params.get(key) != expected_val:
                    return False
        for key, allowed_set in rule.get("in_set", {}).items():
            if key in discriminator_keys and key not in error_fields:
                if key in r.params and r.params.get(key) not in allowed_set:
                    return False
        return True

    def _evaluate_rules_unlocked(
        self,
        rules: list[dict[str, Any]],
        since_seq: int,
    ) -> dict[str, Any]:
        sliced = [ev for ev in self._records if ev.record.seq_id >= since_seq]
        rule_results: list[dict[str, Any]] = []
        has_positive_rule = any("forbid_record_type" not in rule for rule in rules)
        any_positive_passed = False

        for idx, rule in enumerate(rules):
            label = rule.get("label") or f"Điều kiện #{idx + 1}"

            if "forbid_record_type" in rule:
                forbid_probe = {
                    "record_type": rule["forbid_record_type"],
                    "name": rule["forbid_name"],
                    "equals": rule.get("forbid_equals", {}),
                }
                violating = [
                    ev for ev in sliced if self._record_matches_rule(ev, forbid_probe)
                ]
                if violating:
                    rule_results.append(
                        {
                            "label": label,
                            "status": "FAIL",
                            "matched_seq": violating[0].record.seq_id,
                            "detail": f"Vi phạm điều kiện cấm tại dòng #{violating[0].record.seq_id}.",
                        }
                    )
                else:
                    neg_status = (
                        "PASS"
                        if (any_positive_passed or (not has_positive_rule and len(sliced) > 0))
                        else "WAITING"
                    )
                    rule_results.append(
                        {
                            "label": label,
                            "status": neg_status,
                            "matched_seq": None,
                            "detail": (
                                "Không phát sinh sự kiện bị cấm."
                                if neg_status == "PASS"
                                else "Đang chờ thao tác kiểm chứng..."
                            ),
                        }
                    )
                continue

            matched = [ev for ev in sliced if self._record_matches_rule(ev, rule)]
            if not matched:
                same_target_failed = [
                    ev for ev in sliced if self._failed_record_belongs_to_rule(ev, rule)
                ]
                if same_target_failed:
                    first_bad = same_target_failed[0]
                    msg = "; ".join(i.message for i in first_bad.issues)
                    rule_results.append(
                        {
                            "label": label,
                            "status": "FAIL",
                            "matched_seq": first_bad.record.seq_id,
                            "detail": f"Dòng #{first_bad.record.seq_id} sai đặc tả: {msg}",
                        }
                    )
                else:
                    rule_results.append(
                        {
                            "label": label,
                            "status": "WAITING",
                            "matched_seq": None,
                            "detail": "Đang chờ nhận log khớp...",
                        }
                    )
                continue

            bad = [ev for ev in matched if ev.status in {"FAIL", "DUPLICATE"}]
            if bad:
                first_bad = bad[0]
                reason = "; ".join(i.message for i in first_bad.issues) or first_bad.status
                rule_results.append(
                    {
                        "label": label,
                        "status": "FAIL",
                        "matched_seq": first_bad.record.seq_id,
                        "detail": f"Dòng #{first_bad.record.seq_id} ({first_bad.status}): {reason}",
                    }
                )
            else:
                any_positive_passed = True
                first_ok = matched[0]
                rule_results.append(
                    {
                        "label": label,
                        "status": "PASS",
                        "matched_seq": first_ok.record.seq_id,
                        "detail": f"Khớp hợp lệ tại dòng #{first_ok.record.seq_id}.",
                    }
                )

        if any_positive_passed:
            for item in rule_results:
                if item["status"] == "WAITING" and item["detail"] == "Đang chờ thao tác kiểm chứng...":
                    item["status"] = "PASS"
                    item["detail"] = "Không phát sinh sự kiện bị cấm."

        statuses = [r["status"] for r in rule_results]
        if "FAIL" in statuses:
            overall = "FAIL"
        elif statuses and all(s == "PASS" for s in statuses):
            overall = "PASS"
        else:
            overall = "WAITING"

        return {
            "overall_status": overall,
            "since_seq": since_seq,
            "rules": rule_results,
        }

    def evaluate_scenario(self, scenario_id: str, since_seq: int | None = None) -> dict[str, Any]:
        """Tự động chấm một kịch bản chuẩn trong `QA_SCENARIOS` từ mốc `since_seq`."""
        with self._lock:
            scenario = next((s for s in QA_SCENARIOS if s["id"] == scenario_id), None)
            if scenario is None:
                raise ValueError(f"Không tìm thấy kịch bản: {scenario_id}")
            seq = self._checkpoint_seq if since_seq is None else since_seq
            auto_eval = self._evaluate_rules_unlocked(scenario["match_rules"], seq)
            manual = self._manual_verdicts.get(scenario_id)
            return {
                "scenario_id": scenario_id,
                **auto_eval,
                "manual_verdict": manual,
            }

    def evaluate_custom_simulation(
        self,
        feature_name: str,
        action_mode: str,
        compress_quality: str = "balanced",
        since_seq: int | None = None,
    ) -> dict[str, Any]:
        """Sinh kịch bản trực diện cho 1 trong 17 tính năng và tự động chấm trực tiếp trên luồng log."""
        with self._lock:
            sim = build_feature_simulation(feature_name, action_mode, compress_quality)
            rules = [
                {
                    "label": f"{ev['event_name']} — {ev['description']}",
                    **ev["match_rule"],
                }
                for ev in sim["expected_events"]
            ]
            seq = self._checkpoint_seq if since_seq is None else since_seq
            auto_eval = self._evaluate_rules_unlocked(rules, seq)
            return {
                **sim,
                **auto_eval,
            }

    def get_snapshot(self, since_seq: int = 0) -> dict[str, Any]:
        """Trả về toàn bộ trạng thái phiên QA hiện tại cho giao diện Web."""
        with self._lock:
            records_out = [
                ev.to_dict() for ev in self._records if ev.record.seq_id > since_seq
            ]
            counts = {"PASS": 0, "FAIL": 0, "DUPLICATE": 0, "INFO": 0, "TOTAL": len(self._records)}
            for ev in self._records:
                counts[ev.status] = counts.get(ev.status, 0) + 1

            scenario_statuses: dict[str, Any] = {}
            for sc in QA_SCENARIOS:
                sid = sc["id"]
                auto_res = self._evaluate_rules_unlocked(sc["match_rules"], self._checkpoint_seq)
                manual = self._manual_verdicts.get(sid)
                effective = manual["verdict"] if manual else auto_res["overall_status"]
                scenario_statuses[sid] = {
                    "auto_status": auto_res["overall_status"],
                    "effective_status": effective,
                    "rules": auto_res["rules"],
                    "manual": manual,
                }

            return {
                "next_seq": self._next_seq,
                "checkpoint_seq": self._checkpoint_seq,
                "counts": counts,
                "records": records_out,
                "user_properties": self._user_properties,
                "coverage": self._compute_coverage_unlocked(),
                "scenario_statuses": scenario_statuses,
            }

    def export_markdown_report(self) -> str:
        """Xuất báo cáo tổng hợp kết quả kiểm thử QA ra định dạng Markdown tiếng Việt."""
        with self._lock:
            snap = self.get_snapshot()
            cov = snap["coverage"]
            summary = cov["summary"]
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            lines: list[str] = [
                "# Báo Cáo Kiểm Thử Tracking Phone Cleaner (Ver 1.0.4)",
                "",
                f"- **Thời điểm xuất báo cáo:** {now_str}",
                f"- **Tổng số bản ghi Logcat đã thu:** {snap['counts']['TOTAL']} "
                f"(Hợp lệ: `{snap['counts']['PASS']}` | Sai đặc tả: `{snap['counts']['FAIL']}` | "
                f"Cảnh báo bắn trùng: `{snap['counts']['DUPLICATE']}` | Ngữ cảnh khác: `{snap['counts']['INFO']}`)",
                f"- **Độ phủ User Properties:** {summary['user_properties_passed']}/{summary['user_properties_total']}",
                f"- **Độ phủ Feature Funnel (17 tính năng):** Quét `{summary['funnel_scan_passed']}/17` | Hành động `{summary['funnel_action_passed']}/17`",
                f"- **Độ phủ Category Cleaner (7 nhóm):** {summary['category_covered']}/7",
                f"- **Độ phủ Quota Gate (5 luồng):** {summary['quota_covered']}/5",
                "",
                "## 1. Trạng Thái 7 User Properties",
                "",
                "| User Property | Giá trị mới nhất | Số lần cập nhật | Cảnh báo trùng | Trạng thái |",
                "| --- | --- | --- | --- | --- |",
            ]
            for prop_name, pstate in snap["user_properties"].items():
                val = pstate["current_value"] if pstate["current_value"] is not None else "—"
                lines.append(
                    f"| `{prop_name}` | `{val}` | {pstate['update_count']} | {pstate['duplicate_count']} | **{pstate['status']}** |"
                )

            lines.extend(
                [
                    "",
                    "## 2. Ma Trận 17 Tính Năng Feature Funnel & 3 Sự Kiện MO Bổ Sung",
                    "",
                    "| Tính năng (`feature_name`) | Nhóm | `feature_scan_complete` | `scan_result_param` | `feature_action_complete` | `clean_success_param` | `compress_success_param` | Hành động đã test | Lỗi / Trùng |",
                    "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
                ]
            )
            for fn, fstate in cov["funnel_features"].items():
                tag = "Dual + Mới" if fstate["is_newly_added"] else ("Dual" if fstate["is_dual_emission"] else "Chuẩn")
                scan_mark = "PASS" if fstate["scan_passed"] else "Chưa test"
                scan_p_mark = "PASS" if fstate["scan_param_passed"] else "Chưa test"
                act_mark = "PASS" if fstate["action_passed"] else "Chưa test"
                clean_p_mark = (
                    ("PASS" if fstate["clean_param_passed"] else "Chưa test")
                    if fstate["supports_clean"]
                    else "N/A"
                )
                cmp_p_mark = (
                    ("PASS" if fstate["compress_param_passed"] else "Chưa test")
                    if fstate["supports_compress"]
                    else "N/A"
                )
                acts = ", ".join(fstate["actions_seen"]) if fstate["actions_seen"] else "—"
                lines.append(
                    f"| `{fn}` | {tag} | {scan_mark} | {scan_p_mark} | {act_mark} | {clean_p_mark} | {cmp_p_mark} | {acts} | {fstate['fail_or_dup_count']} |"
                )

            lines.extend(
                [
                    "",
                    "## 3. Kết Quả Kịch Bản Kiểm Thử",
                    "",
                    "| Kịch bản | Tự động | Kết luận cuối | Ghi chú Tester |",
                    "| --- | --- | --- | --- |",
                ]
            )
            for sc in QA_SCENARIOS:
                st = snap["scenario_statuses"][sc["id"]]
                note = st["manual"]["note"] if st["manual"] and st["manual"].get("note") else "—"
                lines.append(
                    f"| {sc['title']} | {st['auto_status']} | **{st['effective_status']}** | {note} |"
                )

            failed_or_dup = [
                ev for ev in self._records if ev.status in {"FAIL", "DUPLICATE"}
            ]
            lines.extend(["", "## 4. Danh Sách Bản Ghi Lỗi Hoặc Bắn Trùng", ""])
            if not failed_or_dup:
                lines.append("- Không phát hiện lỗi sai đặc tả hay bắn trùng nào trong phiên này.")
            else:
                for ev in failed_or_dup:
                    reasons = "; ".join(i.message for i in ev.issues)
                    lines.append(
                        f"- **#{ev.record.seq_id} [{ev.status}]** `{ev.record.name}` ({ev.record.timestamp_text or 'N/A'}): {reasons}"
                    )

            return "\n".join(lines) + "\n"

    def export_csv_report(self) -> str:
        """Xuất toàn bộ bản ghi đã chấm điểm ra định dạng CSV để đính kèm ticket bug hoặc Google Sheet."""
        with self._lock:
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(
                [
                    "seq_id",
                    "timestamp",
                    "record_type",
                    "name",
                    "status",
                    "parameters_or_value",
                    "issues",
                    "raw_line",
                ]
            )
            for ev in self._records:
                r = ev.record
                if r.record_type == "user_property":
                    payload = f"{r.name}={r.property_value}"
                else:
                    payload = " ".join(f"{k}={v}" for k, v in r.params.items())
                issues_str = " | ".join(f"[{i.field}] {i.message}" for i in ev.issues)
                writer.writerow(
                    [
                        r.seq_id,
                        r.timestamp_text or "",
                        r.record_type,
                        r.name,
                        ev.status,
                        payload,
                        issues_str,
                        r.raw_line,
                    ]
                )
            return buf.getvalue()
