"""Credential-free tests for privacy-safe runner status beacon."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import status_reporter as sr


class StatusReporterTests(unittest.TestCase):
    def test_valid_payload_builds_and_posts(self):
        client = Mock()
        client.post.return_value = {"recorded": True}
        ok = sr.report_status(
            "awaiting_device_approval",
            classification="DEVICE_APPROVAL_REQUIRED",
            user_action="approve_on_trusted_roblox_app",
            exit_code=0,
            wait_seconds=180,
            signals=["uia_device_approval", "cancel_button"],
            client=client,
        )
        self.assertTrue(ok)
        client.post.assert_called_once_with(
            "/development/status",
            {
                "stage": "awaiting_device_approval",
                "classification": "DEVICE_APPROVAL_REQUIRED",
                "user_action": "approve_on_trusted_roblox_app",
                "exit_code": 0,
                "wait_seconds": 180,
                "signals": ["uia_device_approval", "cancel_button"],
            },
        )

    def test_rejects_arbitrary_text_pii_and_invalid_enums(self):
        with self.assertRaises(ValueError):
            sr.build_status_payload("freeform_stage")
        with self.assertRaises(ValueError):
            sr.build_status_payload("blocked", classification="user@example.com")
        with self.assertRaises(ValueError):
            sr.build_status_payload("blocked", user_action="click https://evil.invalid")
        with self.assertRaises(ValueError):
            sr.build_status_payload("blocked", signals=["secret@email.com"])
        with self.assertRaises(ValueError):
            sr.build_status_payload("blocked", exit_code=999)
        with self.assertRaises(ValueError):
            sr.build_status_payload("awaiting_device_approval", wait_seconds=9999)

    def test_network_error_is_non_fatal(self):
        client = Mock()
        client.post.side_effect = RuntimeError("offline")
        self.assertFalse(sr.report_status("installing_studio", client=client))


if __name__ == "__main__":
    unittest.main()
