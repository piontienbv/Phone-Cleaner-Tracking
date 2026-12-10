"""Đặc tả chuẩn Ver 1.0.4 (Tracking_Phone Cleaner.xlsx) và công thức tính kết quả mong đợi.

Tệp này đóng vai trò nguồn chân lý duy nhất (Single Source of Truth) cho Tool QA,
đối chiếu khớp 100% với mã nguồn Android của ứng dụng Phone Cleaner:
- `AppUserProperties.kt` (hệ nhị phân `1024`, làm tròn `ROUND_HALF_UP`, chính sách `CleanedSpacePolicy`)
- `QuotaAnalyticsEvent.kt` (`quota_limit_reached`, `quota_dialog_action`)
- `FeatureFunnelAnalyticsEvent.kt` (`feature_scan_complete`, `feature_action_complete` cho 17 tính năng)
- `CategoryCleanerAnalyticsEvent.kt` (`category_cleaner_action` cho 7 tính năng nhóm Category)
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Any

BYTES_PER_KB: int = 1024
BYTES_PER_MB: int = 1024 * 1024
BYTES_PER_GB: int = 1024 * 1024 * 1024

STORAGE_FREE_BUCKETS: tuple[str, ...] = ("<2GB", "2_5GB", "5_15GB", ">15GB")
STORAGE_USED_PCT_VALUES: tuple[str, ...] = (
    "0",
    "10",
    "20",
    "30",
    "40",
    "50",
    "60",
    "70",
    "80",
    "90",
    "100",
)
PERM_BOOL_VALUES: tuple[str, ...] = ("true", "false")
PERM_MEDIA_VALUES: tuple[str, ...] = ("full", "limited", "none")
USER_TIER_VALUES: tuple[str, ...] = (
    "free",
    "trial",
    "paid_weekly",
    "paid_yearly",
    "lifetime",
)
TOTAL_CLEANED_MB_BUCKETS: tuple[str, ...] = (
    "0",
    "<100MB",
    "100_500MB",
    "500MB_2GB",
    ">2GB",
)

QUOTA_FEATURES: tuple[str, ...] = (
    "similar_photos",
    "duplicate_photos",
    "blurry_photos",
    "video_compressor",
    "video_max_quality",
)
QUOTA_DIALOG_ACTIONS: tuple[str, ...] = (
    "watch_ad",
    "upgrade_pro",
    "close",
)

FEATURE_FUNNEL_NAMES: tuple[str, ...] = (
    "junk_clean",
    "similar_photos",
    "duplicate_images",
    "blurry_photos",
    "large_files",
    "duplicate_files",
    "duplicate_video",
    "video_compressor",
    "image_compressor",
    "file_compressor",
    "app_manager",
    "screenshot",
    "file_category",
    "image_category",
    "video_category",
    "duplicate_audio",
    "audio_manager",
)

NEWLY_ADDED_FUNNEL_FEATURES: tuple[str, ...] = (
    "file_category",
    "image_category",
    "video_category",
    "duplicate_audio",
    "audio_manager",
)

DUAL_EMISSION_FEATURES: tuple[str, ...] = (
    "screenshot",
    "file_category",
    "image_category",
    "video_category",
    "duplicate_audio",
    "audio_manager",
)

FEATURE_ACTION_TYPES: tuple[str, ...] = (
    "delete",
    "move_to_trash",
    "compress",
    "uninstall",
)

COMPRESS_QUALITY_VALUES: tuple[str, ...] = (
    "light",
    "balanced",
    "maximum",
    "none",
)

MEDIA_COMPRESS_FEATURES: tuple[str, ...] = (
    "similar_photos",
    "duplicate_images",
    "blurry_photos",
    "duplicate_video",
    "video_compressor",
    "image_compressor",
    "screenshot",
    "image_category",
    "video_category",
)

ZIP_COMPRESS_FEATURES: tuple[str, ...] = (
    "large_files",
    "duplicate_files",
    "file_compressor",
    "file_category",
)

CATEGORY_CLEANER_TYPES: tuple[str, ...] = (
    "file_category",
    "image_category",
    "video_category",
    "audio_manager",
    "duplicate_audio",
    "screenshot",
    "device_status",
)

CATEGORY_CLEANER_STEPS: tuple[str, ...] = (
    "scan_start",
    "result_show",
    "preview_show",
    "action_success",
    "empty_show",
)

FEATURE_CATALOG: dict[str, dict[str, Any]] = {
    "junk_clean": {
        "label": "Junk Clean (Dọn rác hệ thống)",
        "entry_path": "Home / Home Cleaner -> Bấm Scan / Clean Junk",
        "actions": ["scan_has_items", "scan_empty", "delete"],
        "compress_mode": None,
    },
    "similar_photos": {
        "label": "Similar Photos (Ảnh tương tự)",
        "entry_path": "File Explorer -> Similar Photos",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash", "compress"],
        "compress_mode": "media",
        "quota_feature": "similar_photos",
    },
    "duplicate_images": {
        "label": "Duplicate Photos (Ảnh trùng lặp)",
        "entry_path": "File Explorer -> Duplicate Photos",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash", "compress"],
        "compress_mode": "media",
        "quota_feature": "duplicate_photos",
    },
    "blurry_photos": {
        "label": "Blurry Photos (Ảnh bị mờ)",
        "entry_path": "File Explorer -> Blurry Photos",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash", "compress"],
        "compress_mode": "media",
        "quota_feature": "blurry_photos",
    },
    "large_files": {
        "label": "Large Files (Tệp dung lượng lớn)",
        "entry_path": "File Explorer -> Large Files",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash", "compress"],
        "compress_mode": "zip",
    },
    "duplicate_files": {
        "label": "Duplicate Files (Tệp trùng lặp)",
        "entry_path": "File Explorer -> Duplicate Files",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash", "compress"],
        "compress_mode": "zip",
    },
    "duplicate_video": {
        "label": "Duplicate Videos (Video trùng lặp)",
        "entry_path": "File Explorer -> Duplicate Videos",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash", "compress"],
        "compress_mode": "media",
    },
    "video_compressor": {
        "label": "Video Compressor (Nén video)",
        "entry_path": "File Explorer -> Video Compressor",
        "actions": ["scan_has_items", "scan_empty", "compress"],
        "compress_mode": "media",
        "quota_feature": "video_compressor",
    },
    "image_compressor": {
        "label": "Image Compressor (Nén ảnh)",
        "entry_path": "File Explorer -> Image Compressor",
        "actions": ["scan_has_items", "scan_empty", "compress"],
        "compress_mode": "media",
    },
    "file_compressor": {
        "label": "File Compressor (Nén tệp ZIP)",
        "entry_path": "File Explorer -> File Compressor",
        "actions": ["scan_has_items", "scan_empty", "compress"],
        "compress_mode": "zip",
    },
    "app_manager": {
        "label": "App Manager (Quản lý & gỡ ứng dụng)",
        "entry_path": "Home Cleaner / Tools -> App Manager",
        "actions": ["scan_has_items", "scan_empty", "uninstall"],
        "compress_mode": None,
    },
    "screenshot": {
        "label": "Screenshot (Ảnh chụp màn hình)",
        "entry_path": "File Explorer -> Screenshot",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash", "compress"],
        "compress_mode": "media",
    },
    "file_category": {
        "label": "File Category (Phân loại tệp tin)",
        "entry_path": "File Explorer -> File Category (All Files / Docs / Archives...)",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash", "compress"],
        "compress_mode": "zip",
    },
    "image_category": {
        "label": "Image Category (Phân loại hình ảnh)",
        "entry_path": "File Explorer -> Image Category",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash", "compress"],
        "compress_mode": "media",
    },
    "video_category": {
        "label": "Video Category (Phân loại video)",
        "entry_path": "File Explorer -> Video Category",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash", "compress"],
        "compress_mode": "media",
    },
    "duplicate_audio": {
        "label": "Duplicate Audio (Âm thanh trùng lặp)",
        "entry_path": "File Explorer -> Duplicate Audio",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash"],
        "compress_mode": None,
    },
    "audio_manager": {
        "label": "Audio Manager (Quản lý âm thanh)",
        "entry_path": "File Explorer -> Audio Manager",
        "actions": ["scan_has_items", "scan_empty", "delete", "move_to_trash"],
        "compress_mode": None,
    },
}

CATEGORY_CATALOG: dict[str, dict[str, Any]] = {
    "file_category": {
        "label": "File Category",
        "supported_steps": ["scan_start", "result_show", "preview_show", "action_success", "empty_show"],
    },
    "image_category": {
        "label": "Image Category",
        "supported_steps": ["scan_start", "result_show", "preview_show", "action_success", "empty_show"],
    },
    "video_category": {
        "label": "Video Category",
        "supported_steps": ["scan_start", "result_show", "preview_show", "action_success", "empty_show"],
    },
    "audio_manager": {
        "label": "Audio Manager",
        "supported_steps": ["scan_start", "result_show", "action_success", "empty_show"],
    },
    "duplicate_audio": {
        "label": "Duplicate Audio",
        "supported_steps": ["scan_start", "result_show", "action_success", "empty_show"],
    },
    "screenshot": {
        "label": "Screenshot",
        "supported_steps": ["scan_start", "result_show", "preview_show", "action_success", "empty_show"],
    },
    "device_status": {
        "label": "Device Status (Tình trạng thiết bị)",
        "supported_steps": ["scan_start", "result_show"],
    },
}

USER_PROPERTIES_SPEC: dict[str, dict[str, Any]] = {
    "storage_free_bucket": {
        "allowed_values": list(STORAGE_FREE_BUCKETS),
        "trigger": "Cập nhật khi mở app tại Splash và ON_RESUME các màn chính (Home / HomeCleaner / FileExplorer).",
        "description": "Phân loại mức độ thiếu dung lượng trống của máy (hệ nhị phân 1 GB = 1024^3 byte).",
        "formula_note": "< 2 GB -> '<2GB' | [2 GB, < 5 GB) -> '2_5GB' | [5 GB, <= 15 GB] -> '5_15GB' | > 15 GB -> '>15GB'",
    },
    "storage_used_pct": {
        "allowed_values": list(STORAGE_USED_PCT_VALUES),
        "trigger": "Đồng bộ cùng thời điểm với storage_free_bucket.",
        "description": "Phần trăm bộ nhớ đã sử dụng làm tròn bậc 10 gần nhất (HALF_UP).",
        "formula_note": "round_half_up((total - free) * 10 / total) * 10 (ví dụ 54% -> '50', 55% -> '60').",
    },
    "perm_all_files": {
        "allowed_values": list(PERM_BOOL_VALUES),
        "trigger": "Mở app và ON_RESUME màn chính (cập nhật ngay khi quay về từ Cài đặt hệ thống).",
        "description": "Trạng thái quyền MANAGE_EXTERNAL_STORAGE (Truy cập tất cả tệp).",
        "formula_note": "'true' nếu đã cấp quyền All Files, ngược lại 'false'.",
    },
    "perm_media": {
        "allowed_values": list(PERM_MEDIA_VALUES),
        "trigger": "Mở app và ON_RESUME màn chính.",
        "description": "Trạng thái quyền truy cập Ảnh/Video (Android 13+ hỗ trợ chọn một phần ảnh).",
        "formula_note": "'full' (toàn bộ) | 'limited' (chỉ chọn vài ảnh/video) | 'none' (chưa cấp).",
    },
    "perm_notification": {
        "allowed_values": list(PERM_BOOL_VALUES),
        "trigger": "Mở app và ON_RESUME màn chính.",
        "description": "Trạng thái quyền hiển thị thông báo POST_NOTIFICATIONS.",
        "formula_note": "'true' nếu được phép hiển thị thông báo, ngược lại 'false'.",
    },
    "user_tier": {
        "allowed_values": list(USER_TIER_VALUES),
        "trigger": "Khởi tạo AppViewModel, khi trạng thái gói Pro thay đổi và khi đồng bộ màn chính từ Adapty SDK.",
        "description": "Phân hạng gói cước hiện tại của người dùng.",
        "formula_note": "'free' | 'trial' | 'paid_weekly' | 'paid_yearly' | 'lifetime'.",
    },
    "total_cleaned_mb_bucket": {
        "allowed_values": list(TOTAL_CLEANED_MB_BUCKETS),
        "trigger": "Khởi tạo từ DataStore lúc mở app và cập nhật ngay sau khi giải phóng dung lượng thật.",
        "description": "Tổng dung lượng đã dọn/nén thực tế cộng dồn qua các phiên dùng app.",
        "formula_note": (
            "CHỈ cộng dồn khi Delete trực tiếp, Xóa vĩnh viễn trong Trash, Compress (phần giảm > 0), Uninstall. "
            "KHÔNG cộng dồn khi Move to Trash!"
        ),
    },
}

EVENTS_SPEC: dict[str, dict[str, Any]] = {
    "quota_limit_reached": {
        "category": "Monetization - Quota Gate",
        "trigger": "Bắn đúng 1 lần khi chọn số lượng ảnh/video vượt hạn mức miễn phí (P > A) hoặc bấm mức chất lượng Maximum đang bị khóa làm bật Dialog Quota.",
        "description": "Đo tỷ lệ người dùng chạm ngưỡng khóa hạn mức miễn phí.",
        "params": {
            "feature": {"type": "string", "allowed_values": list(QUOTA_FEATURES)},
            "selected_count": {"type": "int", "min": 0},
            "remaining_quota": {"type": "int", "min": 0},
        },
        "rules": [
            "Nếu feature == 'video_max_quality' thì remaining_quota bắt buộc bằng 0.",
            "Nếu feature != 'video_max_quality' thì selected_count phải lớn hơn remaining_quota (P > A).",
        ],
    },
    "quota_dialog_action": {
        "category": "Monetization - Quota Gate",
        "trigger": "Bắn khi người dùng bấm chọn hành động trên hộp thoại Quota (Watch Ad / Upgrade Pro / Đóng hộp thoại).",
        "description": "Đo tỷ lệ xem Rewarded Ad vs nâng cấp Pro vs thoát trên Dialog Quota.",
        "params": {
            "feature": {"type": "string", "allowed_values": list(QUOTA_FEATURES)},
            "action": {"type": "string", "allowed_values": list(QUOTA_DIALOG_ACTIONS)},
            "remaining_quota": {"type": "int", "min": 0},
        },
        "rules": [
            "Nếu feature == 'video_max_quality' thì remaining_quota bắt buộc bằng 0.",
            "Lưu ý âm tính: Bấm nút xử lý một phần ('Delete only A' / 'Compress only A') KHÔNG bắn quota_dialog_action.",
        ],
    },
    "feature_scan_complete": {
        "category": "Retention - Feature Funnel",
        "trigger": "Bắn đúng 1 lần khi hoàn tất quét dữ liệu và hiển thị màn Results (kể cả khi quét ra 0 mục chuyển sang màn Empty).",
        "description": "Đo chất lượng quét và thời gian chờ thực tế trên 17 tính năng dọn dẹp.",
        "params": {
            "feature_name": {"type": "string", "allowed_values": list(FEATURE_FUNNEL_NAMES)},
            "items_found": {"type": "int", "min": 0},
            "size_found_mb": {"type": "double", "min": 0.0},
            "scan_duration_sec": {"type": "double", "min": 0.0},
        },
        "rules": [
            "Nếu items_found == 0 thì size_found_mb phải bằng 0.0.",
            "scan_duration_sec = 0.0 là hợp lệ nếu dữ liệu catalog đã được quét ngầm xong từ trước.",
            "Xoay màn hình hoặc quay lại từ màn con không được bắn lặp lần 2 trong cùng phiên.",
        ],
    },
    "feature_action_complete": {
        "category": "Retention - Aha! Moment (Feature Funnel)",
        "trigger": "Bắn đúng 1 lần tại màn Success khi hoàn tất hành động xóa, chuyển thùng rác, nén hoặc gỡ cài đặt trên 17 tính năng.",
        "description": "Chỉ số giá trị cốt lõi đo số mục xử lý và dung lượng giải phóng thực tế.",
        "params": {
            "feature_name": {"type": "string", "allowed_values": list(FEATURE_FUNNEL_NAMES)},
            "action_type": {"type": "string", "allowed_values": list(FEATURE_ACTION_TYPES)},
            "items_processed": {"type": "int", "min": 0},
            "space_saved_mb": {"type": "double", "min": 0.0},
            "compress_quality": {"type": "string", "allowed_values": list(COMPRESS_QUALITY_VALUES)},
        },
        "rules": [
            "Khi action_type là delete, move_to_trash hoặc uninstall -> compress_quality bắt buộc là 'none'.",
            "Khi action_type là compress trên nhóm nén ZIP (file_compressor, file_category, large_files, duplicate_files) -> compress_quality bắt buộc là 'none'.",
            "Khi action_type là compress trên nhóm ảnh/video (similar_photos, duplicate_images, blurry_photos, duplicate_video, image_compressor, video_compressor, screenshot, image_category, video_category) -> compress_quality thuộc {light, balanced, maximum}.",
            "Trên 6 tính năng File Explorer (screenshot, file_category, image_category, video_category, duplicate_audio, audio_manager), màn Success phát đồng thời cả feature_action_complete VÀ category_cleaner_action(step='action_success'), nhưng total_cleaned_mb_bucket chỉ cộng 1 lần.",
        ],
    },
    "category_cleaner_action": {
        "category": "Retention - Unified Category Schema",
        "trigger": "Bắn theo từng bước hành trình (scan_start, result_show, preview_show, action_success, empty_show) của 7 tính năng nhóm Category & Device Status.",
        "description": "Đo phễu thống nhất cho 7 tính năng nhóm Category Cleaner.",
        "params": {
            "category_type": {"type": "string", "allowed_values": list(CATEGORY_CLEANER_TYPES)},
            "step": {"type": "string", "allowed_values": list(CATEGORY_CLEANER_STEPS)},
            "items_count": {"type": "int", "min": 0},
            "size_mb": {"type": "double", "min": 0.0},
        },
        "rules": [
            "Khi step thuộc {scan_start, empty_show} hoặc category_type == 'device_status' -> items_count = 0 và size_mb = 0.0.",
            "Trong File Category và Audio Manager, gõ từ khóa tìm kiếm hoặc chọn bộ lọc không khớp KHÔNG được bắn nhầm step='empty_show'.",
        ],
    },
    "scan_result_param": {
        "category": "MO Bổ Sung - Quota Tier Calibration",
        "trigger": "Bắn song song đúng 1 lần cùng `feature_scan_complete` khi hoàn tất quét trên đủ 17 tính năng (kể cả khi `item_count = 0`).",
        "description": "Đo phân bố số mục và dung lượng quét thật để tinh chỉnh tier quota n1, n2.",
        "params": {
            "feature_name": {"type": "string", "allowed_values": list(FEATURE_FUNNEL_NAMES)},
            "item_count": {"type": "int", "min": 0},
            "found_mb": {"type": "double", "min": 0.0},
        },
        "rules": [
            "Nếu item_count == 0 thì found_mb bắt buộc bằng 0.0.",
            "Luôn đi cặp 1-1 với `feature_scan_complete` và không bắn lặp khi xoay màn hình.",
        ],
    },
    "clean_success_param": {
        "category": "MO Bổ Sung - Clean Value",
        "trigger": "Bắn song song đúng 1 lần cùng `feature_action_complete` tại màn Success cho các thao tác `delete`, `move_to_trash`, `uninstall`.",
        "description": "Đo trực tiếp số lượng mục và dung lượng người dùng vừa dọn dẹp/gỡ bỏ.",
        "params": {
            "feature_name": {"type": "string", "allowed_values": list(FEATURE_FUNNEL_NAMES)},
            "item_count": {"type": "int", "min": 0},
            "freed_mb": {"type": "double", "min": 0.0},
        },
        "rules": [
            "Chỉ bắn cho các tính năng có nhánh delete / move_to_trash / uninstall (KHÔNG bắn cho nhánh compress và 3 công cụ chỉ nén).",
        ],
    },
    "compress_success_param": {
        "category": "MO Bổ Sung - Compression Efficiency",
        "trigger": "Bắn song song đúng 1 lần cùng `feature_action_complete(action_type='compress')` tại đủ 13 màn Compress Success.",
        "description": "Đo dung lượng trước và sau khi nén để đánh giá hiệu quả nén và tinh chỉnh ngưỡng khóa.",
        "params": {
            "feature_name": {"type": "string", "allowed_values": list(FEATURE_FUNNEL_NAMES)},
            "before_mb": {"type": "double", "min": 0.0},
            "after_mb": {"type": "double", "min": 0.0},
            "quality": {"type": "string", "allowed_values": list(COMPRESS_QUALITY_VALUES)},
        },
        "rules": [
            "Chỉ bắn trên 13 tính năng có nhánh nén (KHÔNG bắn trên junk_clean, app_manager, duplicate_audio, audio_manager).",
            "Với 4 tính năng nén ZIP (file_compressor, file_category, large_files, duplicate_files) -> quality bắt buộc là 'none'.",
            "Với 9 tính năng nén ảnh/video -> quality bắt buộc thuộc {light, balanced, maximum}.",
        ],
    },
}


def round_two_decimals(value: float) -> float:
    """Làm tròn số thực dương tới 2 chữ số thập phân theo chuẩn ROUND_HALF_UP, chặn dưới ở 0.0."""
    if not math.isfinite(value) or value <= 0.0:
        return 0.0
    dec = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(dec)


def bytes_to_mb(size_bytes: int) -> float:
    """Quy đổi số byte sang MB hệ nhị phân (1 MB = 1_048_576 byte), làm tròn 2 chữ số thập phân."""
    if size_bytes <= 0:
        return 0.0
    dec = (Decimal(size_bytes) / Decimal(BYTES_PER_MB)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )
    return float(dec)


def resolve_storage_free_bucket(free_bytes: int) -> str:
    """Phân nhóm dung lượng trống cho User Property `storage_free_bucket` khớp `AppUserProperties.kt`."""
    safe_free = max(0, int(free_bytes))
    if safe_free < 2 * BYTES_PER_GB:
        return "<2GB"
    if safe_free < 5 * BYTES_PER_GB:
        return "2_5GB"
    if safe_free <= 15 * BYTES_PER_GB:
        return "5_15GB"
    return ">15GB"


def resolve_storage_used_pct(total_bytes: int, free_bytes: int) -> str:
    """Tính phần trăm bộ nhớ đã dùng làm tròn bậc 10 (HALF_UP) cho `storage_used_pct`."""
    total = int(total_bytes)
    if total <= 0:
        return "0"
    clamped_free = min(max(0, int(free_bytes)), total)
    used = total - clamped_free
    decile = int(
        (Decimal(used) * Decimal(10) / Decimal(total)).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )
    decile = min(max(0, decile), 10)
    return str(decile * 10)


def resolvable_cleaned_delta_bytes(action_source: str, reported_bytes: int) -> int:
    """Tính số byte thực sự được cộng dồn vào `total_cleaned_mb_bucket` theo `CleanedSpacePolicy`."""
    if reported_bytes <= 0:
        return 0
    normalized = (action_source or "").strip().lower()
    if normalized in {"delete", "trash_delete", "compress", "uninstall"}:
        return int(reported_bytes)
    if normalized in {"move_to_trash", "trash_restore"}:
        return 0
    return 0


def resolve_total_cleaned_mb_bucket(total_cleaned_bytes: int) -> str:
    """Phân nhóm tổng dung lượng đã dọn tích lũy cho `total_cleaned_mb_bucket`."""
    total = int(total_cleaned_bytes)
    if total <= 0:
        return "0"
    if total < 100 * BYTES_PER_MB:
        return "<100MB"
    if total < 500 * BYTES_PER_MB:
        return "100_500MB"
    if total <= 2 * BYTES_PER_GB:
        return "500MB_2GB"
    return ">2GB"


def build_feature_simulation(
    feature_name: str,
    action_mode: str,
    compress_quality: str = "balanced",
) -> dict[str, Any]:
    """Sinh hướng dẫn các bước thao tác trên điện thoại và kỳ vọng tracking trực diện cho 1 trong 17 tính năng.

    Tham số `action_mode` hỗ trợ:
    - `scan_has_items`: Mở tính năng trên máy có dữ liệu thật để kiểm tra sự kiện hoàn tất quét
    - `scan_empty`: Mở tính năng trên máy có 0 tệp thuộc loại này để kiểm tra quét rỗng
    - `delete`: Xóa vĩnh viễn tệp/ảnh/video/rác và vào màn hình Success
    - `move_to_trash`: Chuyển tệp/ảnh/video vào Thùng rác và vào màn hình Success
    - `compress`: Nén ảnh/video/tệp ZIP và vào màn hình Compress Success
    - `uninstall`: Gỡ ứng dụng trong App Manager
    """
    if feature_name not in FEATURE_CATALOG:
        raise ValueError(f"Tính năng không thuộc danh sách 17 feature_name: {feature_name}")

    meta = FEATURE_CATALOG[feature_name]
    is_dual = feature_name in DUAL_EMISSION_FEATURES
    is_newly_added = feature_name in NEWLY_ADDED_FUNNEL_FEATURES
    compress_mode = meta.get("compress_mode")

    steps: list[str] = []
    expected_events: list[dict[str, Any]] = []
    notes: list[str] = []

    if is_newly_added:
        notes.append(
            f"Lưu ý: `{feature_name}` thuộc nhóm 5 công cụ File Explorer vừa được bổ sung đồng bộ đầy đủ "
            "`feature_scan_complete` + `feature_action_complete`."
        )

    if action_mode == "scan_has_items":
        steps = [
            f"Đảm bảo trên thiết bị đang có ít nhất 1 mục dữ liệu thật cho `{meta['label']}`.",
            "Bấm nút `Đánh dấu mốc & Bắt đầu test` trên Tool QA (hoặc xóa bộ đệm Logcat).",
            f"Trên điện thoại, đi tới: {meta['entry_path']}.",
            "Chờ quá trình quét hoàn tất và màn hình danh sách kết quả (Results) hiển thị đầy đủ.",
            "Thử xoay màn hình hoặc tắt/bật màn hình tại trang Results để chắc chắn sự kiện quét KHÔNG bị bắn lặp lần 2.",
        ]
        expected_events.append(
            {
                "event_name": "feature_scan_complete",
                "description": "Bắn đúng 1 lần khi màn Results tải xong danh sách (> 0 mục).",
                "expected_params": {
                    "feature_name": feature_name,
                    "items_found": ">= 1 (Int)",
                    "size_found_mb": ">= 0.0 (Double)",
                    "scan_duration_sec": ">= 0.0 (Double, bằng 0.0 nếu đã quét nền sẵn)",
                },
                "match_rule": {
                    "record_type": "event",
                    "name": "feature_scan_complete",
                    "equals": {"feature_name": feature_name},
                    "int_min": {"items_found": 1},
                },
            }
        )
        expected_events.append(
            {
                "event_name": "scan_result_param",
                "description": "Sự kiện MO bổ sung bắn song song cùng `feature_scan_complete`.",
                "expected_params": {
                    "feature_name": feature_name,
                    "item_count": ">= 1 (Int)",
                    "found_mb": ">= 0.0 (Double)",
                },
                "match_rule": {
                    "record_type": "event",
                    "name": "scan_result_param",
                    "equals": {"feature_name": feature_name},
                    "int_min": {"item_count": 1},
                },
            }
        )
        if is_dual:
            expected_events.append(
                {
                    "event_name": "category_cleaner_action",
                    "description": "Phát đồng thời (Dual-Emission) bước `result_show` cho nhóm Category Cleaner.",
                    "expected_params": {
                        "category_type": feature_name,
                        "step": "result_show",
                        "items_count": ">= 1 (Int)",
                        "size_mb": ">= 0.0 (Double)",
                    },
                    "match_rule": {
                        "record_type": "event",
                        "name": "category_cleaner_action",
                        "equals": {"category_type": feature_name, "step": "result_show"},
                        "int_min": {"items_count": 1},
                    },
                }
            )
    elif action_mode == "scan_empty":
        steps = [
            f"Chuẩn bị thiết bị không có mục dữ liệu nào cho `{meta['label']}` (0 tệp nguồn, KHÔNG phải do gõ ô tìm kiếm).",
            "Bấm nút `Đánh dấu mốc & Bắt đầu test` trên Tool QA.",
            f"Trên điện thoại, mở: {meta['entry_path']}.",
            "Quan sát màn hình chuyển sang trạng thái Empty / No Files.",
        ]
        expected_events.append(
            {
                "event_name": "feature_scan_complete",
                "description": "Vẫn bắn đúng 1 lần với `items_found = 0` và `size_found_mb = 0.0`.",
                "expected_params": {
                    "feature_name": feature_name,
                    "items_found": "0",
                    "size_found_mb": "0.0",
                    "scan_duration_sec": ">= 0.0",
                },
                "match_rule": {
                    "record_type": "event",
                    "name": "feature_scan_complete",
                    "equals": {"feature_name": feature_name, "items_found": "0"},
                },
            }
        )
        expected_events.append(
            {
                "event_name": "scan_result_param",
                "description": "Sự kiện MO bổ sung bắn song song khi quét ra 0 mục.",
                "expected_params": {
                    "feature_name": feature_name,
                    "item_count": "0",
                    "found_mb": "0.0",
                },
                "match_rule": {
                    "record_type": "event",
                    "name": "scan_result_param",
                    "equals": {"feature_name": feature_name, "item_count": "0"},
                },
            }
        )
        if is_dual:
            expected_events.append(
                {
                    "event_name": "category_cleaner_action",
                    "description": "Phát đồng thời bước `empty_show` với `items_count = 0` và `size_mb = 0.0`.",
                    "expected_params": {
                        "category_type": feature_name,
                        "step": "empty_show",
                        "items_count": "0",
                        "size_mb": "0.0",
                    },
                    "match_rule": {
                        "record_type": "event",
                        "name": "category_cleaner_action",
                        "equals": {
                            "category_type": feature_name,
                            "step": "empty_show",
                            "items_count": "0",
                        },
                    },
                }
            )
    else:
        effective_quality = "none"
        if action_mode == "compress":
            if compress_mode == "zip":
                effective_quality = "none"
                notes.append(
                    f"`{feature_name}` nén định dạng ZIP không chọn mức chất lượng ảnh/video, nên `compress_quality` bắt buộc là `none`."
                )
            else:
                effective_quality = (
                    compress_quality
                    if compress_quality in {"light", "balanced", "maximum"}
                    else "balanced"
                )

        action_vi_map = {
            "delete": "chọn ít nhất 1 mục rồi bấm nút `Delete` -> xác nhận xóa (cấp quyền hệ thống / đóng quảng cáo nếu có) để vào màn `Delete Success`",
            "move_to_trash": "chọn ít nhất 1 mục rồi bấm nút `Move to Trash` / `Recycle Bin` -> chờ hoàn tất vào màn `Move Success`",
            "compress": (
                f"chọn mục cần nén -> mở màn xem trước (Preview){'' if effective_quality == 'none' else f', chọn mức chất lượng `{effective_quality}`'} "
                "-> bấm `Compress now` -> chờ hoàn tất vào màn `Compress Success`"
            ),
            "uninstall": "chọn 1 ứng dụng không dùng trong danh sách -> bấm `Uninstall` -> xác nhận gỡ cài đặt trên hộp thoại hệ thống để quay về màn kết quả",
        }
        action_desc = action_vi_map.get(action_mode, action_mode)

        steps = [
            f"Mở `{meta['label']}` ({meta['entry_path']}) trên máy có dữ liệu test an toàn.",
            "Bấm nút `Đánh dấu mốc & Bắt đầu test` trên Tool QA ngay trước khi thực hiện hành động.",
            f"Trên điện thoại, {action_desc}.",
            "Kiểm tra sự kiện hoàn tất chỉ bắn ĐÚNG 1 LẦN (kể cả khi có hộp thoại quyền MediaStore hoặc quảng cáo Interstitial xen giữa).",
        ]

        expected_events.append(
            {
                "event_name": "feature_action_complete",
                "description": f"Bắn đúng 1 lần khi hoàn tất `{action_mode}` trên `{feature_name}`.",
                "expected_params": {
                    "feature_name": feature_name,
                    "action_type": action_mode,
                    "items_processed": ">= 1 (Int)",
                    "space_saved_mb": ">= 0.0 (Double)",
                    "compress_quality": effective_quality,
                },
                "match_rule": {
                    "record_type": "event",
                    "name": "feature_action_complete",
                    "equals": {
                        "feature_name": feature_name,
                        "action_type": action_mode,
                        "compress_quality": effective_quality,
                    },
                    "int_min": {"items_processed": 1},
                },
            }
        )

        if action_mode == "compress":
            expected_events.append(
                {
                    "event_name": "compress_success_param",
                    "description": "Sự kiện MO bổ sung đo dung lượng trước & sau nén (`before_mb`, `after_mb`, `quality`).",
                    "expected_params": {
                        "feature_name": feature_name,
                        "before_mb": ">= 0.0 (Double)",
                        "after_mb": ">= 0.0 (Double)",
                        "quality": effective_quality,
                    },
                    "match_rule": {
                        "record_type": "event",
                        "name": "compress_success_param",
                        "equals": {
                            "feature_name": feature_name,
                            "quality": effective_quality,
                        },
                    },
                }
            )
        else:
            expected_events.append(
                {
                    "event_name": "clean_success_param",
                    "description": f"Sự kiện MO bổ sung bắn song song khi hoàn tất `{action_mode}`.",
                    "expected_params": {
                        "feature_name": feature_name,
                        "item_count": ">= 1 (Int)",
                        "freed_mb": ">= 0.0 (Double)",
                    },
                    "match_rule": {
                        "record_type": "event",
                        "name": "clean_success_param",
                        "equals": {"feature_name": feature_name},
                        "int_min": {"item_count": 1},
                    },
                }
            )

        if is_dual and action_mode in {"delete", "move_to_trash", "compress"}:
            if action_mode == "compress" and compress_mode in {"media", "zip"}:
                notes.append(
                    "Khi qua màn hình cấu hình nén (Preview), app cũng sẽ bắn thêm `category_cleaner_action` với `step = preview_show`."
                )
            expected_events.append(
                {
                    "event_name": "category_cleaner_action",
                    "description": "Phát đồng thời (Dual-Emission) bước `action_success` trên màn Success.",
                    "expected_params": {
                        "category_type": feature_name,
                        "step": "action_success",
                        "items_count": ">= 1 (Int)",
                        "size_mb": ">= 0.0 (Double)",
                    },
                    "match_rule": {
                        "record_type": "event",
                        "name": "category_cleaner_action",
                        "equals": {
                            "category_type": feature_name,
                            "step": "action_success",
                        },
                        "int_min": {"items_count": 1},
                    },
                }
            )

        if action_mode == "move_to_trash":
            notes.append(
                "Quy tắc cộng dồn: `Move to Trash` CHƯA xóa thật khỏi bộ nhớ máy nên User Property `total_cleaned_mb_bucket` KHÔNG được tăng ở bước này."
            )
        else:
            notes.append(
                "Quy tắc cộng dồn: Dung lượng thực giải phóng được cộng đúng 1 lần duy nhất vào `total_cleaned_mb_bucket` (nếu vượt qua ranh giới mốc 0 / 100MB / 500MB / 2GB sẽ thấy dòng `setUserProperty: total_cleaned_mb_bucket = ...`)."
            )

    return {
        "feature_name": feature_name,
        "feature_label": meta["label"],
        "action_mode": action_mode,
        "is_dual_emission": is_dual,
        "is_newly_added": is_newly_added,
        "steps": steps,
        "expected_events": expected_events,
        "notes": notes,
    }


QA_SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "up_01_cold_start",
        "group": "A. 7 User Properties",
        "title": "A1. Mở app từ trạng thái lạnh (Splash -> Home) đồng bộ đủ 7 User Properties",
        "target": "storage_free_bucket, storage_used_pct, perm_all_files, perm_media, perm_notification, user_tier, total_cleaned_mb_bucket",
        "steps": [
            "Đóng hoàn toàn ứng dụng Phone Cleaner khỏi đa nhiệm (Force Stop / vuốt tắt app).",
            "Bấm `Đánh dấu mốc & Bắt đầu test` trên Tool QA.",
            "Mở ứng dụng Phone Cleaner, chờ chạy qua màn Splash vào tới màn Home.",
            "Đối chiếu giá trị 7 User Properties hiển thị ở tab `7 User Properties & Máy Tính Bucket` với thông số bộ nhớ & quyền thực tế của máy.",
        ],
        "expected_summary": "Xuất hiện đủ 7 dòng `setUserProperty` hợp lệ khớp dung lượng máy, trạng thái 3 quyền, gói Adapty và mốc đã dọn tích lũy.",
        "notes": [
            "Dùng công cụ `Máy Tính Nhẩm Bucket` ở cột phải (nhập Tổng GB và Trống GB của máy test) để biết chính xác giá trị `storage_free_bucket` và `storage_used_pct` mong đợi."
        ],
        "match_rules": [
            {"label": "Đồng bộ storage_free_bucket", "record_type": "user_property", "name": "storage_free_bucket"},
            {"label": "Đồng bộ storage_used_pct", "record_type": "user_property", "name": "storage_used_pct"},
            {"label": "Đồng bộ perm_all_files", "record_type": "user_property", "name": "perm_all_files"},
            {"label": "Đồng bộ perm_media", "record_type": "user_property", "name": "perm_media"},
            {"label": "Đồng bộ perm_notification", "record_type": "user_property", "name": "perm_notification"},
            {"label": "Đồng bộ user_tier", "record_type": "user_property", "name": "user_tier"},
            {"label": "Đồng bộ total_cleaned_mb_bucket", "record_type": "user_property", "name": "total_cleaned_mb_bucket"},
        ],
    },
    {
        "id": "up_02_permission_toggle",
        "group": "A. 7 User Properties",
        "title": "A2. Thay đổi quyền hệ thống (All Files / Media / Notification) rồi quay lại Home",
        "target": "perm_all_files, perm_media, perm_notification",
        "steps": [
            "Đang ở màn Home của Phone Cleaner, bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Mở Cài đặt hệ thống của ứng dụng (App Info -> Permissions), đổi trạng thái 1 quyền (ví dụ tắt/bật Notification hoặc chuyển Ảnh & Video sang `Ask every time` / `Allow limited access` / `Allow all`).",
            "Quay trở lại màn hình Home của Phone Cleaner.",
            "Chuyển qua lại giữa các tab bên trong app mà KHÔNG đổi quyền một lần nữa để kiểm tra app không bắn lặp cùng một giá trị cũ.",
        ],
        "expected_summary": "User Property của quyền vừa đổi cập nhật ngay sang giá trị mới khi ON_RESUME và không bắn lặp lại nếu giữ nguyên.",
        "notes": [
            "Trên Android 13+, nếu chọn 'Chỉ cho phép một số ảnh/video' thì `perm_media` phải mang giá trị `limited`."
        ],
        "match_rules": [
            {
                "label": "Có ít nhất 1 cập nhật perm_all_files / perm_media / perm_notification hợp lệ",
                "record_type": "user_property",
                "name_in": ["perm_all_files", "perm_media", "perm_notification"],
            }
        ],
    },
    {
        "id": "up_03_move_to_trash_no_bucket",
        "group": "A. 7 User Properties",
        "title": "A3. Kiểm tra Move to Trash KHÔNG cộng dồn vào total_cleaned_mb_bucket",
        "target": "total_cleaned_mb_bucket + feature_action_complete(move_to_trash)",
        "steps": [
            "Ghi nhớ giá trị `total_cleaned_mb_bucket` hiện tại (hoặc dùng bản cài mới đang ở mốc `0` với file > 1MB).",
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Vào `Similar Photos` hoặc `Image Category`, chọn 1 ảnh và bấm `Move to Trash` / `Recycle Bin` cho tới màn `Move Success`.",
        ],
        "expected_summary": "Bắn `feature_action_complete` với `action_type = move_to_trash`, nhưng `total_cleaned_mb_bucket` giữ nguyên (không tăng từ `0` lên `<100MB`).",
        "notes": [
            "Mục đích nghiệp vụ: tránh cộng trùng 2 lần khi người dùng vào Thùng rác xóa vĩnh viễn sau đó."
        ],
        "match_rules": [
            {
                "label": "Bắn feature_action_complete (action_type = move_to_trash, compress_quality = none)",
                "record_type": "event",
                "name": "feature_action_complete",
                "equals": {"action_type": "move_to_trash", "compress_quality": "none"},
            },
            {
                "label": "Không được tăng total_cleaned_mb_bucket sau thao tác Move to Trash",
                "forbid_record_type": "user_property",
                "forbid_name": "total_cleaned_mb_bucket",
            },
        ],
    },
    {
        "id": "up_04_real_clean_updates_bucket",
        "group": "A. 7 User Properties",
        "title": "A4. Xóa trực tiếp / Nén / Xóa trong Trash làm tăng total_cleaned_mb_bucket đúng mốc",
        "target": "total_cleaned_mb_bucket (0 -> <100MB -> 100_500MB...)",
        "steps": [
            "Trên bản cài mới (`total_cleaned_mb_bucket = 0`), chuẩn bị 1 tệp/ảnh test an toàn để xóa vĩnh viễn.",
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Thực hiện `Delete` trực tiếp (hoặc vào `Trash` bấm `Delete` vĩnh viễn) hoàn tất tới màn `Success`.",
        ],
        "expected_summary": "Khi tổng dung lượng giải phóng thực vượt mốc 0 byte (nhỏ hơn 100MB), `setUserProperty: total_cleaned_mb_bucket = <100MB` xuất hiện đúng 1 lần.",
        "notes": [
            "Ngay cả trên các màn phát kép như `Image Category` hay `Screenshot`, số byte chỉ được cộng 1 lần duy nhất nhờ `dedupToken`."
        ],
        "match_rules": [
            {
                "label": "Cập nhật User Property total_cleaned_mb_bucket sang mốc > 0",
                "record_type": "user_property",
                "name": "total_cleaned_mb_bucket",
                "value_in": ["<100MB", "100_500MB", "500MB_2GB", ">2GB"],
            }
        ],
    },
    {
        "id": "quota_01_photo_limit_reached",
        "group": "B. Quota Gate (Monetization)",
        "title": "B1. Chạm hạn mức xóa ảnh miễn phí (Similar / Duplicate / Blurry) & các nút trên Dialog",
        "target": "quota_limit_reached + quota_dialog_action",
        "steps": [
            "Đảm bảo tài khoản đang ở gói `free`.",
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Vào `Similar Photos` (hoặc `Duplicate Photos` / `Blurry Photos`), chọn số lượng ảnh lớn hơn hạn mức miễn phí còn lại (`selected_count > remaining_quota`) rồi bấm `Delete` để mở `PhotoQuotaDialog`.",
            "Trên Dialog Quota, bấm đóng (`X` / `Maybe later`) hoặc `Watch Ad` hoặc `Upgrade Pro`.",
        ],
        "expected_summary": "Khi Dialog hiện ra: bắn đúng 1 `quota_limit_reached`. Khi chọn nút: bắn đúng 1 `quota_dialog_action` với `action` tương ứng (`close` / `watch_ad` / `upgrade_pro`).",
        "notes": [
            "Test âm tính: Mở lại Dialog Quota và bấm nút xóa một phần trong hạn mức (`Delete only X photos`) -> KHÔNG được bắn `quota_dialog_action`."
        ],
        "match_rules": [
            {
                "label": "Bắn quota_limit_reached cho tính năng ảnh",
                "record_type": "event",
                "name": "quota_limit_reached",
                "in_set": {"feature": ["similar_photos", "duplicate_photos", "blurry_photos"]},
            },
            {
                "label": "Bắn quota_dialog_action (watch_ad / upgrade_pro / close)",
                "record_type": "event",
                "name": "quota_dialog_action",
                "in_set": {"action": ["watch_ad", "upgrade_pro", "close"]},
            },
        ],
    },
    {
        "id": "quota_02_video_max_quality",
        "group": "B. Quota Gate (Monetization)",
        "title": "B2. Chọn chất lượng nén Maximum bị khóa trong Video Compressor",
        "target": "quota_limit_reached(video_max_quality) + quota_dialog_action(video_max_quality)",
        "steps": [
            "Đảm bảo tài khoản `free` chưa mở khóa mức nén Maximum.",
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Vào `File Explorer -> Video Compressor`, chọn 1 video sang màn Preview, chạm chọn mức chất lượng `Maximum` để bật `VideoMaxAccessDialog`.",
            "Chọn `Watch Ad`, `Upgrade Pro` hoặc đóng hộp thoại.",
        ],
        "expected_summary": "`quota_limit_reached` và `quota_dialog_action` đều có `feature = video_max_quality` và `remaining_quota = 0`.",
        "notes": [],
        "match_rules": [
            {
                "label": "Bắn quota_limit_reached (feature = video_max_quality, remaining_quota = 0)",
                "record_type": "event",
                "name": "quota_limit_reached",
                "equals": {"feature": "video_max_quality", "remaining_quota": "0"},
            },
            {
                "label": "Bắn quota_dialog_action (feature = video_max_quality, remaining_quota = 0)",
                "record_type": "event",
                "name": "quota_dialog_action",
                "equals": {"feature": "video_max_quality", "remaining_quota": "0"},
            },
        ],
    },
    {
        "id": "funnel_01_image_category_dual",
        "group": "C. Feature Funnel (17 Tính năng)",
        "title": "C1. Kiểm tra luồng Image Category bắn đủ feature_scan_complete & feature_action_complete",
        "target": "feature_scan_complete + feature_action_complete + category_cleaner_action (image_category)",
        "steps": [
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Vào `File Explorer -> Image Category`, chờ danh sách ảnh hiển thị.",
            "Chọn 1 ảnh test an toàn -> thực hiện `Delete` (hoặc `Move to Trash` / `Compress`) cho tới màn `Success`.",
        ],
        "expected_summary": "Tại màn Results bắn cặp `feature_scan_complete` + `category_cleaner_action(result_show)`. Tại màn Success bắn cặp `feature_action_complete(feature_name=image_category)` + `category_cleaner_action(action_success)` đúng 1 lần.",
        "notes": [
            "Đây là luồng từng được báo thiếu `feature_action_complete` trước khi đồng bộ 17 tính năng — cần kiểm tra cả nhánh Delete, Move to Trash và Compress."
        ],
        "match_rules": [
            {
                "label": "Bắn feature_scan_complete (feature_name = image_category)",
                "record_type": "event",
                "name": "feature_scan_complete",
                "equals": {"feature_name": "image_category"},
            },
            {
                "label": "Bắn feature_action_complete (feature_name = image_category)",
                "record_type": "event",
                "name": "feature_action_complete",
                "equals": {"feature_name": "image_category"},
            },
            {
                "label": "Bắn category_cleaner_action (category_type = image_category, step = action_success)",
                "record_type": "event",
                "name": "category_cleaner_action",
                "equals": {"category_type": "image_category", "step": "action_success"},
            },
        ],
    },
    {
        "id": "funnel_02_newly_added_categories",
        "group": "C. Feature Funnel (17 Tính năng)",
        "title": "C2. Kiểm tra File Category & Video Category (Delete / Move to Trash / Compress)",
        "target": "file_category (compress_quality=none khi nén ZIP) & video_category (light/balanced/maximum)",
        "steps": [
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Vào `File Category`, chọn 1 tệp -> bấm `Compress` tạo file ZIP tới màn `Compress Success`.",
            "Quay ra `File Explorer -> Video Category`, chọn 1 video ngắn -> bấm `Compress` (mức Balanced) tới màn `Compress Success`.",
        ],
        "expected_summary": "`file_category` bắn `feature_action_complete` với `compress_quality = none`; `video_category` bắn `feature_action_complete` với `compress_quality = balanced`.",
        "notes": [
            "Bạn cũng có thể chuyển sang tab `Chọn Trực Diện 17 Tính Năng` ở cột trái để test riêng lẻ từng công cụ còn lại."
        ],
        "match_rules": [
            {
                "label": "File Category nén ZIP: feature_action_complete (compress_quality = none)",
                "record_type": "event",
                "name": "feature_action_complete",
                "equals": {
                    "feature_name": "file_category",
                    "action_type": "compress",
                    "compress_quality": "none",
                },
            },
            {
                "label": "Video Category nén media: feature_action_complete (action_type = compress)",
                "record_type": "event",
                "name": "feature_action_complete",
                "equals": {"feature_name": "video_category", "action_type": "compress"},
                "in_set": {"compress_quality": ["light", "balanced", "maximum"]},
            },
        ],
    },
    {
        "id": "funnel_03_audio_branching",
        "group": "C. Feature Funnel (17 Tính năng)",
        "title": "C3. Kiểm tra phân nhánh Duplicate Audio vs Audio Manager trên màn Success dùng chung",
        "target": "duplicate_audio vs audio_manager",
        "steps": [
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Vào `File Explorer -> Duplicate Audio`, xóa hoặc chuyển thùng rác 1 file âm thanh trùng tới màn `Success`.",
            "Quay lại `File Explorer -> Audio Manager`, xóa hoặc chuyển thùng rác 1 file âm thanh tới màn `Success`.",
        ],
        "expected_summary": "Dù dùng chung `DuplicateAudioSuccessFragment`, lượt 1 phải ghi `feature_name = duplicate_audio` và lượt 2 phải ghi `feature_name = audio_manager`.",
        "notes": [],
        "match_rules": [
            {
                "label": "Bắn feature_action_complete cho duplicate_audio",
                "record_type": "event",
                "name": "feature_action_complete",
                "equals": {"feature_name": "duplicate_audio"},
            },
            {
                "label": "Bắn feature_action_complete cho audio_manager",
                "record_type": "event",
                "name": "feature_action_complete",
                "equals": {"feature_name": "audio_manager"},
            },
        ],
    },
    {
        "id": "funnel_04_anti_duplicate_ad_perm",
        "group": "C. Feature Funnel (17 Tính năng)",
        "title": "C4. Kiểm tra chống bắn trùng khi có hộp thoại quyền MediaStore & quảng cáo Interstitial",
        "target": "Không có cảnh báo BẮN TRÙNG (DUPLICATE) trên toàn bộ luồng",
        "steps": [
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Vào một công cụ ảnh/video (ví dụ `Similar Photos` hoặc `Screenshot`), chọn 1 ảnh và bấm `Delete`.",
            "Khi hộp thoại xin quyền xóa của Android (`Allow Phone Cleaner to delete this photo?`) và quảng cáo `OperationInterstitial` xuất hiện, chấp nhận quyền và đóng quảng cáo để vào màn `Success`.",
            "Xoay ngang/dọc màn hình 1 lần tại màn `Success`.",
        ],
        "expected_summary": "`feature_scan_complete` và `feature_action_complete` mỗi sự kiện chỉ xuất hiện ĐÚNG 1 LẦN, không có thẻ cảnh báo `DUPLICATE`.",
        "notes": [],
        "match_rules": [
            {
                "label": "Có sự kiện feature_action_complete hợp lệ",
                "record_type": "event",
                "name": "feature_action_complete",
            }
        ],
    },
    {
        "id": "funnel_05_mo_three_param_events",
        "group": "C. Feature Funnel (17 Tính năng)",
        "title": "C5. [MO Bổ Sung] Kiểm tra bộ 3 scan_result_param, clean_success_param & compress_success_param",
        "target": "scan_result_param + clean_success_param + compress_success_param (before_mb, after_mb, quality)",
        "steps": [
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Vào 1 tính năng có cả Xóa và Nén (ví dụ `Similar Photos`, `Screenshot` hoặc `Image Category`) -> chờ quét xong màn Results.",
            "Chọn 1 ảnh test an toàn -> bấm `Delete` (hoặc `Move to Trash`) tới màn `Success`.",
            "Quay lại chọn 1 ảnh khác -> vào `Compress` -> bấm `Compress now` tới màn `Compress Success`.",
        ],
        "expected_summary": "Quét xong bắn `scan_result_param`; xóa/chuyển thùng rác bắn `clean_success_param`; nén xong bắn `compress_success_param` có đủ `before_mb`, `after_mb`, `quality`.",
        "notes": [
            "Với 4 tính năng nén ZIP (`file_compressor`, `file_category`, `large_files`, `duplicate_files`), tham số `quality` trên `compress_success_param` bắt buộc bằng `none`."
        ],
        "match_rules": [
            {
                "label": "Bắn scan_result_param hợp lệ (feature_name, item_count, found_mb)",
                "record_type": "event",
                "name": "scan_result_param",
            },
            {
                "label": "Bắn clean_success_param hợp lệ (feature_name, item_count, freed_mb)",
                "record_type": "event",
                "name": "clean_success_param",
            },
            {
                "label": "Bắn compress_success_param hợp lệ (feature_name, before_mb, after_mb, quality)",
                "record_type": "event",
                "name": "compress_success_param",
            },
        ],
    },
    {
        "id": "cat_01_device_status",
        "group": "D. Category Cleaner & Case Âm Tính",
        "title": "D1. Kiểm tra Device Status bắn scan_start và result_show với items_count = 0, size_mb = 0.0",
        "target": "category_cleaner_action (category_type = device_status)",
        "steps": [
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Mở tính năng `Device Status` (Kiểm tra tình trạng thiết bị / RAM / Pin / Bộ nhớ).",
            "Chờ hiệu ứng quét hoàn tất để hiển thị màn tổng quan kết quả.",
        ],
        "expected_summary": "Bắn `category_cleaner_action` bước `scan_start` và `result_show` với `category_type = device_status`, cả hai đều có `items_count = 0` và `size_mb = 0.0`.",
        "notes": [],
        "match_rules": [
            {
                "label": "Bắn category_cleaner_action (device_status, step = result_show, items_count = 0)",
                "record_type": "event",
                "name": "category_cleaner_action",
                "equals": {
                    "category_type": "device_status",
                    "step": "result_show",
                    "items_count": "0",
                },
            }
        ],
    },
    {
        "id": "cat_02_search_filter_not_empty_show",
        "group": "D. Category Cleaner & Case Âm Tính",
        "title": "D2. [Case Âm Tính] Gõ từ khóa tìm kiếm không khớp trong File Category / Audio Manager",
        "target": "CategoryInlineEmptyGuard — KHÔNG bắn nhầm step = empty_show",
        "steps": [
            "Trên thiết bị CÓ tệp tin/âm thanh, mở `File Category` (hoặc `Audio Manager`) và chờ danh sách tải xong.",
            "Bấm `Đánh dấu mốc & Bắt đầu test`.",
            "Chạm vào ô tìm kiếm và gõ một chuỗi ký tự ngẫu nhiên không khớp tệp nào (ví dụ `zzzz_khong_ton_tai_999`).",
            "Quan sát giao diện hiện thông báo không tìm thấy kết quả lọc.",
        ],
        "expected_summary": "Tuyệt đối KHÔNG được bắn `category_cleaner_action(step = empty_show)` (chỉ được phép bắn `file_category_no_file_found_show` của Phase 2 nếu ở File Category).",
        "notes": [
            "`step = empty_show` chỉ dành riêng cho trường hợp tổng tệp nguồn trên máy sau khi quét thực sự bằng `0`."
        ],
        "match_rules": [
            {
                "label": "Hiển thị trạng thái không khớp bộ lọc (file_category_no_file_found_show / audio_manager_no_file_found_show / video_cate_no_file_found_show)",
                "record_type": "event",
                "name_in": [
                    "file_category_no_file_found_show",
                    "audio_manager_no_file_found_show",
                    "video_cate_no_file_found_show",
                ],
            },
            {
                "label": "Không được bắn category_cleaner_action (step = empty_show) khi đang lọc tìm kiếm",
                "forbid_record_type": "event",
                "forbid_name": "category_cleaner_action",
                "forbid_equals": {"step": "empty_show"},
            },
        ],
    },
]


DEMO_LOG_SAMPLE: str = """12-09 16:10:01.102 D/TESTERCHECKTRACKING(21450): setUserProperty: storage_free_bucket = 5_15GB
12-09 16:10:01.105 D/TESTERCHECKTRACKING(21450): setUserProperty: storage_used_pct = 80
12-09 16:10:01.108 D/TESTERCHECKTRACKING(21450): setUserProperty: perm_all_files = true
12-09 16:10:01.110 D/TESTERCHECKTRACKING(21450): setUserProperty: perm_media = full
12-09 16:10:01.112 D/TESTERCHECKTRACKING(21450): setUserProperty: perm_notification = true
12-09 16:10:01.115 D/TESTERCHECKTRACKING(21450): setUserProperty: user_tier = free
12-09 16:10:01.118 D/TESTERCHECKTRACKING(21450): setUserProperty: total_cleaned_mb_bucket = 0
12-09 16:10:08.420 D/TESTERCHECKTRACKING(21450): logEvent: file_explorer_item_click_param (item_name : image_category)
12-09 16:10:08.610 D/TESTERCHECKTRACKING(21450): logEvent: category_cleaner_action (category_type : image_category) (step : result_show) (items_count : 24) (size_mb : 48.65)
12-09 16:10:08.612 D/TESTERCHECKTRACKING(21450): logEvent: feature_scan_complete (feature_name : image_category) (items_found : 24) (size_found_mb : 48.65) (scan_duration_sec : 0.42)
12-09 16:10:08.613 D/TESTERCHECKTRACKING(21450): logEvent: scan_result_param (feature_name : image_category) (item_count : 24) (found_mb : 48.65)
12-09 16:10:15.200 D/TESTERCHECKTRACKING(21450): logEvent: image_category_delete_tap
12-09 16:10:18.930 D/TESTERCHECKTRACKING(21450): logEvent: feature_action_complete (feature_name : image_category) (action_type : delete) (items_processed : 3) (space_saved_mb : 6.4) (compress_quality : none)
12-09 16:10:18.931 D/TESTERCHECKTRACKING(21450): logEvent: clean_success_param (feature_name : image_category) (item_count : 3) (freed_mb : 6.4)
12-09 16:10:18.932 D/TESTERCHECKTRACKING(21450): logEvent: category_cleaner_action (category_type : image_category) (step : action_success) (items_count : 3) (size_mb : 6.4)
12-09 16:10:18.935 D/TESTERCHECKTRACKING(21450): setUserProperty: total_cleaned_mb_bucket = <100MB
12-09 16:10:22.400 D/TESTERCHECKTRACKING(21450): logEvent: feature_action_complete (feature_name : image_category) (action_type : compress) (items_processed : 2) (space_saved_mb : 3.1) (compress_quality : balanced)
12-09 16:10:22.402 D/TESTERCHECKTRACKING(21450): logEvent: compress_success_param (feature_name : image_category) (before_mb : 5.2) (after_mb : 2.1) (quality : balanced)
12-09 16:10:25.100 D/TESTERCHECKTRACKING(21450): logEvent: quota_limit_reached (feature : similar_photos) (selected_count : 8) (remaining_quota : 3)
12-09 16:10:28.450 D/TESTERCHECKTRACKING(21450): logEvent: quota_dialog_action (feature : similar_photos) (action : watch_ad) (remaining_quota : 3)
12-09 16:10:35.100 D/TESTERCHECKTRACKING(21450): logEvent: feature_scan_complete (feature_name : similar_photos) (items_found : 12) (size_found_mb : 19.5) (scan_duration_sec : 1.15)
12-09 16:10:35.650 D/TESTERCHECKTRACKING(21450): logEvent: feature_scan_complete (feature_name : similar_photos) (items_found : 12) (size_found_mb : 19.5) (scan_duration_sec : 1.15)
12-09 16:10:42.000 D/TESTERCHECKTRACKING(21450): logEvent: feature_action_complete (feature_name : file_category) (action_type : compress) (items_processed : 2) (space_saved_mb : 1.2) (compress_quality : balanced)
"""
