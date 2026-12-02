"""Carrier guessing for purchase tracking numbers.

The rule that matters: a carrier the user typed for this supplier beats the format guess, so
an override sticks the next time the same kind of number turns up. The format table is only a
starting estimate.
"""

from decimal import Decimal

import pytest

from app.models.purchase import Purchase, PurchaseStatus, PurchaseTrackingNumber
from app.models.supplier import Supplier
from app.routers.purchases import carrier_hint
from app.services.tracking_carrier import detect_from_format, shape


@pytest.mark.parametrize(
    "number,carrier",
    [
        ("AB123456789GB", "Royal Mail"),
        ("ab 123 456 789 gb", "Royal Mail"),
        ("1Z999AA10123456784", "UPS"),
        ("JD014600006281234567", "DHL"),
        ("1234567890", "DHL"),
        ("H01QKD0012345678", "Evri"),
        ("1234567890123456", "Evri"),
        ("12345678901234", "DPD"),
        ("123456789012", "FedEx"),
        ("123456789012345", "FedEx"),
    ],
)
def test_format_estimates(number, carrier):
    assert detect_from_format(number) == carrier


@pytest.mark.parametrize("number", ["", "ABC", "12345", "AB123456789US", "123456789012345678901"])
def test_unrecognised_formats_make_no_guess(number):
    assert detect_from_format(number) is None


def test_shape_ignores_the_random_middle_of_mixed_numbers():
    assert shape("H01QKD0012345678") == shape("H01ZZZ9999999999")
    assert shape("12345678901234") != shape("1234567890123456")  # length differs
    assert shape("AB123456789GB") != shape("AB123456789NL")  # suffix differs


async def _supplier(session, name):
    supplier = Supplier(name=name)
    session.add(supplier)
    await session.flush()
    return supplier


async def _purchase(session, supplier, *numbers: tuple[str, str | None]):
    purchase = Purchase(status=PurchaseStatus.ordered, supplier_id=supplier.id if supplier else None)
    purchase.tracking_numbers = [PurchaseTrackingNumber(tracking_number=n, carrier=c) for n, c in numbers]
    session.add(purchase)
    await session.commit()
    return purchase


async def test_format_guess_when_there_is_no_history(session):
    hint = await carrier_hint("12345678901234", None, session)
    assert (hint.carrier, hint.source) == ("DPD", "format")


async def test_unknown_number_returns_empty_hint(session):
    hint = await carrier_hint("ZZZ", None, session)
    assert (hint.carrier, hint.source) == (None, None)


async def test_an_override_is_remembered_for_that_supplier_and_pattern(session):
    ali = await _supplier(session, "AliExpress")
    # The user overrode the DPD guess with Yanwen on an earlier order.
    await _purchase(session, ali, ("12345678901111", "Yanwen"))

    hint = await carrier_hint("12345678902222", ali.id, session)
    assert (hint.carrier, hint.source) == ("Yanwen", "history")


async def test_the_most_recent_choice_wins(session):
    ali = await _supplier(session, "AliExpress")
    await _purchase(session, ali, ("12345678901111", "Yanwen"))
    await _purchase(session, ali, ("12345678903333", "Evri"))

    hint = await carrier_hint("12345678904444", ali.id, session)
    assert hint.carrier == "Evri"


async def test_history_is_per_supplier(session):
    ali = await _supplier(session, "AliExpress")
    amazon = await _supplier(session, "Amazon")
    await _purchase(session, ali, ("12345678901111", "Yanwen"))

    hint = await carrier_hint("12345678902222", amazon.id, session)
    assert (hint.carrier, hint.source) == ("DPD", "format")


async def test_history_needs_the_same_pattern(session):
    ali = await _supplier(session, "AliExpress")
    await _purchase(session, ali, ("12345678901111", "Yanwen"))

    # A Royal Mail number from the same supplier is a different pattern, so it is not forced to Yanwen.
    hint = await carrier_hint("AB123456789GB", ali.id, session)
    assert (hint.carrier, hint.source) == ("Royal Mail", "format")


async def test_numbers_saved_without_a_carrier_do_not_count_as_a_choice(session):
    ali = await _supplier(session, "AliExpress")
    await _purchase(session, ali, ("12345678901111", None))

    hint = await carrier_hint("12345678902222", ali.id, session)
    assert (hint.carrier, hint.source) == ("DPD", "format")
