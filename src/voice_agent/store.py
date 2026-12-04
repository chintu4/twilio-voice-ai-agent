"""Lightweight SQLite store for service dispatch and appointment booking."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path

DEFAULT_SLOTS = ["09:00 AM", "11:00 AM", "02:00 PM", "04:00 PM"]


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
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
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

    def get_available_slots(self, date_str: str) -> list[str]:
        rows = self._conn.execute(
            "SELECT time_slot FROM bookings WHERE date_str = ? AND status = 'confirmed'",
            (date_str,),
        ).fetchall()
        taken = {row["time_slot"] for row in rows}
        return [slot for slot in DEFAULT_SLOTS if slot not in taken]

    def create_booking(
        self,
        customer_name: str,
        phone_number: str,
        service_type: str,
        date_str: str,
        time_slot: str,
        notes: str = "",
    ) -> Booking:
        available = self.get_available_slots(date_str)
        if time_slot not in available:
            raise ValueError(
                f"Slot {time_slot} on {date_str} is unavailable. Available: {', '.join(available) or 'none'}"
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
                (booking_id, customer_name, phone_number, service_type, date_str, time_slot, notes),
            )
        return Booking(
            booking_id=booking_id,
            customer_name=customer_name,
            phone_number=phone_number,
            service_type=service_type,
            date_str=date_str,
            time_slot=time_slot,
            status="confirmed",
            notes=notes,
        )

    def lookup_by_phone(self, phone_number: str) -> list[Booking]:
        normalized = phone_number.strip()
        rows = self._conn.execute(
            "SELECT * FROM bookings WHERE phone_number = ? ORDER BY date_str, time_slot",
            (normalized,),
        ).fetchall()
        return [Booking(**dict(row)) for row in rows]

    def reschedule_booking(self, booking_id: str, new_date_str: str, new_time_slot: str) -> Booking:
        row = self._conn.execute(
            "SELECT * FROM bookings WHERE booking_id = ?",
            (booking_id,),
        ).fetchone()
        if not row:
            raise ValueError(f"Booking {booking_id} not found.")
        if row["status"] == "cancelled":
            raise ValueError(f"Booking {booking_id} is cancelled and cannot be rescheduled.")
        available = self.get_available_slots(new_date_str)
        if new_time_slot not in available:
            raise ValueError(
                f"Slot {new_time_slot} on {new_date_str} is unavailable. Available: {', '.join(available) or 'none'}"
            )
        with self._conn:
            self._conn.execute(
                "UPDATE bookings SET date_str = ?, time_slot = ? WHERE booking_id = ?",
                (new_date_str, new_time_slot, booking_id),
            )
        updated = self._conn.execute(
            "SELECT * FROM bookings WHERE booking_id = ?",
            (booking_id,),
        ).fetchone()
        return Booking(**dict(updated))

    def cancel_booking(self, booking_id: str) -> Booking:
        row = self._conn.execute(
            "SELECT * FROM bookings WHERE booking_id = ?",
            (booking_id,),
        ).fetchone()
        if not row:
            raise ValueError(f"Booking {booking_id} not found.")
        with self._conn:
            self._conn.execute(
                "UPDATE bookings SET status = 'cancelled' WHERE booking_id = ?",
                (booking_id,),
            )
        updated = self._conn.execute(
            "SELECT * FROM bookings WHERE booking_id = ?",
            (booking_id,),
        ).fetchone()
        return Booking(**dict(updated))
