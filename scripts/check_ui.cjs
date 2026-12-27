// Run with jsdom 29 available on NODE_PATH against a local synthetic deployment.
const {JSDOM}=require("jsdom");
const assert=require("node:assert/strict");
const base=process.env.RESCUE_APP_URL||"http://127.0.0.1:8790";
const opened=[];
const pending=new Set();
async function track(task){
  pending.add(task);
  try{return await task;}
  finally{pending.delete(task);}
}
async function closePages(){
  // Stop new polls, then let in-flight fetches, body reads and their UI updates finish.
  for(const {w,timers} of opened)for(const timer of timers)w.clearInterval(timer);
  do{
    await Promise.allSettled([...pending]);
    await new Promise(resolve=>setImmediate(resolve));
  }while(pending.size);
  for(const {w} of opened)w.close();
}
const pause=ms=>new Promise(done=>setTimeout(done,ms));
async function until(fn){
  for(let i=0;i<150;i++){if(fn())return;await pause(50)}
  throw Error("UI condition timed out");
}
async function page(path,workspace){
  const dom=await JSDOM.fromURL(base+path,{runScripts:"outside-only",pretendToBeVisual:true});
  const w=dom.window;
  if(!w.HTMLDialogElement.prototype.showModal){
    w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
    w.HTMLDialogElement.prototype.close=function(){this.open=false;};
  }
  const timers=[];
  const interval=w.setInterval.bind(w);
  w.setInterval=(...args)=>{
    const id=interval(...args);
    timers.push(id);
    return id;
  };
  opened.push({w,timers});
  if(workspace)w.localStorage.setItem("ndr-demo",workspace);
  w.fetch=async(p,opts)=>{
    const response=await track(fetch(new URL(p,base),opts));
    const json=response.json.bind(response);
    response.json=()=>track(json());
    return response;
  };
  const code=[];
  for(const script of w.document.scripts){
    const response=await fetch(script.src);
    assert.equal(response.status,200);
    code.push(await response.text());
  }
  w.eval(code.join("\n"));
  return {w,el:id=>w.document.getElementById(id)};
}

async function customerFixture(){
  const {el,w}=await page("/");
  async function idle(){
    await until(()=>!el("reset").disabled);
    assert.equal(el("error").hidden,true);
  }
  async function send(text){el("message").value=text;el("composer").requestSubmit();await idle();}
  async function pick(reason){
    el("case-type").value=reason;
    el("case-type").dispatchEvent(new w.Event("change"));
    await idle();
  }
  await idle();
  assert.equal(el("status").textContent,"Open");
  const date=new Date(Date.now()+86400000+19800000);
  if(date.getUTCDay()===0)date.setUTCDate(date.getUTCDate()+1);
  return {el,w,send,pick,date,idle};
}

async function run(){
  const fixture=await customerFixture();
  const {el,w,send,pick,date,idle}=fixture;
  for(const loss of [true,false]){
    await send(date.toISOString().slice(0,10)+" afternoon");
    assert.equal(el("status").textContent,"Confirming");
    assert.equal(el("writes").textContent,"0");
    el("choices").firstChild.click();await idle();
    assert.equal(el("status").textContent,"Verified");
    el("choices").firstChild.click();await idle();
    assert.equal(el("bookings").textContent,"1");
    assert.equal(el("writes").textContent,"1");
    assert.equal(el("checks").textContent,loss?"1":"0");
    assert.match(el("timeline").textContent,/Duplicate prevented/);
    el("loss").click();await idle();
  }
  console.log("PASS clean and lost-response bookings plus duplicate prevention");
  await send("STOP");
  assert.equal(el("message").disabled,true);
  assert.equal(el("status").textContent,"Opted out");
  assert.equal(w.document.querySelectorAll(".bubble").length,2);
  console.log("PASS silent STOP");
  await pick("ADDRESS_ISSUE");
  el("choices").lastChild.click();await idle();
  el("choices").firstChild.click();await idle();
  assert.equal(el("writes").textContent,"0");
  await send("123456");await send("yes");
  assert.equal(el("status").textContent,"Address saved");
  await pick("COD_NOT_READY");
  el("choices").firstChild.click();await idle();await send("yes");
  assert.equal(el("status").textContent,"Payment pending");
  await pick("CUSTOMER_REFUSED");
  await send("Please cancel it");await send("yes");
  assert.equal(el("status").textContent,"Return requested");
  console.log("PASS serviceability, payment link and RTO");
  await checkMetrics(fixture);
}

async function checkMetrics({w,el,send,pick,date}){
  await pick("CUSTOMER_NOT_REACHABLE");
  const {el:desk,w:win}=await page("/ops",w.localStorage.getItem("ndr-demo"));
  await until(()=>!desk("take").hidden);
  const suffix=el("awb").textContent.slice(-4);
  assert.ok(desk("title").textContent.includes(suffix));
  assert.equal(desk("rescued").textContent,"—");
  desk("take").click();await until(()=>!desk("reply").hidden);
  desk("reply").requestSubmit();
  await until(()=>el("messages").textContent.includes("NDR desk"));
  await send("tomorrow evening");await send("yes");
  assert.equal(el("writes").textContent,"0");
  desk("audit").click();
  await until(()=>desk("events").textContent.includes("Desk reply"));
  assert.equal(desk("events").hidden,false);
  console.log("PASS exclusive human takeover, desk to customer reply and bot pause");
  desk("conversation").click();
  desk("write").click();
  desk("freeText").value="Please check your delivery slot.";
  desk("editForm").requestSubmit();
  await until(()=>desk("chat").textContent.includes("Please check your delivery slot.")&&!desk("propose").disabled);
  desk("propose").click();
  desk("whenDay").value=date.toISOString().slice(0,10);
  desk("whenDay").onchange();
  desk("whenSlot").value="evening";
  desk("editForm").requestSubmit();
  await until(()=>desk("reply").hidden&&!desk("record").disabled);
  await send("yes");assert.equal(el("status").textContent,"Verified");
  desk("record").click();
  desk("scan").value="delivered";desk("expense").value="5.00";
  desk("editForm").requestSubmit();
  await until(()=>desk("record").hidden&&!desk("sample").disabled);
  assert.equal(desk("cost").textContent,"₹5.00");
  console.log("PASS typed desk reply, fresh recap, customer consent and scan cost");
  const fresh=await page("/ops");
  const freshDesk=fresh.el;
  await until(()=>!freshDesk("desk").hidden);
  freshDesk("sample").click();await until(()=>freshDesk("rescued").textContent==="50%"&&!freshDesk("sample").disabled);
  assert.equal(freshDesk("cost").textContent,"₹6.00");
  const sampleRows=Array.from(fresh.w.document.querySelectorAll(".row"));
  assert.equal(sampleRows.length,6);
  const scripted=sampleRows.filter(row=>row.querySelector(".scripted"));
  assert.equal(scripted.length,1);
  assert.match(scripted[0].textContent,/Scripted return/);
  scripted[0].click();
  await until(()=>!freshDesk("returnNote").hidden&&freshDesk("returnNote").classList.contains("scripted"));
  assert.equal(freshDesk("reviewCount").textContent,"0");
  freshDesk("owner").value="ops";
  await freshDesk("owner").oninput(new win.Event("input"));
  await until(()=>!freshDesk("view").hidden);
  assert.ok(fresh.w.document.querySelectorAll(".row").length>=2);
  assert.ok(Array.from(fresh.w.document.querySelectorAll(".row .chip")).every(c=>c.classList.contains("ops")));
  freshDesk("repeat").checked=true;
  await freshDesk("repeat").oninput();
  const repeated=Array.from(fresh.w.document.querySelectorAll(".row"));
  assert.ok(repeated.length>0&&repeated.every(row=>row.textContent.includes("Attempt 2")));
  await freshDesk("clear").onclick();
  await until(()=>fresh.w.document.querySelectorAll(".row").length===6);
  assert.equal(freshDesk("cost").textContent,"₹6.00");
  assert.equal(desk("error").hidden,true);
  assert.equal(freshDesk("error").hidden,true);
  console.log("PASS filters and delivery-backed metrics");
}
// Keep the automatic-return test above as a separate, strict capability check.
async function checkDeskReturn(){
  const {el,w}=await page("/");
  const idle=async()=>{
    await until(()=>!el("reset").disabled);
    assert.equal(el("error").hidden,true);
  };
  async function send(text){
    el("message").value=text;
    el("composer").requestSubmit();
    await idle();
  }
  await idle();
  el("case-type").value="CUSTOMER_REFUSED";
  el("case-type").dispatchEvent(new w.Event("change"));
  await idle();
  await send("Cancel the order");
  assert.match(el("messages").textContent,/still want the parcel/i);
  await send("yes");
  assert.equal(el("status").textContent,"Open");
  assert.equal(el("writes").textContent,"0");

  const {el:desk}=await page("/ops",w.localStorage.getItem("ndr-demo"));
  await until(()=>!desk("take").hidden);
  assert.ok(desk("title").textContent.includes(el("awb").textContent.slice(-4)));
  assert.equal(desk("reviewCount").textContent,"1");
  desk("returns").checked=true;
  await desk("returns").oninput();
  assert.match(desk("rows").textContent,/Unconfirmed return/);
  assert.match(desk("returnNote").textContent,/fresh confirmation/);
  desk("returns").checked=false;
  await desk("returns").oninput();
  desk("take").click();
  await until(()=>!desk("propose").hidden&&!desk("propose").disabled);
  await send("I have changed my mind. Please return the parcel.");
  await until(()=>desk("chat").textContent.includes("changed my mind"));
  desk("propose").click();
  desk("actionKind").value="rto";
  desk("actionKind").onchange();
  desk("editForm").requestSubmit();
  await until(()=>el("status").textContent==="Confirming");
  assert.match(el("messages").textContent,/cancel delivery and return/i);
  assert.equal(el("writes").textContent,"0");
  await send("yes");
  assert.equal(el("status").textContent,"Return requested");
  assert.equal(el("writes").textContent,"1");
  await until(()=>desk("reviewCount").textContent==="0"&&desk("returnNote").hidden);
  console.log("PASS clarification flag, desk takeover, fresh return consent and one verified return");
}

(process.argv.includes("--metrics") ? customerFixture().then(checkMetrics) :
  process.argv.includes("--desk-return") ? checkDeskReturn() : run()).catch(error=>{console.error(error.message);process.exitCode=1;}).finally(closePages);
