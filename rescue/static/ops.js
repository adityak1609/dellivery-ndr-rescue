"use strict";
const el=id=>document.getElementById(id);
const live=new URLSearchParams(location.search).has("live");
const session=capability(sessionStorage,"ndr-operator");
const clock=new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",second:"2-digit"});
const labels={desk_check:"Introduce yourself",desk_slot:"Ask about availability",details:"Ask for address details",
  no_promise:"Decline an offer request",close_politely:"Close politely"};
const names={ops:"NDR desk",courier:"Courier",returns:"Returns",agent:"Assistant"};
const authors={agent:"Assistant",desk:"NDR desk",customer:"Customer"};
const node=(tag,text,cls)=>{
  const n=document.createElement(tag);
  n.textContent=text;
  if(cls)n.className=cls;
  return n;
};
const human=value=>value.replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());
let token="",selected="",cases=[],version=0,busy=false,templates={},polling=false;
const assign=(id,text)=>{el(id).textContent=text;};
const show=(id,visible)=>{el(id).hidden=!visible;};
const route=()=>"/api/desk/"+encodeURIComponent(selected);
async function api(url,payload) {
  const headers={"X-Desk-Session":session};
  if(live) headers.Authorization="Bearer "+token;
  else headers["X-Demo-Workspace"]=workspace;
  const init={headers};
  if(payload){
    headers["Content-Type"]="application/json";
    init.method="POST";init.body=JSON.stringify(payload);
  }
  const r=await fetch(url,init);
  if(!r.ok)throw new Error(String(r.status));
  return r.json();
}
function problem(error) {
  assign("feed","Paused");
  assign("error",error.message==="403"?"This workspace is unavailable or your access token was rejected.":
    error.message==="409"?"This case changed. Review the current owner and timeline before continuing.":
    "Couldn’t reach the desk. Retrying automatically.");
  show("error",true);
  if(error.message==="403" && live){show("auth",true);show("desk",false);token="";}
}
function metrics(m){
  assign("contacted",m.contacted);
  assign("resolved",m.resolved);
  assign("median",m.median_seconds==null?"—":m.median_seconds<60?"<1 min":Math.round(m.median_seconds/60)+" min");
  assign("timed",m.timed?m.timed+" timed from failure":"No timed decisions");
  assign("rescued",m.rescued_pct==null?"—":m.rescued_pct+"%");
  assign("delivered",m.delivered+" of "+m.mature+" final · "+m.pending+" pending");
  assign("cost",m.cost_per_rescue==null?"—":"₹"+m.cost_per_rescue.toFixed(2));
  assign("costText",m.cost_per_rescue==null?"Needs costs and deliveries":m.cost_per_rescue>10?"Above ₹10 review level":"All final cases included");
}
function filter(){
  const query=el("find").value.trim().toLowerCase();
  assign("reviewCount",cases.filter(r=>r.return_unconfirmed).length);
  const list=cases.filter(r=>(r.brand+" "+r.awb_last4).toLowerCase().includes(query)
    &&["owner","phase","reason","lang"].every(k=>!el(k).value||r[k==="lang"?"language":k]===el(k).value)
    &&(!el("returns").checked||r.return_unconfirmed)
    &&(!el("repeat").checked||r.attempt>=2));
  if(!list.some(r=>r.id===selected))selected=list[0]?.id||"";
  show("view",Boolean(selected));show("blank",!selected);
  assign("hint",cases.length?"Adjust the filters to see other shipments.":live?"Waiting for shipments.":"Open a customer chat or add example cases.");
  assign("count",list.length+" / "+cases.length);
  const rows=list.map(r=>{
    const button=node("button","","row");
    button.setAttribute("aria-current",String(selected===r.id));
    const top=node("div","","rowtop");
    top.append(node("strong",r.brand+" · …"+r.awb_last4),node("span",r.opened?clock.format(new Date(1000*r.opened)).slice(0,5):"—"));
    const bottom=node("div","","line");
    bottom.append(node("span",r.outcome?human(r.outcome):statusNames[r.phase]||human(r.phase),"chip "+r.owner),
      node("small",r.language.toUpperCase()+" · "+(r.attempt>1?"⚑ ":"")+"Attempt "+r.attempt));
    button.append(top,node("span",caseNames[r.reason]),bottom);
    if(r.return_unconfirmed)button.append(node("span","Unconfirmed return","return-flag"));
    if(r.scripted_return)button.append(node("span","Scripted return","return-flag scripted"));
    button.onclick=()=>{selected=r.id;refreshDetail();};
    return button;
  });
  el("rows").replaceChildren(...rows);
}
function render(d){
  const t=d.timeline;
  assign("title",t.brand+" · AWB …"+t.awb_last4);
  assign("description",caseNames[t.reason]+" · "+t.language.toUpperCase()+" · Attempt "+t.attempt);
  assign("badge",statusNames[t.phase]||human(t.phase));
  const owner=d.return_unconfirmed?"ops":t.owner;
  el("badge").className=owner;
  assign("ownership",d.mine&&!t.suppressed?"You own this":names[owner]);
  show("returnNote",d.return_unconfirmed||d.scripted_return);
  el("returnNote").className=d.scripted_return?"scripted":"return-note";
  assign("returnNote",d.scripted_return?"Scripted return · Sample conversation and carrier scan for this demo.":
    t.suppressed?"Unconfirmed return · STOP received. Review internally only.":
    t.phase==="confirm"&&t.proposal==="rto"?"Unconfirmed return · Waiting for the customer to confirm the return recap.":
    "Unconfirmed return · Review the conversation before proposing a return. A fresh confirmation is required.");
  const signature=selected+":"+d.chat.length+":"+t.events.length;
  if(el("chat").dataset.key!==signature){
    el("chat").dataset.key=signature;
    el("chat").replaceChildren(...d.chat.map(m=>{
      const b=node("div","",m.author==="customer"?"bubble own":"bubble");
      b.append(node("b",authors[m.author]),document.createTextNode(m.text),node("time",clock.format(new Date(m.at*1000))));
      return b;
    }));
    el("chat").scrollTop=el("chat").scrollHeight;
    el("events").replaceChildren(...[...t.events].reverse().map(ev=>{
      const item=node("li","");
      const fields=Object.entries(ev.detail).map(([key,value])=>human(key)+" "+value).join(" · ");
      item.append(node("time",clock.format(new Date(ev.at*1000))),node("strong",human(ev.kind)),node("small",fields));
      return item;
    }));
    el("events").scrollTop=0;
  }
  templates=d.templates;
  const reply=Object.keys(templates).length>0;
  for(const id of ["write","propose","handback"])show(id,reply);
  show("record",d.can_record);
  for(const id of ["write","propose","record"])el(id).onclick=()=>openEdit(id,d);
  show("take",d.claimable);show("release",reply);
  show("approve",live&&t.phase==="review"&&d.claimable);
  show("chatlink",live&&!t.suppressed&&t.phase!=="closed");
  if(live)el("chatlink").href="/chat#"+encodeURIComponent(selected);
  show("reply",reply);show("preview",reply);
  assign("explain",t.suppressed?"STOP received. All outgoing messages are blocked.":reply?"Assistant paused. Only you can reply.":
    d.claimable?"Takeover pauses the assistant and cancels reminders.":t.phase==="human"?"Another operator owns this chat.":"No outgoing messages available.");
  if(reply){
    const selectedTemplate=el("template").value;
    el("template").replaceChildren(...Object.keys(templates).map(k=>new Option(labels[k],k)));
    if(templates[selectedTemplate])el("template").value=selectedTemplate;
    preview();
  }
}
function preview(){assign("preview",templates[el("template").value]||"");}
async function refreshDetail(){
  const current=++version;
  filter();
  if(!selected)return;
  if(!el("chat").dataset.key?.startsWith(selected+":"))show("view",false);
  try{
    const d=await api(route());
    if(current!==version)return;
    render(d);show("view",true);
  }catch(err){if(current===version)problem(err);}
}
async function refresh(){
  if(live&&!token)return;
  const result=await api("/api/desk");
  cases=result.cases;
  metrics(result.metrics);
  show("desk",true);show("auth",false);
  assign("feed","Live · "+clock.format(new Date()));
  await refreshDetail();
}
async function poll(){
  if(busy||polling||(live&&!token))return;
  polling=true;
  try{await refresh();if(el("error").textContent.includes("Retrying"))show("error",false);}
  catch(err){problem(err);}
  finally{polling=false;}
}
async function act(endpoint,payload={}){
  if(busy)return;
  busy=true;show("error",false);
  document.querySelectorAll("button").forEach(b=>b.disabled=true);
  try{await api(endpoint,payload);await refresh();}
  catch(err){problem(err);}
  finally{busy=false;document.querySelectorAll("button").forEach(b=>b.disabled=false);}
}
el("handback").onclick=()=>act(route()+"/handback");
const editor=el("editor");
el("dismiss").onclick=()=>editor.close();
function openEdit(mode,d){
  const target=selected, endpoint=route(), form=el("editForm");
  const [title,cta,action]={
    write:["Reply to customer","Send reply","messages"],
    propose:["Request confirmation","Send recap","propose"],
    record:["Record outcome","Close case","outcome"]
  }[mode];
  form.reset();
  assign("editorTitle",title);assign("submitEdit",cta);assign("editSubject",el("title").textContent);
  show("writeFields",mode==="write");show("proposalFields",mode==="propose");show("outcomeFields",mode==="record");
  show("editError",false);
  const day=el("whenDay"),slot=el("whenSlot"),kind=el("actionKind");
  day.replaceChildren(...Object.keys(d.slots).map(k=>new Option(k,k)));
  day.onchange=()=>slot.replaceChildren(...(d.slots[day.value]||[]).map(s=>new Option(human(s),s)));
  kind.onchange=()=>show("slotFields",kind.value==="reattempt");
  day.onchange();kind.onchange();
  const warn=text=>{show("editError",true);assign("editError",text);};
  form.onsubmit=async e=>{
    e.preventDefault();
    if(target!==selected)return warn("Selection changed. Reopen the case.");
    if(busy)return;
    let payload;
    if(mode==="write"){
      const text=el("freeText").value.trim();
      if(!text||/refund|discount|free[ -]*(delivery|shipping)|cashback|waiv|money back|booked|cancelled|canceled/i.test(text))return warn("Enter a factual reply without a financial or booking promise.");
      payload={text};
    }else if(mode==="propose"){
      payload={kind:kind.value};
      if(kind.value==="reattempt")Object.assign(payload,{date:day.value,slot:slot.value});
    }else{
      if(!el("scan").value)return warn("Select a verified scan.");
      const cost=el("expense").value;
      payload={outcome:el("scan").value,cost_paise:cost===""?null:Math.round(100*Number(cost))};
    }
    busy=true;el("submitEdit").disabled=true;
    try{await api(endpoint+"/"+action,payload);editor.close();await refresh();}
    catch(err){warn(err.message==="422"?"Check the details and remove any unsupported promises.":"Case or slot unavailable. Refresh and check its current status.");}
    finally{busy=false;el("submitEdit").disabled=false;}
  };
  editor.showModal();
}
el("sample").onclick=()=>act("/api/demo/examples");
el("auth").onsubmit=e=>{e.preventDefault();token=el("token").value;el("token").value="";show("error",false);poll();};
el("take").onclick=()=>act(route()+"/takeover");
el("release").onclick=()=>act(route()+"/release");
el("approve").onclick=()=>act("/api/ops/conversations/"+encodeURIComponent(selected)+"/approve");
el("reply").onsubmit=e=>{e.preventDefault();act(route()+"/messages",{template:el("template").value});};
el("template").onchange=preview;
for(const [k,v] of Object.entries(caseNames))el("reason").add(new Option(v,k));
for(const [k,v] of Object.entries(statusNames))el("phase").add(new Option(v,k));
for(const item of document.querySelectorAll(".filters input,.filters select"))item.oninput=refreshDetail;
el("clear").onclick=()=>{for(const item of document.querySelectorAll(".filters input,.filters select")){
  if(item.type==="checkbox")item.checked=false;else item.value="";
}return refreshDetail();};
function tab(audit){
  show("chat",!audit);show("events",audit);
  el("audit").setAttribute("aria-pressed",String(audit));
  el("conversation").setAttribute("aria-pressed",String(!audit));
  if(!audit)el("chat").scrollTop=el("chat").scrollHeight;
}
el("conversation").onclick=()=>tab(false);
el("audit").onclick=()=>tab(true);
if(live){
  show("auth",true);show("sample",false);show("home",false);
  assign("feed","Staff access");assign("scope","Authorised staff · All pilot shipments");
  assign("foot","Delivery metrics use recorded final outcomes");
  assign("switch","Leave desk");el("switch").href="/ops";
}else poll();
setInterval(()=>{if(!document.hidden)poll();},4000);
