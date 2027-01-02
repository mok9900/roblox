"""Finite, explicitly started development session with a 30-minute handoff.

No permanent schedule; at most 24 hours from the first ready runner.
Read-only rolling until durable place checkpoint transfer is implemented.
"""
import argparse
import json
import os
import time
import urllib.request
import uuid
from runner import Runner, OPENER, hosted_only, TemporaryRelayError
from studio_session import StudioSession
from place_open import exact_id
from status_reporter import report_status
from session_guard import Monitor, RECHECK, bind_job, hosted_job

WORKFLOW="https://api.github.com/repos/mok9900/roblox/actions/workflows/roblox-workers-relay-dev.yml/dispatches"
OVERLAP_MS=1800000
RUN_MS=15000000
MAX_HOP=7

def now_ms():
    return int(time.time()*1000)

# Single-machine mode uses the job's measured remaining budget, not a fresh
# six-hour clock after login. Reserve cleanup time before the hosted job limit.
MAX_MACHINE_MS=358*60000

def session_plan(hours,sid,end,hop,edits,now,machine_deadline=None,all_tools=False):
    all_tools=bool(all_tools)
    if hours==0:
        if sid or end or hop!=0 or (edits and not all_tools):
            raise ValueError("maximum machine mode requires one initial read-only runner")
        if type(machine_deadline) is not int or not now<machine_deadline<=now+MAX_MACHINE_MS:
            raise ValueError("invalid remaining machine budget")
        plan={"session_id":str(uuid.uuid4()),"session_end":machine_deadline,
              "deadline":machine_deadline,"hop":0,"hours":0,"allow_edits":all_tools}
        if all_tools:plan["allow_all_tools"]=True
        return plan
    if not 1<=hours<=24 or not 0<=hop<=MAX_HOP:
        raise ValueError("invalid development duration or hop")
    eff_edits=bool(edits or all_tools)
    if eff_edits and hours>4:
        raise ValueError("rolling edits require durable checkpoint transfer")
    if hop==0:
        if sid or end: raise ValueError("initial session has no predecessor")
        sid=str(uuid.uuid4())
        end=now+hours*3600000
    elif not sid or str(uuid.UUID(sid))!=sid or not now<end<=now+hours*3600000 or eff_edits:
        raise ValueError("invalid or expired successor session")
    plan={"session_id":sid,"session_end":end,"deadline":min(end,now+RUN_MS),
          "hop":hop,"hours":hours,"allow_edits":eff_edits}
    if all_tools:plan["allow_all_tools"]=True
    return plan

def successor_payload(plan):
    if plan["allow_edits"] or plan.get("allow_all_tools") or plan["hop"]>=MAX_HOP or plan["deadline"]>=plan["session_end"]:
        return None
    return {"ref":"main","inputs":{"windows_runner":"windows-2022","dev_hours":str(plan["hours"]),
        "dev_session_id":plan["session_id"],"dev_session_end":str(plan["session_end"]),
        "dev_hop":str(plan["hop"]+1),"dev_allow_local_edits":"false"}}

def start_successor(plan):
    payload=successor_payload(plan)
    if payload is None:return False
    request=urllib.request.Request(WORKFLOW,data=json.dumps(payload).encode(),method="POST",
        headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"],"Accept":"application/vnd.github+json",
                 "Content-Type":"application/json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"roblox-ci-dev/0.2"})
    with OPENER.open(request,timeout=25) as response:
        if response.status not in (200,204):
            raise RuntimeError("successor dispatch rejected")
    return True

def mcp_error(message):
    return {"content":[{"type":"text","text":message}],"isError":True}

def execute(job,session):
    rid=job.get("request_id")
    if not isinstance(rid,str) or str(uuid.UUID(rid))!=rid or type(job.get("generation")) is not int:
        raise ValueError("invalid fenced request")
    a=job.get("action")
    if not isinstance(a,dict) or not isinstance(a.get("name"),str) or not isinstance(a.get("arguments"),dict):
        raise ValueError("invalid action")
    try:
        if a["name"]=="verify_ci_studio":
            if a["arguments"]:raise ValueError("unexpected arguments")
            proof=session.verify_development(startup_wait=10 if getattr(session,"live",False) is True else 0)
            result={"content":[{"type":"text","text":json.dumps(proof)}],"isError":not proof["verified"]}
        else:
            result=session.invoke(a["name"],a["arguments"])
        max_result=480000 if getattr(session,"allow_all_tools",False) is True else 59000
        if not isinstance(result,dict) or not isinstance(result.get("content"),list) or len(json.dumps(result,ensure_ascii=False).encode())>max_result:
            result=mcp_error("Result exceeds supported size or format; outcome may be unknown.")
    except Exception:
        result=mcp_error("Official Studio request failed or target unavailable. Do not replay edits automatically.")
    return {"request_id":rid,"generation":job["generation"],"result":result}

def smoke_target(universe,place,hop,edits,hours,all_tools=False):
    if not universe and not place:return None
    if all_tools:
        if not universe or hop!=0 or hours not in (0,1,2,3,4):
            raise ValueError("place smoke requires initial single-machine or bounded mode")
    elif not universe or hop!=0 or edits or hours not in (0,1):
        raise ValueError("place smoke requires initial read-only single-machine or one-hour mode")
    target={"universe_id":exact_id(universe)}
    if place:target["place_id"]=exact_id(place)
    return target

def smoke_place(session,target,now=time.monotonic,sleep=time.sleep):
    """One explicit launch, bounded observation, and exact native read proof."""
    try:
        result=session.invoke("open_studio_place",target)
    except Exception:
        return "RS_PLACE_SMOKE_OPEN_FAILED"
    deadline=now()+100
    read_failures=0
    while True:
        if not isinstance(result,dict) or result.get("isError"):return "RS_PLACE_SMOKE_OPEN_FAILED"
        value=result.get("structuredContent",{})
        if not isinstance(value,dict):return "RS_PLACE_SMOKE_NOT_VERIFIED"
        if value.get("universe_id")!=target["universe_id"] or ("place_id" in target and value.get("place_id")!=target["place_id"]):
            return "RS_PLACE_SMOKE_ID_MISMATCH"
        if value.get("status")=="opened":
            studio_id=value.get("studio_id")
            if not isinstance(studio_id,str) or not studio_id:return "RS_PLACE_SMOKE_NOT_VERIFIED"
            try:
                state=session.invoke("get_studio_state",{"studio_id":studio_id})
                if isinstance(state,dict) and not state.get("isError") and isinstance(state.get("content"),list) and any(isinstance(item,dict) and item.get("type")=="text" and isinstance(item.get("text"),str) and item["text"].strip() for item in state["content"]):
                    return "RS_PLACE_SMOKE_EXACT_NATIVE_READ_VERIFIED"
            except Exception:
                pass
            read_failures+=1
            if read_failures>=4 or now()>=deadline:
                return "RS_PLACE_SMOKE_NATIVE_READ_FAILED"
        elif value.get("status") not in ("opening","not_verified") or (value.get("status")=="not_verified" and read_failures==0):
            return "RS_PLACE_SMOKE_NOT_VERIFIED"
        if now()>=deadline:
            return "RS_PLACE_SMOKE_NATIVE_READ_FAILED" if read_failures else "RS_PLACE_SMOKE_NOT_VERIFIED"
        sleep(min(5,max(0,deadline-now())))
        try:result=session.invoke("get_open_place_status",{})
        except Exception:return "RS_PLACE_SMOKE_NATIVE_READ_FAILED" if read_failures else "RS_PLACE_SMOKE_NOT_VERIFIED"

def main():
    hosted_only()
    p=argparse.ArgumentParser()
    p.add_argument("--validate-only",action="store_true")
    p.add_argument("--resume",action="store_true")
    args=p.parse_args()
    hours=int(os.environ.get("RS_DEV_HOURS","0"))
    sid=os.environ.get("RS_DEV_SESSION_ID","")
    end=int(os.environ.get("RS_DEV_SESSION_END","") or 0)
    hop=int(os.environ.get("RS_DEV_HOP","") or 0)
    edits=os.environ.get("RS_DEV_ALLOW_EDITS","false").lower()=="true"
    all_tools=os.environ.get("RS_DEV_ALLOW_ALL_TOOLS","false").lower()=="true"
    mode_switch=os.environ.get("RS_DEV_ALLOW_MODE_SWITCH","false").lower()=="true"
    if mode_switch and (hop!=0 or hours not in (0,1,2,3,4) or (edits and not all_tools)):
        mode_switch=False
    machine_deadline=int(os.environ["RS_MACHINE_DEADLINE_MS"]) if hours==0 else None
    session_plan(hours,sid,end,hop,edits,now_ms(),machine_deadline,all_tools=all_tools)
    target=smoke_target(os.environ.get("RS_DEV_SMOKE_UNIVERSE",""),os.environ.get("RS_DEV_SMOKE_PLACE",""),hop,edits,hours,all_tools=all_tools)
    if not hosted_job() or (args.resume and hours!=0):
        raise RuntimeError("invalid hosted runner or resume mode")
    if args.validate_only:return
    client=Runner()
    report_status("verifying_studio_mcp",client=client)
    session_kwargs={"allow_local_edits":edits,"allow_place_open":(all_tools or not edits)}
    if all_tools:session_kwargs["allow_all_tools"]=True
    if mode_switch:session_kwargs["allow_mode_switch"]=True
    with StudioSession(**session_kwargs) as session:
        proof=session.verify(startup_wait=60)
        if not proof["verified"]:raise RuntimeError("official fixture unavailable")
        session.invoke("list_roblox_studios",{})
        if target:
            report_status("opening_place",client=client)
            outcome=smoke_place(session,target)
            print(outcome,flush=True)
            proof=session.verify_development(startup_wait=30)
            if not proof["verified"]:
                print("RS_DEVELOPMENT_NO_VERIFIED_TARGET",flush=True)
                raise RuntimeError("no verified target after place smoke")
            selected=proof.get("selected_place") or {}
            expected_read_only=not all_tools
            if (proof.get("read_only") is not expected_read_only or selected.get("status")!="opened"
                    or any(selected.get(k)!=v for k,v in target.items())):
                print("RS_DEVELOPMENT_SELECTED_PLACE_NO_LONGER_VERIFIED",flush=True)
                raise RuntimeError("selected place disappeared after smoke")
            if proof.get("selected_place"):
                print("RS_DEVELOPMENT_CLOUD_FULL_PROOF_VERIFIED" if all_tools else "RS_DEVELOPMENT_CLOUD_READ_PROOF_VERIFIED",flush=True)
        plan=session_plan(hours,sid,end,hop,edits,now_ms(),machine_deadline,all_tools=all_tools)
        monitor=None
        if hours==0:
            bind_job(plan,target,args.resume)
            monitor=Monitor(resume=args.resume)
        registration={k:plan[k] for k in ("session_id","session_end","deadline","allow_edits")}
        if getattr(session,"allow_all_tools",False) is True:
            registration["allow_all_tools"]=True
        if getattr(session,"allow_mode_switch",False) is True:
            registration["allow_mode_switch"]=True
        registration.update(proof=proof,catalog=session.visible_catalog())
        if client.post("/development/register",registration).get("registered") is not True:
            raise RuntimeError("development registration failed")
        print("RS_DEVELOPMENT_REGISTERED",flush=True)
        report_status("registered",client=client)
        dispatched=False
        errors=0
        outages=0
        fast_poll_until=0.0
        while now_ms()<plan["deadline"]:
            try:
                job=client.post("/development/poll",{"session_id":plan["session_id"]})
                role=job.get("role")
                if role=="retired":
                    print("RS_HANDOFF_COMPLETE",flush=True)
                    return
                if role not in ("active","standby"):raise RuntimeError("invalid role")
                if job.get("request_id") is not None:
                    if role!="active":raise RuntimeError("standby received work")
                    prev_all=getattr(session,"allow_all_tools",False) is True
                    result=execute(job,session)
                    if job.get("action",{}).get("name")=="set_studio_access_mode" and not result["result"].get("isError"):
                        now_all=getattr(session,"allow_all_tools",False) is True
                        updated=dict(registration,allow_edits=bool(edits or now_all),allow_all_tools=now_all,mode_update=True,catalog=session.visible_catalog(),proof=session.verify_development())
                        if updated["proof"].get("verified") is True and client.post("/development/register",updated).get("registered") is True:
                            registration.clear()
                            registration.update(updated)
                            print(f"RS_DEVELOPMENT_MODE_UPDATED allow_all_tools={now_all} catalog_size={len(registration['catalog'])}",flush=True)
                        else:
                            if hasattr(session,"allow_all_tools"):session.allow_all_tools=prev_all
                            result["result"]=mcp_error("Live access mode switch failed to sync with relay; previous mode preserved.")
                    if client.post("/development/result",result).get("accepted") is not True:
                        raise RuntimeError("result not accepted")
                    print("RS_DEVELOPMENT_RESULT_ACCEPTED",flush=True)
                    fast_poll_until=time.monotonic()+20.0
                if monitor and role=="active" and job.get("request_id") is None:
                    observation=monitor.poll(session)
                    if observation not in ("idle","healthy"):
                        print("RS_SESSION_HEALTH="+observation,flush=True)
                    if observation in ("closed","login"):
                        if now_ms()+180000>=plan["deadline"]:
                            raise SystemExit("RS_INSUFFICIENT_RECOVERY_BUDGET")
                        report_status("verifying_studio_mcp",signals=["recheck_"+observation],client=client)
                        raise SystemExit(RECHECK)
                    if observation in ("blocked","exhausted"):
                        report_status("blocked",signals=["recheck_"+observation],client=client)
                        raise SystemExit("RS_RECHECK_STOPPED")
                    if observation=="reconnected":
                        now_all=getattr(session,"allow_all_tools",False) is True
                        registration["allow_edits"]=bool(edits or now_all)
                        if now_all:registration["allow_all_tools"]=True
                        elif "allow_all_tools" in registration:registration["allow_all_tools"]=False
                        registration["catalog"]=session.visible_catalog()
                        registration["proof"]=session.verify_development()
                        if registration["proof"].get("verified") is True:
                            if client.post("/development/register",registration).get("registered") is not True:
                                raise RuntimeError("renewal failed")
                if role=="active" and not dispatched and now_ms()>=plan["deadline"]-OVERLAP_MS and successor_payload(plan):
                    dispatched=True
                    try:
                        if start_successor(plan):print("RS_SUCCESSOR_DISPATCHED",flush=True)
                    except Exception:
                        # An ambiguous dispatch response must not create another job.
                        print("RS_SUCCESSOR_DISPATCH_UNCONFIRMED",flush=True)
                errors=0
                outages=0
            except TemporaryRelayError:
                if hours!=0:
                    errors+=1
                    if errors>=5:raise RuntimeError("development relay unavailable") from None
                outages=min(outages+1,5)
                pause=min(60,5*2**(outages-1),max(0,(plan["deadline"]-now_ms())/1000))
                print("RS_NETWORK_WAIT_NO_LOGIN",flush=True)
                time.sleep(pause)
                continue
            except Exception:
                errors+=1
                print("RS_DEVELOPMENT_RELAY_FAILURE",flush=True)
                if errors>=5:raise RuntimeError("development relay unavailable") from None
            time.sleep(0.25 if time.monotonic()<fast_poll_until else 2.5)
        print("RS_DEVELOPMENT_DEADLINE_REACHED",flush=True)
        report_status("deadline_reached",client=client)

if __name__=="__main__":
    try: main()
    except Exception: raise SystemExit("RS_DEVELOPMENT_FAILED: details withheld") from None

