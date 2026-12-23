// Run with jsdom 29 available on NODE_PATH against a local synthetic deployment.
const {JSDOM}=require("jsdom");
const assert=require("node:assert/strict");
const base=process.env.RESCUE_APP_URL||"http://127.0.0.1:8790";
const opened=[];
const pause=ms=>new Promise(done=>setTimeout(done,ms));
async function until(fn){
  for(let i=0;i<150;i++){if(fn())return;await pause(50)}
  throw Error("UI condition timed out");
}
async function page(path,workspace){
  const dom=await JSDOM.fromURL(base+path,{runScripts:"outside-only",pretendToBeVisual:true});
  const w=dom.window;
  opened.push(w);
  if(workspace)w.localStorage.setItem("ndr-demo",workspace);
  w.fetch=(p,opts)=>fetch(new URL(p,base),opts);
  const code=[];
  for(const script of w.document.scripts){
    const response=await fetch(script.src);
    assert.equal(response.status,200);
    code.push(await response.text());
  }
  w.eval(code.join("\n"));
  return {w,el:id=>w.document.getElementById(id)};
}

async function run(){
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
  desk("sample").click();await until(()=>desk("rescued").textContent==="50%"&&!desk("sample").disabled);
  assert.equal(desk("cost").textContent,"₹6.00");
  desk("owner").value="ops";
  await desk("owner").oninput(new win.Event("input"));
  await until(()=>!desk("view").hidden);
  assert.ok(win.document.querySelectorAll(".row").length>=2);
  assert.ok(Array.from(win.document.querySelectorAll(".row .chip")).every(c=>c.classList.contains("ops")));
  assert.equal(desk("error").hidden,true);
  console.log("PASS filters and delivery-backed metrics");
}
run().catch(error=>{console.error(error.message);process.exitCode=1;}).finally(()=>opened.forEach(w=>w.close()));
