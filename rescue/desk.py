"""A protected inbox. Desk ownership and bot replies use the same shipment lock."""

from dataclasses import dataclass
from statistics import median

from sqlalchemy import select

from . import language as lang
from .service import Conflict, Missing, owner
from .store import Case, Chat, Context, Outcome, record

TEMPLATES = ("desk_check", "desk_slot", "details", "no_promise", "close_politely")


@dataclass(frozen=True)
class Access:
    workspace: str | None
    operator: str

    @property
    def demo(self):
        return self.workspace is not None


def summary(rows):
    eligible = [row for row in rows if row["opened"] is not None]
    times = [
        max(0, r["resolved"] - r["attempted"])
        for r in eligible
        if r["resolved"] is not None
        and r["attempted"] is not None
        and r["resolved"] >= r["attempted"]
    ]
    mature = [r for r in eligible if r["outcome"]]
    delivered = sum(r["outcome"] == "delivered" for r in mature)
    cost = None
    if delivered and all(r["cost_paise"] is not None for r in mature):
        cost = round(sum(r["cost_paise"] for r in mature) / (100 * delivered), 2)
    return {
        "contacted": len(eligible),
        "resolved": sum(r["resolved"] is not None for r in eligible),
        "median_seconds": round(median(times)) if times else None,
        "timed": len(times),
        "mature": len(mature),
        "delivered": delivered,
        "pending": len(eligible) - len(mature),
        "rescued_pct": round(100 * delivered / len(mature), 1) if mature else None,
        "cost_per_rescue": cost,
    }


class Desk:
    def __init__(self, flow):
        self.flow = flow
        self.store = flow.store

    def _rows(self, access):
        return (
            select(Case, Context, Outcome)
            .join(Context, Context.shipment == Case.id)
            .outerjoin(Outcome, Outcome.shipment == Case.id)
            .where(Case.demo == access.demo, Context.workspace == access.workspace)
        )

    def _get(self, session, cid, access):
        row = session.execute(self._rows(access).where(Case.id == cid)).one_or_none()
        if not row:
            raise Missing()
        return row

    def queue(self, access):
        rows = []
        with self.store.session() as db:
            for case, ctx, final in db.execute(
                self._rows(access).order_by(Context.opened.desc().nulls_last(), Case.id)
            ):
                rows.append(
                    {
                        "id": case.id,
                        "brand": case.brand,
                        "awb_last4": case.suffix,
                        "reason": case.reason,
                        "language": case.language,
                        "attempt": case.attempt,
                        "phase": case.phase,
                        "owner": owner(case),
                        "attempted": ctx.attempted,
                        "opened": ctx.opened,
                        "resolved": ctx.resolved,
                        "outcome": final.outcome if final else None,
                        "cost_paise": final.cost_paise if final else None,
                    }
                )
        return {"cases": rows, "metrics": summary(rows)}

    def history(self, session, cid, after=0):
        messages = session.scalars(
            select(Chat).where(Chat.shipment == cid, Chat.seq > after).order_by(Chat.seq)
        )
        return [
            {
                "id": msg.seq,
                "at": msg.at,
                "author": msg.author,
                "text": self.store.decrypt(msg.sealed),
            }
            for msg in messages
        ]

    def detail(self, cid, access):
        with self.store.session() as db:
            case, ctx, final = self._get(db, cid, access)
            allowed = self.can_claim(case, final) and ctx.operator in {None, access.operator}
            return {
                "timeline": self.flow.timeline(cid, demo=access.demo),
                "chat": self.history(db, cid),
                "mine": ctx.operator == access.operator,
                "claimable": allowed and ctx.operator is None,
                "templates": {k: lang.reply(case, k, self.flow.gateway.today()) for k in TEMPLATES}
                if allowed and ctx.operator
                else {},
            }

    def can_claim(self, case, final):
        return (
            not final
            and not case.suppressed
            and case.phase not in {"writing", "opting_out", "closed_chat", "closed"}
        )

    def change(self, cid, access, *, template=None, release=False):
        ref = self.store.find_ref(cid, access.demo)
        if not ref:
            raise Missing()
        with self.store.locked(ref), self.store.session.begin() as db:
            case, ctx, final = self._get(db, cid, access)
            if not self.can_claim(case, final) or ctx.operator not in {None, access.operator}:
                raise Conflict()
            if release:
                if ctx.operator != access.operator:
                    raise Conflict()
                case.phase, ctx.operator = "ops", None
                record(db, case, "returned_to_queue", owner="ops")
            elif template is None:
                if ctx.operator is None:
                    ctx.operator = access.operator
                    case.reminder_pending = False
                    case.phase = "human"
                    record(db, case, "taken_over", owner="ops")
                    record(db, case, "reminders_cancelled")
            else:
                if (
                    template not in TEMPLATES
                    or ctx.operator != access.operator
                    or case.phase != "human"
                ):
                    raise Conflict()
                body = lang.reply(case, template, self.flow.gateway.today())
                self.flow._chat(db, case, "desk", body)
                record(db, case, "desk_reply", template=template, language=case.language)
                if template == "close_politely":
                    case.phase, ctx.operator = "closed_chat", None
                    record(db, case, "chat_closed", owner="ops")
        return {"ok": True}

    def outcome(self, cid, access, outcome, cost_paise):
        ref = self.store.find_ref(cid, access.demo)
        if not ref:
            raise Missing()
        with self.store.locked(ref), self.store.session.begin() as db:
            case, ctx, prior = self._get(db, cid, access)
            if prior:
                if (prior.outcome, prior.cost_paise) != (outcome, cost_paise):
                    raise Conflict()
            else:
                if not ctx.opened or case.phase in {"writing", "opting_out"}:
                    raise Conflict()
                db.add(Outcome(shipment=cid, outcome=outcome, cost_paise=cost_paise))
                case.reminder_pending = False
                ctx.operator = None
                if not case.suppressed:
                    case.phase = "closed"
                record(db, case, "physical_outcome", outcome=outcome)
        return {"ok": True}

    def examples(self, access):
        if not access.demo:
            raise Missing()
        day = lang.options(self.flow.gateway.today())[-1].isoformat()
        for reason, brand, language, turns, final in [
            ("FUTURE_DELIVERY_REQUESTED", "Juniper", "en", [day + " morning", "yes"], "delivered"),
            ("CUSTOMER_REFUSED", "Field Notes", "en", ["Please return it", "yes"], "rto"),
            ("ADDRESS_ISSUE", "Juniper", "hi", [], None),
            ("COD_NOT_READY", "Field Notes", "hinglish", ["UPI link bhej do", "Haan"], None),
            ("CUSTOMER_NOT_REACHABLE", "Northstar", "ta", ["STOP"], None),
            ("CUSTOMER_NOT_REACHABLE", "Northstar", "en", [day + " evening"], None),
        ]:
            cid = self.flow.start_demo(
                False,
                access.workspace,
                reason,
                language,
                brand=brand,
                attempt=1 if language == "en" else 2,
            )["conversation_id"]
            for turn in turns:
                self.flow.turn(cid, turn, demo=True)
            if final:
                self.outcome(cid, access, final, 300)
        return {"ok": True}
