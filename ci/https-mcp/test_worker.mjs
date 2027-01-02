import test from "node:test";
import assert from "node:assert/strict";
import {Relay, validResult, runnerIdentity, attachPlaceStatus} from "./worker.mjs";

const proof={verified:true,matching_local_fixtures:1,source:"official_studio_mcp"};
const call=(relay,path,runner,body)=>relay.fetch(new Request("https://relay.internal"+path,{method:"POST",headers:{"Content-Type":"application/json",...(runner?{"X-Verified-Runner":runner}:{})},...(body?{body:JSON.stringify(body)}:{})}));

test("proof requires exact type, count and source",()=>{
  assert.equal(validResult(proof),true);
  assert.equal(validResult({...proof,matching_local_fixtures:2}),false);
  assert.equal(validResult({...proof,verified:"true"}),false);
  assert.equal(validResult({...proof,source:"fixture"}),false);
  assert.equal(validResult({...proof,verified:false,matching_local_fixtures:0}),true);
});

test("runner identity requires exact repo ID, workflow and hosted runner",()=>{
  const p={repository:"mok9900/roblox",repository_id:"911533556",ref:"refs/heads/main",runner_environment:"github-hosted",workflow_ref:"mok9900/roblox/.github/workflows/roblox-workers-relay-live.yml@refs/heads/main",event_name:"push",run_id:"100",run_attempt:"1"};
  assert.equal(runnerIdentity(p),"100:1");
  for(const change of [{repository_id:"123"},{runner_environment:"self-hosted"},{ref:"refs/heads/other"},{workflow_ref:"other"},{event_name:"pull_request"}]){
    assert.throws(()=>runnerIdentity({...p,...change}));
  }
});

test("offline, unauthorized, and stale responses fail closed",async()=>{
  const r=new Relay();
  assert.equal((await call(r,"/request")).status,503);
  assert.equal((await call(r,"/runner/poll")).status,401);
  assert.equal((await call(r,"/runner/result","1:1",{request_id:"unknown",result:proof})).status,409);
});

test("authenticated relay routes one request and accepts only matching proof",async()=>{
  const r=new Relay(), first="100:1", other="200:1";
  assert.deepEqual(await (await call(r,"/runner/poll",first)).json(),{request_id:null});
  assert.equal((await call(r,"/runner/poll",other)).status,409);
  const pending=call(r,"/request");
  assert.equal((await call(r,"/request")).status,409);
  const job=await (await call(r,"/runner/poll",first)).json();
  assert.equal(job.action,"verify_ci_studio");
  assert.match(job.request_id,/^[0-9a-f-]{36}$/);
  assert.deepEqual(await (await call(r,"/runner/poll",first)).json(),{request_id:null});
  assert.equal((await call(r,"/runner/result",other,{request_id:job.request_id,result:proof})).status,409);
  assert.equal((await call(r,"/runner/result",first,{request_id:job.request_id,result:{...proof,matching_local_fixtures:0}})).status,400);
  assert.equal((await call(r,"/runner/result",first,{request_id:job.request_id,result:proof})).status,200);
  assert.deepEqual(await (await pending).json(),proof);
  assert.equal((await call(r,"/runner/result",first,{request_id:job.request_id,result:proof})).status,409);
});

import {HandoffModel} from "./handoff-model.mjs";

function scenario(){
  let t=0;
  const m=new HandoffModel({now:()=>t,sessionEnd:7200000});
  assert.equal(m.admit("100:1",3600000,proof),true);
  return {m,at:(v)=>{t=v;}};
}
test("bounded handoff admits a verified successor only in the overlap window",()=>{
  const {m,at}=scenario();
  at(1799999);
  assert.equal(m.admit("200:1",7200000,proof),false);
  at(1800000);
  assert.equal(m.admit("200:1",7200000,{...proof,verified:false,matching_local_fixtures:0}),false);
  assert.equal(m.admit("200:1",7200000,proof),true);
  assert.equal(m.admit("300:1",7200000,proof),false);
  assert.equal(m.heartbeat("100:1"),true);
  assert.equal(m.begin("r1").runner,"100:1");
  assert.equal(m.promote(),false);
  assert.equal(m.finish("200:1","r1",1),false);
  assert.equal(m.finish("100:1","r1",1),true);
  assert.equal(m.promote(),true);
  assert.equal(m.heartbeat("100:1"),false);
  assert.deepEqual(m.begin("r2"),{requestId:"r2",runner:"200:1",generation:2});
  assert.equal(m.finish("100:1","r2",1),false);
  assert.equal(m.finish("200:1","r2",2),true);
});
test("stale successor cannot take traffic; old runner remains available",()=>{
  const {m,at}=scenario();
  at(1800000);
  assert.equal(m.admit("200:1",7200000,proof),true);
  at(1820001);m.heartbeat("100:1");
  assert.equal(m.promote(),false);
  assert.equal(m.begin("r").runner,"100:1");
});
test("session expiry and ambiguous requests fail closed",()=>{
  const {m,at}=scenario();
  at(1800000);m.heartbeat("100:1");
  assert.equal(m.admit("200:1",7200001,proof),false);
  assert.equal(m.admit("200:1",7200000,proof),true);
  const old=m.begin("old");
  assert.equal(m.promote(),false);
  assert.equal(m.abandon("old",old.generation),true);
  assert.equal(m.promote(),true);
  assert.equal(m.finish("100:1","old",old.generation),false);
  at(7200000);
  assert.equal(m.begin("new"),null);
  assert.equal(m.heartbeat("200:1"),false);
  assert.equal(m.admit("300:1",7300000,proof),false);
});

import {DevelopmentBroker} from "./development_broker.mjs";
const sid="12345678-1234-4234-9234-123456789012";
const cat=[{name:"list_roblox_studios",inputSchema:{type:"object"}},{name:"get_studio_state",inputSchema:{type:"object"}}];
function devScenario(){
  let t=1000;
  const b=new DevelopmentBroker({now:()=>t,requestTimeout:1000});
  const reg={session_id:sid,session_end:7201000,deadline:3601000,allow_edits:false,proof,catalog:cat};
  assert.equal(b.register("100:1",reg).status,200);
  return {b,reg,at:v=>{t=v;}};
}
test("development broker requires live proof and separately authenticated workflow",()=>{
  const p={repository:"mok9900/roblox",repository_id:"911533556",ref:"refs/heads/main",runner_environment:"github-hosted",workflow_ref:"mok9900/roblox/.github/workflows/roblox-workers-relay-dev.yml@refs/heads/main",event_name:"workflow_dispatch",run_id:"100",run_attempt:"1"};
  assert.equal(runnerIdentity(p,false,true),"100:1");
  assert.throws(()=>runnerIdentity({...p,event_name:"push"},false,true));
  assert.throws(()=>runnerIdentity(p));
  const {b,reg,at}=devScenario();
  at(1801000);
  assert.equal(b.register("200:1",{...reg,deadline:7201000,proof:{...proof,verified:false}}).status,400);
  assert.equal(b.register("200:1",{...reg,deadline:7201000,catalog:[...cat,{name:"open_cloud_invoke",inputSchema:{type:"object"}}]}).status,400);
});
test("real broker handoff drains old request and fences late results",async()=>{
  const {b,reg,at}=devScenario();
  at(1800999);b.poll("100:1",{session_id:sid});
  assert.equal(b.register("200:1",{...reg,deadline:7201000}).status,409);
  at(1801000);b.poll("100:1",{session_id:sid});
  const pending=b.request({name:"get_studio_state",arguments:{studio_id:"old"}});
  const job=b.poll("100:1",{session_id:sid}).value;
  assert.equal(job.action.name,"get_studio_state");
  assert.equal(b.register("200:1",{...reg,deadline:7201000}).status,200);
  assert.equal(b.poll("200:1",{session_id:sid}).value.role,"standby");
  const result={request_id:job.request_id,generation:job.generation,result:{content:[{type:"text",text:"ok"}]}};
  assert.equal(b.result("200:1",result).status,409);
  assert.equal(b.result("100:1",result).status,200);
  assert.equal((await pending).status,200);
  assert.equal(b.poll("100:1",{session_id:sid}).value.role,"retired");
  assert.equal(b.poll("200:1",{session_id:sid}).value.role,"active");
  assert.equal(b.result("100:1",result).status,409);
  assert.equal(b.request({name:"execute_luau",arguments:{}}).status,403);
});
test("finite development session expires and cannot accept another session early",()=>{
  const {b,reg,at}=devScenario();
  assert.equal(b.register("200:1",{...reg,session_id:"22345678-1234-4234-9234-123456789012"}).status,409);
  at(7201000);
  assert.equal(b.catalog().status,503);
  assert.equal(b.poll("100:1",{session_id:sid}).status,410);
});

import {DurableDevelopmentRelay} from "./development_broker.mjs";
class MemoryStorage {
  constructor(initial){this.value=initial===undefined?undefined:structuredClone(initial);this.fail=false;}
  async get(key){assert.equal(key,"development-state-v1");return this.value===undefined?undefined:structuredClone(this.value);}
  async put(key,value){assert.equal(key,"development-state-v1");if(this.fail)throw Error("synthetic storage failure");this.value=structuredClone(value);}
}
function durableFixture(edits=false){
  let t=1000;
  const options={now:()=>t,requestTimeout:50};
  const reg={session_id:sid,session_end:7201000,deadline:3601000,allow_edits:edits,proof,catalog:edits?[...cat,{name:"multi_edit",inputSchema:{type:"object"}}]:cat};
  return {options,reg,at:v=>{t=v;}};
}
test("actual Relay reconstructs registration from durable storage after eviction",async()=>{
  const storage=new MemoryStorage(),r=new Relay({storage});
  const now=Date.now(),reg={session_id:sid,session_end:now+3600000,deadline:now+1800000,allow_edits:false,proof,catalog:cat};
  assert.equal((await call(r,"/development/register","100:1",reg)).status,200);
  const fresh=new Relay({storage});
  assert.equal((await call(fresh,"/development/poll","100:1",{session_id:sid})).status,200);
  assert.deepEqual(await (await call(fresh,"/development/catalog")).json(),{tools:cat});
  assert.equal((await call(fresh,"/development/poll","100:1",{session_id:"22345678-1234-4234-9234-123456789012"})).status,410);
});
test("durable handoff preserves retired runner fencing after reconstruction",async()=>{
  const {options,reg,at}=durableFixture(),storage=new MemoryStorage();
  let r=new DurableDevelopmentRelay(storage,options);
  assert.equal((await r.call("/development/register","100:1",reg)).status,200);
  at(1801000);
  assert.equal((await r.call("/development/poll","100:1",{session_id:sid})).status,200);
  assert.equal((await r.call("/development/register","200:1",{...reg,deadline:7201000})).status,200);
  r=new DurableDevelopmentRelay(storage,options);
  assert.equal((await r.call("/development/poll","100:1",{session_id:sid})).value.role,"retired");
  assert.equal((await r.call("/development/register","100:1",reg)).status,410);
  assert.equal((await r.call("/development/poll","200:1",{session_id:sid})).value.role,"active");
});
test("interrupted read request is never replayed; stale reply is rejected after restart",async()=>{
  const {options,reg}=durableFixture(),storage=new MemoryStorage();
  const old=new DurableDevelopmentRelay(storage,options);
  await old.call("/development/register","100:1",reg);
  const pending=old.call("/development/request",null,{name:"get_studio_state",arguments:{studio_id:"private-arg"}});
  const job=(await old.call("/development/poll","100:1",{session_id:sid})).value;
  assert.equal(job.action.name,"get_studio_state");
  assert.equal(storage.value.interrupted.delivered,true);
  assert.ok(!JSON.stringify(storage.value).includes("private-arg"));
  // Isolated snapshot simulates a new actor after the previous actor is gone.
  const restored=new DurableDevelopmentRelay(new MemoryStorage(storage.value),options);
  assert.equal((await restored.call("/development/poll","100:1",{session_id:sid})).value.request_id,null);
  assert.equal((await restored.call("/development/result","100:1",{request_id:job.request_id,generation:job.generation,result:{content:[]}})).status,409);
  assert.equal((await pending).status,504);
});
test("interrupted edit is quarantined until the bounded session ends",async()=>{
  const {options,reg,at}=durableFixture(true),storage=new MemoryStorage();
  const old=new DurableDevelopmentRelay(storage,options);
  await old.call("/development/register","100:1",reg);
  const pending=old.call("/development/request",null,{name:"multi_edit",arguments:{studio_id:"local"}});
  await old.call("/development/poll","100:1",{session_id:sid});
  const restarted=new DurableDevelopmentRelay(new MemoryStorage(storage.value),options);
  assert.equal((await restarted.call("/development/catalog",null)).status,503);
  assert.equal((await restarted.call("/development/request",null,{name:"multi_edit",arguments:{}})).status,409);
  assert.equal((await pending).status,504);
  at(7201000);
  assert.equal((await restarted.call("/development/catalog",null)).status,503);
});
test("storage failure before job delivery fails closed",async()=>{
  const {options,reg}=durableFixture(),storage=new MemoryStorage();
  const r=new DurableDevelopmentRelay(storage,options);
  await r.call("/development/register","100:1",reg);
  const pending=r.call("/development/request",null,{name:"get_studio_state",arguments:{}});
  // Wait for durable request admission; then simulate the delivery write failing.
  await r.tail;
  storage.fail=true;
  const failed=await r.call("/development/poll","100:1",{session_id:sid});
  assert.equal(failed.status,503);
  assert.equal(storage.value.interrupted.delivered,false);
  assert.equal((await pending).status,503);
});

test("existing proof includes only verified selected place status",async()=>{
  const original={content:[{type:"text",text:JSON.stringify(proof)}]};
  const catalog=[{name:"get_open_place_status"}];
  const selected={status:"opened",universe_id:"111",place_id:"222",studio_id:"private-studio",mode:"Edit",name:"private-name"};
  let called=0;
  const dev={fetch:async(url,options)=>{
    called++;assert.equal(url,"https://relay.internal/development/request");
    assert.deepEqual(JSON.parse(options.body),{name:"get_open_place_status",arguments:{}});
    return Response.json({result:{structuredContent:selected}});
  }};
  const result=await attachPlaceStatus(original,catalog,dev);
  assert.deepEqual(JSON.parse(result.content[0].text),{...proof,selected_place:{status:"opened",universe_id:"111",place_id:"222"}});
  assert.equal(called,1);
  assert.deepEqual(await attachPlaceStatus(original,[],dev),original);
  assert.equal(called,1);
});
test("place status refuses malformed results and preserves fixture proof",async()=>{
  const original={content:[{type:"text",text:JSON.stringify(proof)}]};
  const cat=[{name:"get_open_place_status"}];
  for(const p of [{status:"opened",universe_id:"111",place_id:"222",mode:"Edit"},{status:"opening",universe_id:"invalid",place_id:"222"}]){
    const result=await attachPlaceStatus(original,cat,{fetch:async()=>Response.json({result:{structuredContent:p}})});
    assert.deepEqual(JSON.parse(result.content[0].text),{...proof,selected_place:{status:"unavailable"}});
  }
  const idle=await attachPlaceStatus(original,cat,{fetch:async()=>Response.json({result:{structuredContent:{status:"idle"}}})});
  assert.deepEqual(JSON.parse(idle.content[0].text).selected_place,{status:"idle"});
});

test("cloud-only proof admits exact read-only development session, never edits",()=>{
  const cloud={verified:true,matching_local_fixtures:0,source:"official_studio_mcp",read_only:true,selected_place:{status:"opened",universe_id:"111",place_id:"222"}};
  const {reg}=devScenario();
  for(const p of [ {...cloud,read_only:false},{...cloud,matching_local_fixtures:2},{...cloud,selected_place:{...cloud.selected_place,status:"opening"}},{...cloud,selected_place:{...cloud.selected_place,place_id:"18446744073709551616"}},{...cloud,selected_place:{...cloud.selected_place,place_id:222}} ]){
    const b=new DevelopmentBroker({now:()=>1000});
    assert.equal(b.register("100:1",{...reg,proof:p}).status,400);
  }
  const b=new DevelopmentBroker({now:()=>1000});
  assert.equal(b.register("100:1",{...reg,proof:cloud,allow_edits:true}).status,400);
  assert.equal(b.register("100:1",{...reg,proof:cloud}).status,200);
  assert.equal(b.request({name:"multi_edit",arguments:{}}).status,403);
});
test("fresh selected Place proof is returned directly, without a redundant broker request",async()=>{
  const cloud={verified:true,matching_local_fixtures:0,source:"official_studio_mcp",read_only:true,selected_place:{status:"opened",universe_id:"111",place_id:"222"}};
  const result={content:[{type:"text",text:JSON.stringify(cloud)}],isError:false};
  const dev={fetch:async()=>{throw Error("unexpected second request");}};
  assert.deepEqual(await attachPlaceStatus(result,[{name:"get_open_place_status"}],dev),result);
});

test("development status beacon enforces strict allowlist, persists across eviction, and never leaks arbitrary fields",async()=>{
  const storage=new MemoryStorage(), r=new Relay({storage});
  // Unauthenticated runner status write is denied.
  assert.equal((await call(r,"/development/status",null,{stage:"installing_studio"})).status,401);
  // Arbitrary text / unknown fields / PII-shaped signals fail closed with 400.
  for(const bad of [
    {stage:"unknown_stage"},
    {stage:"blocked",classification:"freeform text"},
    {stage:"blocked",signals:["secret@example.com"]},
    {stage:"blocked",extra_field:"leaked"},
    {stage:"awaiting_device_approval",wait_seconds:9999},
  ]){
    assert.equal((await call(r,"/development/status","51930024681:1",bad)).status,400);
  }
  // Valid sanitized status succeeds and survives Durable Object eviction.
  const valid={stage:"awaiting_device_approval",classification:"DEVICE_APPROVAL_REQUIRED",user_action:"approve_on_trusted_roblox_app",exit_code:0,wait_seconds:180,signals:["uia_device_approval","cancel_button"]};
  assert.deepEqual(await (await call(r,"/development/status","51930024681:1",valid)).json(),{recorded:true});
  const fresh=new Relay({storage});
  const got=await (await call(fresh,"/development/status_get")).json();
  assert.equal(got.runner_active,false);
  assert.equal(got.status.run_id,"51930024681");
  assert.equal(got.status.stage,"awaiting_device_approval");
  assert.equal(got.status.classification,"DEVICE_APPROVAL_REQUIRED");
  assert.equal(got.status.user_action,"approve_on_trusted_roblox_app");
  assert.deepEqual(got.status.signals,["uia_device_approval","cancel_button"]);
});

test("legacy v1 durable snapshot without status field restores cleanly",async()=>{
  const legacy={version:1,session:null,active:null,standby:null,generation:2,used:[],blocked:false,interrupted:null};
  const r=new Relay({storage:new MemoryStorage(legacy)});
  const got=await (await call(r,"/development/status_get")).json();
  assert.equal(got.runner_active,false);
  assert.equal(got.status,null);
});

import {statusResult} from "./worker.mjs";

test("cached verifier reports progress and device expiry, never a Studio proof",async()=>{
  let now=5000;
  const b=new DevelopmentBroker({now:()=>now});
  const dev={fetch:async url=>{
    assert.equal(new URL(url).pathname,"/development/status_get");
    return Response.json(b.getStatus().value);
  }};
  const read=async()=>{
    const r=await statusResult(dev,true);
    assert.equal(r.isError,false);
    const v=JSON.parse(r.content[0].text);
    assert.equal(v.verified,false);assert.equal(v.source,"ci_status");
    return v;
  };
  assert.equal((await read()).monitor,"idle");
  b.reportStatus("101:2",{stage:"preflight"});
  assert.equal((await read()).next_check_seconds,15);
  b.reportStatus("101:2",{stage:"awaiting_device_approval",wait_seconds:180,classification:"DEVICE_APPROVAL_REQUIRED"});
  now+=177000;
  const v=await read();
  assert.equal(v.monitor,"device_approval");assert.equal(v.approval_seconds_left,3);assert.equal(v.next_check_seconds,3);
  now+=3000;
  assert.equal((await read()).monitor,"stale");
  b.reportStatus("101:2",{stage:"verifying_baseplate"});
  assert.equal((await read()).monitor,"starting");
  b.reportStatus("101:2",{stage:"registered"});
  assert.equal((await read()).monitor,"stale");
});

test("blocked challenge is terminal and cannot trigger another login",async()=>{
  const b=new DevelopmentBroker();
  b.reportStatus("102:1",{stage:"blocked",classification:"CAPTCHA_CHALLENGE_CONFIRMED",exit_code:31});
  const dev={fetch:async()=>Response.json(b.getStatus().value)};
  for(const verification of [true,false]){
    const result=await statusResult(dev,verification);
    const v=JSON.parse(result.content[0].text);
    assert.equal(v.monitor,"blocked");assert.equal(v.next_check_seconds,0);
    assert.equal(v.status.exit_code,31);assert.notEqual(v.verified,true);
  }
  assert.equal((await statusResult({fetch:async()=>new Response(null,{status:503})},true)).isError,true);
});

test("concurrent Antigravity and ChatGPT requests serialize cleanly in FIFO order without 409 Busy",async()=>{
  const storage=new MemoryStorage();
  let t=1000;
  const r=new DurableDevelopmentRelay(storage,{now:()=>t,requestTimeout:5000});
  const reg={session_id:sid,session_end:7201000,deadline:3601000,allow_edits:false,proof,catalog:cat};
  assert.equal((await r.call("/development/register","100:1",reg)).status,200);
  const p1=r.call("/development/request",null,{name:"list_roblox_studios",arguments:{}});
  const p2=r.call("/development/request",null,{name:"get_studio_state",arguments:{studio_id:"s1"}});
  const p3=r.call("/development/request",null,{name:"list_roblox_studios",arguments:{}});
  await r.tail;
  const expected=["list_roblox_studios","get_studio_state","list_roblox_studios"];
  for(let i=0;i<3;i++){
    const job=(await r.call("/development/poll","100:1",{session_id:sid})).value;
    assert.equal(job.action.name,expected[i]);
    const res=await r.call("/development/result","100:1",{request_id:job.request_id,generation:job.generation,result:{content:[{type:"text",text:`ok-${i}`}]}});
    assert.equal(res.status,200);
  }
  const [r1,r2,r3]=await Promise.all([p1,p2,p3]);
  assert.equal(r1.status,200);assert.equal(r1.value.result.content[0].text,"ok-0");
  assert.equal(r2.status,200);assert.equal(r2.value.result.content[0].text,"ok-1");
  assert.equal(r3.status,200);assert.equal(r3.value.result.content[0].text,"ok-2");
});

test("abandoned read-only session can be superseded by a fresh runner after 120s silence, never an active or edit session",()=>{
  const {b,reg,at}=devScenario();
  const nextSid="22345678-1234-4234-9234-123456789012";
  at(60000);
  assert.equal(b.register("200:1",{...reg,session_id:nextSid}).status,409);
  at(121000);
  assert.equal(b.register("200:1",{...reg,session_id:nextSid,session_end:7321000,deadline:3721000}).status,200);
  assert.equal(b.poll("100:1",{session_id:sid}).status,410);
  assert.equal(b.poll("200:1",{session_id:nextSid}).value.role,"active");
  // Mutable edit session cannot be superseded early even after silence.
  let t2=1000;
  const eb=new DevelopmentBroker({now:()=>t2});
  const editReg={...reg,allow_edits:true,catalog:[...cat,{name:"multi_edit",inputSchema:{type:"object"}}]};
  assert.equal(eb.register("300:1",editReg).status,200);
  t2=200000;
  assert.equal(eb.register("400:1",{...reg,session_id:nextSid,session_end:7400000,deadline:3800000}).status,409);
});

class MapStorage {
  constructor(initial=new Map()){this.map=new Map(initial);}
  async get(key){const v=this.map.get(key);return v===undefined?undefined:structuredClone(v);}
  async put(key,value){this.map.set(key,structuredClone(value));}
  async delete(key){this.map.delete(key);}
}

test("full official 50-tool catalog persists across chunked DO storage, supports cloud edits, and live mode switch without restart",async()=>{
  const storage=new MapStorage();
  let t=1000;
  const r=new DurableDevelopmentRelay(storage,{now:()=>t,requestTimeout:5000});
  const cloudRead={verified:true,matching_local_fixtures:0,source:"official_studio_mcp",read_only:true,selected_place:{status:"opened",universe_id:"111",place_id:"222"}};
  const cloudFull={...cloudRead,read_only:false};
  const readCat=[...cat,{name:"set_studio_access_mode",inputSchema:{type:"object"}}];
  const fullCat=[
    ...readCat,
    {name:"multi_edit",inputSchema:{type:"object"}},
    {name:"execute_luau",inputSchema:{type:"object"}},
    {name:"open_cloud_invoke",inputSchema:{type:"object"}},
    {name:"http_get",inputSchema:{type:"object"}},
    ...Array.from({length:48},(_,i)=>({name:`official_tool_${i}`,description:"x".repeat(2200),inputSchema:{type:"object",properties:{studio_id:{type:"string"}}}})),
  ];
  const initReg={session_id:sid,session_end:7201000,deadline:3601000,allow_edits:false,allow_mode_switch:true,proof:cloudRead,catalog:readCat};
  assert.equal((await r.call("/development/register","100:1",initReg)).status,200);
  assert.equal((await r.call("/development/status_get",null)).value.access_mode,"read_only");
  assert.equal((await r.call("/development/request",null,{name:"execute_luau",arguments:{}})).status,403);
  // Live hotfix mode switch on the SAME runner without restart (writes chunked DO state > 60KB).
  const modeReq=r.call("/development/request",null,{name:"set_studio_access_mode",arguments:{mode:"full"}});
  const modeJob=(await r.call("/development/poll","100:1",{session_id:sid})).value;
  assert.equal(modeJob.action.name,"set_studio_access_mode");
  const fullReg={...initReg,allow_edits:true,allow_all_tools:true,mode_update:true,proof:cloudFull,catalog:fullCat};
  assert.equal((await r.call("/development/register","100:1",fullReg)).status,200);
  assert.equal((await r.call("/development/result","100:1",{request_id:modeJob.request_id,generation:modeJob.generation,result:{content:[{type:"text",text:'{"mode":"full"}'}]}})).status,200);
  assert.equal((await modeReq).status,200);
  assert.equal(storage.map.get("development-state-v1").chunked,true);
  assert.ok(storage.map.get("development-state-v1").count>=2);
  // Simulate DO isolate eviction and verify full 55-tool catalog restores cleanly.
  const restored=new DurableDevelopmentRelay(new MapStorage(storage.map),{now:()=>t,requestTimeout:5000});
  const gotCat=(await restored.call("/development/catalog",null)).value.tools;
  assert.equal(gotCat.length,fullCat.length);
  assert.equal((await restored.call("/development/status_get",null)).value.access_mode,"full");
  const luauReq=restored.call("/development/request",null,{name:"execute_luau",arguments:{studio_id:"cloud-id",code:"return 1+1"}});
  const luauJob=(await restored.call("/development/poll","100:1",{session_id:sid})).value;
  assert.equal(luauJob.action.name,"execute_luau");
  assert.equal((await restored.call("/development/result","100:1",{request_id:luauJob.request_id,generation:luauJob.generation,result:{content:[{type:"text",text:"x".repeat(120000)}]}})).status,200);
  assert.equal((await luauReq).value.result.content[0].text.length,120000);
  // Abandoned full-access session can be cleanly superseded after 120s runner silence.
  t=200000;
  const nextSid="22345678-1234-4234-9234-123456789012";
  assert.equal((await restored.call("/development/register","200:1",{...fullReg,session_id:nextSid,session_end:7400000,deadline:3800000,mode_update:false})).status,200);
});
