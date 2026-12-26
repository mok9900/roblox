"""Credential-free visual candidate selection tests; do not take screenshots."""
import importlib.util
import pathlib
import unittest

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "visual_twofactor.py"
spec = importlib.util.spec_from_file_location("visual_twofactor", SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
pick = module.unique_ocr_target


class VisualCandidateTest(unittest.TestCase):
    def setUp(self):
        self.controls = [
            ("MenuItem", 220, 210, 580, 256),
            ("MenuItem", 220, 260, 580, 306),
        ]

    def test_unique_email_menu_is_selected(self):
        self.assertEqual(pick([
            ("Email verification", .97, 280, 220, 400, 244)
        ], self.controls), 0)

    def test_masked_email_menu_is_selected(self):
        self.assertEqual(pick([
            ("s***@gmail.com", .93, 280, 268, 430, 289)
        ], self.controls), 1)

    def test_ocr_lines_outside_real_controls_are_ignored(self):
        self.assertIsNone(pick([
            ("Email verification", .99, 350, 140, 480, 160)
        ], self.controls))

    def test_two_distinct_email_choices_are_ambiguous(self):
        self.assertIsNone(pick([
            ("Email", .95, 280, 220, 340, 243),
            ("Email", .94, 280, 268, 345, 291),
        ], self.controls))

    def test_untrusted_ocr_confidence_is_rejected(self):
        self.assertIsNone(pick([
            ("Email", .75, 280, 220, 330, 243)
        ], self.controls))

    def test_account_settings_email_not_clicked(self):
        self.assertIsNone(pick([
            ("Change Email in account settings", .99, 280, 220, 500, 243)
        ], self.controls))

    def test_nonmenu_large_pane_not_clicked(self):
        self.assertIsNone(pick([
            ("Email", .96, 280, 220, 330, 243)
        ], [("Pane", 190, 180, 710, 450)]))

    def test_duplicate_nested_menu_targets_fail_closed(self):
        controls = self.controls + [
            ("ListItem", 215, 200, 590, 265)
        ]
        self.assertIsNone(pick([
            ("Email", .95, 280, 220, 340, 243)
        ], controls))

    def test_oversized_menu_row_rejected(self):
        self.assertIsNone(pick([
            ("Email", .95, 280, 220, 340, 243)
        ], [("MenuItem", 0, 0, 1500, 700)]))

    def test_error_without_any_candidates(self):
        self.assertIsNone(pick([("Email", .99, 200, 200, 250, 220)], []))



class ExactVisualMenuTests(unittest.TestCase):
    def setUp(self):
        self.rows = [("MenuItem", 220, 210, 580, 256),
                     ("MenuItem", 220, 260, 580, 306)]

    def test_residual_login_label_does_not_poison_real_choice(self):
        self.assertEqual(pick([
            ("Username, email, or phone", .99, 300, 400, 520, 420),
            ("Email", .98, 280, 220, 340, 244)
        ], self.rows), 0)

    def test_unrelated_explicit_label_outside_menu_is_not_a_target(self):
        result, counts = module.inspect_ocr_targets([
            ("Email verification", .99, 280, 150, 420, 170),
            ("Email", .98, 280, 220, 340, 244)
        ], self.rows)
        self.assertEqual(result, 0)
        self.assertEqual(counts["outside"], 1)

    def test_generic_email_sentence_not_accepted(self):
        for name in ("Username, email, or phone", "Check your email", "Change email",
                     "Email address", "Login with email or phone"):
            self.assertIsNone(pick([(name,.99,280,220,420,244)],self.rows))

    def test_nonmethod_button_never_selected(self):
        self.assertIsNone(pick([("Email",.99,280,220,340,244)],
                               [("Button",220,210,580,256)]))

    def test_counts_distinguish_low_confidence_from_outside(self):
        result, counts = module.inspect_ocr_targets([
            ("Email",.75,280,220,340,244),
            ("Email verification",.95,280,150,420,170)
        ],self.rows)
        self.assertIsNone(result)
        self.assertEqual(counts["low_confidence"],1)
        self.assertEqual(counts["outside"],1)

    def test_disabled_row_is_not_a_candidate(self):
        from types import SimpleNamespace
        row = SimpleNamespace(element_info=SimpleNamespace(control_type="MenuItem"),
            is_visible=lambda:True,is_enabled=lambda:False,
            rectangle=lambda:SimpleNamespace(left=220,top=210,right=580,bottom=256))
        self.assertEqual(module._target_rects([row],(0,0,1000,800)),([],[]))


class BrowserFocusGuardTest(unittest.TestCase):
    def setUp(self):
        import ast
        from types import SimpleNamespace
        from unittest.mock import Mock
        source=SOURCE.with_name("visual-browser-login.py")
        tree=ast.parse(source.read_text(encoding="utf-8"))
        nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ("verified_browser_url","fresh_form")]
        self.win=SimpleNamespace(handle=12)
        self.edits=[object(),object()]
        self.target=object()
        self.url="https://www.roblox.com/login"
        self.scope={
            "browser_form":Mock(return_value=(self.win,self.edits)),
            "verified_browser_url":Mock(return_value=self.url),
            "submit_target":Mock(return_value=(self.target,1,1)),
            "user32":SimpleNamespace(GetForegroundWindow=Mock(return_value=12)),
            "focus_studio":Mock(return_value=True)}
        # Keep URL parser separate from the injected mock used by fresh_form.
        urls={}
        exec(compile(ast.Module(body=[nodes[0]],type_ignores=[]),str(source),"exec"),urls)
        self.parse_url=urls["verified_browser_url"]
        exec(compile(ast.Module(body=[nodes[1]],type_ignores=[]),str(source),"exec"),self.scope)
        self.fresh=self.scope["fresh_form"]

    def test_exact_window_and_url(self):
        self.assertEqual(self.fresh(12,self.url,True),(self.win,self.edits,self.target))
        self.assertIsNone(self.fresh(13,self.url))
        self.assertIsNone(self.fresh(12,"https://www.roblox.com/other"))
        self.scope["focus_studio"].assert_not_called()

    def test_one_guarded_refocus_requires_revalidation(self):
        self.scope["user32"].GetForegroundWindow.side_effect=[99,12,12]
        self.assertEqual(self.fresh(12,self.url,True,True),(self.win,self.edits,self.target))
        self.scope["focus_studio"].assert_called_once_with(self.win)
        self.assertEqual(self.scope["browser_form"].call_count,2)

    def test_changed_url_after_reactivation_is_rejected(self):
        self.scope["user32"].GetForegroundWindow.return_value=99
        self.scope["verified_browser_url"].side_effect=[self.url,"https://www.roblox.com/other"]
        self.assertIsNone(self.fresh(12,self.url,True,True))
        self.scope["focus_studio"].assert_called_once()

    def test_ambiguous_target_and_unverified_origin_do_not_refocus(self):
        self.scope["user32"].GetForegroundWindow.return_value=99
        self.scope["submit_target"].return_value=(None,2,2)
        self.assertIsNone(self.fresh(12,self.url,True,True))
        self.scope["verified_browser_url"].return_value=None
        self.assertIsNone(self.fresh(12,self.url,True,True))
        self.scope["focus_studio"].assert_not_called()

    def test_origin_requires_unique_exact_https_url(self):
        from types import SimpleNamespace
        def control(value):
            return SimpleNamespace(element_info=SimpleNamespace(name="Address and search bar"),is_visible=lambda:True,get_value=lambda:value)
        def win(*urls):
            return SimpleNamespace(descendants=lambda **kw:[control(u) for u in urls])
        self.assertEqual(self.parse_url(win(self.url,self.url)),self.url)
        self.assertIsNone(self.parse_url(win(self.url,"https://www.roblox.com/other")))
        for bad in ("http://www.roblox.com/login","https://www.roblox.com.evil.invalid/login","https://user@www.roblox.com/login","https://www.roblox.com:8443/login"):
            self.assertIsNone(self.parse_url(win(bad)))


class InputFocusWaitTest(unittest.TestCase):
    def setUp(self):
        import ast
        from types import SimpleNamespace
        from unittest.mock import Mock
        source=SOURCE.with_name("visual-browser-login.py")
        tree=ast.parse(source.read_text(encoding="utf-8"))
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="wait_input_focus")
        self.field=Mock()
        self.field.is_enabled.return_value=True
        self.field.has_keyboard_focus.return_value=False
        self.win=SimpleNamespace(handle=12)
        self.url="https://www.roblox.com/login"
        self.t=0
        def sleep(delay): self.t+=delay
        self.scope={"time":SimpleNamespace(monotonic=lambda:self.t,sleep=sleep),
            "fresh_form":Mock(return_value=(self.win,[self.field,self.field],object())),
            "click_center":Mock(),"activate_input":Mock(),"user32":SimpleNamespace(GetForegroundWindow=Mock(return_value=12)),
            "verified_browser_url":Mock(return_value=self.url)}
        exec(compile(ast.Module(body=[node],type_ignores=[]),str(source),"exec"),self.scope)
        self.wait=self.scope["wait_input_focus"]
    def test_delayed_uia_focus_needs_no_physical_click(self):
        self.field.has_keyboard_focus.side_effect=[False,False,True]
        self.assertTrue(self.wait(12,self.url,0))
        self.scope["activate_input"].assert_called_once_with(self.field)
        self.scope["click_center"].assert_not_called()
    def test_never_focused_times_out_without_repeated_clicks(self):
        self.assertFalse(self.wait(12,self.url,0,timeout=2))
        self.scope["activate_input"].assert_called_once()
        self.scope["click_center"].assert_called_once()
    def test_form_changes_after_activation(self):
        self.scope["fresh_form"].side_effect=[(self.win,[self.field,self.field],object()),None]
        self.assertFalse(self.wait(12,self.url,0))
        self.scope["activate_input"].assert_called_once()
        self.scope["click_center"].assert_not_called()
    def test_uia_error_uses_single_guarded_physical_fallback(self):
        self.scope["activate_input"].side_effect=RuntimeError("test")
        self.field.has_keyboard_focus.side_effect=[False,False,True]
        self.assertTrue(self.wait(12,self.url,0))
        self.scope["activate_input"].assert_called_once_with(self.field)
        self.scope["click_center"].assert_called_once_with(self.field)
    def test_fallback_needs_verified_focus(self):
        self.scope["activate_input"].side_effect=RuntimeError("test")
        self.assertFalse(self.wait(12,self.url,0,timeout=1))
        self.scope["activate_input"].assert_called_once()
        self.scope["click_center"].assert_called_once()
    def test_final_origin_or_foreground_change_denies_input(self):
        self.field.has_keyboard_focus.return_value=True
        self.scope["verified_browser_url"].return_value="https://www.roblox.com/other"
        self.assertFalse(self.wait(12,self.url,0))
        self.scope["click_center"].assert_not_called()
        self.scope["verified_browser_url"].return_value=self.url
        self.scope["user32"].GetForegroundWindow.return_value=99
        self.assertFalse(self.wait(12,self.url,0))
    def test_disabled_field_never_clicked(self):
        self.field.is_enabled.return_value=False
        self.assertFalse(self.wait(12,self.url,0))
        self.scope["activate_input"].assert_not_called()
        self.scope["click_center"].assert_not_called()
    def test_initial_foreground_drop_uses_single_guarded_refocus(self):
        self.scope["user32"].GetForegroundWindow.side_effect=[99,12,12]
        self.field.has_keyboard_focus.side_effect=[False,True]
        self.assertTrue(self.wait(12,self.url,0))
        self.scope["fresh_form"].assert_any_call(12,self.url,False,True)
        self.scope["activate_input"].assert_called_once_with(self.field)
        self.scope["click_center"].assert_not_called()
    def test_initial_refocus_failure_fails_closed_without_typing_or_retry(self):
        self.scope["user32"].GetForegroundWindow.return_value=99
        self.scope["fresh_form"].return_value=None
        self.assertFalse(self.wait(12,self.url,0))
        self.scope["fresh_form"].assert_called_once_with(12,self.url,False,True)
        self.scope["activate_input"].assert_not_called()
        self.scope["click_center"].assert_not_called()

if __name__ == "__main__":
    unittest.main()
