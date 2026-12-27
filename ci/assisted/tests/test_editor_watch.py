"""Offline fixtures. No Roblox account, external UI or network."""
import ast
import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import editor_watch as w


class EditorWatch(unittest.TestCase):
    def setUp(self):
        self.win = Mock(handle=21)
        self.win.window_text.return_value = "CI_Only_Baseplate_Test.rbxlx - Roblox Studio"
        self.api = Mock()
        self.api.GetLastActivePopup.return_value = 21
        self.api.IsIconic.return_value = True
        self.rows = [(self.win, 9, "Studio")]
        self.scan = lambda: w.locate(self.rows, "Studio", self.api)

    def test_modal_wrong_path_nonfixture_and_duplicates_block_actions(self):
        self.assertIsNone(w.locate(self.rows, "other", self.api)[0])
        self.assertIsNone(w.locate(self.rows*2, "Studio", self.api)[0])
        self.api.GetLastActivePopup.return_value = 99
        self.assertEqual(self.scan(), (None, "editor_modal"))
        self.api.GetLastActivePopup.return_value = 21
        self.win.window_text.return_value = "Other CI_Only_Baseplate_Test.rbxlx - Roblox Studio"
        self.assertIsNone(self.scan()[0])

    def test_single_remedy_verified(self):
        def show(ident):
            self.api.IsIconic.return_value = False
            self.api.GetForegroundWindow.return_value = 21
            self.api.IsZoomed.return_value = True
        fix = Mock(side_effect=show)
        self.assertEqual(w.recover(self.scan, fix, Mock(), Mock()), "editor_refocused")
        self.assertEqual(w.recover(self.scan, fix, Mock(), Mock()), "editor_ready")
        fix.assert_called_once_with((9, 21))

    def test_target_change_or_failure_never_replayed(self):
        fix = Mock()
        scan = Mock(side_effect=[self.scan(), ((10, 22), "editor_minimized")])
        self.assertEqual(w.recover(scan, fix, Mock(), Mock()), "editor_changed")
        fix.assert_not_called()
        self.assertEqual(w.recover(self.scan, fix, Mock(), Mock()), "editor_unchanged")
        fix.assert_called_once()

    def test_report_only_whitelisted_flags(self):
        with patch.dict(os.environ, {}, clear=True), redirect_stdout(io.StringIO()) as out:
            w.observe("raw window title")
            w.observe("assistant_opened", flags=["assistant", "raw text"])
        self.assertEqual(out.getvalue(), "STUDIO_VIEW assistant_opened assistant\n")

    def funcs(self):
        tree = ast.parse((BASE / "activate-mcp-ui.py").read_text(encoding="utf8"))
        functions = [f for f in tree.body if isinstance(f, ast.FunctionDef)
                     and f.name in ("enable_toggle", "wait_for_launcher")]
        scope = {k:Mock() for k in ("time", "observe", "launcher_ready", "find_toggle", "toggle_state")}
        exec(compile(ast.Module(body=functions, type_ignores=[]), "offline", "exec"), scope)
        return scope

    def test_switch_on_or_unknown_never_clicked(self):
        s = self.funcs()
        s["toggle_state"].return_value = 1
        s["enable_toggle"]()
        s["toggle_state"].return_value = None
        with self.assertRaises(SystemExit):
            s["enable_toggle"]()
        s["find_toggle"].return_value.click_input.assert_not_called()

    def test_delayed_launcher_single_click(self):
        s = self.funcs()
        s["toggle_state"].side_effect = [0, 1]
        s["launcher_ready"].side_effect = [False, False, False, True, True]
        s["enable_toggle"]()
        s["wait_for_launcher"]()
        s["find_toggle"].return_value.click_input.assert_called_once()
        s["observe"].assert_called_with("launcher_ready")

    def test_missing_launcher_is_not_success(self):
        s = self.funcs()
        s["launcher_ready"].return_value = False
        with self.assertRaises(SystemExit):
            s["wait_for_launcher"]()
        s["observe"].assert_called_with("launcher_pending", blocked=True)

    @unittest.skipUnless(sys.platform == "win32", "Win32 desktop")
    def test_real_win32_minimize_and_restore_on_owned_fixture(self):
        # This process owns the only test window. Never enumerate unrelated windows.
        import ctypes as ct
        from ctypes import wintypes as wt
        api = ct.WinDLL("user32", use_last_error=True)
        api.CreateWindowExW.restype = wt.HWND
        api.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
            ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        api.GetLastActivePopup.restype = wt.HWND
        api.GetForegroundWindow.restype = wt.HWND
        title = "CI_Only_Baseplate_Test.rbxlx - Roblox Studio"
        handle = api.CreateWindowExW(0, "STATIC", title, 0x00CF0000, 50, 50, 600, 400,
                                     None, None, None, None)
        self.assertTrue(handle)
        try:
            api.ShowWindow(handle, 6)
            win = Mock(handle=handle)
            win.window_text.return_value = title
            rows = [(win, os.getpid(), sys.executable)]
            def snapshot():
                return w.locate(rows, sys.executable, api)
            self.assertEqual(snapshot()[1], "editor_minimized")
            def restore(ident):
                self.assertEqual(ident, (os.getpid(), handle))
                api.ShowWindow(handle, 3)
            action = Mock(side_effect=restore)
            result = w.recover(snapshot, action)
            action.assert_called_once()
            self.assertFalse(api.IsIconic(handle))
            self.assertTrue(api.IsZoomed(handle))
            self.assertEqual(result, "editor_refocused" if api.GetForegroundWindow() == handle else "editor_unchanged")
        finally:
            api.DestroyWindow(handle)
