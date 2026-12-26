"""Credential-free tests for official Roblox security challenge classification."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import auth_challenge as ac


def ctrl(typ, name="", automation_id="", help_text=""):
    return SimpleNamespace(
        element_info=SimpleNamespace(
            control_type=typ,
            name=name,
            automation_id=automation_id,
            help_text=help_text,
        )
    )


class AuthChallengeClassificationTest(unittest.TestCase):
    def test_run_51930024681_shape_is_unclassified_iframe_not_confirmed_captcha(self):
        # Exact UIA structure observed in Job 160556697532:
        # Pane:10, Group:3, Text:3, Document:2, Button:1 (Cancel), edits=0, ui_hints=log_in,verify
        cs = (
            [ctrl("Pane") for _ in range(10)]
            + [ctrl("Group") for _ in range(3)]
            + [ctrl("Document"), ctrl("Document")]
            + [ctrl("Text", "Log in"), ctrl("Text", "Verification"), ctrl("Text", "Please wait")]
            + [ctrl("Button", "Cancel")]
        )
        res = ac.classify_challenge(cs)
        self.assertEqual(res["kind"], "EMBEDDED_CHALLENGE_IFRAME_UNCLASSIFIED")
        self.assertEqual(res["exit_code"], ac.EXIT_EMBEDDED_IFRAME_UNCLASSIFIED)
        self.assertEqual(res["documents"], 2)
        self.assertTrue(res["has_cancel"])
        self.assertNotEqual(res["kind"], "CAPTCHA_CHALLENGE_CONFIRMED")

    def test_ocr_distinguishes_confirmed_captcha_inside_opaque_iframe(self):
        cs = [ctrl("Document"), ctrl("Document"), ctrl("Button", "Cancel")]
        res = ac.classify_challenge(
            cs, ocr_lines=["Verification", "Solve the puzzle to protect your account", "Start Puzzle"]
        )
        self.assertEqual(res["kind"], "CAPTCHA_CHALLENGE_CONFIRMED")
        self.assertEqual(res["confidence"], "explicit_ocr")
        self.assertEqual(res["exit_code"], ac.EXIT_CAPTCHA_CONFIRMED)
        self.assertTrue(res["used_ocr"])
        self.assertFalse(res["retryable"])

    def test_explicit_uia_captcha_takes_precedence_over_email_edit(self):
        cs = [
            ctrl("Text", "Verify you are human"),
            ctrl("Edit", "Verification Code"),
            ctrl("Button", "Cancel"),
        ]
        res = ac.classify_challenge(cs, has_code_edit=True)
        self.assertEqual(res["kind"], "CAPTCHA_CHALLENGE_CONFIRMED")
        self.assertEqual(res["exit_code"], ac.EXIT_CAPTCHA_CONFIRMED)

    def test_device_approval_detected_from_text_controls_and_allows_user_resume(self):
        cs = [
            ctrl("Text", "Approve sign-in"),
            ctrl("Text", "Check your Roblox app on another device to approve this login."),
            ctrl("Button", "Cancel"),
        ]
        res = ac.classify_challenge(cs)
        self.assertEqual(res["kind"], "DEVICE_APPROVAL_REQUIRED")
        self.assertEqual(res["exit_code"], ac.EXIT_DEVICE_APPROVAL_TIMEOUT)
        self.assertTrue(res["retryable"])
        self.assertEqual(res["user_action"], "approve_on_trusted_roblox_app")

    def test_korean_device_approval_detected(self):
        cs = [ctrl("Text", "다른 기기에서 승인해 주세요"), ctrl("Button", "취소")]
        res = ac.classify_challenge(cs)
        self.assertEqual(res["kind"], "DEVICE_APPROVAL_REQUIRED")

    def test_quick_login_detected_distinctly(self):
        cs = [
            ctrl("Text", "Quick Log In"),
            ctrl("Text", "Enter this code on another device"),
            ctrl("Button", "Cancel"),
        ]
        res = ac.classify_challenge(cs)
        self.assertEqual(res["kind"], "QUICK_LOGIN_AVAILABLE")
        self.assertEqual(res["exit_code"], ac.EXIT_UNSUPPORTED_METHOD)

    def test_rate_limit_and_login_error_classified_distinctly(self):
        rl = ac.classify_challenge([ctrl("Text", "Too many attempts. Please try again later.")])
        self.assertEqual(rl["kind"], "RATE_LIMIT_OR_LOCKOUT")
        self.assertEqual(rl["exit_code"], ac.EXIT_RATE_LIMIT)

        err = ac.classify_challenge([ctrl("Text", "Incorrect username or password.")])
        self.assertEqual(err["kind"], "CREDENTIAL_OR_LOGIN_ERROR")
        self.assertEqual(err["exit_code"], ac.EXIT_LOGIN_ERROR)

    def test_passkey_and_external_webauthn_process_detected(self):
        p1 = ac.classify_challenge([ctrl("Text", "Use your passkey to sign in")])
        self.assertEqual(p1["kind"], "PASSKEY_OR_SECURITY_KEY_REQUIRED")
        self.assertEqual(p1["exit_code"], ac.EXIT_UNSUPPORTED_METHOD)

        p2 = ac.classify_challenge([ctrl("Button", "Cancel")], external_webauthn=True)
        self.assertEqual(p2["kind"], "PASSKEY_OR_SECURITY_KEY_REQUIRED")
        self.assertTrue(p2["external_webauthn"])

    def test_authenticator_and_backup_sms_detected(self):
        a = ac.classify_challenge([ctrl("Text", "Enter the code from your authenticator app")], has_code_edit=True)
        self.assertEqual(a["kind"], "AUTHENTICATOR_APP_REQUIRED")
        self.assertEqual(a["exit_code"], ac.EXIT_UNSUPPORTED_METHOD)

        b = ac.classify_challenge([ctrl("Text", "Enter a backup code")])
        self.assertEqual(b["kind"], "BACKUP_CODE_OR_SMS_REQUIRED")

    def test_email_otp_and_email_method_detected(self):
        e1 = ac.classify_challenge([ctrl("Edit", "Verification Code")], has_code_edit=True)
        self.assertEqual(e1["kind"], "EMAIL_OTP_FORM")
        self.assertEqual(e1["exit_code"], 0)

        e2 = ac.classify_challenge([ctrl("MenuItem", "Email")], has_email_method=True)
        self.assertEqual(e2["kind"], "EMAIL_METHOD_AVAILABLE")

    def test_unrecognized_ui_not_labeled_as_captcha(self):
        res = ac.classify_challenge([ctrl("Pane"), ctrl("Text", "Loading...")])
        self.assertEqual(res["kind"], "UI_UNRECOGNIZED_OR_ACCESSIBILITY_GAP")
        self.assertEqual(res["exit_code"], ac.EXIT_UI_UNRECOGNIZED)

    def test_format_log_never_leaks_pii_or_raw_ocr_or_quick_login_code(self):
        cs = [
            ctrl("Text", "Approve sign-in for secretuser@example.com code ABCDEF"),
            ctrl("Button", "Cancel"),
        ]
        res = ac.classify_challenge(
            cs,
            ocr_lines=["secretuser@example.com", "XYZ999", "Approve sign-in"],
        )
        line = ac.format_classification_log(res)
        self.assertTrue(line.startswith("AUTH_CHALLENGE_CLASSIFIED:"))
        self.assertIn("kind=DEVICE_APPROVAL_REQUIRED", line)
        for secret in ("secretuser", "example.com", "ABCDEF", "XYZ999"):
            self.assertNotIn(secret, line)

    def test_external_webauthn_process_detection(self):
        fake_procs = [SimpleNamespace(info={"name": "msedge.exe"}), SimpleNamespace(info={"name": "CredentialUIBroker.exe"})]
        self.assertTrue(ac.has_external_webauthn_dialog(process_iter=lambda: fake_procs))
        self.assertFalse(ac.has_external_webauthn_dialog(process_iter=lambda: [SimpleNamespace(info={"name": "msedge.exe"})]))

    def test_device_approval_wait_bounds(self):
        import os
        old = os.environ.get("ROBLOX_DEVICE_APPROVAL_WAIT_SECONDS")
        try:
            os.environ["ROBLOX_DEVICE_APPROVAL_WAIT_SECONDS"] = "9999"
            self.assertEqual(ac.device_approval_wait_seconds(), 300)
            os.environ["ROBLOX_DEVICE_APPROVAL_WAIT_SECONDS"] = "5"
            self.assertEqual(ac.device_approval_wait_seconds(), 30)
            os.environ["ROBLOX_DEVICE_APPROVAL_WAIT_SECONDS"] = "bad"
            self.assertEqual(ac.device_approval_wait_seconds(), 180)
        finally:
            if old is None:
                os.environ.pop("ROBLOX_DEVICE_APPROVAL_WAIT_SECONDS", None)
            else:
                os.environ["ROBLOX_DEVICE_APPROVAL_WAIT_SECONDS"] = old


if __name__ == "__main__":
    unittest.main()
