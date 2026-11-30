# -*- coding: utf-8 -*-
"""Short learning glosses for high school, CET and general or specialist books."""
import json
from pathlib import Path


FILENAME = "book_meanings.json"


def load(data_dir):
    try:
        with (Path(data_dir) / FILENAME).open(encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("schema") != 1:
        return {}
    profiles = data.get("profiles")
    if not isinstance(profiles, dict):
        return {}
    return {
        profile: {word: value.strip() for word, value in mapping.items()
                  if word and isinstance(value, str) and value.strip()}
        for profile, mapping in profiles.items() if isinstance(mapping, dict)
    }


def profile_for(book):
    group = book.get("group") or book.get("id")
    if group in ("cet4", "cet6"):
        return "cet"
    if book.get("main") == "highschool":
        return "highschool"
    return group


def apply(entry, profile, general):
    """Apply an existing gloss to a learning view, keeping the original entry intact."""
    word = entry["w"]
    short = profile.get(word) or general.get(word)
    return dict(entry, s=short) if short else entry
