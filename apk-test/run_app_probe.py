import subprocess, time, re, pathlib, json, xml.etree.ElementTree as ET, sys
E=pathlib.Path("evidence"); E.mkdir(exist_ok=True)
PKG="com.blogspot.newapphorizons.fakegps"
ACT=PKG+"/.ui.views.MainActivity"
OBS="qa.aster.probe"
def adb(*args, check=True):
    p=subprocess.run(["adb","-s","emulator-5554",*args],capture_output=True,text=True,timeout=45)
    if check and p.returncode: raise RuntimeError("adb "+str(args[:3])+": "+p.stderr[-400:])
    return p.stdout.strip()
def shell(*args,check=True): return adb("shell",*args,check=check)
def snap(tag):
    for _ in range(3):
        try:
            shell("uiautomator","dump","/sdcard/aster-qa.xml")
            xml=adb("exec-out","cat","/sdcard/aster-qa.xml")
            root=ET.fromstring(xml)
            (E/(tag+".xml")).write_text(xml)
            with (E/(tag+".png")).open("wb") as f: subprocess.run(["adb","-s","emulator-5554","exec-out","screencap","-p"],stdout=f,check=True)
            return root
        except Exception: time.sleep(1)
    raise RuntimeError("UI not available")
def find(root, ids=(), labels=()):
    for n in root.iter("node"):
        rid=n.get("resource-id","").split("/")[-1]
        txt=n.get("text","").strip().lower()
        desc=n.get("content-desc","").strip().lower()
        if n.get("enabled")=="true" and (rid in ids or txt in labels or desc in labels):
            return n
def tap(n):
    a,b,c,d=map(int,re.findall(r"\d+",n.get("bounds","")))
    assert c>a and d>b
    shell("input","tap",str((a+c)//2),str((b+d)//2))
def dismiss_setup(tag):
    # Local disposable app only. No account or external service sign-in.
    for i in range(12):
        rt=snap(tag+"-setup-"+str(i))
        if find(rt,ids=("activity_main_fab",)): return True
        n=find(rt,ids=("permission_allow_foreground_only_button","permission_allow_button","permission_allow_one_time_button"),
            labels=("accept","i agree","agree","while using the app","allow","got it","continue","ok","not now"))
        if n is None: time.sleep(2)
        else: tap(n); time.sleep(2)
    return False
def observe(phase):
    shell("am","force-stop",OBS)
    shell("am","start","-W","-n",OBS+"/.LocationProbe","--es","phase",phase)
    time.sleep(10)
    (E/(phase+"-location.txt")).write_text(shell("dumpsys","location"))
    lines=adb("logcat","-d","-s","ASTER_QA:I","*:S")
    lines=[line for line in lines.splitlines() if " "+phase+" " in line]
    (E/(phase+"-observer.log")).write_text("\n".join(lines)+"\n")
    print("\n".join(lines),flush=True)
    return {"local_http":any("HTTP status=200 expectedPayload=true" in s for s in lines),
            "https":any("HTTPS status=200" in s for s in lines),
            "mock":any(" mock=true " in s for s in lines),
            "location_seen":any(" lat=" in s for s in lines)}
def launch(): shell("am","start","-W","-n",ACT); time.sleep(5)
def service(tag):
    result=shell("dumpsys","activity","services",PKG)
    (E/(tag+"-service.txt")).write_text(result)
    return "FakeGPSServiceV2" in result and "ServiceRecord" in result
def click_fab(tag):
    root=snap(tag)
    n=find(root,ids=("activity_main_fab",))
    if not n: return False
    tap(n); return True
summary={}
assert shell("getprop","ro.kernel.qemu")=="1"
shell("settings","put","global","development_settings_enabled","1")
shell("cmd","location","set-location-enabled","true",check=False)
adb("install","-g","probe.apk")
for variant,file in [("original","original.apk"),("candidate","AsTeR_Ai_Les_OSM_beta.apk")]:
    record={}; summary[variant]=record
    try:
        result=adb("install","-g",file,check=False);record["install"]=result;print(variant,result,flush=True)
        if "Success" not in result: continue
        shell("appops","set",PKG,"android:mock_location","allow")
        shell("appops","get",PKG,"android:mock_location")
        # A synthetic emulator baseline in the ocean; no user location.
        adb("emu","geo","fix","-25.0","0.5")
        time.sleep(3)
        record["before"]=observe(variant+"-before")
        launch()
        record["ui_ready"]=dismiss_setup(variant)
        if not record["ui_ready"]: continue
        # Change the center of the app's map using its normal UI.
        root=snap(variant+"-before-pan")
        mapnode=find(root,ids=("map",))
        if mapnode:
            a,b,c,d=map(int,re.findall(r"\d+",mapnode.get("bounds","")))
            if c-a>100 and d-b>100:
                shell("input","swipe",str((a+c)//2),str((b+d)//2),str((a+c)//2+min(150,(c-a)//4)),str((b+d)//2- min(120,(d-b)//4)),"450")
        time.sleep(2)
        record["start_tapped"]=click_fab(variant+"-start-ui")
        time.sleep(8)
        snap(variant+"-after-start")
        record["active_service"]=service(variant+"-active")
        record["active"]=observe(variant+"-active")
        launch()
        record["stop_tapped"]=click_fab(variant+"-stop-ui") if record["active_service"] else False
        time.sleep(6)
        record["service_after_stop"]=service(variant+"-stopped")
        # Re-feed ordinary emulator GPS to see if normal state returns.
        adb("emu","geo","fix","-25.0","0.5")
        record["after"]=observe(variant+"-after")
        (E/(variant+"-crash.txt")).write_text(adb("logcat","-d","-b","crash"))
    except Exception as e:
        record["error"]=str(e)
    finally:
        shell("am","force-stop",PKG,check=False)
        adb("uninstall",PKG,check=False)
        shell("am","force-stop",OBS,check=False)
        (E/"summary.json").write_text(json.dumps(summary,indent=2))
print(json.dumps(summary,indent=2),flush=True)
# The isolated pass criterion is deliberately independent of third-party services.
c=summary.get("candidate",{})
if not (c.get("active_service") and c.get("active",{}).get("mock") and c.get("before",{}).get("local_http") and c.get("active",{}).get("local_http") and c.get("after",{}).get("local_http") and c.get("stop_tapped") and c.get("service_after_stop") is False):
    sys.exit("CANDIDATE_UI_OR_NETWORK_OR_LOCATION_NOT_VERIFIED")
print("CANDIDATE_ISOLATED_MOCK_LOCATION_AND_NETWORK_PASS")
