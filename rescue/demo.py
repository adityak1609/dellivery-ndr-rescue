"""In-process demo carrier. No external credentials or network calls."""

from sqlalchemy import JSON, String, select
from sqlalchemy.orm import Mapped, mapped_column

from .store import Base, Case
from .tms import Gateway


class Receipt(Base):
    __tablename__ = "demo_receipts"
    tenant: Mapped[str] = mapped_column(String(64), primary_key=True)
    snapshot: Mapped[dict] = mapped_column(JSON)


class DemoGateway(Gateway):
    def request(self, tenant, key, path, *, action=None, params=None):
        with self.store.session.begin() as db:
            case = db.scalar(select(Case).where(Case.tenant == tenant, Case.demo.is_(True)))
            if not case:
                return 404, {}
            receipt = db.get(Receipt, tenant)
            if receipt is None:
                receipt = Receipt(
                    tenant=tenant,
                    snapshot={
                        "awb": self.store.credentials(case)[0],
                        "status": "NDR",
                        "next_attempt": None,
                        "opted_out": False,
                    },
                )
                db.add(receipt)
            if action is None:
                return 200, receipt.snapshot
            if action.kind == "opt-out":
                receipt.snapshot = {**receipt.snapshot, "opted_out": True}
            else:
                receipt.snapshot = {
                    **receipt.snapshot,
                    "status": "REATTEMPT_SCHEDULED",
                    "next_attempt": {k: action.payload[k] for k in ("date", "slot")},
                }
                if case.lose_reply and action.sends == 1:
                    return 0, {}
            return 200, receipt.snapshot
