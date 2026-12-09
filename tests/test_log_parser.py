import unittest

from qa_tool.log_parser import parse_log_line, parse_log_text


class LogParserTest(unittest.TestCase):
    """Kiểm thử bóc tách mọi biến thể định dạng log tag TESTERCHECKTRACKING."""

    def test_parse_adb_time_event_with_multiple_params_and_trailing_space(self) -> None:
        line = (
            "12-09 11:35:02.764 D/TESTERCHECKTRACKING(12345): "
            "logEvent: feature_action_complete (items_processed : 1) "
            "(compress_quality : none) (space_saved_mb : 0.38) "
            "(feature_name : similar_photos) (action_type : delete) "
        )
        rec = parse_log_line(line, seq_id=7)
        self.assertIsNotNone(rec)
        assert rec is not None
        self.assertEqual(7, rec.seq_id)
        self.assertEqual("event", rec.record_type)
        self.assertEqual("feature_action_complete", rec.name)
        self.assertEqual("11:35:02.764", rec.timestamp_text)
        self.assertIsNotNone(rec.epoch_hint_sec)
        self.assertEqual(
            {
                "items_processed": "1",
                "compress_quality": "none",
                "space_saved_mb": "0.38",
                "feature_name": "similar_photos",
                "action_type": "delete",
            },
            rec.params,
        )

    def test_parse_android_studio_new_logcat_table_format_without_params(self) -> None:
        line = (
            "2026-12-09 11:34:42.894  18231-18231  TESTERCHECKTRACKING  "
            "pion.tech.pionbase  D  logEvent: similar_photos_delete_tap"
        )
        rec = parse_log_line(line, seq_id=1)
        self.assertIsNotNone(rec)
        assert rec is not None
        self.assertEqual("event", rec.record_type)
        self.assertEqual("similar_photos_delete_tap", rec.name)
        self.assertEqual({}, rec.params)
        self.assertEqual("11:34:42.894", rec.timestamp_text)

    def test_parse_user_property_with_angle_brackets_and_null(self) -> None:
        line_lt = "11:30:01.120 D TESTERCHECKTRACKING: setUserProperty: storage_free_bucket = <2GB"
        line_gt = "11:30:01.125 D TESTERCHECKTRACKING: setUserProperty: total_cleaned_mb_bucket = >2GB"
        line_null = "11:30:01.130 D TESTERCHECKTRACKING: setUserProperty: user_tier = null"

        rec_lt = parse_log_line(line_lt, seq_id=2)
        rec_gt = parse_log_line(line_gt, seq_id=3)
        rec_null = parse_log_line(line_null, seq_id=4)

        assert rec_lt is not None and rec_gt is not None and rec_null is not None
        self.assertEqual("user_property", rec_lt.record_type)
        self.assertEqual("storage_free_bucket", rec_lt.name)
        self.assertEqual("<2GB", rec_lt.property_value)

        self.assertEqual("total_cleaned_mb_bucket", rec_gt.name)
        self.assertEqual(">2GB", rec_gt.property_value)

        self.assertEqual("user_tier", rec_null.name)
        self.assertEqual("null", rec_null.property_value)

    def test_parse_bare_pasted_lines_ansi_codes_and_ignore_noise(self) -> None:
        raw_block = """
        --------- beginning of main
        12-09 11:00:00.000 I/ActivityTaskManager(1000): START u0
        \x1b[32m11:35:00.500 D TESTERCHECKTRACKING: logScreen: HomeFragment\x1b[0m
        logEvent: quota_limit_reached (feature : video_max_quality) (selected_count : 1) (remaining_quota : 0)
        setUserProperty: perm_media = limited
        """
        records = parse_log_text(raw_block, start_seq=10)
        self.assertEqual(3, len(records))
        self.assertEqual(10, records[0].seq_id)
        self.assertEqual("screen", records[0].record_type)
        self.assertEqual("HomeFragment", records[0].name)

        self.assertEqual(11, records[1].seq_id)
        self.assertEqual("quota_limit_reached", records[1].name)
        self.assertEqual("0", records[1].params["remaining_quota"])

        self.assertEqual(12, records[2].seq_id)
        self.assertEqual("user_property", records[2].record_type)
        self.assertEqual("limited", records[2].property_value)

    def test_timestamp_delta_monotonic_across_seconds(self) -> None:
        records = parse_log_text(
            "11:35:02.100 D TESTERCHECKTRACKING: logEvent: a\n"
            "11:35:02.850 D TESTERCHECKTRACKING: logEvent: b\n"
        )
        self.assertEqual(2, len(records))
        assert records[0].epoch_hint_sec is not None and records[1].epoch_hint_sec is not None
        self.assertAlmostEqual(0.75, records[1].epoch_hint_sec - records[0].epoch_hint_sec, places=2)

    def test_leap_day_pid_extraction_and_parentheses_inside_param_value(self) -> None:
        records = parse_log_text(
            "02-29 08:00:01.200 D/TESTERCHECKTRACKING(21450): logEvent: custom_ev (note : photo (1).jpg) (count : 2)\n"
            "08:00:02.000 D TESTERCHECKTRACKING: logEvent: custom_ev (note : ok) (count : 2)\n"
        )
        self.assertEqual(2, len(records))
        self.assertEqual("21450", records[0].pid)
        self.assertEqual("photo (1).jpg", records[0].params["note"])
        self.assertEqual("2", records[0].params["count"])
        # Cả hai định dạng có ngày (02-29) và không ngày (HH:MM:SS) đều dùng chung thang giây trong ngày tương thích
        assert records[0].epoch_hint_sec is not None and records[1].epoch_hint_sec is not None
        self.assertAlmostEqual(0.8, records[1].epoch_hint_sec - records[0].epoch_hint_sec, places=2)


if __name__ == "__main__":
    unittest.main()
