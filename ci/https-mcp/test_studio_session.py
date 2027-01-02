import json
import unittest
from unittest.mock import Mock
from studio_session import StudioSession
from place_open import PlaceOpener, resolve_target, cloud_root_from_response, official_install_path
from pathlib import PureWindowsPath

def entry(name):
    return {"name":name,"inputSchema":{"type":"object"}}

def record(**changes):
    return {"id":"local-fixture-id","name":"CI_Only_Baseplate_Test.rbxlx","persistedToCloud":False,**changes}

class FakeChild:
    def __init__(self,argv):
        self.calls=[]
        self.records=[record()]
        self.closed=False
    def send(self,method,params=None,notification=False):
        self.calls.append((method,params,notification))
        if method=="initialize": return {"protocolVersion":"2025-06-18"}
        if method=="notifications/initialized": return None
        if method=="tools/list":
            return {"tools":[entry(n) for n in ("list_roblox_studios","get_studio_state","multi_edit","execute_luau","open_cloud_invoke","unknown_future_tool")]}
        if params["name"]=="list_roblox_studios":
            return {"structuredContent":{"studios":self.records}}
        return {"content":[{"type":"text","text":"synthetic"}]}
    def close(self): self.closed=True

class SessionTests(unittest.TestCase):
    def test_persistent_process_and_discovery(self):
        factory=Mock(side_effect=FakeChild)
        with StudioSession(["stub"],child_factory=factory) as s:
            child=s.child
            self.assertTrue(s.verify()["verified"])
            self.assertTrue(s.verify()["verified"])
            self.assertEqual(s.invoke("list_roblox_studios",{})["structuredContent"]["studios"][0]["id"],"local-fixture-id")
            self.assertEqual([t["name"] for t in s.visible_catalog()],["get_studio_state","list_roblox_studios"])
            s.invoke("get_studio_state",{"studio_id":"local-fixture-id"})
            factory.assert_called_once()
        self.assertTrue(child.closed)

    def test_cloud_and_stale_targets_rejected(self):
        with StudioSession(["stub"],child_factory=FakeChild) as s:
            with self.assertRaises(ValueError):
                s.invoke("get_studio_state",{"studio_id":"wrong"})
            s.child.records=[record(persistedToCloud=True)]
            with self.assertRaises(RuntimeError):
                s.invoke("get_studio_state",{"studio_id":"local-fixture-id"})

    def test_local_edit_opt_in_never_enables_account_tools(self):
        with StudioSession(["stub"],allow_local_edits=True,child_factory=FakeChild) as s:
            s.invoke("multi_edit",{"studio_id":"local-fixture-id"})
            for name in ("execute_luau","open_cloud_invoke","unknown_future_tool"):
                with self.assertRaises(ValueError): s.invoke(name,{"studio_id":"local-fixture-id"})
        with StudioSession(["stub"],child_factory=FakeChild) as s:
            with self.assertRaises(ValueError): s.invoke("multi_edit",{"studio_id":"local-fixture-id"})

    def test_ambiguous_fixture_and_missing_id_rejected(self):
        with StudioSession(["stub"],child_factory=FakeChild) as s:
            s.child.records=[record(),record(id="second")]
            with self.assertRaises(RuntimeError): s.invoke("list_roblox_studios",{})
            s.child.records=[record(id=None)]
            with self.assertRaises(RuntimeError): s.invoke("list_roblox_studios",{})

    def test_no_fallback_from_structured_cloud_result(self):
        with StudioSession(["stub"],child_factory=FakeChild) as s:
            s.child.records=[record(persistedToCloud=True)]
            self.assertFalse(s.verify()["verified"])

class PlaceOpeningTests(unittest.TestCase):
    def setup_session(self):
        launcher=Mock()
        opener=PlaceOpener(launcher=launcher,root_lookup=lambda u:"222")
        return StudioSession(["stub"],child_factory=FakeChild,allow_place_open=True,place_opener=opener),launcher
    def cloud(self,**kw):
        return {"id":"cloud-id","name":"Chosen place","persistedToCloud":True,"placeId":222,"universeId":111,"mode":"Edit",**kw}
    def test_explicit_place_open_and_exact_read_target(self):
        session,launcher=self.setup_session()
        with session as s:
            result=s.invoke("open_studio_place",{"universe_id":"111","place_id":"222"})["structuredContent"]
            self.assertEqual(result["status"],"opening")
            launcher.assert_called_once_with(("111","222"))
            s.child.records.extend([self.cloud(),self.cloud(id="unrelated",placeId=333)])
            status=s.invoke("get_open_place_status",{})["structuredContent"]
            self.assertEqual(status["studio_id"],"cloud-id")
            self.assertEqual(status["status"],"opened")
            records=s.invoke("list_roblox_studios",{})["structuredContent"]["studios"]
            self.assertEqual([r["id"] for r in records],["local-fixture-id","cloud-id"])
            s.invoke("get_studio_state",{"studio_id":"cloud-id"})
            for name in ("multi_edit","open_cloud_invoke","execute_luau"):
                with self.assertRaises(ValueError):s.invoke(name,{"studio_id":"cloud-id"})
            with self.assertRaises(ValueError):s.invoke("get_studio_state",{"studio_id":"unrelated"})
    def test_selected_place_never_falls_back_to_local_or_rediscovers(self):
        session,launcher=self.setup_session()
        with session as s:
            s.invoke("open_studio_place",{"universe_id":"111","place_id":"222"})
            s.child.records=[record()]
            self.assertFalse(s.verify_development()["verified"])
            s.child.records.append(self.cloud())
            s.snapshot=Mock(wraps=s.snapshot)
            self.assertTrue(s.verify_development()["verified"])
            s.snapshot.assert_called_once()
            launcher.assert_called_once()
    def test_cloud_only_remains_verified_after_local_fixture_disappears(self):
        session,_=self.setup_session()
        with session as s:
            s.invoke("open_studio_place",{"universe_id":"111","place_id":"222"})
            s.child.records=[self.cloud()]
            self.assertFalse(s.verify()["verified"])
            self.assertEqual(s.verify_development(),{"verified":True,"matching_local_fixtures":0,"source":"official_studio_mcp","selected_place":{"status":"opened","universe_id":"111","place_id":"222"},"read_only":True})
            s.child.records=[self.cloud(placeId=333)]
            self.assertFalse(s.verify_development()["verified"])
    def test_cloud_proof_rejects_ambiguous_or_empty_native_response(self):
        session,_=self.setup_session()
        with session as s:
            s.invoke("open_studio_place",{"universe_id":"111","place_id":"222"})
            s.child.records=[self.cloud(),self.cloud(id="duplicate")]
            self.assertFalse(s.verify_development()["verified"])
            s.child.records=[self.cloud()]
            s._invoke_native=Mock(return_value={"content":[]})
            self.assertFalse(s.verify_development()["verified"])
    def test_never_launch_twice_and_never_accept_wrong_place(self):
        session,launcher=self.setup_session()
        with session as s:
            args={"universe_id":"111"}
            s.invoke("open_studio_place",args)
            s.child.records.append(self.cloud(universeId=999))
            self.assertEqual(s.invoke("open_studio_place",args)["structuredContent"]["status"],"opening")
            with self.assertRaises(RuntimeError):s.invoke("open_studio_place",{"universe_id":"333","place_id":"444"})
            launcher.assert_called_once()
            s.child.records=[record(),self.cloud(),self.cloud(id="duplicate")]
            self.assertNotEqual(s.invoke("get_open_place_status",{})["structuredContent"]["status"],"opened")
    def test_denies_bad_identifiers_and_extra_arguments(self):
        for args in ({"universe_id":"--task"},{"universe_id":"0"},{"universe_id":True},{"universe_id":"111","place_id":"222;cmd"},{"universe_id":"111","command":"x"}):
            with self.assertRaises(ValueError):resolve_target(args,lambda u:"222")
    def test_private_root_parser_requires_exact_success(self):
        body={"path":"universes/111","rootPlace":"universes/111/places/222"}
        good={"structuredContent":{"statusCode":200,"body":body}}
        self.assertEqual(cloud_root_from_response(good,"111"),"222")
        for bad in ({"structuredContent":{"statusCode":403,"body":body}},{"structuredContent":{"statusCode":200,"body":{**body,"rootPlace":"universes/999/places/222"}}},{"structuredContent":{"statusCode":200,"body":{**body,"path":"universes/999"}}},{"isError":True,"structuredContent":good["structuredContent"]}):
            with self.assertRaises(ValueError):cloud_root_from_response(bad,"111")
    def test_local_edit_sessions_cannot_open_cloud(self):
        with StudioSession(["stub"],child_factory=FakeChild,allow_local_edits=True,allow_place_open=True) as s:
            with self.assertRaises(ValueError):s.invoke("open_studio_place",{"universe_id":"111","place_id":"222"})
    def test_full_official_tools_opt_in_and_live_mode_switch_on_cloud_place(self):
        launcher=Mock()
        opener=PlaceOpener(launcher=launcher,root_lookup=lambda u:"222")
        with StudioSession(["stub"],child_factory=FakeChild,allow_place_open=True,place_opener=opener,allow_all_tools=False,allow_mode_switch=True) as s:
            s.invoke("open_studio_place",{"universe_id":"111","place_id":"222"})
            s.child.records=[self.cloud()]
            self.assertEqual(s.verify_development()["read_only"],True)
            with self.assertRaises(ValueError):s.invoke("multi_edit",{"studio_id":"cloud-id"})
            with self.assertRaises(ValueError):s.invoke("execute_luau",{"studio_id":"cloud-id"})
            with self.assertRaises(ValueError):s.invoke("open_cloud_invoke",{"studio_id":"cloud-id"})
            switched=s.invoke("set_studio_access_mode",{"mode":"full"})["structuredContent"]
            self.assertEqual(switched["mode"],"full")
            self.assertEqual(switched["read_only"],False)
            self.assertEqual(s.verify_development()["read_only"],False)
            names=[t["name"] for t in s.visible_catalog()]
            for expected in ("multi_edit","execute_luau","open_cloud_invoke","unknown_future_tool","open_studio_place","get_open_place_status","set_studio_access_mode"):
                self.assertIn(expected,names)
            for name in ("multi_edit","execute_luau","open_cloud_invoke","unknown_future_tool"):
                self.assertFalse(s.invoke(name,{"studio_id":"cloud-id"}).get("isError",False))
            # Stale/wrong studio_id is still rejected in full mode when studio_id is passed.
            with self.assertRaises(ValueError):s.invoke("execute_luau",{"studio_id":"wrong-id"})
            # Switching back to read_only immediately re-locks cloud edits.
            reverted=s.invoke("set_studio_access_mode",{"mode":"read_only"})["structuredContent"]
            self.assertEqual(reverted["read_only"],True)
            with self.assertRaises(ValueError):s.invoke("multi_edit",{"studio_id":"cloud-id"})
    def test_prior_studios_retire_once_on_verified_open_or_fallback(self):
        t=[10.0]
        prior={(101,1.0),(102,2.0)}
        launcher=Mock(return_value=prior)
        retirer=Mock(return_value=2)
        opener=PlaceOpener(launcher=launcher,root_lookup=lambda u:"222",now=lambda:t[0],retirer=retirer)
        with StudioSession(["stub"],child_factory=FakeChild,allow_place_open=True,place_opener=opener) as s:
            self.assertEqual(s.invoke("open_studio_place",{"universe_id":"111","place_id":"222"})["structuredContent"]["status"],"opening")
            retirer.assert_not_called()
            t[0]=25.0
            self.assertEqual(s.invoke("get_open_place_status",{})["structuredContent"]["status"],"opening")
            retirer.assert_not_called()
            s.child.records=[self.cloud()]
            self.assertEqual(s.invoke("get_open_place_status",{})["structuredContent"]["status"],"opened")
            retirer.assert_called_once_with(prior)
            self.assertEqual(s.invoke("get_open_place_status",{})["structuredContent"]["status"],"opened")
            retirer.assert_called_once()
    def test_live_session_retries_transient_empty_snapshot(self):
        session,_=self.setup_session()
        with unittest.mock.patch("studio_session.time.sleep") as sleep:
            with session as s:
                s.live=True
                s.invoke("open_studio_place",{"universe_id":"111","place_id":"222"})
                snapshots=[{"studios":[]},{"studios":[self.cloud()]}]
                s.snapshot=Mock(side_effect=snapshots)
                out=s.invoke("get_studio_state",{"studio_id":"cloud-id"})
                self.assertFalse(out.get("isError",False))
                self.assertEqual(s.snapshot.call_count,2)
                sleep.assert_called_once_with(1.5)
    def test_live_session_survives_multi_poll_bootstrap_slot_alternation(self):
        with unittest.mock.patch("studio_session.time.sleep") as sleep:
            with StudioSession(["stub"],child_factory=FakeChild) as s:
                s.live=True
                start_page={"studios":[{"id":"launcher-id","name":"StartPage","mode":"StartPage","state":"idle"}]}
                s.snapshot=Mock(side_effect=[start_page]*5+[{"studios":[record()]}])
                res=s.invoke("list_roblox_studios",{})["structuredContent"]["studios"]
                self.assertEqual([r["id"] for r in res],["local-fixture-id"])
                self.assertEqual(sleep.call_count,5)

class OfficialInstallPathTests(unittest.TestCase):
    def test_per_user_and_machine_roots(self):
        roots=[PureWindowsPath(r"C:\Users\runner\AppData\Local\Roblox\Versions"),PureWindowsPath(r"C:\Program Files\Roblox\Versions"),PureWindowsPath(r"C:\Program Files (x86)\Roblox\Versions")]
        for root in roots:
            self.assertTrue(official_install_path(root/"version-abc"/"RobloxStudioBeta.exe",roots))
        for invalid in (roots[0]/"other"/"RobloxStudioBeta.exe",roots[0]/"version-abc"/"nested"/"RobloxStudioBeta.exe",roots[0]/"version-abc"/"other.exe",PureWindowsPath(r"C:\Temp\version-abc\RobloxStudioBeta.exe")):
            self.assertFalse(official_install_path(invalid,roots))

if __name__=="__main__":
    unittest.main(verbosity=2)
