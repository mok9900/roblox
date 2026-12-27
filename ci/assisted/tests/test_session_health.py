import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from session_health import classify, probe


class SessionHealthTests(unittest.TestCase):
    def test_stable_editor_skips_login(self):
        self.assertEqual(classify([("TabItem", k) for k in ("model","test","view")]), "signed")
        self.assertEqual(probe(Mock(side_effect=["unknown","signed","signed"]), Mock()), "signed")

    def test_only_stable_login_is_expired(self):
        self.assertEqual(classify([("Button","로그인")]), "login")
        self.assertEqual(probe(Mock(side_effect=["login","login"]), Mock()), "login")
        self.assertEqual(probe(Mock(side_effect=["login","unknown","login"]), Mock()), "unknown")

    def test_error_is_not_expiry(self):
        self.assertEqual(classify([("Text","connection failed"),("Button","log in")]), "unknown")
        self.assertEqual(classify([("Text","recent"),("Text","templates"),("Button","log in")]), "unknown")
        self.assertEqual(probe(Mock(side_effect=TimeoutError), Mock()), "unknown")

    def test_challenge_prevents_reentry(self):
        self.assertEqual(classify([("Text","captcha"),("Button","login")]), "challenge")
        self.assertEqual(probe(Mock(side_effect=["login","challenge"]), Mock()), "challenge")
