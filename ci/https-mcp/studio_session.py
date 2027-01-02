"""Persistent official Studio MCP session; staged development transport.

The exact CI-local fixture and an explicitly selected, verified read-only cloud place are exposed. Tool discovery uses the official
catalog; external/account-wide tools require a future separate authorization.
No automatic replay of mutations. Do not log raw RPC results.
"""
import json
import os
import time
from pathlib import Path
from bridge import Child, ROOT, FIXTURE, local_fixture_count, proof_shape
from place_open import PlaceOpener, OPEN_TOOL, STATUS_TOOL, CLOUD_READ, verified_cloud_record, public_root, cloud_root_from_response

READ = frozenset(("list_roblox_studios","get_studio_state","search_game_tree",
    "inspect_instance","script_search","script_read","script_grep",
    "get_console_output","screen_capture","list_skills","skill"))
EDIT = frozenset(("multi_edit","save_place","start_stop_play","user_mouse_input",
    "user_keyboard_input","character_navigation","generate_procedural_model"))
# Tools with account/network/asset/code-execution effects are intentionally
# not authorized by enabling local edits. Each requires its own policy.
EXTERNAL = frozenset(("execute_luau","open_cloud_invoke","upload_image","store_image",
    "http_get","search_asset","insert_asset","generate_scene","generate_mesh",
    "generate_material","generate_texture","generate_avatar","generate_animation",
    "segment_mesh","auto_setup_avatar","wait_job_finished","create_skill","edit_skill",
    "subagent","submit_feedback"))

def proof_payload(result):
    if not isinstance(result,dict) or result.get("isError"):
        raise RuntimeError("official list failed")
    return result.get("structuredContent",result)

def fixture_records(value,depth=0):
    if depth>12:
        return []
    if isinstance(value,str):
        try: return fixture_records(json.loads(value),depth+1)
        except (ValueError,RecursionError): return []
    if isinstance(value,list):
        return [r for item in value[:100] for r in fixture_records(item,depth+1)]
    if not isinstance(value,dict):
        return []
    if local_fixture_count({k:value[k] for k in ("name","file","persistedToCloud") if k in value})==1:
        return [value]
    return [r for k in ("studios","instances","content","structuredContent","text","result")
            if k in value for r in fixture_records(value[k],depth+1)]

def official_argv():
    if os.name!="nt" or os.getenv("GITHUB_ACTIONS")!="true" or os.getenv("RUNNER_OS")!="Windows":
        raise RuntimeError("GitHub-hosted Windows required")
    if not (Path(os.environ["LOCALAPPDATA"])/"Roblox"/"mcp.bat").is_file() or not (ROOT/"roblox-mcp-stdio.cmd").is_file():
        raise RuntimeError("official launcher missing")
    return ["cmd.exe","/d","/c","roblox-mcp-stdio.cmd"]

MODE_TOOL={
    "name":"set_studio_access_mode",
    "description":"Owner-authenticated live switch between read_only and full official Studio MCP tool access on the active runner without restarting Studio.",
    "inputSchema":{
        "type":"object",
        "properties":{"mode":{"type":"string","enum":["read_only","full"]}},
        "required":["mode"],
        "additionalProperties":False,
    },
    "annotations":{"readOnlyHint":False,"destructiveHint":False,"openWorldHint":False},
}

class StudioSession:
    def __init__(self,argv=None,allow_local_edits=False,child_factory=Child,allow_place_open=False,place_opener=None,allow_all_tools=False,allow_mode_switch=False):
        self.live=argv is None
        self.argv=official_argv() if self.live else argv
        self.child=None
        self.child_factory=child_factory
        self.catalog={}
        self.allow_local_edits=bool(allow_local_edits)
        self.allow_all_tools=bool(allow_all_tools)
        self.allow_mode_switch=bool(allow_mode_switch)
        self.opener=(place_opener or PlaceOpener()) if allow_place_open and (self.allow_all_tools or not self.allow_local_edits) else None
        self.allowed=READ | (EDIT if self.allow_local_edits else frozenset())

    def set_access_mode(self,mode):
        if not self.allow_mode_switch:
            raise ValueError("live mode switch not enabled")
        if mode not in ("read_only","full"):
            raise ValueError("invalid access mode")
        self.allow_all_tools=(mode=="full")
        return {"mode":mode,"read_only":not self.allow_all_tools,"catalog_size":len(self.visible_catalog())}

    def __enter__(self):
        try:
            self.child=self.child_factory(self.argv)
            init=self.child.send("initialize",{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"roblox-ci-session","version":"0.2.0"}})
            if not isinstance(init,dict) or not isinstance(init.get("protocolVersion"),str):
                raise RuntimeError("invalid initialization")
            self.child.send("notifications/initialized",notification=True)
            cursor=None
            seen=set()
            for _ in range(10):
                result=self.child.send("tools/list",{"cursor":cursor} if cursor else {})
                if not isinstance(result,dict) or not isinstance(result.get("tools"),list):
                    raise RuntimeError("invalid catalog")
                for tool in result["tools"]:
                    if not isinstance(tool,dict) or not isinstance(tool.get("name"),str) or not isinstance(tool.get("inputSchema"),dict):
                        raise RuntimeError("invalid catalog entry")
                    name=tool["name"]
                    if name in self.catalog:
                        raise RuntimeError("duplicate tool")
                    self.catalog[name]=tool
                cursor=result.get("nextCursor")
                if not cursor: break
                if not isinstance(cursor,str) or cursor in seen:
                    raise RuntimeError("invalid catalog cursor")
                seen.add(cursor)
            else: raise RuntimeError("catalog too large")
            if "list_roblox_studios" not in self.catalog:
                raise RuntimeError("official discovery unavailable")
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        child,self.child=self.child,None
        self.catalog={}
        if child: child.close()

    def __exit__(self,*args):
        self.close()

    def snapshot(self):
        if not self.child: raise RuntimeError("session closed")
        result=self.child.send("tools/call",{"name":"list_roblox_studios","arguments":{}})
        payload=proof_payload(result)
        count=local_fixture_count(payload)
        if self.live:
            print("OFFICIAL_STUDIO_PROOF_SHAPE="+json.dumps(proof_shape(payload),sort_keys=True),flush=True)
        return payload

    def discover(self):
        payload=self.snapshot()
        return local_fixture_count(payload),fixture_records(payload)

    def verify(self,startup_wait=0):
        deadline=time.monotonic()+min(60,max(0,startup_wait))
        while True:
            try:
                count,_=self.discover()
            except RuntimeError:
                if time.monotonic()>=deadline:raise
                count=0
            if count!=0 or time.monotonic()>=deadline:
                return {"verified":count==1,"matching_local_fixtures":count,"source":"official_studio_mcp"}
            time.sleep(min(5,max(0,deadline-time.monotonic())))

    def verify_development(self, startup_wait=0):
        """Fresh proof of the local fixture or the explicitly selected read-only place."""
        deadline=time.monotonic()+min(60,max(0,startup_wait))
        while True:
            try:
                payload=self.snapshot()
            except RuntimeError:
                if time.monotonic()>=deadline:raise
                time.sleep(min(2,max(0,deadline-time.monotonic())))
                continue
            count=local_fixture_count(payload)
            records=fixture_records(payload)
            local_ok=(count==1 and len(records)==1 and isinstance(records[0].get("id"),str)
                      and bool(records[0]["id"]))
            cloud=verified_cloud_record(payload,self.opener.target) if self.opener and self.opener.target else None
            if cloud is not None and self.opener:
                self.opener.retire_if_ready(verified=True)
            elif self.opener and self.opener.target:
                self.opener.retire_if_ready(verified=False)
            if count<=1 and count==len(records) and cloud is not None:
                if not local_ok or cloud["id"]!=records[0]["id"]:
                    try:
                        state=self._invoke_native("get_studio_state",{"studio_id":cloud["id"]},payload)
                        content=state.get("content")
                        if not state.get("isError") and isinstance(content,list) and any(
                            isinstance(item,dict) and item.get("type")=="text" and
                            isinstance(item.get("text"),str) and item["text"].strip() for item in content):
                            return {"verified":True,"matching_local_fixtures":count,"source":"official_studio_mcp",
                                    "selected_place":{"status":"opened","universe_id":self.opener.target[0],
                                                      "place_id":self.opener.target[1]},"read_only":not self.allow_all_tools}
                    except Exception:
                        pass
            if self.opener and self.opener.target:
                local_ok=False
            if local_ok or time.monotonic()>=deadline:
                return {"verified":local_ok,"matching_local_fixtures":count,"source":"official_studio_mcp"}
            time.sleep(min(5,max(0,deadline-time.monotonic())))

    def resolve_root(self,universe,payload):
        try:
            return public_root(universe)
        except Exception:
            pass
        # Only a fixed, explicitly requested GET; never expose arbitrary Open Cloud.
        records=fixture_records(payload)
        if "open_cloud_invoke" not in self.catalog or local_fixture_count(payload)!=1 or len(records)!=1:
            raise ValueError("root place unavailable; authorized universe read required")
        studio_id=records[0].get("id")
        if not isinstance(studio_id,str) or not studio_id:
            raise ValueError("verified fixture ID unavailable")
        result=self.child.send("tools/call",{"name":"open_cloud_invoke","arguments":{"studio_id":studio_id,"method":"GET","endpoint":"/cloud/v2/universes/"+universe,"scopes":["universe:read"]}})
        return cloud_root_from_response(result,universe)

    def visible_catalog(self):
        names=sorted(self.catalog.keys()) if self.allow_all_tools else sorted(self.allowed & self.catalog.keys())
        tools=[self.catalog[name] for name in names]
        if self.opener:tools.extend((OPEN_TOOL,STATUS_TOOL))
        if self.allow_mode_switch:tools.append(MODE_TOOL)
        return tools

    def invoke(self,name,args):
        if not isinstance(args,dict):
            raise ValueError("invalid arguments")
        max_args=262144 if self.allow_all_tools else 65536
        if len(json.dumps(args,ensure_ascii=False).encode())>max_args:
            raise ValueError("arguments too large")
        if name=="set_studio_access_mode":
            if set(args)!={"mode"}:raise ValueError("expected mode")
            value=self.set_access_mode(args["mode"])
            return {"content":[{"type":"text","text":json.dumps(value)}],"structuredContent":value}
        if name in ("open_studio_place","get_open_place_status"):
            if not self.opener:raise ValueError("place opening not enabled")
            if name=="get_open_place_status" and args:raise ValueError("unexpected arguments")
            payload={}
            snap_attempts=3 if (name=="open_studio_place" and self.live) else 1
            for attempt in range(snap_attempts):
                try:
                    payload=self.snapshot()
                    break
                except RuntimeError:
                    if attempt+1<snap_attempts:
                        time.sleep(1.5)
                        continue
                    if name=="get_open_place_status" and self.live and self.opener.target is not None and not self.opener.launch_failed and self.opener.now()-self.opener.started<90:
                        payload={}
                    else:
                        raise
            value=self.opener.open(args,payload,root_lookup=(lambda u:self.resolve_root(u,payload)) if self.live else None) if name=="open_studio_place" else self.opener.status(payload)
            return {"content":[{"type":"text","text":json.dumps(value)}],"structuredContent":value}
        return self._invoke_native(name,args)

    def _invoke_native(self,name,args,payload=None):
        if name not in self.catalog or (not self.allow_all_tools and name not in self.allowed):
            raise ValueError("tool denied")
        attempts=12 if (payload is None and self.live) else 1
        records=[]
        for attempt in range(attempts):
            try:
                current=self.snapshot() if payload is None else payload
            except RuntimeError:
                if attempt+1<attempts:
                    time.sleep(1.5)
                    continue
                raise
            count=local_fixture_count(current)
            records=fixture_records(current)
            if count!=len(records) or count>1:
                raise RuntimeError("local fixture ambiguous")
            cloud=verified_cloud_record(current,self.opener.target) if self.opener and self.opener.target else None
            if cloud:
                if self.opener:self.opener.retire_if_ready(verified=True)
                records.append(cloud)
            ready=bool(records) and (not (self.opener and self.opener.target) or cloud is not None)
            if not ready and attempt+1<attempts:
                time.sleep(1.5)
                continue
            break
        if not records:
            raise RuntimeError("verified target unavailable")
        ids=[r.get("id") for r in records]
        if any(not isinstance(v,str) or not v for v in ids) or len(set(ids))!=len(ids):
            raise RuntimeError("missing or ambiguous verified studio ID")
        if name=="list_roblox_studios":
            if args:raise ValueError("unexpected arguments")
            data=[{k:r[k] for k in ("id","name","mode","state","persistedToCloud","placeId","universeId") if k in r} for r in records]
            return {"content":[{"type":"text","text":json.dumps({"studios":data})}],"structuredContent":{"studios":data}}
        schema=self.catalog[name].get("inputSchema") or {}
        props=schema.get("properties") if isinstance(schema.get("properties"),dict) else {}
        needs_sid=(not self.allow_all_tools) or ("studio_id" in props) or ("studio_id" in args)
        if needs_sid:
            studio_id=args.get("studio_id")
            if studio_id not in ids:
                raise ValueError("wrong or stale studio ID")
            target=records[ids.index(studio_id)]
            if target.get("persistedToCloud") is True and not self.allow_all_tools and name not in CLOUD_READ:
                raise ValueError("cloud target is read-only")
        elif not self.allow_all_tools and any(r.get("persistedToCloud") is True for r in records) and name not in CLOUD_READ:
            raise ValueError("cloud target is read-only")
        try:
            result=self.child.send("tools/call",{"name":name,"arguments":args},timeout=45)
        except TypeError:
            result=self.child.send("tools/call",{"name":name,"arguments":args})
        if not isinstance(result,dict):
            raise RuntimeError("invalid tool response")
        return result
