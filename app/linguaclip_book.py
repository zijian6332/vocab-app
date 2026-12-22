"""Read the optional, locally synced LinguaClip word book without modifying its source."""
import json
from pathlib import Path

BOOK_ID = "personal-linguaclip"
NAME = "LinguaClip 生词本"


class ClipBook:
    def __init__(self, directory):
        self.file = Path(directory) / "linguaclip.json"
        self.stamp = None
        self.entries = []
        self.meta = {"id": BOOK_ID, "name": NAME, "display": NAME, "path": ["个人词书"],
                     "source_note": "来自 LinguaClip 收藏。原句和来源可在翻面后悬停查看。",
                     "words": [], "count": 0, "type": "word", "is_union": False}
        self.refresh()

    def refresh(self):
        try:
            info = self.file.stat()
            stamp = (info.st_mtime_ns, info.st_size)
            if stamp == self.stamp:
                return False
            data = json.loads(self.file.read_text(encoding="utf-8-sig"))
            if data["schema"] != 1 or not isinstance(data["words"], list):
                return False
            entries = {}
            for item in data["words"]:
                word = item["word"].strip()
                meaning = item["meaning"].strip()
                if not word or not meaning:
                    continue
                # A selected sense in a video can differ from the general exam definition.
                key = "linguaclip:" + word.casefold()
                entries[key] = {"w": key, "display_w": word, "s": meaning,
                                "ipa": item.get("ipa", ""), "raw": item.get("definition") or meaning,
                                "context": "\n".join(filter(None, (item.get("text"), item.get("video"))))}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return False
        self.entries = list(entries.values())
        self.meta.update(count=len(entries), words=list(entries))
        self.stamp = stamp
        return True
