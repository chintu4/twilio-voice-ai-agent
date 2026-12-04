"""Unit tests for the dispatch SQLite store."""

from __future__ import annotations

import pytest

from voice_agent.store import DispatchStore


def test_booking_lifecycle() -> None:
    store = DispatchStore(":memory:")
    slots = store.get_available_slots("2026-12-10")
    assert "09:00 AM" in slots

    booking = store.create_booking(
        customer_name="Alex Rivera",
        phone_number="+15550109999",
        service_type="HVAC Inspection",
        date_str="2026-12-10",
        time_slot="09:00 AM",
    )
    assert booking.booking_id.startswith("BK-")
    assert booking.status == "confirmed"

    remaining = store.get_available_slots("2026-12-10")
    assert "09:00 AM" not in remaining

    found = store.lookup_by_phone("+15550109999")
    assert len(found) == 1
    assert found[0].booking_id == booking.booking_id

    rescheduled = store.reschedule_booking(booking.booking_id, "2026-12-11", "02:00 PM")
    assert rescheduled.date_str == "2026-12-11"
    assert rescheduled.time_slot == "02:00 PM"

    cancelled = store.cancel_booking(booking.booking_id)
    assert cancelled.status == "cancelled"

    with pytest.raises(ValueError, match="cancelled"):
        store.reschedule_booking(booking.booking_id, "2026-12-12", "09:00 AM")
