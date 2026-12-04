"""Function tools exposed to the Voice AI Agent."""

from __future__ import annotations

from agents import function_tool

from voice_agent.store import DispatchStore

_store: DispatchStore | None = None


def get_store() -> DispatchStore:
    """Lazily initialize the SQLite dispatch store to avoid disk side effects on import."""
    global _store
    if _store is None:
        _store = DispatchStore()
    return _store


def set_store(store: DispatchStore | None) -> None:
    """Override the active DispatchStore (primarily for testing)."""
    global _store
    _store = store


@function_tool
def check_available_slots(date_str: str, service_type: str) -> str:
    """Check open appointment time slots for a given date (YYYY-MM-DD) and service type."""
    slots = get_store().get_available_slots(date_str)
    if not slots:
        return f"No slots are available on {date_str} for {service_type}."
    return f"Available slots on {date_str} for {service_type}: {', '.join(slots)}."


@function_tool
def book_appointment(
    customer_name: str,
    phone_number: str,
    service_type: str,
    date_str: str,
    time_slot: str,
    notes: str = "",
) -> str:
    """Book a new service appointment and return the confirmation ID."""
    try:
        booking = get_store().create_booking(
            customer_name=customer_name,
            phone_number=phone_number,
            service_type=service_type,
            date_str=date_str,
            time_slot=time_slot,
            notes=notes,
        )
        return (
            f"Confirmed booking {booking.booking_id} for {booking.customer_name}: "
            f"{booking.service_type} on {booking.date_str} at {booking.time_slot}."
        )
    except ValueError as exc:
        return str(exc)


@function_tool
def lookup_appointment(phone_number: str) -> str:
    """Look up active appointments by customer phone number."""
    bookings = get_store().lookup_by_phone(phone_number)
    if not bookings:
        return f"No active appointments found for {phone_number}."
    lines = [
        f"{b.booking_id}: {b.service_type} on {b.date_str} at {b.time_slot} ({b.status})"
        for b in bookings
    ]
    return "Appointments found: " + "; ".join(lines)


@function_tool
def reschedule_appointment(booking_id: str, new_date_str: str, new_time_slot: str) -> str:
    """Reschedule an existing appointment to a new date and time slot."""
    try:
        booking = get_store().reschedule_booking(booking_id, new_date_str, new_time_slot)
        return (
            f"Rescheduled {booking.booking_id} to {booking.date_str} at {booking.time_slot}."
        )
    except ValueError as exc:
        return str(exc)


@function_tool
def cancel_appointment(booking_id: str) -> str:
    """Cancel an existing appointment by its booking ID."""
    try:
        booking = get_store().cancel_booking(booking_id)
        return f"Booking {booking.booking_id} has been cancelled."
    except ValueError as exc:
        return str(exc)


DISPATCH_TOOLS = [
    check_available_slots,
    book_appointment,
    lookup_appointment,
    reschedule_appointment,
    cancel_appointment,
]
