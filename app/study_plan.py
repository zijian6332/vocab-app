"""Desktop study order and card labels."""
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QPushButton

from study_queue import STUDY_ORDERS

FIXED = dict(daily_limit=0, retention=90, fsrs_parameters=None)
DEFAULTS = dict(study_order="mixed", **FIXED)
ORDER_LABELS = (("mixed", "新旧交替"), ("review_first", "复习优先"), ("new_first", "新词优先"))


def normalize(progress):
    # Older builds offered editable limits and weights. Do not reuse hidden overrides.
    progress.update(FIXED)
    if progress.get("study_order") not in STUDY_ORDERS:
        progress["study_order"] = DEFAULTS["study_order"]


def item_label(item):
    if item["kind"] == "new":
        return "新词"
    if item["kind"] == "retry" or (item.get("st") or {}).get("streak", 0):
        return "重考"
    return "复习"


class PlanControls:
    def __init__(self, card, layout):
        self.card = card
        self.orders = {}
        layout.addWidget(card.reg(QLabel("出题顺序"), "note", 12))
        row = QHBoxLayout()
        for key, text in ORDER_LABELS:
            button = QPushButton(text)
            button.setObjectName("chip")
            button.setMinimumHeight(30)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _, k=key: card._commit_preferences({"study_order": k}))
            row.addWidget(button)
            self.orders[key] = button
        self.orders["mixed"].setToolTip("有新词和到期词时轮流出题。只有一类时继续出该类。")
        self.orders["new_first"].setToolTip("本书有新词时会先出新词。想穿插复习，可选新旧交替。")
        self.orders["review_first"].setToolTip("先完成到期复习和旧记录中的重考，再学新词。")
        row.addStretch()
        layout.addLayout(row)
        layout.addSpacing(6)

    def refresh(self):
        p = self.card.progress
        for key, button in self.orders.items():
            button.setProperty("on", "1" if key == p["study_order"] else "0")
            button.style().unpolish(button)
            button.style().polish(button)
