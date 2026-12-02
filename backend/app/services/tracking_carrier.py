"""Guessing which carrier a tracking number belongs to.

Two sources, in this order:

1. **What you chose before.** A supplier tends to use the same carrier for the same kind of
   number, and carriers with overlapping formats (a 14-digit number could be DPD or something
   else) are exactly where a format guess is weakest. So the most recent number on this
   supplier's other orders with the same *shape* wins, and whatever carrier was typed there —
   including one that overrode an earlier guess — is reused. No extra table: the choice is
   already stored on each tracking number's `carrier`.
2. **The number's format.** Only patterns that are specific enough to be worth suggesting. This
   is an estimate, never a fact, which is why the result says where it came from and the UI
   leaves the carrier editable.

UK-centric because that is the author's market; other carriers still work by typing them, and
history learns them after the first time.
"""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.purchase import Purchase, PurchaseTrackingNumber

# Names match the suggestions the purchase UI offers, so a guess lines up with the datalist.
_FORMATS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^[A-Z]{2}\d{9}GB$"), "Royal Mail"),
    (re.compile(r"^1Z[0-9A-Z]{16}$"), "UPS"),
    (re.compile(r"^JJD\d{10,}$"), "DHL"),
    (re.compile(r"^JD\d{18}$"), "DHL"),
    (re.compile(r"^\d{10}$"), "DHL"),
    (re.compile(r"^H0[0-9A-Z]{14}$"), "Evri"),
    (re.compile(r"^\d{16}$"), "Evri"),
    (re.compile(r"^\d{14}$"), "DPD"),
    (re.compile(r"^(?:\d{12}|\d{15})$"), "FedEx"),
]


@dataclass(frozen=True)
class CarrierHint:
    carrier: str
    # "history" (this supplier's earlier choice) or "format" (an estimate from the number).
    source: str


def normalise(number: str) -> str:
    """Spaces and case are noise: carriers print numbers in groups, people paste them either way."""
    return re.sub(r"\s+", "", number or "").upper()


def shape(number: str) -> str:
    """The coarse fingerprint two numbers from the same carrier tend to share: the leading and
    trailing letters, the length, and whether it is all digits. Deliberately not a per-character
    mask — some carriers mix random letters and digits in the middle, which would make every
    number look different."""
    n = normalise(number)
    prefix = re.match(r"[A-Z]*", n).group(0)[:4]  # type: ignore[union-attr]
    suffix = re.search(r"[A-Z]*$", n).group(0)[-4:]  # type: ignore[union-attr]
    kind = "num" if n.isdigit() else "alnum"
    return f"{prefix}|{suffix}|{len(n)}|{kind}"


def detect_from_format(number: str) -> str | None:
    n = normalise(number)
    for pattern, carrier in _FORMATS:
        if pattern.match(n):
            return carrier
    return None


async def suggest_carrier(session: AsyncSession, number: str, supplier_id: int | None) -> CarrierHint | None:
    if not normalise(number):
        return None
    if supplier_id is not None:
        wanted = shape(number)
        rows = await session.execute(
            select(PurchaseTrackingNumber.tracking_number, PurchaseTrackingNumber.carrier)
            .join(Purchase, Purchase.id == PurchaseTrackingNumber.purchase_id)
            .where(Purchase.supplier_id == supplier_id, PurchaseTrackingNumber.carrier.is_not(None))
            .order_by(PurchaseTrackingNumber.id.desc())
            .limit(200)
        )
        for past_number, carrier in rows.all():
            if carrier and shape(past_number) == wanted:
                return CarrierHint(carrier=carrier, source="history")
    guessed = detect_from_format(number)
    return CarrierHint(carrier=guessed, source="format") if guessed else None
