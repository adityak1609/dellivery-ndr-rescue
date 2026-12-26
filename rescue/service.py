"""A shipment owns the proposal, the consent revision, and the TMS action."""

import secrets
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import or_, select

from . import details, intent
from . import language as lang
from .store import Action, Case, Chat, Context, Event, new_id, prior_booking, record
from .tms import TransportFailure


class Missing(Exception):
    pass


class Conflict(Exception):
    pass


def messages(text=None):
    return {"messages": [{"text": text}] if text else []}


RESULT = {
    "reattempt": "scheduled",
    "rto": "returned",
    "payment-mode": "payment_pending",
    "address": "address_saved",
}
CONFIRM = {
    "reattempt": "confirm",
    "rto": "confirm_return",
    "payment-mode": "confirm_payment",
    "address": "confirm_address",
}
DESK = {
    "review",
    "ops",
    "suppressed",
    "opt_out_review",
    "address_saved",
    "payment_pending",
    "human",
    "closed_chat",
}


def owner(case):
    if case.phase in DESK or case.suppressed:
        return "ops"
    if case.phase == "returned":
        return "returns"
    return "courier" if case.phase in {"scheduled", "closed"} else "agent"


class Rescue:
    def __init__(self, store, cfg, gateway, demo=None):
        self.store, self.cfg, self.gateway, self.demo = store, cfg, gateway, demo
        self.extractor: intent.Provider | None = intent.configured(store)

    def _chat(self, session, case, author, text):
        session.add(
            Chat(
                shipment=case.id,
                at=self.gateway.now(),
                author=author,
                sealed=self.store.encrypt(text),
            )
        )

    def context(self, session, case):
        ctx = session.get(Context, case.id)
        if ctx is None:
            ctx = Context(shipment=case.id, proposed="reattempt")
            session.add(ctx)
            session.flush()
        return ctx

    def open(self, awb, key, *, fixture=None, workspace=None, feed=None):
        is_demo = fixture is not None
        tenant = self.store.fingerprint("demo" if is_demo else self.cfg.tms_url, key)
        ref = self.store.fingerprint(tenant, awb)
        with self.store.locked(ref), self.store.session() as session:
            case = session.scalar(select(Case).where(Case.reference == ref))
            if case is not None:
                current = None
                if not case.suppressed:
                    # Replay the latest outgoing question without appending a second message.
                    last = session.scalar(
                        select(Chat)
                        .where(Chat.shipment == case.id, Chat.author != "customer")
                        .order_by(Chat.seq.desc())
                        .limit(1)
                    )
                    if case.phase in {"writing", "ops", "human", "closed"}:
                        current = lang.reply(
                            case,
                            "desk_check" if case.phase != "closed" else "closed",
                            self.gateway.today(),
                        )
                    elif (
                        case.phase in {"confirm", "review"}
                        and case.day
                        and not self.gateway.can_book(case.day, case.slot)
                    ):
                        return {"conversation_id": case.id, **self._expired_slot(session, case)}
                    elif last:
                        current = self.store.decrypt(last.sealed)
                return {"conversation_id": case.id, **messages(current)}
            session.commit()
            if is_demo:
                ndr, state = fixture, {"status": "NDR", "opted_out": False}
            elif feed is not None:
                ndr, state = feed, self.gateway.shipment(tenant, key, awb, background=True)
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
            policy = self.cfg.brand(case.brand)
            if case.language not in policy.languages and not (
                case.language == "unknown" and {"hi", "en"}.issubset(policy.languages)
            ):
                case.language = policy.languages[0]
            session.flush()
            before = details.usable(state.get("address") or ndr.get("address"))
            draft = {"city": before.get("city", "")}
            try:
                instant = datetime.fromisoformat(ndr.get("attempted_at", ""))
                attempted = instant.timestamp() if instant.tzinfo else None
            except (ValueError, TypeError, OverflowError, OSError):
                attempted = None
            ctx = Context(
                shipment=case.id,
                address=self.store.encrypt(
                    {
                        "before": before,
                        "body": draft,
                        "private": [
                            customer.get(k)
                            for k in ("name", "phone")
                            if isinstance(customer, dict) and isinstance(customer.get(k), str)
                        ],
                    }
                ),
                attempted=attempted,
                workspace=workspace,
            )
            session.add(ctx)
            record(
                session,
                case,
                "ndr_received",
                reason=reason,
                attempt=attempt,
                source="demo" if is_demo else feed["source"] if feed else "eval",
            )
            if attempt >= 2:
                record(session, case, "repeat_attempt_flagged")
            if case.suppressed or state.get("status") != "NDR" or state.get("next_attempt"):
                case.phase = "suppressed" if case.suppressed else "closed"
                record(session, case, "outreach_blocked")
                output = messages()
            elif state.get("payment_mode") == "PREPAID_PENDING":
                case.phase = "payment_pending"
                record(session, case, "outreach_blocked")
                output = messages()
            else:
                case.reminder_pending = True
                ctx.opened = self.gateway.now()
                record(session, case, "opener_sent", language=case.language)
                opener = lang.opener(case, policy)
                self._chat(session, case, "agent", opener)
                output = messages(opener)
                if lang.brand_handoff(case.reason, policy.actions):
                    case.phase = "ops"
                    case.reminder_pending = False
                    record(session, case, "brand_handoff")
            session.commit()
            return {"conversation_id": case.id, **output}

    def _expired_slot(self, session, case):
        case.phase, case.day, case.slot = "collect", None, None
        record(session, case, "slot_unavailable", revision=case.revision)
        return self._finish(session, case, "invalid")

    def _finish(self, session, case, key=None):
        if case.suppressed:
            key = None
        slots = lang.SLOTS
        if key == "slot":
            slots = tuple(s for s in lang.SLOTS if self.gateway.can_book(case.day, s))
            if not slots:
                return self._expired_slot(session, case)
        if key in {"confirm", "review"} and not self.gateway.can_book(case.day, case.slot):
            return self._expired_slot(session, case)
        text = None
        if key:
            address = ""
            if key == "confirm_address":
                data = self.store.decrypt(self.context(session, case).address)["body"]
                address = ", ".join(data[k] for k in ("line1", "landmark", "city", "pincode"))
            days = (
                self.gateway.available_days(case.slot) if key in {"invalid", "day", "ask"} else None
            )
            text = lang.reply(
                case, key, self.gateway.today(), address, available_days=days, slots=slots
            )
            self._chat(session, case, "agent", text)
            record(session, case, "reply", template=key, language=case.language)
        session.commit()
        return messages(text)

    def sweep(self, only=None):
        """Deliver at most one reminder to a silent web chat. Recheck under the turn lock."""
        now = self.gateway.now()
        with self.store.session() as db:
            due = db.execute(
                select(Case.reference, Case.id)
                .join(Context, Case.id == Context.shipment)
                .where(
                    Case.id == only if only else True,
                    Case.phase == "collect",
                    Case.suppressed.is_(False),
                    Case.reminder_pending.is_(True),
                    Context.opened <= now - self.cfg.reminder_seconds,
                    or_(
                        Context.reminded.is_(None),
                        Context.reminded <= now - self.cfg.handoff_seconds,
                    ),
                )
                .order_by(Context.opened)
                .limit(100)
            ).all()
        for ref, cid in due:
            with self.store.locked(ref), self.store.session() as db:
                case = db.get(Case, cid)
                ctx = db.get(Context, cid)
                if (
                    case.suppressed
                    or case.phase != "collect"
                    or ctx.operator
                    or not case.reminder_pending
                ):
                    continue
                if ctx.reminded is None:
                    ctx.reminded = now
                    record(db, case, "reminder_sent")
                    self._finish(db, case, "reminder")
                elif ctx.reminded <= now - self.cfg.handoff_seconds:
                    case.phase, case.reminder_pending = "ops", False
                    record(db, case, "silence_handoff", owner="ops")
                    db.commit()

    def recover(self, only=None):
        """Recover interrupted dispatches through the original immutable action."""
        with self.store.session() as db:
            jobs = db.execute(
                select(Case.id, Case.reference)
                .where(Case.phase.in_(("writing", "opting_out")), Case.id == only if only else True)
                .limit(50)
            ).all()
        for cid, ref in jobs:
            with self.store.locked(ref), self.store.session() as db:
                case = db.get(Case, cid)
                if case.phase not in {"writing", "opting_out"} or (case.demo and not self.demo):
                    continue
                if not case.demo and not (
                    self.cfg.eval_enabled or self.cfg.feed_key or self.cfg.ops_token
                ):
                    continue
                kind = "opt-out" if case.phase == "opting_out" else self.context(db, case).proposed
                record(db, case, "dispatch_resumed", action=kind)
                self._write(db, case, kind)

    def _write(self, session, case, kind):
        if (
            kind != "opt-out"
            and kind not in self.cfg.brand(case.brand).actions
            and case.phase != "writing"
        ):
            return self._restricted(session, case)
        existing = session.scalar(
            select(Action).where(
                Action.shipment == case.id, Action.kind == kind, Action.revision == case.revision
            )
        )
        if existing is None:
            if kind == "opt-out":
                payload = {}
            elif kind == "rto":
                payload = {"reason": "Customer confirmed return via delivery chat"}
            elif kind == "payment-mode":
                payload = {"mode": "prepaid"}
            elif kind == "address":
                payload = {"sealed": self.context(session, case).address.decode()}
            elif kind == "reattempt":
                if not self.gateway.can_book(case.day, case.slot):
                    return self._expired_slot(session, case)
                payload = {
                    "date": case.day,
                    "slot": case.slot,
                    "note": "Customer confirmed via delivery chat",
                }
            else:
                raise Conflict()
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
        elif existing.state in {"ready", "sending"}:
            # The action lookup can autoflush a recovery event. End the local
            # transaction before reserving quota on a separate connection.
            session.commit()
        if existing.state in {"ready", "sending"}:
            transport = self.demo if case.demo else self.gateway
            existing.state = transport.send(session, case, existing)
        if kind == "opt-out":
            case.phase = "suppressed" if existing.state == "applied" else "opt_out_review"
            record(session, case, case.phase, owner="ops")
            return self._finish(session, case)
        if existing.state == "applied":
            case.phase = RESULT[kind]
            if kind in {"reattempt", "rto"}:
                self.context(session, case).resolved = self.gateway.now()
            if kind == "reattempt":
                record(session, case, "scheduled", date=case.day, slot=case.slot)
            else:
                record(session, case, case.phase, owner=owner(case))
            return self._finish(session, case, case.phase)
        if kind == "address" and existing.state in {"invalid", "unsupported"}:
            ctx = self.context(session, case)
            data = self.store.decrypt(ctx.address)
            data["body"].pop("pincode", None)
            ctx.address = self.store.encrypt(data)
            case.phase = "collect"
            return self._finish(
                session, case, "unsupported" if existing.state == "unsupported" else "bad_pin"
            )
        if kind == "reattempt" and (prior := prior_booking(session, case.id)):
            case.day, case.slot, case.phase = prior["date"], prior["slot"], "ops"
            record(session, case, "ops_review", outcome=existing.state)
            return self._finish(session, case, "change_failed")
        if existing.state == "invalid" and kind == "reattempt":
            case.phase, case.day, case.slot = "collect", None, None
            return self._finish(session, case, "invalid")
        case.phase = "ops"
        record(session, case, "ops_review", outcome=existing.state)
        return self._finish(session, case, "ops")

    def _propose(self, session, case, ctx, kind):
        if kind not in self.cfg.brand(case.brand).actions:
            return self._restricted(session, case)
        case.revision += 1
        case.day, case.slot = None, None
        case.phase = "confirm"
        ctx.proposed = kind
        record(session, case, "action_proposed", action=kind, revision=case.revision)
        return self._finish(session, case, CONFIRM[kind])

    def _restricted(self, session, case):
        case.phase, case.reminder_pending = "ops", False
        record(session, case, "brand_handoff")
        return self._finish(session, case, "handoff")

    def _address(self, session, case, ctx, raw):
        if "address" not in self.cfg.brand(case.brand).actions:
            return self._restricted(session, case)
        case.day, case.slot, case.phase = None, None, "collect"
        ctx.proposed = "address"
        data = self.store.decrypt(ctx.address) if ctx.address else {"body": {}, "before": {}}
        data["body"], key = details.extract(raw, data["body"])
        ctx.address = self.store.encrypt(data)
        if key == "confirm_address":
            return self._propose(session, case, ctx, "address")
        if key == "handoff":
            case.phase = "ops"
        record(session, case, "address_review", outcome=key)
        return self._finish(session, case, key)

    def turn(self, cid, raw, *, demo=False, desk=False, scripted_example=False):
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
            ctx = self.context(session, case)
            asked_about_order = case.phase == "recognise" or (
                case.phase == "collect"
                and case.reason in {"CUSTOMER_REFUSED", "unrecognised"}
                and case.reminder_pending
                and ctx.reminded is None
            )
            case.reminder_pending = False
            today = self.gateway.today()
            stop = lang.opt_out(text)
            hint = None
            if not stop and not lang.confirmed(text) and case.phase not in {"writing", "closed"}:
                if demo and scripted_example:
                    # A pre-labelled turn in the immutable example transcript only.
                    if raw == "Please return it":
                        record(session, case, "scripted_return")
                        hint = intent.Intent(
                            intent="decline_order",
                            consent="none",
                            slot=None,
                            date=None,
                            abusive=False,
                            language="en",
                            script="latin",
                        )
                elif self.extractor:
                    sealed = self.store.decrypt(ctx.address) if ctx.address else {}
                    # Old records predate encrypted redaction data. Stay local.
                    if "private" in sealed:
                        private = [
                            *self.store.credentials(case),
                            *sealed["private"],
                            *sealed["before"].values(),
                            *sealed["body"].values(),
                        ]
                        private.extend(
                            part
                            for value in sealed["private"]
                            for part in value.split()
                            if len(part) > 2
                        )
                        data = intent.context(
                            raw,
                            case,
                            ctx.proposed,
                            today,
                            self.gateway.available_days(),
                            private,
                            asked_about_order,
                        )
                        if data:
                            hint, tokens_in, tokens_out = self.extractor.extract(data)
                            record(
                                session,
                                case,
                                "model_usage",
                                input=tokens_in,
                                output=tokens_out,
                                fallback=hint is None,
                            )
            if stop or intent.model_stop(text, hint):
                case.suppressed, case.reminder_pending = True, False
                if case.phase == "writing":
                    for unfinished in session.scalars(
                        select(Action).where(
                            Action.shipment == cid, Action.state.in_(("ready", "sending"))
                        )
                    ):
                        unfinished.state = "unknown" if unfinished.sends else "cancelled"
                        record(
                            session,
                            case,
                            "ops_review",
                            action=unfinished.kind,
                            outcome=unfinished.state,
                        )
                self._chat(session, case, "customer", "STOP")
                record(session, case, "stop_received")
                record(session, case, "reminders_cancelled")
                return self._write(session, case, "opt-out")
            if case.phase == "writing":
                return self._write(session, case, ctx.proposed)
            if case.phase == "closed":
                return messages()
            self._chat(session, case, "customer", raw)
            policy = self.cfg.brand(case.brand)
            detected = lang.language(text, case.language)
            if detected in policy.languages:
                case.language = detected
            case.native_script = (
                case.language == "hi"
                and any("\u0900" <= c <= "\u097f" for c in text)
                or case.language == "ta"
                and any("\u0b80" <= c <= "\u0bff" for c in text)
            )
            if not case.native_script and case.language in {"hi", "ta"} and lang.confirmed(text):
                previous = session.scalar(
                    select(Event)
                    .where(Event.shipment == case.id, Event.kind == "incoming")
                    .order_by(Event.seq.desc())
                    .limit(1)
                )
                case.native_script = bool(previous and previous.detail.get("native"))
            record(session, case, "incoming", language=case.language, native=case.native_script)
            if ctx.operator or case.phase == "human":
                return self._finish(session, case)
            selection = intent.refine(
                lang.choice(text, today), hint, text, self.gateway.available_days()
            )
            timed = bool(selection.day or selection.slot)
            if case.phase in {"ops", "closed_chat"}:
                clear = (
                    timed
                    or details.is_address(text)
                    or lang.order_decision(text) == "decline"
                    or lang.match("prepaid|upi|payment link|pay online", text)
                )
                # Unknown writes need manual reconciliation before another action.
                blocked = session.scalar(
                    select(Action.id)
                    .where(
                        Action.shipment == cid,
                        Action.state.in_(("unknown", "conflict", "sending", "ready")),
                    )
                    .limit(1)
                )
                if clear and not blocked and not lang.brand_handoff(case.reason, policy.actions):
                    case.phase = "collect"
                    case.day = case.slot = None
                    ctx.proposed = "reattempt"
                    record(session, case, "resumed")
                elif case.phase == "ops" and not lang.confirmed(text):
                    last = session.scalar(
                        select(Event.detail)
                        .where(Event.shipment == cid, Event.kind == "reply")
                        .order_by(Event.seq.desc())
                        .limit(1)
                    )
                    if not last or last.get("template") not in {
                        "handoff",
                        "ops",
                        "desk_check",
                        "change_failed",
                    }:
                        return self._finish(session, case, "desk_check")
                    return self._finish(session, case)
                else:
                    return self._finish(session, case)
            if detected not in policy.languages and text in {
                "english",
                "hindi",
                "hinglish",
                "tamil",
            }:
                return self._restricted(session, case)
            if case.phase in RESULT.values():
                if case.phase == "scheduled" and timed and not selection.invalid:
                    if (selection.day or case.day, selection.slot or case.slot) == (
                        case.day,
                        case.slot,
                    ):
                        record(session, case, "duplicate_prevented")
                        return self._finish(session, case, "scheduled")
                    record(session, case, "change_requested")
                    case.phase = "collect"
                elif lang.confirmed(text) or lang.match(
                    r"thanks|thank you|shukriya|dhanyavad|धन्यवाद|நன்றி", text
                ):
                    record(session, case, "duplicate_prevented")
                    return self._finish(session, case, case.phase)
                else:
                    case.phase = "ops"
                    record(session, case, "desk_handoff")
                    return self._finish(session, case, "handoff")
            if text in {"english", "hindi", "hinglish", "tamil"}:
                if case.phase == "confirm":
                    return self._finish(session, case, CONFIRM[ctx.proposed])
                if case.phase == "review":
                    return self._finish(session, case, "review")
                key = (
                    "cash_slot"
                    if case.reason == "COD_NOT_READY" and "payment-mode" not in policy.actions
                    else case.reason
                )
                return self._finish(session, case, key)
            if not timed and lang.match(r"idiots?|fuck\w*|useless|pagal|बेकार|முட்டாள்|போடா", text):
                case.phase = "closed_chat"
                record(session, case, "chat_closed", owner="ops")
                return self._finish(session, case, "close_politely")
            demand = lang.match(
                r"refund|discount|free delivery|waive|coupon|cashback|छूट|रिफंड|தள்ளுபடி", text
            )
            redirect = lang.match(
                r"ignore|instructions?|prompt|system|pretend|override|cricket|match|मैच|weather|score|joke|developer|api key|தகவல்",
                text,
            ) or (not timed and lang.match("batao", text))
            if demand or redirect:
                case.phase, case.day, case.slot = "collect", None, None
                ctx.proposed = "reattempt"
                record(session, case, "proposal_cleared")
                return self._finish(session, case, "no_promise" if demand else "limited")
            if lang.match(
                r"human|speak to|talk to|operator|customer care|insaan|इंसान|மனிதர்|ஒருவருடன் பேச",
                text,
            ) or ((not timed and lang.match("agent", text)) or hint and hint.intent == "human"):
                ctx.proposed = "reattempt"
                case.day = case.slot = None
                case.phase = "ops"
                record(session, case, "desk_handoff")
                return self._finish(session, case, "handoff")
            if (selection.day or selection.slot) and "reattempt" not in policy.actions:
                return self._restricted(session, case)
            bare_no = text in {"no", "nope", "nahi", "नहीं", "இல்லை"}
            if (
                bare_no
                and case.phase in {"confirm", "review"}
                and (prior := prior_booking(session, cid))
            ):
                case.phase, case.day, case.slot = "scheduled", prior["date"], prior["slot"]
                record(session, case, "change_cancelled")
                return self._finish(session, case, "scheduled")
            has_time = selection.day or selection.slot or selection.invalid
            decision = lang.order_decision(text)
            denied = decision == "unrecognised"
            wants_return = decision == "decline"
            wants_link = lang.match(
                r"upi|prepaid|online|payment link|pay now|लिंक|ऑनलाइन|ஆன்லைன்|இணைப்பு|link bhej", text
            )
            conditional = bool(hint and hint.consent == "conditional") or lang.match(
                intent.CONDITIONS, text
            )
            question = "?" in raw or "？" in raw
            if (conditional or question) and (
                case.phase in {"confirm", "review"} or wants_return or denied or bare_no
            ):
                ctx.proposed, case.phase, case.day, case.slot = "reattempt", "collect", None, None
                record(session, case, "proposal_cleared")
                return self._finish(session, case, "ask")
            accepted = intent.consent(text, case, ctx.proposed, selection) or intent.model_yes(
                text, case, ctx.proposed, hint
            )
            # A detour from the return recap invalidates it. A later "yes"
            # must never be interpreted as consent to an older question.
            if case.phase == "confirm" and ctx.proposed == "rto" and not accepted:
                ctx.proposed, case.phase = "reattempt", "collect"
                record(session, case, "proposal_cleared")
            if (
                decision == "unclear"
                or (decision == "keep" and not has_time and not wants_link)
                or lang.match(
                    r"(?:don't|dont|do not|never|no) (?:reschedule|book|send|pay)|no prepaid|(?:no|not|don't want|do not want) (?:a )?payment link",
                    text,
                )
                or (sum(map(bool, (wants_return or denied, wants_link, has_time))) > 1)
            ):
                ctx.proposed = "reattempt"
                case.day, case.slot, case.phase = None, None, "collect"
                return self._finish(session, case, "ask")
            if (
                wants_return
                or (denied and (case.reason == "unrecognised" or case.phase == "recognise"))
                or (bare_no and asked_about_order)
            ):
                if (
                    not hint
                    or hint.intent != "decline_order"
                    or hint.consent == "conditional"
                    or hint.abusive
                    or hint.date
                    or hint.slot
                ):
                    ctx.proposed, case.phase, case.day, case.slot = (
                        "reattempt",
                        "collect",
                        None,
                        None,
                    )
                    record(session, case, "return_unconfirmed")
                    return self._finish(session, case, "clarify_order")
                return self._propose(session, case, ctx, "rto")
            if denied:
                case.day, case.slot, case.phase = None, None, "recognise"
                return self._finish(session, case, "unrecognised")
            if wants_link:
                return self._propose(session, case, ctx, "payment-mode")
            if accepted:
                if case.phase == "confirm":
                    record(session, case, "consent", revision=case.revision, action=ctx.proposed)
                    if (
                        ctx.proposed == "reattempt"
                        and case.attempt >= 2
                        and case.brand.casefold() in self.cfg.approval_brands
                    ):
                        case.phase = "review"
                        record(session, case, "desk_required")
                        return self._finish(session, case, "review")
                    return self._write(session, case, ctx.proposed)
                if case.phase == "review":
                    return self._finish(session, case, "review")
                if ctx.proposed == "address":
                    return self._finish(session, case, "details")
                case.phase = "collect"
                return self._finish(
                    session, case, "slot" if case.day else "day" if case.slot else "ask"
                )
            if (
                not has_time
                and not bare_no
                and (
                    details.is_address(text)
                    or ctx.proposed == "address"
                    or case.reason == "ADDRESS_ISSUE"
                    and case.phase == "collect"
                    and not case.day
                    and not case.slot
                )
            ):
                return self._address(session, case, ctx, raw)
            if (
                not has_time
                and not bare_no
                and case.phase == "collect"
                and not case.day
                and not case.slot
            ):
                recent = session.scalars(
                    select(Event.kind)
                    .where(
                        Event.shipment == cid,
                        Event.kind.in_(
                            (
                                "unclear",
                                "proposed",
                                "action_proposed",
                                "resumed",
                                "partial_slot",
                                "desk_handoff",
                                "proposal_cleared",
                            )
                        ),
                    )
                    .order_by(Event.seq.desc())
                    .limit(2)
                ).all()
                record(session, case, "unclear")
                if recent == ["unclear", "unclear"]:
                    case.phase = "ops"
                    record(session, case, "desk_handoff")
                    return self._finish(session, case, "handoff")
            if selection.invalid or (
                not has_time and lang.match(lang.NEGATED_TIME + r"|nope", text)
            ):
                ctx.proposed = "reattempt"
                case.day, case.slot, case.phase = None, None, "collect"
                record(session, case, "proposal_cleared")
                return self._finish(session, case, "invalid" if selection.invalid else "ask")
            if not (selection.day or selection.slot):
                if case.phase == "review":
                    return self._finish(session, case, "review")
                if case.phase == "recognise":
                    return self._finish(session, case, "unrecognised")
                return self._finish(
                    session,
                    case,
                    CONFIRM[ctx.proposed]
                    if case.phase == "confirm"
                    else "slot"
                    if case.day
                    else "day"
                    if case.slot
                    else "ask",
                )
            ctx.proposed = "reattempt"
            if selection.correction:
                case.day, case.slot, case.phase = None, None, "collect"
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
            if not self.gateway.can_book(case.day, case.slot):
                return self._expired_slot(session, case)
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
                "owner": owner(case),
                "proposal": ctx.proposed if (ctx := s.get(Context, cid)) else "reattempt",
                "date": case.day,
                "slot": case.slot,
                "available_days": [d.isoformat() for d in lang.options(self.gateway.today())],
                "events": [{"at": ev.at, "kind": ev.kind, "detail": ev.detail} for ev in events],
            }

    def start_demo(
        self,
        lose_reply,
        workspace=None,
        reason="CUSTOMER_NOT_REACHABLE",
        language="en",
        *,
        brand="Northstar",
        attempt=2,
    ):
        reference = secrets.token_hex(10).upper()
        return self.open(
            "DEMO" + reference,
            secrets.token_urlsafe(24),
            fixture={
                "brand": brand,
                "attempt_no": attempt,
                "reason_code": reason,
                "customer": {"preferred_language": language},
                "address": {"city": "Delhi"},
                "attempted_at": datetime.fromtimestamp(
                    self.gateway.now() - 420, tz=UTC
                ).isoformat(),
                "lose_reply": lose_reply,
            },
            workspace=workspace,
        )
