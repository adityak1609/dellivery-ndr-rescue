"use strict";
function capability(storage, key) {
  let token=storage.getItem(key);
  if(!token){
    const bytes=crypto.getRandomValues(new Uint8Array(24));
    token=Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("");
    storage.setItem(key,token);
  }
  return token;
}
const workspace=capability(localStorage,"ndr-demo");
const caseNames={
  CUSTOMER_NOT_REACHABLE:"Customer unreachable",FUTURE_DELIVERY_REQUESTED:"Later delivery",
  CUSTOMER_REFUSED:"Delivery declined",unrecognised:"Order unrecognised",COD_NOT_READY:"Cash unavailable",ADDRESS_ISSUE:"Address issue"
};
const statusNames={collect:"Open",confirm:"Confirming",recognise:"Clarifying",scheduled:"Booked",
  review:"Desk review",ops:"With ops",human:"Taken over",closed_chat:"Chat closed",closed:"Closed",
  payment_pending:"Payment pending",returned:"Return requested",address_saved:"Address saved",
  suppressed:"Opted out",opt_out_review:"Opt-out review",writing:"Verifying",opting_out:"Opting out"};
