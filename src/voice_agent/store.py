"""Thread-safe SQLite store for service dispatch and appointment booking."""

from __future__ import annotations

import re
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

DEFAULT_SLOTS = ["09:00 AM", "11:00 AM", "02:00 PM", "04:00 PM"]


def normalize_phone(phone_number: str) -> str:
    """Normalize phone numbers by stripping formatting while preserving a leading '+'."""
    raw = phone_number.strip()
    has_plus = raw.startswith("+")
    digits = re.sub(r"\D", "", raw)
    return f"+{digits}" if has_plus and digits else digits


def normalize_time_slot(time_slot: str) -> str:
    """Normalize common spoken/24h time formats (e.g. '2 PM', '14:00') to 'HH:MM AM/PM'."""
    cleaned = re.sub(r"\.", "", time_slot.strip()).upper()
    cleaned = re.sub(r"\s+", " ", cleaned)
    for fmt in ("%I:%M %p", "%I:%M%p", "%I %p", "%I%p", "%H:%M"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%I:%M %p")
        except ValueError:
            continue
    return cleaned


@dataclass
class Booking:
    booking_id: str
    customer_name: str
    phone_number: str
    service_type: str
    date_str: str
    time_slot: str
    status: str
    notes: str = ""


class DispatchStore:
    """Thread-safe SQLite store for appointments."""

    def __init__(self, db_path: str | Path = "data/dispatch.db") -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bookings (
                    booking_id TEXT PRIMARY KEY,
                    customer_name TEXT NOT NULL,
                    phone_number TEXT NOT NULL,
                    service_type TEXT NOT NULL,
                    date_str TEXT NOT NULL,
                    time_slot TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'confirmed',
                    notes TEXT NOT NULL DEFAULT ''
                )
                """
            )

    def _available_slots_unlocked(self, date_str: str, exclude_booking_id: str | None = None) -> list[str]:
        if exclude_booking_id:
            rows = self._conn.execute(
                "SELECT time_slot FROM bookings WHERE date_str = ? AND status = 'confirmed' AND booking_id != ?",
                (date_str, exclude_booking_id),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT time_slot FROM bookings WHERE date_str = ? AND status = 'confirmed'",
                (date_str,),
            ).fetchall()
        taken = {row["time_slot"] for row in rows}
        return [slot for slot in DEFAULT_SLOTS if slot not in taken]

    def get_available_slots(self, date_str: str) -> list[str]:
        with self._lock:
            return self._available_slots_unlocked(date_str.strip())

    def create_booking(
        self,
        customer_name: str,
        phone_number: str,
        service_type: str,
        date_str: str,
        time_slot: str,
        notes: str = "",
    ) -> Booking:
        date_clean = date_str.strip()
        slot_clean = normalize_time_slot(time_slot)
        phone_clean = normalize_phone(phone_number)
        with self._lock:
            available = self._available_slots_unlocked(date_clean)
            if slot_clean not in available:
                raise ValueError(
                    f"Slot {slot_clean} on {date_clean} is unavailable. Available: {', '.join(available) or 'none'}"
                )
            booking_id = f"BK-{uuid.uuid4().hex[:6].upper()}"
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO bookings (
                        booking_id, customer_name, phone_number, service_type,
                        date_str, time_slot, status, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, 'confirmed', ?)
                    """,
                    (
                        booking_id,
                        customer_name.strip(),
                        phone_clean,
                        service_type.strip(),
                        date_clean,
                        slot_clean,
                        notes.strip(),
                    ),
                )
        return Booking(
            booking_id=booking_id,
            customer_name=customer_name.strip(),
            phone_number=phone_clean,
            service_type=service_type.strip(),
            date_str=date_clean,
            time_slot=slot_clean,
            status="confirmed",
            notes=notes.strip(),
        )

    def lookup_by_phone(self, phone_number: str, include_cancelled: bool = False) -> list[Booking]:
        normalized = normalize_phone(phone_number)
        query = "SELECT * FROM bookings WHERE phone_number = ?"
        if not include_cancelled:
            query += " AND status != 'cancelled'"
        query += " ORDER BY date_str, time_slot"
        with self._lock:
            rows = self._conn.execute(query, (normalized,)).fetchall()
        return [Booking(**dict(row)) for row in rows]

    def reschedule_booking(self, booking_id: str, new_date_str: str, new_time_slot: str) -> Booking:
        date_clean = new_date_str.strip()
        slot_clean = normalize_time_slot(new_time_slot)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM bookings WHERE booking_id = ?",
                (booking_id.strip(),),
            ).fetchone()
            if not row:
                raise ValueError(f"Booking {booking_id} not found.")
            if row["status"] == "cancelled":
                raise ValueError(f"Booking {booking_id} is cancelled and cannot be rescheduled.")
            available = self._available_slots_unlocked(date_clean, exclude_booking_id=row["booking_id"])
            if slot_clean not in available:
                raise ValueError(
                    f"Slot {slot_clean} on {date_clean} is unavailable. Available: {', '.join(available) or 'none'}"
                )
            with self._conn:
                self._conn.execute(
                    "UPDATE bookings SET date_str = ?, time_slot = ? WHERE booking_id = ?",
                    (date_clean, slot_clean, row["booking_id"]),
                )
            updated = self._conn.execute(
                "SELECT * FROM bookings WHERE booking_id = ?",
                (row["booking_id"],),
            ).fetchone()
        return Booking(**dict(updated))

    def cancel_booking(self, booking_id: str) -> Booking:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM bookings WHERE booking_id = ?",
                (booking_id.strip(),),
            ).fetchone()
            if not row:
                raise ValueError(f"Booking {booking_id} not found.")
            with self._conn:
                self._conn.execute(
                    "UPDATE bookings SET status = 'cancelled' WHERE booking_id = ?",
                    (row["booking_id"],),
                )
            updated = self._conn.execute(
                "SELECT * FROM bookings WHERE booking_id = ?",
                (row["booking_id"],),
            ).fetchone()
        return Booking(**dict(updated))
