"use strict";
const el=id=>document.getElementById(id);
const id=location.hash.slice(1);
const route="/api/chat/"+encodeURIComponent(id);
const clock=new Intl.DateTimeFormat("en-IN",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit"});
let busy=false,last=0,stopped=false;
function lock(active){
  document.querySelectorAll("button,input").forEach(node=>node.disabled=active||stopped);
}
function append(message){
  if(message.id<=last)return;
  const item=document.createElement("div");
  item.className="bubble"+(message.author==="customer"?" own":"");
  item.textContent=(message.author==="desk"?"Dellivery desk · ":"")+message.text;
  const time=document.createElement("time");
  time.textContent=clock.format(new Date(message.at*1000));
  item.append(time);
  el("messages").append(item);
  el("messages").scrollTop=el("messages").scrollHeight;
  last=message.id;
}
async function update(turn){
  if(busy||stopped)return;
  busy=true;
  if(turn){lock(true);el("error").hidden=true;el("presence").textContent="Checking your request…";}
  try{
    if(!/^[A-Za-z0-9_-]{32}$/.test(id))throw Error("invalid");
    if(turn){
      const sent=await fetch(route,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:turn})});
      if(!sent.ok)throw Error("send");
      el("message").value="";
    }
    const response=await fetch(route+"?after="+last);
    if(!response.ok)throw Error("unavailable");
    const data=await response.json();
    for(const item of data.chat)append(item);
    stopped=data.suppressed;
    el("presence").textContent=stopped?"Messaging stopped":"Delivery support · IST";
    lock(false);
  }catch{
    el("presence").textContent=last?"Reconnecting…":"Check your delivery link";
    if(turn){el("error").textContent="Connection interrupted. Check the messages before retrying.";el("error").hidden=false;}
    lock(!last);
  }finally{busy=false;}
}
el("composer").onsubmit=event=>{event.preventDefault();const value=el("message").value.trim();if(value)update(value);};
for(const label of ["English","Hindi","Hinglish","Tamil"]){
  const button=document.createElement("button");button.type="button";button.textContent=label;
  button.onclick=()=>update(label);el("choices").append(button);
}
lock(true);
update();
setInterval(()=>{if(!document.hidden)update();},3500);
