"""Credential-free tests for pre-login overlap lock, cooldown, and resume guard."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import auth_guard as ag


class AuthGuardTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 26, 10, 0, 0, tzinfo=timezone.utc)

    def _iso(self, minutes_ago):
        return (self.now - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")

    def test_diagnostic_run_does_not_reset_login_cooldown(self):
        import io, json
        rows = [
            {"id": 1, "created_at": self._iso(14), "status": "completed", "conclusion":"failure"},
            {"id": 2, "created_at": self._iso(12), "status": "completed", "conclusion":"failure"},
            {"id": 3, "created_at": self._iso(7), "status": "completed", "conclusion":"success",
             "display_title": "RS status check (no Roblox login)"},
        ]
        def opened(*args, **kwargs):
            return io.BytesIO(json.dumps({"workflow_runs":rows}).encode())
        runs = ag.fetch_workflow_runs(ag.REPO, "test", ["roblox-workers-relay-dev.yml"], opener=opened)
        self.assertTrue(ag.evaluate_cooldown(runs, now_utc=self.now, current_run_id="4")["blocked"])

    def test_overlap_blocks_same_or_cross_workflow_active_run(self):
        runs = [
            {"id": 100, "workflow": "roblox-workers-relay-dev.yml", "status": "in_progress"},
            {"id": 99, "workflow": "roblox-studio-hosted-mcp.yml", "status": "in_progress"},
        ]
        res = ag.evaluate_overlap(runs, current_run_id="100", hop=0)
        self.assertTrue(res["blocked"])
        self.assertEqual(res["active_count"], 1)

        runs2 = [
            {"id": 100, "workflow": "roblox-workers-relay-dev.yml", "status": "in_progress"},
            {"id": 98, "workflow": "roblox-workers-relay-dev.yml", "status": "queued"},
        ]
        res2 = ag.evaluate_overlap(runs2, current_run_id="100", hop=0)
        self.assertTrue(res2["blocked"])

    def test_overlap_ignores_self_and_completed_runs(self):
        runs = [
            {"id": 100, "workflow": "roblox-workers-relay-dev.yml", "status": "in_progress"},
            {"id": 99, "workflow": "roblox-workers-relay-dev.yml", "status": "completed"},
        ]
        res = ag.evaluate_overlap(runs, current_run_id="100", hop=0)
        self.assertFalse(res["blocked"])
        self.assertEqual(res["active_count"], 0)

    def test_overlap_allows_single_predecessor_only_for_valid_rolling_handoff(self):
        runs = [
            {"id": 101, "workflow": "roblox-workers-relay-dev.yml", "status": "in_progress"},
            {"id": 100, "workflow": "roblox-workers-relay-dev.yml", "status": "in_progress"},
        ]
        ok = ag.evaluate_overlap(runs, current_run_id="101", hop=1, session_id="abc-session")
        self.assertFalse(ok["blocked"])
        self.assertTrue(ok.get("handoff_overlap_allowed"))

        # Two active predecessors or cross-workflow active run must still fail closed.
        runs_two = runs + [{"id": 99, "workflow": "roblox-workers-relay-dev.yml", "status": "in_progress"}]
        self.assertTrue(ag.evaluate_overlap(runs_two, current_run_id="101", hop=1, session_id="abc-session")["blocked"])

        runs_cross = [
            {"id": 101, "workflow": "roblox-workers-relay-dev.yml", "status": "in_progress"},
            {"id": 99, "workflow": "roblox-workers-relay-live.yml", "status": "in_progress"},
        ]
        self.assertTrue(ag.evaluate_overlap(runs_cross, current_run_id="101", hop=1, session_id="abc-session")["blocked"])

    def test_cooldown_blocks_after_two_consecutive_failures_in_window(self):
        runs = [
            {"id": 10, "status": "completed", "conclusion": "failure", "created_at": self._iso(10)},
            {"id": 9, "status": "completed", "conclusion": "failure", "created_at": self._iso(25)},
        ]
        res = ag.evaluate_cooldown(runs, now_utc=self.now, current_run_id="11")
        self.assertTrue(res["blocked"])
        self.assertEqual(res["consecutive_failures"], 2)
        self.assertEqual(res["retry_after_minutes"], 35)

    def test_cooldown_resets_on_success_and_expires_after_window(self):
        runs_reset = [
            {"id": 10, "status": "completed", "conclusion": "failure", "created_at": self._iso(10)},
            {"id": 9, "status": "completed", "conclusion": "success", "created_at": self._iso(20)},
            {"id": 8, "status": "completed", "conclusion": "failure", "created_at": self._iso(30)},
        ]
        res1 = ag.evaluate_cooldown(runs_reset, now_utc=self.now, current_run_id="11")
        self.assertFalse(res1["blocked"])
        self.assertEqual(res1["consecutive_failures"], 1)

        runs_old = [
            {"id": 10, "status": "completed", "conclusion": "failure", "created_at": self._iso(15)},
            {"id": 9, "status": "completed", "conclusion": "failure", "created_at": self._iso(75)},
        ]
        res2 = ag.evaluate_cooldown(runs_old, now_utc=self.now, current_run_id="11")
        self.assertFalse(res2["blocked"])
        self.assertEqual(res2["consecutive_failures"], 1)

    def test_cooldown_override_flag_only_bypasses_cooldown_with_audit_marker(self):
        runs = [
            {"id": 10, "status": "completed", "conclusion": "failure", "created_at": self._iso(5)},
            {"id": 9, "status": "completed", "conclusion": "failure", "created_at": self._iso(15)},
        ]
        res = ag.evaluate_cooldown(runs, now_utc=self.now, current_run_id="11", override_cooldown=True)
        self.assertFalse(res["blocked"])
        self.assertTrue(res["would_block"])
        self.assertTrue(res["override_used"])

    def test_resume_run_id_validation_and_safe_summary(self):
        self.assertEqual(ag.validate_resume_run_id(""), "")
        self.assertEqual(ag.validate_resume_run_id("51930024681"), "51930024681")
        for bad in ("0", "-1", "abc", "51930024681;rm"):
            with self.assertRaises(ValueError):
                ag.validate_resume_run_id(bad)

        summary = ag.build_resume_summary(
            reason="AUTH_GUARD_COOLDOWN_ACTIVE",
            current_run_id="51930024681",
            smoke_universe="10754452512",
            smoke_place="111509469183927",
            retry_after_minutes=45,
        )
        self.assertIn("AUTH_GUARD_COOLDOWN_ACTIVE", summary)
        self.assertIn("resume_from_run_id", summary)
        self.assertIn("51930024681", summary)
        self.assertIn("10754452512", summary)


if __name__ == "__main__":
    unittest.main()
