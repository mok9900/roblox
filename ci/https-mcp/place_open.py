"""Owner-selected cloud place opening, without saving/publishing or arbitrary CLI.
Roblox Creator Hub: https://create.roblox.com/docs/studio/cli
The existing authenticated Studio installation and account permissions are reused.
"""
import json
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path
from bridge import safe_env

MAX_ID=2**64-1
ID_PATTERN=r"[1-9][0-9]{0,19}"
OPEN_TOOL={"name":"open_studio_place","description":"Open an explicitly selected Roblox place using the official Studio CLI. Returns launch status, not proof until the exact place and universe are observed. If place_id is omitted, resolve the public root place only. Never saves, publishes or edits the place.","inputSchema":{"type":"object","properties":{"universe_id":{"type":"string","pattern":"^"+ID_PATTERN+"$"},"place_id":{"type":"string","pattern":"^"+ID_PATTERN+"$"}},"required":["universe_id"],"additionalProperties":False},"annotations":{"readOnlyHint":False,"destructiveHint":False,"openWorldHint":True}}
STATUS_TOOL={"name":"get_open_place_status","description":"Check whether the owner-selected place is visible in the official Studio MCP. Never launches or retries.","inputSchema":{"type":"object","properties":{},"additionalProperties":False},"annotations":{"readOnlyHint":True}}
CLOUD_READ=frozenset(("get_studio_state","search_game_tree","inspect_instance","script_search","script_read","script_grep","get_console_output","screen_capture"))

def exact_id(value):
    if type(value) is int:
        value=str(value)
    if not isinstance(value,str) or not re.fullmatch(ID_PATTERN,value) or int(value)>MAX_ID:
        raise ValueError("invalid Roblox ID")
    return value

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise RuntimeError("redirect denied")

def public_root(universe):
    universe=exact_id(universe)
    req=urllib.request.Request("https://games.roblox.com/v1/games?universeIds="+universe,headers={"Accept":"application/json","User-Agent":"Roblox-CI-Place-Resolver/1.0"})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=5) as response:
        raw=response.read(65537)
    if len(raw)>65536:raise ValueError("metadata too large")
    value=json.loads(raw)
    data=value.get("data") if isinstance(value,dict) else None
    if not isinstance(data,list) or len(data)!=1 or not isinstance(data[0],dict):
        raise ValueError("root place not available")
    if exact_id(data[0].get("id"))!=universe:
        raise ValueError("universe mismatch")
    return exact_id(data[0].get("rootPlaceId"))

def resolve_target(args,root_lookup=public_root):
    if not isinstance(args,dict) or set(args)-{"universe_id","place_id"} or "universe_id" not in args:
        raise ValueError("expected universe_id and optional place_id")
    universe=exact_id(args["universe_id"])
    place=exact_id(args["place_id"]) if "place_id" in args else exact_id(root_lookup(universe))
    return universe,place

def matching_cloud_records(value,target,depth=0):
    if depth>12:return []
    if isinstance(value,str):
        try:return matching_cloud_records(json.loads(value),target,depth+1)
        except (ValueError,RecursionError):return []
    if isinstance(value,list):
        return [r for v in value[:100] for r in matching_cloud_records(v,target,depth+1)]
    if not isinstance(value,dict):return []
    if value.get("persistedToCloud") is True:
        try:
            if (exact_id(value.get("universeId")),exact_id(value.get("placeId")))==target:
                return [value]
        except ValueError:pass
        return []
    return [r for k in ("studios","instances","content","structuredContent","text","result") if k in value for r in matching_cloud_records(value[k],target,depth+1)]

def verified_cloud_record(payload,target):
    matches=matching_cloud_records(payload,target)
    if len(matches)!=1:return None
    r=matches[0]
    if not isinstance(r.get("id"),str) or not r["id"] or str(r.get("mode","")).casefold()!="edit":
        return None
    return r

def studio_executable():
    if os.name!="nt" or os.getenv("GITHUB_ACTIONS")!="true" or os.getenv("RUNNER_OS")!="Windows":
        raise RuntimeError("GitHub-hosted Windows required")
    import psutil
    root=(Path(os.environ["LOCALAPPDATA"])/"Roblox"/"Versions").resolve(strict=True)
    found=set()
    for proc in psutil.process_iter(["name","exe"]):
        try:
            if (proc.info["name"] or "").casefold()!="robloxstudiobeta.exe":continue
            p=Path(proc.info["exe"]).resolve(strict=True)
            rel=p.relative_to(root)
            if len(rel.parts)==2 and rel.parts[0].casefold().startswith("version-") and p.name.casefold()=="robloxstudiobeta.exe" and p.is_file():
                found.add(p)
        except (OSError,ValueError,TypeError,psutil.Error):continue
    if len(found)!=1:raise RuntimeError("unique running official Studio executable unavailable")
    return next(iter(found))

def launch_place(target):
    universe,place=map(exact_id,target)
    exe=studio_executable()
    subprocess.Popen([str(exe),"--task","EditPlace","--placeId",place,"--universeId",universe],cwd=str(exe.parent),env=safe_env(),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,shell=False)

class PlaceOpener:
    def __init__(self,launcher=launch_place,root_lookup=public_root,now=time.monotonic):
        self.launcher=launcher
        self.root_lookup=root_lookup
        self.now=now
        self.target=None
        self.started=0
        self.attempted=set()
        self.launch_failed=False

    def status(self,payload):
        if self.target is None:return {"status":"idle"}
        result={"universe_id":self.target[0],"place_id":self.target[1]}
        record=verified_cloud_record(payload,self.target)
        if record is not None:
            return {**result,"status":"opened","studio_id":record["id"],"name":record.get("name",""),"mode":record["mode"]}
        return {**result,"status":"not_verified" if self.launch_failed or self.now()-self.started>=90 else "opening"}

    def open(self,args,payload):
        target=resolve_target(args,self.root_lookup)
        if target==self.target:return self.status(payload)
        if self.target is not None and self.status(payload)["status"]=="opening":
            raise RuntimeError("previous launch still pending")
        if target in self.attempted:raise RuntimeError("previous launch not replayed")
        if len(self.attempted)>=8:raise RuntimeError("bounded place launch limit reached")
        self.target=target
        self.started=self.now()
        self.launch_failed=False
        if verified_cloud_record(payload,target) is not None:
            return self.status(payload)
        self.attempted.add(target)
        try:self.launcher(target)
        except Exception:
            self.launch_failed=True
            raise RuntimeError("launch failed; outcome not verified") from None
        return self.status(payload)
