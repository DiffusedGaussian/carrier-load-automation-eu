"""
SQLite-backed data store for call records.

Keeps an in-memory dict (keyed by call ID) for O(1) reads and automatic
deduplication of retried webhooks; persists every write to SQLite so data
survives container restarts.  Drop-in replacement for the old list-based
DataStore — all existing callers remain unchanged.
"""

import logging
import os
import sqlite3
from datetime import datetime, timedelta, UTC
from typing import Dict, List

from core.domain.enums import CallOutcome, CarrierSentiment
from core.domain.call import CallMetrics, CallRecord

logger = logging.getLogger(__name__)


class DataStore:
    """SQLite-backed call-record store with in-memory dict cache."""

    def __init__(self, db_path: str = "/data/calls.db") -> None:
        db_dir = os.path.dirname(db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        self._db_path = db_path
        self._init_db()
        self._records: Dict[str, CallRecord] = self._load_from_db()
        logger.info("DataStore loaded %d records from %s", len(self._records), db_path)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _init_db(self) -> None:
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS call_records (
                    id        TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    data      TEXT NOT NULL
                )
            """)
            conn.commit()

    def _load_from_db(self) -> Dict[str, CallRecord]:
        with sqlite3.connect(self._db_path) as conn:
            rows = conn.execute(
                "SELECT data FROM call_records ORDER BY timestamp ASC"
            ).fetchall()
        records: Dict[str, CallRecord] = {}
        for (data,) in rows:
            try:
                record = CallRecord.model_validate_json(data)
                records[record.id] = record
            except Exception:
                logger.warning("Failed to deserialise a stored call record — skipping")
        return records

    def _persist(self, record: CallRecord) -> None:
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO call_records (id, timestamp, data) VALUES (?, ?, ?)",
                (record.id, record.timestamp.isoformat(), record.model_dump_json()),
            )
            conn.commit()

    # ------------------------------------------------------------------
    # Public interface  (synchronous — unchanged from previous version)
    # ------------------------------------------------------------------

    def add_call(self, record: CallRecord) -> None:
        """Insert or replace a call record. Duplicate IDs are silently replaced
        (handles duplicate call-complete calls without creating ghost records)."""
        if record.id in self._records:
            logger.info("Call %s already exists — replacing (likely webhook retry)", record.id)
        self._records[record.id] = record
        self._persist(record)

    def get_call_by_id(self, call_id: str) -> CallRecord | None:
        return self._records.get(call_id)

    def update_call(self, record: CallRecord) -> None:
        """Replace an existing record in-memory and re-persist it."""
        if record.id not in self._records:
            logger.warning("update_call: record %s not found — ignoring", record.id)
            return
        self._records[record.id] = record
        self._persist(record)

    def clear_all(self) -> int:
        """Delete all call records from memory and SQLite. Returns count deleted."""
        count = len(self._records)
        self._records = {}
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("DELETE FROM call_records")
            conn.commit()
        return count

    def get_all_calls(self) -> List[CallRecord]:
        return sorted(self._records.values(), key=lambda r: r.timestamp, reverse=True)

    def get_outcome_distribution(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for outcome in CallOutcome:
            count = sum(1 for r in self._records.values() if r.outcome == outcome)
            if count > 0:
                result[outcome.value] = count
        return result

    def get_sentiment_distribution(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for sentiment in CarrierSentiment:
            count = sum(1 for r in self._records.values() if r.sentiment == sentiment)
            if count > 0:
                result[sentiment.value] = count
        return result

    def get_daily_volume(self, days: int) -> list[dict]:
        result = []
        for i in range(days):
            date = datetime.now(UTC) - timedelta(days=i)
            count = sum(
                1 for r in self._records.values()
                if r.timestamp.date() == date.date()
            )
            result.append({"date": date.strftime("%Y-%m-%d"), "calls": count})
        return result

    def get_metrics(self) -> CallMetrics:
        """Calculate metrics from call records."""
        records = list(self._records.values())
        if not records:
            return CallMetrics()

        total = len(records)
        bookings = sum(1 for c in records if c.outcome == CallOutcome.LOAD_BOOKED)
        transfers = sum(1 for c in records if c.outcome == CallOutcome.PRICE_AGREED_TRANSFER)
        no_agree = sum(1 for c in records if c.outcome == CallOutcome.NO_AGREEMENT)
        ineligible = sum(1 for c in records if c.outcome == CallOutcome.CARRIER_INELIGIBLE)

        positive = sum(1 for c in records if c.sentiment in [
            CarrierSentiment.VERY_POSITIVE, CarrierSentiment.POSITIVE, CarrierSentiment.EAGER
        ])
        neutral = sum(1 for c in records if c.sentiment == CarrierSentiment.NEUTRAL)
        negative = sum(1 for c in records if c.sentiment in [
            CarrierSentiment.NEGATIVE, CarrierSentiment.VERY_NEGATIVE, CarrierSentiment.FRUSTRATED
        ])

        durations = [c.duration_seconds for c in records if c.duration_seconds]
        avg_duration = sum(durations) / len(durations) if durations else 0

        negotiations = [c.negotiation_rounds for c in records if c.negotiation_rounds]
        avg_negotiations = sum(negotiations) / len(negotiations) if negotiations else 0

        revenue = sum(c.final_rate or 0 for c in records if c.outcome in [
            CallOutcome.LOAD_BOOKED, CallOutcome.PRICE_AGREED_TRANSFER
        ])

        discounts: List[float] = []
        for c in records:
            if c.final_rate and c.loadboard_rate and c.loadboard_rate > 0:
                discount = ((c.loadboard_rate - c.final_rate) / c.loadboard_rate) * 100
                discounts.append(discount)
        avg_discount = sum(discounts) / len(discounts) if discounts else 0

        successful = bookings + transfers
        conversion = (successful / total * 100) if total > 0 else 0

        return CallMetrics(
            total_calls=total,
            successful_bookings=bookings,
            transfers_to_rep=transfers,
            no_agreement=no_agree,
            carrier_ineligible=ineligible,
            avg_call_duration_seconds=round(avg_duration, 1),
            avg_negotiation_rounds=round(avg_negotiations, 1),
            total_revenue_booked=round(revenue, 2),
            avg_discount_from_loadboard=round(avg_discount, 1),
            conversion_rate=round(conversion, 1),
            sentiment_positive=positive,
            sentiment_neutral=neutral,
            sentiment_negative=negative,
        )
