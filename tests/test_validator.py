import unittest

from qa_tool.log_parser import parse_log_text
from qa_tool.validator import TrackingQaSession


class ValidatorAndSessionTest(unittest.TestCase):
    """Kiểm thử bộ chấm hợp lệ Ver 1.0.4, phát hiện bắn trùng, tự chấm kịch bản và ma trận độ phủ."""

    def test_valid_events_and_user_properties_pass_and_update_coverage(self) -> None:
        session = TrackingQaSession()
        records = parse_log_text(
            "11:00:01.000 D TESTERCHECKTRACKING: setUserProperty: storage_free_bucket = <2GB\n"
            "11:00:01.010 D TESTERCHECKTRACKING: setUserProperty: storage_used_pct = 90\n"
            "11:00:02.000 D TESTERCHECKTRACKING: logEvent: image_category_delete_tap\n"
            "11:00:03.000 D TESTERCHECKTRACKING: logEvent: feature_scan_complete "
            "(feature_name : image_category) (items_found : 10) (size_found_mb : 24.5) (scan_duration_sec : 0.35)\n"
            "11:00:05.000 D TESTERCHECKTRACKING: logEvent: feature_action_complete "
            "(feature_name : image_category) (action_type : compress) (items_processed : 4) "
            "(space_saved_mb : 8.12) (compress_quality : balanced)\n"
        )
        evaluated = session.ingest_records(records)
        self.assertEqual(5, len(evaluated))
        self.assertEqual("PASS", evaluated[0].status)
        self.assertEqual("PASS", evaluated[1].status)
        self.assertEqual("INFO", evaluated[2].status)
        self.assertFalse(evaluated[2].is_v104_target)
        self.assertEqual("PASS", evaluated[3].status)
        self.assertEqual("PASS", evaluated[4].status)

        snap = session.get_snapshot()
        self.assertEqual("<2GB", snap["user_properties"]["storage_free_bucket"]["current_value"])
        self.assertTrue(snap["coverage"]["funnel_features"]["image_category"]["scan_passed"])
        self.assertTrue(snap["coverage"]["funnel_features"]["image_category"]["action_passed"])

    def test_type_and_cross_parameter_violations_marked_fail(self) -> None:
        session = TrackingQaSession()
        records = parse_log_text(
            # 1. items_found là số thập phân thay vì Int & thiếu scan_duration_sec
            "11:01:01.000 D TESTERCHECKTRACKING: logEvent: feature_scan_complete "
            "(feature_name : similar_photos) (items_found : 1.5) (size_found_mb : 2,5)\n"
            # 2. delete nhưng compress_quality != none
            "11:01:02.000 D TESTERCHECKTRACKING: logEvent: feature_action_complete "
            "(feature_name : similar_photos) (action_type : delete) (items_processed : 1) "
            "(space_saved_mb : 0.5) (compress_quality : balanced)\n"
            # 3. file_category nén ZIP nhưng compress_quality != none
            "11:01:03.000 D TESTERCHECKTRACKING: logEvent: feature_action_complete "
            "(feature_name : file_category) (action_type : compress) (items_processed : 2) "
            "(space_saved_mb : 1.2) (compress_quality : light)\n"
            # 4. image_category nén media nhưng compress_quality = none
            "11:01:04.000 D TESTERCHECKTRACKING: logEvent: feature_action_complete "
            "(feature_name : image_category) (action_type : compress) (items_processed : 2) "
            "(space_saved_mb : 1.2) (compress_quality : none)\n"
            # 5. video_max_quality nhưng remaining_quota != 0
            "11:01:05.000 D TESTERCHECKTRACKING: logEvent: quota_limit_reached "
            "(feature : video_max_quality) (selected_count : 1) (remaining_quota : 2)\n"
            # 6. similar_photos nhưng selected_count <= remaining_quota
            "11:01:06.000 D TESTERCHECKTRACKING: logEvent: quota_limit_reached "
            "(feature : similar_photos) (selected_count : 2) (remaining_quota : 5)\n"
            # 7. category_cleaner_action step=empty_show nhưng items_count > 0
            "11:01:07.000 D TESTERCHECKTRACKING: logEvent: category_cleaner_action "
            "(category_type : file_category) (step : empty_show) (items_count : 3) (size_mb : 1.0)\n"
        )
        evaluated = session.ingest_records(records)
        for idx, rec in enumerate(evaluated):
            self.assertEqual("FAIL", rec.status, f"Bản ghi #{idx} phải FAIL nhưng lại {rec.status}")
            self.assertTrue(len(rec.issues) >= 1)

    def test_duplicate_fire_detector_distinguishes_rapid_bug_from_second_test_run(self) -> None:
        session = TrackingQaSession(duplicate_window_sec=3.0)
        records = parse_log_text(
            "11:10:00.100 D TESTERCHECKTRACKING: logEvent: feature_scan_complete "
            "(feature_name : blurry_photos) (items_found : 5) (size_found_mb : 7.2) (scan_duration_sec : 0.8)\n"
            # Bắn lặp sau 0.6s -> DUPLICATE
            "11:10:00.700 D TESTERCHECKTRACKING: logEvent: feature_scan_complete "
            "(feature_name : blurry_photos) (items_found : 5) (size_found_mb : 7.2) (scan_duration_sec : 0.8)\n"
            # Tester test lại lượt mới sau 15s -> PASS
            "11:10:16.000 D TESTERCHECKTRACKING: logEvent: feature_scan_complete "
            "(feature_name : blurry_photos) (items_found : 5) (size_found_mb : 7.2) (scan_duration_sec : 0.8)\n"
            # UserProperty bắn lặp cùng giá trị liên tiếp -> DUPLICATE
            "11:10:17.000 D TESTERCHECKTRACKING: setUserProperty: perm_all_files = true\n"
            "11:10:18.000 D TESTERCHECKTRACKING: setUserProperty: perm_all_files = true\n"
        )
        evaluated = session.ingest_records(records)
        self.assertEqual("PASS", evaluated[0].status)
        self.assertEqual("DUPLICATE", evaluated[1].status)
        self.assertEqual("PASS", evaluated[2].status)
        self.assertEqual("PASS", evaluated[3].status)
        self.assertEqual("DUPLICATE", evaluated[4].status)

    def test_dual_emission_simulation_and_negative_scenario_grading(self) -> None:
        session = TrackingQaSession()
        cp = session.mark_checkpoint()

        # Chỉ mới bắn feature_action_complete mà thiếu category_cleaner_action -> chưa đủ Dual-Emission
        session.ingest_text(
            "11:20:01.000 D TESTERCHECKTRACKING: logEvent: feature_action_complete "
            "(feature_name : image_category) (action_type : delete) (items_processed : 2) "
            "(space_saved_mb : 3.4) (compress_quality : none)\n"
        )
        partial = session.evaluate_custom_simulation("image_category", "delete", "none", since_seq=cp)
        self.assertEqual("WAITING", partial["overall_status"])

        # Bổ sung category_cleaner_action(step=action_success) -> PASS hoàn chỉnh!
        session.ingest_text(
            "11:20:01.010 D TESTERCHECKTRACKING: logEvent: category_cleaner_action "
            "(category_type : image_category) (step : action_success) (items_count : 2) (size_mb : 3.4)\n"
        )
        complete = session.evaluate_custom_simulation("image_category", "delete", "none", since_seq=cp)
        self.assertEqual("PASS", complete["overall_status"])

        # Kiểm tra kịch bản âm tính A3: Move to Trash mà lỡ tăng total_cleaned_mb_bucket -> FAIL
        cp2 = session.mark_checkpoint()
        session.ingest_text(
            "11:22:01.000 D TESTERCHECKTRACKING: logEvent: feature_action_complete "
            "(feature_name : similar_photos) (action_type : move_to_trash) (items_processed : 1) "
            "(space_saved_mb : 2.1) (compress_quality : none)\n"
            "11:22:01.050 D TESTERCHECKTRACKING: setUserProperty: total_cleaned_mb_bucket = <100MB\n"
        )
        verdict_a3 = session.evaluate_scenario("up_03_move_to_trash_no_bucket", since_seq=cp2)
        self.assertEqual("FAIL", verdict_a3["overall_status"])

        # Xuất báo cáo Markdown & CSV không rỗng
        md = session.export_markdown_report()
        csv_text = session.export_csv_report()
        self.assertIn("Báo Cáo Kiểm Thử Tracking", md)
        self.assertIn("image_category", csv_text)


if __name__ == "__main__":
    unittest.main()
