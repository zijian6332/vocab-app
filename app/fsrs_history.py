"""Convert committed VocabApp answers to compact Anki-compatible FSRS training data.

See Anki rslib/src/scheduler/fsrs/params.rs (reviews_for_fsrs and
fsrs_items_for_training). Only ordinal card IDs, ratings and elapsed days
leave this adapter. No words, definitions, timestamps or profile IDs are sent.
"""
from datetime import datetime, timedelta, timezone
import time


_RATINGS = {"Again": 1, "Hard": 2, "Good": 3, "Easy": 4}
# fsrs-rs 6.6.2 TrainingConfig::default() drops longer sequences. Skip them
# before materializing all prefixes and marshaling them into the CLI as JSON.
MAX_SEQ_LEN = 256


def _timestamp(value):
    if isinstance(value, str):
        if value.endswith("Z"):  # also support Python 3.10's fromisoformat
            value = value[:-1] + "+00:00"
        value = datetime.fromisoformat(value)
    if isinstance(value, datetime):
        if value.utcoffset() is None:
            raise ValueError("answer timestamp requires an explicit offset")
        return value.timestamp()
    if type(value) in (int, float):
        return datetime.fromtimestamp(value, timezone.utc).timestamp()
    raise ValueError("invalid answer timestamp")


def _next_day_at(now):
    # Use the machine's local time zone, even though review storage is UTC.
    # Naive local timestamp() uses the offset applicable at the rollover.
    wall = datetime.fromtimestamp(now)
    cutoff = wall.replace(hour=4, minute=0, second=0, microsecond=0)
    if cutoff <= wall:
        cutoff += timedelta(days=1)
    return int(cutoff.timestamp())


def _histories(review_log, now):
    seen = set()
    groups = {}
    for event in review_log:
        if (not isinstance(event, dict) or event.get("effective") is not True
                or event.get("scheduler_applied") is not True
                or event.get("hint_exposure_before_answer") is not False):
            continue
        key, identifier = event.get("word_key"), event.get("review_id")
        if (not isinstance(key, str) or not key or not isinstance(identifier, str)
                or not identifier or identifier in seen):
            continue
        try:
            when = _timestamp(event["answered_at"])
            rating = _RATINGS[event["scheduler_rating"]]
        except (KeyError, ValueError, OverflowError, TypeError, OSError):
            continue
        if when > now:
            continue
        # A correction reuses the old review_id; only effective rows are seen.
        # Both modes maintain an FSRS card and share states across books.
        seen.add(identifier)
        groups.setdefault(key, []).append((when, rating, event))

    for card_id, rows in enumerate(groups.values(), start=1):
        rows.sort(key=lambda row: row[0])
        # Like Anki, keep the most recent learning sequence after a reset.
        # Old compact logs sometimes omit the snapshots entirely.
        start = 0
        for index in range(len(rows) - 1, -1, -1):
            event = rows[index][2]
            before = event.get("state_before")
            if (("state_before" in event and before is None)
                    or (isinstance(before, dict) and before.get("st") == "new"
                        and not before.get("fsrs_card"))):
                start = index
                break
        if len(rows) - start < 2:
            continue
        yield card_id, rows[start:start + MAX_SEQ_LEN]


def _targets(review_log, now, expand):
    now = time.time() if now is None else _timestamp(now)
    cutoff = _next_day_at(now)
    for card_id, rows in _histories(review_log, now):
        history = []
        previous = None
        for when, rating, event in rows:
            # Never pretend a partial history started with a fresh card. When
            # available, verify the previous link so a missing event cannot
            # turn two same-day reviews into a spurious long-delay example.
            before = event.get("state_before") or {}
            if not isinstance(before, dict):
                break
            card = before.get("fsrs_card")
            if card is not None:
                try:
                    if previous is None or _timestamp(card["last_review"]) != previous:
                        break
                except (KeyError, ValueError, OverflowError, TypeError, OSError):
                    break
            days_ago = (cutoff - int(when)) // 86400
            delta = 0 if previous is None else prev_days_ago - days_ago
            if expand:
                history.append([rating, delta])
            if delta > 0:
                # Only interday answers are prediction targets. Their prefixes
                # include all intraday reviews, including the first grade.
                yield when, card_id, history.copy() if expand else None
            previous, prev_days_ago = when, days_ago


def sample_count(review_log, *, now=None):
    """Count interday examples before the Rust library's outlier filtering."""
    return sum(1 for _ in _targets(review_log, now, False))


def training_data(review_log, *, now=None):
    """Return JSON-ready {items, card_ids}, sorted by prediction target time."""
    targets = sorted(_targets(review_log, now, True), key=lambda row: row[0])
    return {"items": [row[2] for row in targets], "card_ids": [row[1] for row in targets]}


def training_items(review_log, *, now=None):
    return training_data(review_log, now=now)["items"]
