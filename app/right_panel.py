"""Sağ panel: tarih/saat, günlük check-list, not."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from . import theme, utils
from .icons import icon, pixmap
from .widgets import Card, ProgressRing, label


class RightPanel(QFrame):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.db = ctx.db
        self.setObjectName("rightpanel")
        self.setFixedWidth(300)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea(); sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget(); inner.setObjectName("content")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(16, 22, 16, 16)
        lay.setSpacing(16)
        sc.setWidget(inner)
        outer.addWidget(sc)

        # Saat kartı
        clock = Card(margins=(16, 14, 16, 14), spacing=2)
        row = QHBoxLayout()
        col = QVBoxLayout(); col.setSpacing(2)
        self.date_lbl = label("", "dateLbl")
        self.time_lbl = label("", "clock")
        col.addWidget(self.date_lbl); col.addWidget(self.time_lbl)
        row.addLayout(col)
        row.addStretch()
        self.sky = QLabel()
        row.addWidget(self.sky, 0, Qt.AlignmentFlag.AlignBottom)
        clock.lay.addLayout(row)
        lay.addWidget(clock)

        # Check-list
        self.check = Card("Günlük Check-List", spacing=8)
        prow = QHBoxLayout(); prow.setSpacing(10)
        self.ring = ProgressRing(30)
        pcol = QVBoxLayout(); pcol.setSpacing(4)
        top = QHBoxLayout()
        self.pct = label(""); self.pct.setStyleSheet("font-weight:700; font-size:13px;")
        self.cnt = label("", "muted")
        top.addWidget(self.pct); top.addStretch(); top.addWidget(self.cnt)
        self.bar = QProgressBar(); self.bar.setTextVisible(False); self.bar.setFixedHeight(6)
        pcol.addLayout(top); pcol.addWidget(self.bar)
        prow.addWidget(self.ring); prow.addLayout(pcol, 1)
        self.check.lay.addLayout(prow)
        sep = QFrame(); sep.setFixedHeight(1); sep.setStyleSheet(f"background:{theme.BORDER};")
        self.check.lay.addSpacing(4)
        self.check.lay.addWidget(sep)
        self.tasks_box = QVBoxLayout(); self.tasks_box.setSpacing(9)
        self.check.lay.addLayout(self.tasks_box)
        sep2 = QFrame(); sep2.setFixedHeight(1); sep2.setStyleSheet(f"background:{theme.BORDER};")
        self.check.lay.addWidget(sep2)
        add = QPushButton("  Yeni Görev Ekle"); add.setObjectName("link")
        add.setIcon(icon("plus", theme.PRIMARY, 14))
        add.clicked.connect(self._add_task)
        self.check.lay.addWidget(add)
        lay.addWidget(self.check)

        # Not
        note = QFrame(); note.setObjectName("noteCard")
        note.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        nl = QVBoxLayout(note); nl.setContentsMargins(14, 12, 14, 12); nl.setSpacing(6)
        nh = QHBoxLayout()
        ni = QLabel(); ni.setPixmap(pixmap("note", "#A16207", 15))
        nt = label("Not:"); nt.setStyleSheet("font-weight:700; color:#713F12;")
        nh.addWidget(ni); nh.addWidget(nt); nh.addStretch()
        nl.addLayout(nh)
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText("Kendinize kısa bir not bırakın…")
        self.note.setStyleSheet("background:transparent; border:none; padding:0; color:#713F12; font-size:12px;")
        self.note.setFixedHeight(64)
        self.note.document().setDocumentMargin(0)
        self._note_timer = QTimer(self); self._note_timer.setSingleShot(True); self._note_timer.setInterval(600)
        self._note_timer.timeout.connect(lambda: self.db.set("note", self.note.toPlainText()))
        self.note.textChanged.connect(self._note_timer.start)
        nl.addWidget(self.note)
        lay.addWidget(note)
        lay.addStretch()

        self.today = dt.date.today()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        self._tick()
        self.note.setPlainText(self.db.get("note"))

    def _tick(self):
        now = dt.datetime.now()
        self.date_lbl.setText(utils.tr_upper(f"{now.day} {utils.AYLAR[now.month - 1]} {now.year}, {utils.GUNLER[now.weekday()]}"))
        self.time_lbl.setText(now.strftime("%H:%M"))
        day = 7 <= now.hour < 19
        self.sky.setPixmap(pixmap("sun" if day else "moon", "#E0A526" if day else "#7C8DB5", 34, 1.6))
        if now.date() != self.today:
            self.today = now.date()
            self.refresh()

    def _add_task(self):
        t, ok = QInputDialog.getText(self, "Yeni görev", "Görev:")
        if ok and t.strip():
            self.db.add_task(t.strip())
            self.ctx.changed.emit()

    def _task_menu(self, cb: QCheckBox, tid: int, pos):
        m = QMenu(cb)
        m.addAction("Yeniden adlandır…", lambda: self._rename(tid, cb.text()))
        m.addAction("Görevi kaldır", lambda: (self.db.remove_task(tid), self.ctx.changed.emit()))
        m.exec(cb.mapToGlobal(pos))

    def _rename(self, tid, old):
        t, ok = QInputDialog.getText(self, "Görevi yeniden adlandır", "Görev:", text=old)
        if ok and t.strip():
            self.db.rename_task(tid, t.strip())
            self.ctx.changed.emit()

    def _toggle(self, tid, on):
        self.db.set_task_done(tid, self.today.isoformat(), on)
        self._update_progress()

    def _update_progress(self):
        tasks = self.db.tasks_for(self.today.isoformat())
        done = sum(1 for t in tasks if t["done"])
        n = len(tasks) or 1
        self.ring.set_value(done / n)
        self.pct.setText(f"%{round(100 * done / n)} Tamamlandı")
        self.cnt.setText(f"{done}/{len(tasks)} görev")
        self.bar.setRange(0, n); self.bar.setValue(done)

    def refresh(self):
        while self.tasks_box.count():
            it = self.tasks_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for t in self.db.tasks_for(self.today.isoformat()):
            cb = QCheckBox(t["title"])
            cb.setChecked(bool(t["done"]))
            cb.toggled.connect(lambda on, x=t["id"]: self._toggle(x, on))
            cb.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            cb.customContextMenuRequested.connect(lambda pos, c=cb, x=t["id"]: self._task_menu(c, x, pos))
            self.tasks_box.addWidget(cb)
        self._update_progress()
