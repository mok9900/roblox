import json
import unittest
from unittest.mock import Mock
from dev_runner import session_plan, successor_payload, execute, smoke_target, smoke_place

class DevRunnerTests(unittest.TestCase):
    def test_bounded_chain(self):
        now=1000000
        p=session_plan(24,"",0,0,False,now)
        self.assertEqual(p["session_end"],now+86400000)
        self.assertEqual(p["deadline"],now+15000000)
        nxt=successor_payload(p)["inputs"]
        self.assertEqual(nxt["dev_hop"],"1")
        q=session_plan(24,nxt["dev_session_id"],int(nxt["dev_session_end"]),1,False,now+14000000)
        self.assertEqual(q["session_end"],p["session_end"])
        self.assertIsNone(successor_payload({**q,"hop":7}))
        self.assertIsNone(successor_payload({**q,"deadline":q["session_end"]}))

    def test_max_machine_mode_uses_remaining_budget_and_never_rolls(self):
        now=1000000
        end=now+358*60000
        p=session_plan(0,"",0,0,False,now,end)
        self.assertEqual(p["deadline"],end)
        self.assertEqual(p["session_end"],end)
        self.assertIsNone(successor_payload(p))
        later=session_plan(0,"",0,0,False,now+1200000,end)
        self.assertEqual(later["deadline"],end)
    def test_max_machine_rejects_missing_expired_or_excess_budget(self):
        now=1000000
        for end in (None,now-1,now,now+358*60000+1,True):
            with self.assertRaises(ValueError):session_plan(0,"",0,0,False,now,end)
        for sid,end,hop,edits in (("old",0,0,False),("",100,0,False),("",0,1,False),("",0,0,True)):
            with self.assertRaises(ValueError):session_plan(0,sid,end,hop,edits,now,now+3600000)

    def test_edit_session_cannot_roll_or_exceed_four_hours(self):
        with self.assertRaises(ValueError):session_plan(24,"",0,0,True,1000)
        p=session_plan(4,"",0,0,True,1000)
        self.assertIsNone(successor_payload(p))
        with self.assertRaises(ValueError):session_plan(4,p["session_id"],p["session_end"],1,True,2000)

    def test_full_official_tools_single_machine_plan_and_cloud_smoke(self):
        now=1000000
        end=now+358*60000
        p=session_plan(0,"",0,0,False,now,end,all_tools=True)
        self.assertTrue(p["allow_edits"])
        self.assertTrue(p["allow_all_tools"])
        self.assertIsNone(successor_payload(p))
        self.assertEqual(smoke_target("111","222",0,False,0,all_tools=True),{"universe_id":"111","place_id":"222"})
        self.assertEqual(smoke_target("111","222",0,True,4,all_tools=True),{"universe_id":"111","place_id":"222"})
        with self.assertRaises(ValueError):session_plan(24,"",0,0,False,now,all_tools=True)
        with self.assertRaises(ValueError):smoke_target("111","222",1,False,0,all_tools=True)

    def test_result_fencing_and_no_retry(self):
        s=Mock()
        s.invoke.side_effect=RuntimeError("synthetic unknown outcome")
        job={"request_id":"12345678-1234-4234-9234-123456789012","generation":2,
             "action":{"name":"multi_edit","arguments":{"studio_id":"fixture"}}}
        result=execute(job,s)
        self.assertEqual(result["generation"],2)
        self.assertTrue(result["result"]["isError"])
        s.invoke.assert_called_once()
        with self.assertRaises(ValueError):execute({**job,"generation":"2"},s)

class PlaceSmokeTests(unittest.TestCase):
    def test_only_explicit_initial_read_only_one_hour(self):
        self.assertIsNone(smoke_target("","",0,False,1))
        self.assertEqual(smoke_target("111","222",0,False,1),{"universe_id":"111","place_id":"222"})
        self.assertEqual(smoke_target("111","222",0,False,0),{"universe_id":"111","place_id":"222"})
        for a in (("","222",0,False,1),("111","",1,False,1),("111","",0,True,1),("111","",0,False,5),("--task","",0,False,1)):
            with self.assertRaises(ValueError):smoke_target(*a)
    def test_exact_place_and_native_read_once(self):
        s=Mock()
        t={"universe_id":"111","place_id":"222"}
        s.invoke.side_effect=[{"structuredContent":{**t,"status":"opening"}},{"structuredContent":{**t,"status":"opened","studio_id":"cloud-id"}},{"content":[{"type":"text","text":"verified state"}]}]
        self.assertEqual(smoke_place(s,t,sleep=lambda _:None),"RS_PLACE_SMOKE_EXACT_NATIVE_READ_VERIFIED")
        self.assertEqual([c.args[0] for c in s.invoke.call_args_list],["open_studio_place","get_open_place_status","get_studio_state"])
    def test_empty_or_error_state_is_not_proof(self):
        for state in ({"content":[]},{"content":[{"type":"text","text":" "}]},{"content":[{"type":"text","text":"error"}],"isError":True}):
            s=Mock()
            t={"universe_id":"111","place_id":"222"}
            s.invoke.side_effect=[{"structuredContent":{**t,"status":"opened","studio_id":"cloud-id"}},state]
            self.assertEqual(smoke_place(s,t),"RS_PLACE_SMOKE_NATIVE_READ_FAILED")
    def test_verify_external_call_uses_fresh_development_proof(self):
        s=Mock()
        proof={"verified":True,"matching_local_fixtures":0,"source":"official_studio_mcp","read_only":True,"selected_place":{"status":"opened","universe_id":"111","place_id":"222"}}
        s.verify_development.return_value=proof
        job={"request_id":"12345678-1234-4234-9234-123456789012","generation":1,"action":{"name":"verify_ci_studio","arguments":{}}}
        result=execute(job,s)["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(json.loads(result["content"][0]["text"]),proof)
        s.verify_development.assert_called_once()
        s.verify.assert_not_called()
    def test_deny_mismatch_or_repeated_launch(self):
        s=Mock()
        t={"universe_id":"111","place_id":"222"}
        s.invoke.return_value={"structuredContent":{**t,"place_id":"333","status":"opened","studio_id":"wrong"}}
        self.assertEqual(smoke_place(s,t),"RS_PLACE_SMOKE_ID_MISMATCH")
        s.invoke.assert_called_once()
    def test_denied_scope_does_not_retry(self):
        s=Mock()
        s.invoke.side_effect=RuntimeError("not authorized")
        self.assertEqual(smoke_place(s,{"universe_id":"111"}),"RS_PLACE_SMOKE_OPEN_FAILED")
        s.invoke.assert_called_once()

if __name__=="__main__":
    unittest.main(verbosity=2)
