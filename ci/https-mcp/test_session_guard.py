import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, MagicMock, patch
import session_guard as sg


class GuardTests(unittest.TestCase):
    def test_checkpoint_keeps_session_and_original_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"relay.json"
            plan=dict(session_id=str(uuid.uuid4()),hours=0,allow_edits=False,hop=0,deadline=12345)
            target={"universe_id":"111","place_id":"222"}
            sg.checkpoint(path,plan,target,"111:1:job")
            resumed=dict(plan,session_id=str(uuid.uuid4()))
            sg.checkpoint(path,resumed,target,"111:1:job",True)
            self.assertEqual(resumed,plan)
            self.assertEqual(set(json.loads(path.read_text())),{"session_id","job","deadline","target"})
            for key,t,p in [("111:2:job",target,plan),("111:1:job",{},plan),
                            ("111:1:job",target,dict(plan,deadline=99999)),
                            ("111:1:job",target,dict(plan,allow_edits=True))]:
                with self.assertRaises(ValueError):
                    sg.checkpoint(path,p,t,key,True)
            with self.assertRaises(FileExistsError):
                sg.checkpoint(path,plan,target,"111:1:job")
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"relay-full.json"
            full_plan=dict(session_id=str(uuid.uuid4()),hours=0,allow_edits=True,allow_all_tools=True,hop=0,deadline=12345)
            target={"universe_id":"111","place_id":"222"}
            sg.checkpoint(path,full_plan,target,"111:1:job")
            resumed=dict(full_plan,session_id=str(uuid.uuid4()))
            sg.checkpoint(path,resumed,target,"111:1:job",True)
            self.assertEqual(resumed["session_id"],full_plan["session_id"])

    def run_checks(self, states, observed="unknown", reset_ok=False, resumed=False):
        s=Mock()
        s.verify_development.side_effect=states
        clock=Mock(return_value=0)
        inspect,reset=Mock(return_value=observed),Mock(return_value=reset_ok)
        guard=sg.Monitor(resumed,clock)
        out=[guard.poll(s,inspect=inspect,reset=reset)]
        for i in range(len(states)):
            clock.return_value=45*(i+1)
            out.append(guard.poll(s,inspect=inspect,reset=reset))
        return out,inspect,reset

    def test_gap_and_recovery_no_login(self):
        out,probe,reset=self.run_checks([TimeoutError(),{},{"verified":True},{}],"login")
        self.assertEqual(out,["idle","transient","transient","healthy","transient"])
        probe.assert_not_called()
        reset.assert_not_called()

    def test_stdio_only_before_ui(self):
        out,probe,reset=self.run_checks([{}]*3,"login",True)
        self.assertEqual(out[-1],"reconnected")
        probe.assert_not_called()
        reset.assert_called_once()

    def test_only_recheck_login_or_missing_process(self):
        for state,want in [("unknown","unconfirmed"),("signed","unconfirmed"),("challenge","blocked"),("closed","closed"),("login","login")]:
            self.assertEqual(self.run_checks([{}]*3,state)[0][-1],want)
        self.assertEqual(self.run_checks([{}]*3,"login",resumed=True)[0][-1],"exhausted")

    def test_no_command_replay(self):
        s=MagicMock()
        s.verify_development.return_value={"verified":True}
        self.assertTrue(sg.reconnect(s))
        s.close.assert_called_once()
        s.__enter__.assert_called_once()
        s.invoke.assert_not_called()


class SameJobTests(unittest.TestCase):
    def test_resume_keeps_id_and_proof_and_no_duplicate_registration_after_outage(self):
        import dev_runner as d
        import os
        import sys
        import time
        with tempfile.TemporaryDirectory() as tmp:
            end=int(time.time()*1000)+1200000
            env={"RS_MACHINE_DEADLINE_MS":str(end),"GITHUB_RUN_ID":"1","GITHUB_RUN_ATTEMPT":"1",
                 "GITHUB_JOB":"unit","RUNNER_TEMP":tmp,"RS_DEV_HOURS":"0"}
            registration=[]
            polls=iter([d.TemporaryRelayError(),{"role":"active"},{"role":"retired"}])
            def post(path, payload):
                if path.endswith("/register"):
                    registration.append(payload.copy())
                    return {"registered":True}
                self.assertTrue(path.endswith("/poll"))
                item=next(polls)
                if isinstance(item,Exception):
                    raise item
                return item
            with patch.dict(os.environ,env,clear=True), patch.object(d,"hosted_only"), \
                 patch.object(d,"hosted_job",return_value=True), patch.object(sg,"hosted_job",return_value=True), \
                 patch.object(d,"Runner") as runner, patch.object(d,"StudioSession") as cls, \
                 patch.object(d,"report_status"), patch.object(d.time,"sleep") as sleep, patch.object(d,"Monitor") as mon:
                studio=cls.return_value.__enter__.return_value
                studio.verify.return_value={"verified":True,"source":"official_studio_mcp","matching_local_fixtures":1}
                studio.visible_catalog.return_value=[]
                runner.return_value.post.side_effect=post
                mon.return_value.poll.return_value="closed"
                with patch.object(sys,"argv",["dev_runner.py"]), self.assertRaises(SystemExit) as caught:
                    d.main()
                self.assertEqual(caught.exception.code,23)
                sleep.assert_called_once_with(5)
                with patch.object(sys,"argv",["dev_runner.py","--resume"]):
                    d.main()
                self.assertEqual(len(registration),2)
                self.assertEqual(registration[0],registration[1])
                self.assertEqual(registration[1]["deadline"],end)
                self.assertEqual(studio.verify.call_count,2)
                mon.assert_called_with(resume=True)


if __name__=="__main__":
    unittest.main()
