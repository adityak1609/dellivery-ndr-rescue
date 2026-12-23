"use strict";

const el = id => document.getElementById(id);
const api = "/api/demo/conversations";
const languages = {en:"English", hi:"Hindi", hinglish:"Hinglish", ta:"Tamil"};
const phases = {collect:"Open", confirm:"Confirming", scheduled:"Verified", review:"Desk review",
  ops:"With ops", suppressed:"Opted out", opt_out_review:"With ops"};
const words = {
  ndr_received:["parcel","Delivery failed","Customer unreachable"],
  repeat_attempt_flagged:["flag","Second attempt flagged","Visible to the NDR desk","warn"],
  opener_sent:["bubble","Customer contacted","Reason-specific opener"],
  incoming:["bubble","Customer replied","Message received"],
  proposed:["clock","New slot proposed","Waiting for explicit confirmation"],
  consent:["tick","Customer confirmed","Authorised the proposed slot","good"],
  partial_slot:["clock","Delivery preference received","More details needed"],
  proposal_cleared:["refresh","Previous slot cleared","No TMS update"],
  intent_saved:["shield","Write key saved","Persisted before contacting the TMS"],
  write_started:["send","Write sent to TMS",""],
  response_unclear:["bolt","Response lost","Checking the shipment before any retry","warn"],
  shipment_checked:["shield","Shipment checked",""],
  response_verified:["check","Response verified","Shipment and requested state match","good"],
  scheduled:["check","Re-attempt booked","","good"],
  duplicate_prevented:["shield","Duplicate prevented","Reused the verified result","good"],
  stop_received:["flag","STOP received","All outreach suppressed","warn"],
  reminders_cancelled:["clock","Reminders cancelled","No further messages"],
  suppressed:["shield","Opt-out verified","The open case stays with ops","good"],
  desk_handoff:["flag","Transferred to ops","No automatic return"],
  landmark_referred:["flag","Landmark referred to ops","Address review needed"],
  desk_required:["flag","Desk approval required","The slot is still unbooked","warn"],
  ops_review:["flag","Review required","No booking confirmed","warn"],
  rejected:["flag","TMS rejected the change","New confirmation needed","warn"],
  rate_limited:["clock","Waiting for quota","Retry-After honoured","warn"],
  reply:["bubble","Assistant replied","Templated response"]
};
const displayTime = new Intl.DateTimeFormat("en-GB", {hour:"2-digit", minute:"2-digit",
  second:"2-digit", timeZone:"Asia/Kolkata"});
const displayDate = new Intl.DateTimeFormat("en-GB",{weekday:"short",day:"numeric",
  month:"short", timeZone:"Asia/Kolkata"});
const dayName = day => displayDate.format(new Date(day+"T12:00:00+05:30"));
let path, state, busy = false;

function node(tag, text, className) {
  const out = document.createElement(tag);
  if (text) out.textContent = text;
  if (className) out.className = className;
  return out;
}
function icon(id) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns,"svg");
  const use = document.createElementNS(ns,"use");
  use.setAttribute("href","#"+id);
  svg.setAttribute("aria-hidden","true");
  svg.append(use);
  return svg;
}
async function data(url, payload) {
  const result = await fetch(url, payload ? {method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify(payload)} : {});
  if (!result.ok) throw new Error("request failed");
  return result.json();
}
function bubble(text, own=false) {
  const div = node("div",text,own ? "bubble own" : "bubble");
  div.append(node("time", displayTime.format(new Date()).slice(0,5)));
  el("messages").append(div);
  el("messages").scrollTop = el("messages").scrollHeight;
}
function eventItem(event) {
  const d=event.detail;
  const [symbol,title,hint,color] = words[event.kind] || ["clock",event.kind.replaceAll("_"," "),"Recorded"];
  const li=node("li",null,color);
  const marker=node("span",null,"node");
  marker.append(icon(symbol));
  const detail=node("div");
  let caption=hint;
  if (event.kind==="scheduled" || event.kind==="proposed") caption=dayName(d.date)+" · "+d.slot+" IST";
  if (event.kind==="write_started") caption="POST /"+d.action+" · Attempt "+d.attempt;
  if (event.kind==="shipment_checked") caption=d.outcome==="applied" ? "Existing change found. No retry needed." : "Result: "+d.outcome;
  if (event.kind==="opener_sent") caption=languages[d.language]+" · Includes STOP";
  detail.append(node("strong",title),node("small",caption));
  li.append(marker,detail,node("time",displayTime.format(new Date(event.at*1000))));
  return li;
}
function quick(label, value, primary=false) {
  const btn=node("button",label,primary?"primary":"");
  btn.type="button";
  btn.addEventListener("click",()=>send(value));
  el("choices").append(btn);
}
function choices() {
  el("choices").replaceChildren();
  if (!state) return;
  if (state.phase==="scheduled") {
    quick("Repeat ‘yes’","yes");
    return;
  }
  if (state.phase==="confirm") {
    quick("Yes, confirm","Yes, correct",true);
    quick("Change slot","No");
    return;
  }
  if (state.phase!=="collect") return;
  if (!state.date && !state.slot) {
    quick("Tomorrow morning","Tomorrow morning",true);
    quick("Kal shaam","Kal shaam");
    quick("நாளை மதியம்","நாளை மதியம்");
  } else if (!state.date) {
    for(const day of state.available_days) quick(dayName(day),day);
  } else {
    for(const slot of ["Morning","Afternoon","Evening"]) quick(slot,slot);
  }
}
function render() {
  const s=state;
  const count=kind=>s.events.filter(e=>e.kind===kind).length;
  const booked=s.phase==="scheduled";
  document.body.classList.toggle("verified",booked);
  el("brand").textContent=s.brand;
  el("awb").textContent="AWB •••• "+s.awb_last4;
  el("status").textContent=phases[s.phase]||"Open";
  el("language").textContent=languages[s.language]||"Auto";
  el("contact-note").textContent=s.suppressed?"Messaging stopped":"Customer chat";
  el("writes").textContent=count("write_started");
  el("checks").textContent=count("shipment_checked");
  el("bookings").textContent=count("scheduled");
  // Keep the newest operational decision at the top. Replies are already in the chat.
  const events=s.events.filter(e=>e.kind!=="reply");
  el("timeline").replaceChildren(...events.reverse().map(eventItem));
  el("timeline").scrollTop=0;
  let summary=["Awaiting a slot","No write until the customer confirms."];
  if(s.phase==="confirm") summary=["Awaiting confirmation",dayName(s.date)+" · "+s.slot+" IST"];
  if(s.owner==="ops") summary=["With the NDR desk",s.suppressed?"Outreach is disabled. The NDR remains open.":"An operator will review the case."];
  if(booked) summary=["Verified · "+dayName(s.date)+" · "+s.slot,
    count("response_unclear") ? "The shipment check recovered the booking without a second write." :
    "The TMS confirmed the new slot in its first response."];
  el("headline").textContent=summary[0];
  el("description").textContent=summary[1];
  choices();
}
function lock(value) {
  busy=value;
  const blocked=busy||!state||state.suppressed||state.phase==="ops";
  for (const field of document.querySelectorAll(".compose input,.compose button")) field.disabled=blocked;
  el("reset").disabled=busy;
  el("loss").disabled=busy;
  el("message").placeholder=state?.suppressed?"Messaging stopped":state?.phase==="ops"?"Transferred to the desk":"Reply as the customer…";
}
async function start() {
  if(busy) return;
  lock(true);
  el("error").hidden=true;
  el("scenario-note").textContent=el("loss").checked?
    "The TMS saves the booking but drops its reply.":"The TMS returns the updated shipment.";
  try {
    const opened=await data(api,{lose_reply:el("loss").checked});
    path=api+"/"+opened.conversation_id;
    state=await data(path+"/timeline");
    el("messages").replaceChildren(node("div","Today","day"));
    el("message").value="";
    for(const msg of opened.messages) bubble(msg.text);
    render();
  } catch {
    state=null;
    el("error").textContent="Couldn’t open the simulator. Try New case.";
    el("error").hidden=false;
  } finally { lock(false); }
}
async function send(value) {
  const text=value.trim();
  if(!text||busy||!state||state.suppressed) return;
  lock(true);
  el("error").hidden=true;
  el("message").value="";
  bubble(text,true);
  el("status").textContent="Checking…";
  try {
    const response=await data(path+"/messages",{text});
    for(const message of response.messages) bubble(message.text);
    state=await data(path+"/timeline");
    render();
  } catch {
    el("error").textContent="Connection interrupted. Check the timeline before retrying.";
    el("error").hidden=false;
    try { state=await data(path+"/timeline");render(); } catch { el("status").textContent="Offline"; }
  } finally {
    lock(false);
  }
}
el("composer").addEventListener("submit",event=>{event.preventDefault();send(el("message").value);});
el("reset").addEventListener("click",start);
el("loss").addEventListener("change",start);
start();
