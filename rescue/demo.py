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
    def request(self, tenant, key, path, *, action=None, params=None, background=False):
        with self.store.session.begin() as db:
            if action is None:
                self.reserve(tenant)
            if path.startswith("/v1/pincodes/"):
                pin = path.rsplit("/", 1)[-1]
                return 200, {"pincode": pin, "valid": True, "serviceable": pin != "999999"}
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
                pass
            elif action.kind == "opt-out":
                receipt.snapshot = {**receipt.snapshot, "opted_out": True}
            elif action.kind == "rto":
                receipt.snapshot = {**receipt.snapshot, "status": "RTO_CONFIRMED"}
            elif action.kind == "payment-mode":
                receipt.snapshot = {
                    **receipt.snapshot,
                    "payment_mode": "PREPAID_PENDING",
                    "payment_link": "simulated",
                }
            elif action.kind == "address":
                receipt.snapshot = {**receipt.snapshot, "private_address": action.payload["sealed"]}
            else:
                receipt.snapshot = {
                    **receipt.snapshot,
                    "status": "REATTEMPT_SCHEDULED",
                    "next_attempt": {k: action.payload[k] for k in ("date", "slot")},
                }
            if action and action.kind != "opt-out" and case.lose_reply and action.sends == 1:
                return 0, {}
            snapshot = receipt.snapshot.copy()
            if "private_address" in snapshot:
                snapshot["address"] = self.store.decrypt(snapshot.pop("private_address").encode())[
                    "body"
                ]
            return 200, snapshot
