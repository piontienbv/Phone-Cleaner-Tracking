import unittest

from qa_tool.spec_v104 import (
    BYTES_PER_GB,
    BYTES_PER_MB,
    CATEGORY_CLEANER_STEPS,
    CATEGORY_CLEANER_TYPES,
    DEMO_LOG_SAMPLE,
    DUAL_EMISSION_FEATURES,
    EVENTS_SPEC,
    FEATURE_ACTION_TYPES,
    FEATURE_FUNNEL_NAMES,
    MEDIA_COMPRESS_FEATURES,
    NEWLY_ADDED_FUNNEL_FEATURES,
    QA_SCENARIOS,
    QUOTA_DIALOG_ACTIONS,
    QUOTA_FEATURES,
    USER_PROPERTIES_SPEC,
    ZIP_COMPRESS_FEATURES,
    build_feature_simulation,
    bytes_to_mb,
    resolvable_cleaned_delta_bytes,
    resolve_storage_free_bucket,
    resolve_storage_used_pct,
    resolve_total_cleaned_mb_bucket,
    round_two_decimals,
)


class SpecAndCalculatorTest(unittest.TestCase):
    """Kiểm thử đặc tả Ver 1.0.4, công thức nhị phân và bộ sinh kịch bản trực diện."""

    def test_v104_catalog_completeness(self) -> None:
        self.assertEqual(7, len(USER_PROPERTIES_SPEC))
        self.assertEqual(
            {
                "storage_free_bucket",
                "storage_used_pct",
                "perm_all_files",
                "perm_media",
                "perm_notification",
                "user_tier",
                "total_cleaned_mb_bucket",
            },
            set(USER_PROPERTIES_SPEC.keys()),
        )
        self.assertEqual(8, len(EVENTS_SPEC))
        self.assertEqual(
            {
                "quota_limit_reached",
                "quota_dialog_action",
                "feature_scan_complete",
                "feature_action_complete",
                "category_cleaner_action",
                "scan_result_param",
                "clean_success_param",
                "compress_success_param",
            },
            set(EVENTS_SPEC.keys()),
        )
        self.assertEqual(17, len(FEATURE_FUNNEL_NAMES))
        for newly_added in (
            "file_category",
            "image_category",
            "video_category",
            "duplicate_audio",
            "audio_manager",
        ):
            self.assertIn(newly_added, FEATURE_FUNNEL_NAMES)
            self.assertIn(newly_added, NEWLY_ADDED_FUNNEL_FEATURES)

        self.assertEqual(
            {
                "screenshot",
                "file_category",
                "image_category",
                "video_category",
                "duplicate_audio",
                "audio_manager",
            },
            set(DUAL_EMISSION_FEATURES),
        )
        self.assertEqual(7, len(CATEGORY_CLEANER_TYPES))
        self.assertEqual(5, len(CATEGORY_CLEANER_STEPS))
        self.assertEqual(5, len(QUOTA_FEATURES))
        self.assertEqual(3, len(QUOTA_DIALOG_ACTIONS))
        self.assertEqual(4, len(FEATURE_ACTION_TYPES))
        self.assertGreaterEqual(len(QA_SCENARIOS), 12)
        self.assertIn("TESTERCHECKTRACKING", DEMO_LOG_SAMPLE)

    def test_storage_free_bucket_binary_boundaries(self) -> None:
        self.assertEqual("<2GB", resolve_storage_free_bucket(-100))
        self.assertEqual("<2GB", resolve_storage_free_bucket(0))
        self.assertEqual("<2GB", resolve_storage_free_bucket(2 * BYTES_PER_GB - 1))
        self.assertEqual("2_5GB", resolve_storage_free_bucket(2 * BYTES_PER_GB))
        self.assertEqual("2_5GB", resolve_storage_free_bucket(5 * BYTES_PER_GB - 1))
        self.assertEqual("5_15GB", resolve_storage_free_bucket(5 * BYTES_PER_GB))
        self.assertEqual("5_15GB", resolve_storage_free_bucket(15 * BYTES_PER_GB))
        self.assertEqual(">15GB", resolve_storage_free_bucket(15 * BYTES_PER_GB + 1))

    def test_storage_used_pct_half_up_deciles(self) -> None:
        self.assertEqual("0", resolve_storage_used_pct(0, 0))
        self.assertEqual("0", resolve_storage_used_pct(100, 100))
        self.assertEqual("100", resolve_storage_used_pct(100, 0))
        # 54% used -> 50, 55% used -> 60 (HALF_UP giống BigDecimal Kotlin)
        self.assertEqual("50", resolve_storage_used_pct(100, 46))
        self.assertEqual("60", resolve_storage_used_pct(100, 45))
        # Clamp free > total hoặc free < 0
        self.assertEqual("0", resolve_storage_used_pct(100, 150))
        self.assertEqual("100", resolve_storage_used_pct(100, -10))

    def test_cleaned_space_policy_and_total_cleaned_bucket(self) -> None:
        self.assertEqual(0, resolvable_cleaned_delta_bytes("move_to_trash", 50 * BYTES_PER_MB))
        self.assertEqual(0, resolvable_cleaned_delta_bytes("trash_restore", 50 * BYTES_PER_MB))
        self.assertEqual(0, resolvable_cleaned_delta_bytes("compress", -1024))
        self.assertEqual(
            25 * BYTES_PER_MB,
            resolvable_cleaned_delta_bytes("delete", 25 * BYTES_PER_MB),
        )
        self.assertEqual(
            25 * BYTES_PER_MB,
            resolvable_cleaned_delta_bytes("trash_delete", 25 * BYTES_PER_MB),
        )
        self.assertEqual(
            10 * BYTES_PER_MB,
            resolvable_cleaned_delta_bytes("compress", 10 * BYTES_PER_MB),
        )
        self.assertEqual(
            80 * BYTES_PER_MB,
            resolvable_cleaned_delta_bytes("uninstall", 80 * BYTES_PER_MB),
        )

        self.assertEqual("0", resolve_total_cleaned_mb_bucket(0))
        self.assertEqual("0", resolve_total_cleaned_mb_bucket(-5))
        self.assertEqual("<100MB", resolve_total_cleaned_mb_bucket(1))
        self.assertEqual("<100MB", resolve_total_cleaned_mb_bucket(100 * BYTES_PER_MB - 1))
        self.assertEqual("100_500MB", resolve_total_cleaned_mb_bucket(100 * BYTES_PER_MB))
        self.assertEqual("100_500MB", resolve_total_cleaned_mb_bucket(500 * BYTES_PER_MB - 1))
        self.assertEqual("500MB_2GB", resolve_total_cleaned_mb_bucket(500 * BYTES_PER_MB))
        self.assertEqual("500MB_2GB", resolve_total_cleaned_mb_bucket(2 * BYTES_PER_GB))
        self.assertEqual(">2GB", resolve_total_cleaned_mb_bucket(2 * BYTES_PER_GB + 1))

    def test_bytes_to_mb_half_up_two_decimals(self) -> None:
        self.assertEqual(0.0, bytes_to_mb(0))
        self.assertEqual(0.0, bytes_to_mb(-500))
        self.assertEqual(1.0, bytes_to_mb(BYTES_PER_MB))
        # 398_459 bytes / 1_048_576 = 0.3800001... -> 0.38
        self.assertEqual(0.38, bytes_to_mb(398_459))

    def test_build_feature_simulation_dual_emission_and_zip_rules(self) -> None:
        sim_img = build_feature_simulation("image_category", "compress", "balanced")
        self.assertTrue(sim_img["is_dual_emission"])
        expected_names = [e["event_name"] for e in sim_img["expected_events"]]
        self.assertIn("feature_action_complete", expected_names)
        self.assertIn("compress_success_param", expected_names)
        self.assertIn("category_cleaner_action", expected_names)
        fac = next(
            e for e in sim_img["expected_events"] if e["event_name"] == "feature_action_complete"
        )
        self.assertEqual("balanced", fac["expected_params"]["compress_quality"])
        csp = next(
            e for e in sim_img["expected_events"] if e["event_name"] == "compress_success_param"
        )
        self.assertEqual("balanced", csp["expected_params"]["quality"])

        sim_scan = build_feature_simulation("similar_photos", "scan_has_items")
        self.assertIn("scan_result_param", [e["event_name"] for e in sim_scan["expected_events"]])

        sim_clean = build_feature_simulation("similar_photos", "delete")
        self.assertIn("clean_success_param", [e["event_name"] for e in sim_clean["expected_events"]])

        # file_category & large_files & duplicate_files nén ZIP luôn buộc compress_quality = none
        for zip_feat in ("file_category", "large_files", "duplicate_files", "file_compressor"):
            self.assertIn(zip_feat, ZIP_COMPRESS_FEATURES)
            sim_zip = build_feature_simulation(zip_feat, "compress", "balanced")
            fac_zip = next(
                e for e in sim_zip["expected_events"] if e["event_name"] == "feature_action_complete"
            )
            self.assertEqual("none", fac_zip["expected_params"]["compress_quality"])

        # similar_photos, duplicate_images, blurry_photos, duplicate_video đều hỗ trợ nén media
        for media_feat in (
            "similar_photos",
            "duplicate_images",
            "blurry_photos",
            "duplicate_video",
            "video_compressor",
            "image_compressor",
            "screenshot",
            "image_category",
            "video_category",
        ):
            self.assertIn(media_feat, MEDIA_COMPRESS_FEATURES)
            sim_media = build_feature_simulation(media_feat, "compress", "maximum")
            fac_media = next(
                e for e in sim_media["expected_events"] if e["event_name"] == "feature_action_complete"
            )
            self.assertEqual("maximum", fac_media["expected_params"]["compress_quality"])

    def test_round_two_decimals_handles_nan_and_infinity_safely(self) -> None:
        self.assertEqual(0.0, round_two_decimals(float("nan")))
        self.assertEqual(0.0, round_two_decimals(float("inf")))
        self.assertEqual(0.0, round_two_decimals(float("-inf")))


if __name__ == "__main__":
    unittest.main()
