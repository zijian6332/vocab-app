# -*- coding: utf-8 -*-
"""Two review schedules sharing one answer history and one next due date."""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import math
import time
from fsrs import Card, Scheduler, Rating, State

SCHEMA = 3
SCHEDULER_VERSION = "py-fsrs-6.3.0/FSRS-6"
PARAMETER_VERSION = "default-0.90-no-fuzz-v1"
MODEL = Scheduler(desired_retention=0.90, enable_fuzzing=False)
MEMORY_MODES = ("fsrs", "simple")
SIMPLE_STEPS = (600, *(days * 86400 for days in (1, 3, 7, 15, 30, 60, 120)))
DONE = ("retired", "mastered", "learning", "known", "fsrs_active")
_TERMINAL = ("retired", "mastered", "known", "suspended", "excluded")


def configured_model(retention=90, parameters=None):
    if parameters is None and retention == 90:
        return MODEL
    return Scheduler(parameters=MODEL.parameters if parameters is None else parameters,
                     desired_retention=retention / 100, enable_fuzzing=False)


def parameter_version(model):
    model = model or MODEL
    if model.parameters == MODEL.parameters:
        name = "default"
    else:
        import hashlib
        name = "personal-" + hashlib.sha256(repr(model.parameters).encode()).hexdigest()[:12]
    return f"{name}-{model.desired_retention:.2f}-no-fuzz-v1"


def utc(now=None):
    if now is None:
        return datetime.fromtimestamp(time.time(), timezone.utc)
    if isinstance(now, str):
        now = datetime.fromisoformat(now)
    if isinstance(now, datetime):
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("作答时间必须带时区")
        return now.astimezone(timezone.utc)
    if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now):
        raise ValueError("作答时间无效")
    return datetime.fromtimestamp(now, timezone.utc)


def _now(now):
    return utc(now).timestamp()


def new_state(now=None):
    return {"st": "new", "lv": 0, "due": None, "fsrs_card": None,
            "seen": 0, "lapse": 0, "streak": 0, "revision": 0}


def _is_new(st):
    return not st or (st.get("st", "new") == "new" and not st.get("fsrs_card")
                      and st.get("lv", 0) == 0)


def _is_learning(st):
    return bool(st and st.get("st") == "fsrs_active" and st.get("fsrs_card"))


def validate_state(st):
    if not isinstance(st, dict):
        raise ValueError("逐词记忆状态必须为对象")
    if "simple_level" in st and (type(st["simple_level"]) is not int
                                 or not 0 <= st["simple_level"] <= len(SIMPLE_STEPS)):
        raise ValueError("简单等级超出范围")
    if st.get("fsrs_card"):
        card = Card.from_dict(st["fsrs_card"])
        if (not _is_learning(st) and st.get("st") not in _TERMINAL):
            raise ValueError("FSRS 卡与应用状态不一致")
        if (card.last_review is None or card.stability is None or card.difficulty is None
                or not math.isfinite(card.stability) or card.stability <= 0
                or not math.isfinite(card.difficulty) or not 1 <= card.difficulty <= 10
                or card.last_review.utcoffset() is None or card.due.utcoffset() is None
                or card.due < card.last_review
                or not math.isfinite(st.get("due", float("nan")))
                or abs(card.due.timestamp() - st["due"]) > 0.001):
            raise ValueError("FSRS 卡片或时间格式异常")
    elif not _is_new(st) and st.get("st") not in _TERMINAL:
        raise ValueError("旧学习记录不适用于本次从零开始的 FSRS 版本")
    elif _is_new(st) and st.get("due") is not None:
        raise ValueError("未入队的新词不应有复习时间")
    return deepcopy(st)


def migrate_state(st, legacy=False):
    # Kept as a validation entry point for callers, never reconstructs old history.
    return validate_state(st) if st else new_state()


def migrate_states(states, legacy=False):
    return {key: migrate_state(value, legacy) for key, value in states.items()}


def _level_before(st, card):
    if "simple_level" in st:
        return st["simple_level"]
    if card is None or card.state != State.Review:
        return 0
    # A pre-switch version has no ladder. Start at the last completed interval.
    interval = (card.due - card.last_review).total_seconds()
    return sum(step <= interval for step in SIMPLE_STEPS)


def _simple_step(level, rating):
    if rating == Rating.Again:
        return max(0, level - 2), 60
    if rating == Rating.Hard:
        return level, SIMPLE_STEPS[level - 1] if level else 300
    level = min(level + 1, len(SIMPLE_STEPS))
    return level, SIMPLE_STEPS[level - 1]


def apply_rating(st, rating, now=None, *, memory_mode=None, scheduler=None):
    if memory_mode is not None and memory_mode not in MEMORY_MODES:
        raise ValueError("无效的复习方式")
    moment = utc(now)
    out = migrate_state(st)
    if out.get("st") in _TERMINAL:
        raise ValueError("暂停或排除的词不能作答")
    card_data = out.get("fsrs_card")
    if card_data:
        card = Card.from_dict(card_data)
        if moment < card.last_review:
            raise ValueError("系统时间早于上次复习；请校正时间后重试，本题未推进")
    else:
        card = None
    out["seen"] = out.get("seen", 0) + 1
    out["revision"] = out.get("revision", 0) + 1
    if rating == Rating.Again:
        out["lapse"] = out.get("lapse", 0) + 1
        out["streak"] = out.get("streak", 0) + 1
    else:
        out["streak"] = 0
    # Older queue clients without a mode still manage their own new-word retries.
    if card is None and rating == Rating.Again and memory_mode is None:
        return out, None
    level, delay = _simple_step(_level_before(out, card), rating)
    if card is None:
        card = Card(due=moment)
    # Keep both histories current. Only the selected rule sets the next due date.
    card, log = (scheduler or MODEL).review_card(card, rating, review_datetime=moment)
    if memory_mode is not None:
        out.update(simple_level=level, memory_mode=memory_mode)
    if memory_mode == "simple":
        card.due = moment + timedelta(seconds=delay)
    out.update(st="fsrs_active", lv=1, due=card.due.timestamp(), fsrs_card=card.to_dict())
    return out, log.to_dict()


def on_remember(st, now=None):
    return apply_rating(st, Rating.Good, now)[0]


def on_forget(st, now=None):
    return apply_rating(st, Rating.Again, now)[0]


def on_fuzzy(st, now=None):
    return apply_rating(st, Rating.Hard, now)[0]


def on_retire(st):
    out = migrate_state(st)
    out["st"] = "retired"
    return out


def review_items(words, states, now=None, *, memory_mode=None, scheduler=None):
    moment = utc(now)
    items = []
    for idx, word in enumerate(words):
        st = states.get(word["w"])
        if _is_learning(st) and st["due"] <= moment.timestamp():
            if memory_mode == "simple":
                items.append(((st["due"], idx), {"kind": "review", "w": word, "st": st, "idx": idx}))
                continue
            card = Card.from_dict(st["fsrs_card"])
            # Short learning/relearning steps precede ordinary overdue reviews.
            priority = (0, st["due"], idx) if card.state != State.Review else (
                1, (scheduler or MODEL).get_card_retrievability(card, current_datetime=moment), idx)
            items.append((priority, {"kind": "review", "w": word, "st": st, "idx": idx}))
    return [item for _, item in sorted(items, key=lambda entry: entry[0])]


def due_queue(words, states, now=None):
    return [(item["st"]["due"], item["w"], item["st"])
            for item in review_items(words, states, now)]


def next_new(words, states, cursor):
    for idx in range(max(0, int(cursor)), len(words)):
        word = words[idx]
        if _is_new(states.get(word["w"])):
            return {"kind": "new", "w": word, "st": states.get(word["w"]), "idx": idx}, idx
    return None, len(words)
