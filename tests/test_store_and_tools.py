"""Unit tests for DispatchStore, normalization, concurrency, and stream filtering."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from voice_agent.main import extract_text_delta
from voice_agent.store import DispatchStore, normalize_phone, normalize_time_slot


def test_normalization_helpers() -> None:
    assert normalize_phone("+1 (555) 010-9999") == "+15550109999"
    assert normalize_phone("555-010-9999") == "5550109999"
    assert normalize_time_slot("2 PM") == "02:00 PM"
    assert normalize_time_slot("2:00 p.m.") == "02:00 PM"
    assert normalize_time_slot("14:00") == "02:00 PM"
    assert normalize_time_slot("09:00 AM") == "09:00 AM"


def test_booking_lifecycle_and_normalization() -> None:
    store = DispatchStore(":memory:")
    slots = store.get_available_slots("2026-12-10")
    assert "09:00 AM" in slots

    booking = store.create_booking(
        customer_name="Alex Rivera",
        phone_number="+1 (555) 010-9999",
        service_type="HVAC Inspection",
        date_str="2026-12-10",
        time_slot="9 AM",
    )
    assert booking.booking_id.startswith("BK-")
    assert booking.time_slot == "09:00 AM"
    assert booking.phone_number == "+15550109999"

    remaining = store.get_available_slots("2026-12-10")
    assert "09:00 AM" not in remaining

    found = store.lookup_by_phone("+15550109999")
    assert len(found) == 1
    assert found[0].booking_id == booking.booking_id

    # Reschedule using 24-hour time input
    rescheduled = store.reschedule_booking(booking.booking_id, "2026-12-11", "14:00")
    assert rescheduled.date_str == "2026-12-11"
    assert rescheduled.time_slot == "02:00 PM"

    # Rescheduling to own current slot should succeed cleanly
    same_slot = store.reschedule_booking(booking.booking_id, "2026-12-11", "2 PM")
    assert same_slot.time_slot == "02:00 PM"

    cancelled = store.cancel_booking(booking.booking_id)
    assert cancelled.status == "cancelled"
    assert store.lookup_by_phone("+15550109999") == []
    assert len(store.lookup_by_phone("+15550109999", include_cancelled=True)) == 1

    with pytest.raises(ValueError, match="cancelled"):
        store.reschedule_booking(booking.booking_id, "2026-12-12", "09:00 AM")


def test_concurrent_bookings_are_thread_safe() -> None:
    store = DispatchStore(":memory:")

    def attempt_book(idx: int) -> bool:
        try:
            store.create_booking(
                customer_name=f"Caller {idx}",
                phone_number=f"+1555010000{idx}",
                service_type="Plumbing",
                date_str="2026-12-15",
                time_slot="09:00 AM",
            )
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt_book, range(8)))

    assert sum(results) == 1


def test_extract_text_delta_filters_tool_arguments() -> None:
    text_event = SimpleNamespace(
        type="raw_response_event",
        data=SimpleNamespace(type="response.output_text.delta", delta="Hello caller"),
    )
    tool_args_event = SimpleNamespace(
        type="raw_response_event",
        data=SimpleNamespace(
            type="response.function_call_arguments.delta",
            delta='{"date_str":"2026-12-10"}',
        ),
    )
    other_event = SimpleNamespace(type="run_item_stream_event", data=None)

    assert extract_text_delta(text_event) == "Hello caller"
    assert extract_text_delta(tool_args_event) is None
    assert extract_text_delta(other_event) is None
