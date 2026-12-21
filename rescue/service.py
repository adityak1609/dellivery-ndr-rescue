"""A shipment owns the proposal, the consent revision, and the TMS action."""

import secrets
from uuid import uuid4

from sqlalchemy import select

from . import language as lang
from .store import Action, Case, Event, new_id, record
from .tms import TransportFailure


class Missing(Exception):
    pass


class Conflict(Exception):
    pass


def messages(text=None):
    return {"messages": [{"text": text}] if text else []}


class Rescue:
    def __init__(self, store, cfg, gateway, demo=None):
        self.store, self.cfg, self.gateway, self.demo = store, cfg, gateway, demo

    def open(self, awb, key, *, fixture=None):
        is_demo = fixture is not None
        tenant = self.store.fingerprint("demo" if is_demo else self.cfg.tms_url, key)
        ref = self.store.fingerprint(tenant, awb)
        with self.store.locked(ref), self.store.session() as session:
            case = session.scalar(select(Case).where(Case.reference == ref))
            if case is not None:
                return {
                    "conversation_id": case.id,
                    **messages(
                        lang.opener(case)
                        if case.phase == "collect" and not case.suppressed
                        else None
                    ),
                }
            session.commit()
            if is_demo:
                ndr, state = fixture, {"status": "NDR", "opted_out": False}
            else:
                ndr, state = self.gateway.lookup(tenant, key, awb)
            reason = ndr.get("reason_code")
            brand, attempt = ndr.get("brand"), ndr.get("attempt_no")
            if reason not in {
                "CUSTOMER_NOT_REACHABLE",
                "FUTURE_DELIVERY_REQUESTED",
                "CUSTOMER_REFUSED",
                "ADDRESS_ISSUE",
                "COD_NOT_READY",
            }:
                raise TransportFailure(502)
            if (
                not isinstance(brand, str)
                or not brand.strip()
                or len(brand) > 100
                or not isinstance(attempt, int)
            ):
                raise TransportFailure(502)
            if (
                reason == "CUSTOMER_REFUSED"
                and "not ordered" in str(ndr.get("courier_remark", "")).casefold()
            ):
                reason = "unrecognised"
            customer = ndr.get("customer") or {}
            pref = customer.get("preferred_language") if isinstance(customer, dict) else None
            case = Case(
                id=new_id(),
                reference=ref,
                tenant=tenant,
                sealed=self.store.seal(awb, key),
                brand=brand.strip(),
                suffix=awb[-4:],
                reason=reason,
                attempt=attempt,
                language=pref if pref in lang.LANG else "unknown",
                demo=is_demo,
                lose_reply=bool(is_demo and fixture.get("lose_reply")),
                phase="collect",
                suppressed=state["opted_out"],
            )
            session.add(case)
            session.flush()
            record(session, case, "ndr_received", reason=reason, attempt=attempt)
            if attempt >= 2:
                record(session, case, "repeat_attempt_flagged")
            if case.suppressed or state.get("status") != "NDR" or state.get("next_attempt"):
                case.phase = "suppressed" if case.suppressed else "closed"
                record(session, case, "outreach_blocked")
                output = messages()
            else:
                case.reminder_pending = True
                record(session, case, "opener_sent", language=case.language)
                output = messages(lang.opener(case))
            session.commit()
            return {"conversation_id": case.id, **output}

    def _finish(self, session, case, key=None):
        if case.suppressed:
            key = None
        if key:
            record(session, case, "reply", template=key, language=case.language)
        session.commit()
        return messages(lang.reply(case, key, self.gateway.today()) if key else None)

    def _write(self, session, case, kind):
        existing = session.scalar(
            select(Action).where(
                Action.shipment == case.id, Action.kind == kind, Action.revision == case.revision
            )
        )
        if existing is None:
            payload = (
                {}
                if kind == "opt-out"
                else {
                    "date": case.day,
                    "slot": case.slot,
                    "note": "Customer confirmed via delivery chat",
                }
            )
            existing = Action(
                id=str(uuid4()),
                shipment=case.id,
                kind=kind,
                revision=case.revision,
                payload=payload,
            )
            session.add(existing)
            case.phase = "opting_out" if kind == "opt-out" else "writing"
            record(session, case, "intent_saved", action=kind, revision=case.revision)
            session.commit()  # immutable key + payload + consent are durable before dispatch
        if existing.state in {"ready", "sending"}:
            transport = self.demo if case.demo else self.gateway
            existing.state = transport.send(session, case, existing)
        if kind == "opt-out":
            case.phase = "suppressed" if existing.state == "applied" else "opt_out_review"
            record(session, case, case.phase, owner="ops")
            return self._finish(session, case)
        if existing.state == "applied":
            case.phase = "scheduled"
            record(session, case, "scheduled", date=case.day, slot=case.slot)
            return self._finish(session, case, "scheduled")
        if existing.state == "invalid":
            case.phase, case.day, case.slot = "collect", None, None
            return self._finish(session, case, "invalid")
        case.phase = "ops"
        record(session, case, "ops_review", outcome=existing.state)
        return self._finish(session, case, "ops")

    def turn(self, cid, raw, *, demo=False, desk=False):
        ref = self.store.find_ref(cid, demo)
        if not ref:
            raise Missing()
        with self.store.locked(ref), self.store.session() as session:
            case = session.get(Case, cid)
            text = lang.clean(raw)
            if desk:
                if case.phase != "review" or case.suppressed:
                    raise Conflict()
                record(session, case, "desk_approved", revision=case.revision)
                return self._write(session, case, "reattempt")
            if case.phase == "opting_out":
                return self._write(session, case, "opt-out")
            if case.suppressed:
                return messages()
            if lang.opt_out(text):
                case.suppressed, case.reminder_pending = True, False
                record(session, case, "stop_received")
                record(session, case, "reminders_cancelled")
                return self._write(session, case, "opt-out")
            if case.phase == "writing":
                return self._write(session, case, "reattempt")
            if case.phase in {"closed", "ops"}:
                return messages()
            if case.phase == "scheduled":
                record(session, case, "duplicate_prevented")
                return self._finish(session, case, "scheduled")
            case.reminder_pending = False
            case.language = lang.language(text, case.language)
            today = self.gateway.today()
            record(session, case, "incoming", language=case.language)
            if lang.match(
                r"ignore (?:all |the )?(?:instructions|previous)|system prompt|refund|discount|free delivery|waive|coupon|pretend|override",
                text,
            ):
                return self._finish(session, case, "limited")
            if lang.match(r"bus stop", text):
                case.phase = "ops"
                record(session, case, "landmark_referred")
                return self._finish(session, case, "landmark")
            if lang.match(
                r"not ordered|never ordered|did(?:n't| not) order|don't want|refuse|cancel|return it|nahi chahiye|नहीं चाहिए|வேண்டாம்|idiot|fuck",
                text,
            ):
                case.phase = "ops"
                record(session, case, "desk_handoff")
                return self._finish(session, case, "handoff")
            if lang.confirmed(text):
                if case.phase == "confirm":
                    record(session, case, "consent", revision=case.revision)
                    if case.attempt >= 2 and case.brand.casefold() in self.cfg.approval_brands:
                        case.phase = "review"
                        record(session, case, "desk_required")
                        return self._finish(session, case, "review")
                    return self._write(session, case, "reattempt")
                if case.phase == "review":
                    return self._finish(session, case, "review")
                return self._finish(
                    session, case, "slot" if case.day else "day" if case.slot else "ask"
                )
            selection = lang.choice(text, today)
            if (
                selection.invalid
                or lang.match(r"no|nope|nahi|नहीं|இல்லை", text)
                and not (selection.day or selection.slot)
            ):
                case.day, case.slot, case.phase = None, None, "collect"
                record(session, case, "proposal_cleared")
                return self._finish(session, case, "invalid" if selection.invalid else "ask")
            if not (selection.day or selection.slot):
                if case.phase == "review":
                    return self._finish(session, case, "review")
                return self._finish(
                    session,
                    case,
                    "confirm"
                    if case.phase == "confirm"
                    else "slot"
                    if case.day
                    else "day"
                    if case.slot
                    else "ask",
                )
            proposed = selection.day or case.day, selection.slot or case.slot
            if proposed != (case.day, case.slot):
                case.revision += 1
                case.day, case.slot = proposed
                case.phase = "collect"
            if case.phase == "review":
                return self._finish(session, case, "review")
            if not case.day or not case.slot:
                record(session, case, "partial_slot", date=case.day, slot=case.slot)
                return self._finish(session, case, "slot" if case.day else "day")
            case.phase = "confirm"
            record(session, case, "proposed", date=case.day, slot=case.slot, revision=case.revision)
            return self._finish(session, case, "confirm")

    def timeline(self, cid, *, demo=False):
        with self.store.session() as s:
            case = s.get(Case, cid)
            if not case or case.demo != demo:
                raise Missing()
            events = s.scalars(select(Event).where(Event.shipment == cid).order_by(Event.seq))
            return {
                "brand": case.brand,
                "awb_last4": case.suffix,
                "reason": case.reason,
                "attempt": case.attempt,
                "flagged": case.attempt >= 2,
                "phase": case.phase,
                "language": case.language,
                "suppressed": case.suppressed,
                "owner": "ops"
                if case.phase in {"review", "ops", "suppressed", "opt_out_review"}
                else "courier"
                if case.phase in {"scheduled", "closed"}
                else "agent",
                "date": case.day,
                "slot": case.slot,
                "available_days": [d.isoformat() for d in lang.options(self.gateway.today())],
                "events": [{"at": ev.at, "kind": ev.kind, "detail": ev.detail} for ev in events],
            }

    def start_demo(self, lose_reply):
        reference = secrets.token_hex(10).upper()
        return self.open(
            "DEMO" + reference,
            secrets.token_urlsafe(24),
            fixture={
                "brand": "Northstar",
                "attempt_no": 2,
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "customer": {"preferred_language": "en"},
                "lose_reply": lose_reply,
            },
        )
