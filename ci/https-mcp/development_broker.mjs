// Staged bounded development relay. Requires authenticated runner identity
// from the existing Worker; no public path to this class.
const MAX_SESSION=24*60*60*1000, OVERLAP=30*60*1000, FRESH=20000, MAX_QUEUE=12, ABANDONED=120000;
const MAX_CATALOG_TOOLS=128, MAX_CATALOG_BYTES=262144, MAX_ACTION_BYTES=262144, MAX_RESULT_BYTES=500000;
const CHUNK_THRESHOLD=60000, CHUNK_CHARS=45000, MAX_CHUNKS=32;
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const RUN=/^\d+:\d+$/;
const TOOL_NAME=/^[A-Za-z][A-Za-z0-9_.-]{0,63}$/;
const READ=new Set(["open_studio_place","get_open_place_status","list_roblox_studios","get_studio_state","search_game_tree","inspect_instance","script_search","script_read","script_grep","get_console_output","screen_capture","list_skills","skill"]);
const EDIT=new Set(["multi_edit","save_place","start_stop_play","user_mouse_input","user_keyboard_input","character_navigation","generate_procedural_model"]);
const STAGES=new Set(["preflight","installing_studio","submitting_login","awaiting_email_2fa","awaiting_device_approval","awaiting_user_auth","verifying_baseplate","priming_official_mcp","verifying_studio_mcp","opening_place","registered","blocked","deadline_reached","completed"]);
const CLASSES=new Set(["","NONE","EMAIL_OTP_FORM","EMAIL_METHOD_AVAILABLE","CAPTCHA_CHALLENGE_CONFIRMED","RATE_LIMIT_OR_LOCKOUT","DEVICE_APPROVAL_REQUIRED","PASSKEY_OR_SECURITY_KEY_REQUIRED","QUICK_LOGIN_AVAILABLE","AUTHENTICATOR_APP_REQUIRED","BACKUP_CODE_OR_SMS_REQUIRED","EMBEDDED_CHALLENGE_IFRAME_UNCLASSIFIED","CREDENTIAL_OR_LOGIN_ERROR","UI_UNRECOGNIZED_OR_ACCESSIBILITY_GAP","AUTH_GUARD_OVERLAPPING_RUN_DETECTED","AUTH_GUARD_COOLDOWN_ACTIVE","OPAQUE_STUDIO_UI_EDITFILE_VERIFYING","USER_INTERACTIVE_AUTH_REQUIRED"]);
const ACTIONS=new Set(["","none","approve_on_trusted_roblox_app","complete_interactive_auth_via_viewer","wait_cooldown_or_official_user_verification","wait_rate_limit_cooldown","inspect_credentials_or_roblox_status","passkey_not_supported_on_ephemeral_runner","quick_login_requires_private_channel_and_ip_compat","enable_or_select_email_2fa","unconfirmed_embedded_challenge_wait_before_retry","inspect_safe_ui_diagnostics"]);
const STATUS_KEYS=new Set(["stage","classification","user_action","exit_code","wait_seconds","signals"]);
const SIGNAL_RE=/^[a-z0-9_]{1,40}$/;
const STATUS_TTL=24*60*60*1000;
const isObject=v=>v&&typeof v==="object"&&!Array.isArray(v);
export function validRunnerStatus(b){
  if(!isObject(b)||Object.keys(b).some(k=>!STATUS_KEYS.has(k)))return false;
  if(typeof b.stage!=="string"||!STAGES.has(b.stage))return false;
  const cls=b.classification??"";
  if(typeof cls!=="string"||!CLASSES.has(cls))return false;
  const act=b.user_action??"";
  if(typeof act!=="string"||!ACTIONS.has(act))return false;
  const code=b.exit_code??0;
  if(!Number.isSafeInteger(code)||code<0||code>255)return false;
  const wait=b.wait_seconds??0;
  if(!Number.isSafeInteger(wait)||wait<0||wait>600)return false;
  const sigs=b.signals??[];
  if(!Array.isArray(sigs)||sigs.length>12||sigs.some(s=>typeof s!=="string"||!SIGNAL_RE.test(s)))return false;
  return true;
}
const bytes=v=>new TextEncoder().encode(JSON.stringify(v)).length;
const reply=(v,status=200)=>({status,value:v});
const error=(s,status=409)=>reply({error:s},status);
export function verifiedDevelopmentProof(v,edits=false,allTools=false){
  if(!isObject(v)||v.verified!==true||v.source!=="official_studio_mcp")return false;
  if(!Object.hasOwn(v,"selected_place"))return v.matching_local_fixtures===1;
  const p=v.selected_place;
  const exactId=x=>typeof x==="string"&&/^[1-9][0-9]{0,19}$/.test(x)&&BigInt(x)<=18446744073709551615n;
  const modeOk=allTools?(v.read_only===false):(edits===false&&v.read_only===true);
  return modeOk&&(v.matching_local_fixtures===0||v.matching_local_fixtures===1)&&
    isObject(p)&&p.status==="opened"&&exactId(p.universe_id)&&exactId(p.place_id);
}
function validCatalog(c,edits,allTools=false){
  const maxTools=allTools?MAX_CATALOG_TOOLS:READ.size+EDIT.size+1;
  if(!Array.isArray(c)||c.length>maxTools)return false;
  const seen=new Set();
  for(const t of c){
    if(!isObject(t)||typeof t.name!=="string"||!TOOL_NAME.test(t.name)||seen.has(t.name)||!isObject(t.inputSchema))return false;
    if(!allTools&&!(READ.has(t.name)||t.name==="set_studio_access_mode"||(edits&&EDIT.has(t.name))))return false;
    seen.add(t.name);
  }
  return seen.has("list_roblox_studios")&&bytes(c)<=(allTools?MAX_CATALOG_BYTES:60000);
}
export class DevelopmentBroker {
  constructor({now=()=>Date.now(),makeId=()=>crypto.randomUUID(),requestTimeout=60000}={}){
    this.now=now;this.makeId=makeId;this.requestTimeout=requestTimeout;
    this.session=null;this.active=null;this.standby=null;this.pending=null;this.queue=[];
    this.generation=0;this.used=new Set();this.blocked=false;this.status=null;
  }
  fresh(r){return !!this.session&&!!r&&this.now()<r.deadline&&this.now()-r.at<=FRESH&&this.now()<this.session.end;}
  promote(){
    if(this.pending||!this.fresh(this.standby))return false;
    this.active=this.standby;this.standby=null;this.generation++;return true;
  }
  drainInvalidQueue(){
    while(this.queue.length&&(this.blocked||!this.fresh(this.active))){
      const next=this.queue.shift();
      next.cancel(this.blocked?error("Interrupted edit session; manual reconciliation required",409):error("Development runner unavailable",503));
    }
  }
  dequeue(){
    while(!this.pending&&this.queue.length){
      this.clean();
      this.promote();
      if(this.blocked||!this.fresh(this.active)){
        this.drainInvalidQueue();
        break;
      }
      const next=this.queue.shift();
      next.activate(this.active.id,this.generation);
    }
  }
  clean(){
    if(this.standby&&this.now()>=this.standby.deadline)this.standby=null;
    if(this.session&&this.now()>=this.session.end&&!this.pending){
      while(this.queue.length)this.queue.shift().cancel(error("Development runner unavailable",503));
      this.session=null;this.active=null;this.standby=null;this.used.clear();this.blocked=false;
    }
    if(this.status&&this.now()-this.status.updated_at>STATUS_TTL){
      this.status=null;
    }
  }
  reportStatus(id,b){
    this.clean();
    if(!RUN.test(id)||!validRunnerStatus(b))return error("Invalid status",400);
    const now=this.now();
    this.status={
      runner_id:id,
      run_id:id.split(":")[0],
      stage:b.stage,
      classification:b.classification||"NONE",
      user_action:b.user_action||"none",
      exit_code:b.exit_code??0,
      wait_seconds:b.wait_seconds??0,
      signals:Array.isArray(b.signals)?[...b.signals]:[],
      updated_at:now,
    };
    return reply({recorded:true});
  }
  getStatus(){
    this.clean();if(!this.pending)this.promote();
    const active=this.fresh(this.active);
    const s=this.status;
    return reply({
      runner_active:active,
      catalog_size:active?this.active.catalog.length:0,
      session_active:!!this.session&&this.now()<this.session.end,
      access_mode:active?(this.session?.all_tools?"full":(this.session?.edits?"local_edits":"read_only")):null,
      status:s,
      age_seconds:s?Math.max(0,Math.floor((this.now()-s.updated_at)/1000)):null,
    });
  }
  register(id,b){
    this.clean();const now=this.now();
    if(!isObject(b)||(b.allow_all_tools!==undefined&&typeof b.allow_all_tools!=="boolean")||(b.allow_mode_switch!==undefined&&typeof b.allow_mode_switch!=="boolean")||(b.mode_update!==undefined&&typeof b.mode_update!=="boolean"))return error("Invalid registration",400);
    const allTools=b.allow_all_tools===true;
    const modeSwitch=b.allow_mode_switch===true;
    const modeUpdate=b.mode_update===true;
    if(!RUN.test(id)||!UUID.test(b.session_id)||!Number.isSafeInteger(b.session_end)||b.session_end<=now||b.session_end>now+MAX_SESSION||!Number.isSafeInteger(b.deadline)||b.deadline<=now||b.deadline>b.session_end||typeof b.allow_edits!=="boolean"||(allTools&&!b.allow_edits)||!verifiedDevelopmentProof(b.proof,b.allow_edits,allTools)||!validCatalog(b.catalog,b.allow_edits,allTools))return error("Invalid registration",400);
    const existing=[this.active,this.standby].find(x=>x?.id===id);
    const sameLiveModeSwitch=Boolean(existing&&modeUpdate&&this.session&&this.session.id===b.session_id&&this.session.end===b.session_end&&this.session.mode_switch===true&&existing.deadline===b.deadline&&!this.standby);
    if(this.session&&!sameLiveModeSwitch&&(this.session.id!==b.session_id||this.session.end!==b.session_end||this.session.edits!==b.allow_edits||(this.session.all_tools===true)!==allTools)){
      const silent=r=>!r||now-r.at>=ABANDONED;
      if((!this.session.edits||this.session.all_tools)&&!this.blocked&&!this.pending&&!this.queue.length&&silent(this.active)&&silent(this.standby)&&!this.used.has(id)){
        this.session=null;this.active=null;this.standby=null;this.used.clear();this.generation++;
      }else{
        return error("Another bounded session is active");
      }
    }
    if(!this.session){
      this.session={id:b.session_id,end:b.session_end,edits:b.allow_edits,...(allTools?{all_tools:true}:{}),...(modeSwitch?{mode_switch:true}:{})};
    }
    if(existing){
      if(existing.deadline!==b.deadline)return error("Deadline changed");
      if(sameLiveModeSwitch){
        this.session.edits=b.allow_edits;
        if(allTools)this.session.all_tools=true;
        else delete this.session.all_tools;
      }
      existing.at=now;existing.catalog=b.catalog;return reply({registered:true});
    }
    if(this.used.has(id))return error("Runner retired",410);
    if(this.active&&this.session.edits)return error("Editing sessions cannot roll without checkpoint transfer");
    if(this.active&&this.standby)return error("Standby occupied");
    if(this.active&&now<this.active.deadline-OVERLAP&&this.fresh(this.active))return error("Outside handoff window");
    const candidate={id,deadline:b.deadline,at:now,catalog:b.catalog};
    this.used.add(id);
    if(!this.active){this.active=candidate;this.generation++;}
    else {this.standby=candidate;this.promote();}
    return reply({registered:true});
  }
  poll(id,b){
    this.clean();
    if(!this.session||b?.session_id!==this.session.id)return error("Session unavailable",410);
    const r=[this.active,this.standby].find(x=>x?.id===id);
    if(!r)return reply({role:"retired",request_id:null});
    if(this.now()>=r.deadline||this.now()>=this.session.end)return reply({role:"retired",request_id:null});
    r.at=this.now();
    if(!this.pending){this.promote();this.dequeue();}
    if(this.active?.id!==id)return reply({role:this.standby?.id===id?"standby":"retired",request_id:null});
    const p=this.pending;
    if(p&&p.runner===id&&!p.delivered){p.delivered=true;return reply({role:"active",request_id:p.id,generation:p.generation,action:p.action});}
    return reply({role:"active",request_id:null});
  }
  catalog(){
    this.clean();if(!this.pending)this.promote();
    return !this.blocked&&this.fresh(this.active)?reply({tools:this.active.catalog}):error("Development runner unavailable",503);
  }
  request(action){
    this.clean();if(!this.pending)this.promote();
    if(this.blocked)return error("Interrupted edit session; manual reconciliation required",409);
    if(!this.fresh(this.active))return error("Development runner unavailable",503);
    const maxAction=this.session?.all_tools?MAX_ACTION_BYTES:60000;
    if(!isObject(action)||!isObject(action.arguments)||typeof action.name!=="string"||bytes(action)>maxAction)return error("Invalid action",400);
    if(action.name!=="verify_ci_studio"&&!this.active.catalog.some(t=>t.name===action.name))return error("Tool denied",403);
    if(this.pending&&this.queue.length>=MAX_QUEUE)return error("Busy",409);
    const id=this.makeId();
    return new Promise(resolve=>{
      let settled=false;
      const timer=setTimeout(()=>{
        if(settled)return;
        settled=true;
        const idx=this.queue.findIndex(q=>q.id===id);
        if(idx>=0)this.queue.splice(idx,1);
        if(this.pending?.id===id){
          if(this.session?.edits&&!this.session?.all_tools&&this.pending.delivered)this.blocked=true;
          if(this.pending.delivered)this.generation++;
          this.pending=null;
          this.dequeue();
        }
        resolve(error("Request timeout; outcome unknown",504));
      },this.requestTimeout);
      const activate=(runner,generation)=>{
        if(action.name!=="verify_ci_studio"&&!this.active?.catalog?.some(t=>t.name===action.name)){
          settled=true;clearTimeout(timer);resolve(error("Tool denied",403));return;
        }
        this.pending={id,runner,generation,action,delivered:false,finish:(v)=>{
          if(settled)return;
          settled=true;clearTimeout(timer);this.pending=null;resolve(v);
        }};
      };
      if(!this.pending){
        activate(this.active.id,this.generation);
      }else{
        this.queue.push({
          id,
          activate,
          cancel:(v)=>{
            if(settled)return;
            settled=true;clearTimeout(timer);resolve(v);
          },
        });
      }
    });
  }
  snapshot(){
    return {version:1,session:this.session,active:this.active,standby:this.standby,generation:this.generation,used:[...this.used],blocked:this.blocked,status:this.status,
      interrupted:this.pending?{id:this.pending.id,runner:this.pending.runner,generation:this.pending.generation,delivered:this.pending.delivered}:null};
  }
  restore(v){
    if(!isObject(v)||v.version!==1||!Number.isSafeInteger(v.generation)||v.generation<0||!Array.isArray(v.used)||v.used.some(x=>!RUN.test(x))||typeof v.blocked!=="boolean")throw Error("Invalid stored development state");
    if(v.session!==null&&(!isObject(v.session)||!UUID.test(v.session.id)||!Number.isSafeInteger(v.session.end)||typeof v.session.edits!=="boolean"||(v.session.all_tools!==undefined&&typeof v.session.all_tools!=="boolean")||(v.session.mode_switch!==undefined&&typeof v.session.mode_switch!=="boolean")))throw Error("Invalid stored session");
    const allTools=v.session?.all_tools===true;
    for(const r of [v.active,v.standby])if(r!==null&&(!v.session||!isObject(r)||!RUN.test(r.id)||!v.used.includes(r.id)||!Number.isSafeInteger(r.deadline)||r.deadline>v.session.end||!Number.isSafeInteger(r.at)||!validCatalog(r.catalog,v.session.edits,allTools)))throw Error("Invalid stored runner");
    let restoredStatus=null;
    if(v.status!==undefined&&v.status!==null){
      if(!isObject(v.status)||!RUN.test(v.status.runner_id)||!Number.isSafeInteger(v.status.updated_at)||!validRunnerStatus({stage:v.status.stage,classification:v.status.classification,user_action:v.status.user_action,exit_code:v.status.exit_code,wait_seconds:v.status.wait_seconds,signals:v.status.signals}))throw Error("Invalid stored status");
      restoredStatus=v.status;
    }
    this.session=v.session;this.active=v.active;this.standby=v.standby;this.used=new Set(v.used);this.generation=v.generation;this.blocked=v.blocked;this.status=restoredStatus;
    if(v.interrupted){
      // An old request may have reached Studio. Never restore its payload or replay it.
      this.generation++;
      if(this.session?.edits&&!this.session?.all_tools&&v.interrupted.delivered)this.blocked=true;
    }
    while(this.queue.length)this.queue.shift().cancel(error("Development storage reset",503));
    this.pending=null;this.clean();
  }
  result(id,b){
    const p=this.pending;
    if(!p||!p.delivered||p.runner!==id||b?.request_id!==p.id||b.generation!==p.generation)return error("Stale request");
    if(!isObject(b.result)||bytes(b.result)>MAX_RESULT_BYTES)return error("Invalid result",400);
    p.finish(reply({result:b.result}));this.promote();this.dequeue();return reply({accepted:true});
  }
}

// Serialize storage writes and protocol transitions, but never hold the lock
// while waiting for a runner result. Persist the delivery fence before returning
// the job to the runner. No request arguments or tool results are stored.
export class DurableDevelopmentRelay {
  constructor(storage,options={}){
    this.storage=storage;this.broker=new DevelopmentBroker(options);
    this.tail=Promise.resolve();this.loaded=false;this.failed=false;this.prevChunks=0;
  }
  async loadState(){
    const saved=await this.storage.get("development-state-v1");
    if(saved===undefined)return;
    if(isObject(saved)&&saved.version===2&&saved.chunked===true){
      if(!Number.isSafeInteger(saved.count)||saved.count<1||saved.count>MAX_CHUNKS)throw Error("Invalid stored chunk count");
      let joined="";
      for(let i=0;i<saved.count;i++){
        const part=await this.storage.get("development-state-v1:chunk:"+i);
        if(typeof part!=="string")throw Error("Missing stored chunk");
        joined+=part;
      }
      this.prevChunks=saved.count;
      this.broker.restore(JSON.parse(joined));
      return;
    }
    this.prevChunks=0;
    this.broker.restore(saved);
  }
  async saveState(){
    const snap=this.broker.snapshot();
    if(bytes(snap)<=CHUNK_THRESHOLD){
      await this.storage.put("development-state-v1",snap);
      if(this.prevChunks>0&&typeof this.storage.delete==="function"){
        for(let i=0;i<this.prevChunks;i++)await this.storage.delete("development-state-v1:chunk:"+i);
      }
      this.prevChunks=0;
      return;
    }
    const raw=JSON.stringify(snap);
    const chunks=[];
    for(let i=0;i<raw.length;i+=CHUNK_CHARS)chunks.push(raw.slice(i,i+CHUNK_CHARS));
    if(chunks.length>MAX_CHUNKS)throw Error("Development state too large");
    for(let i=0;i<chunks.length;i++)await this.storage.put("development-state-v1:chunk:"+i,chunks[i]);
    await this.storage.put("development-state-v1",{version:2,chunked:true,count:chunks.length});
    if(this.prevChunks>chunks.length&&typeof this.storage.delete==="function"){
      for(let i=chunks.length;i<this.prevChunks;i++)await this.storage.delete("development-state-v1:chunk:"+i);
    }
    this.prevChunks=chunks.length;
  }
  step(fn){
    const task=this.tail.then(async()=>{
      if(this.failed)throw Error("Development storage unavailable");
      try{
        if(!this.loaded){
          await this.loadState();
          this.loaded=true;
        }
        const out=fn(this.broker);
        await this.saveState();
        return out;
      }catch(e){this.failed=true;throw e;}
    });
    this.tail=task.catch(()=>{});
    return task;
  }
  async call(path,id,body){
    try{
      if(path==="/development/request"){
        const box=await this.step(b=>({wait:b.request(body)}));
        const result=await box.wait;
        // Confirm result/timeout transition durably committed before replying.
        await this.step(()=>null);
        return result;
      }
      return await this.step(b=>{
        if(path==="/development/catalog")return b.catalog();
        if(path==="/development/status_get")return b.getStatus();
        if(!id)return error("Unauthorized",401);
        if(path==="/development/status")return b.reportStatus(id,body);
        if(path==="/development/register")return b.register(id,body);
        if(path==="/development/poll")return b.poll(id,body);
        if(path==="/development/result")return b.result(id,body);
        return error("Not found",404);
      });
    }catch{return error("Development storage unavailable; outcome unknown",503);}
  }
}
