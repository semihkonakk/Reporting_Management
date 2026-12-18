"""Ayarlar ekranı."""
from __future__ import annotations

import datetime as dt
import subprocess
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLineEdit,
                               QMessageBox, QPushButton, QSpinBox, QTableWidgetItem)

from .. import services, theme, utils
from ..db import PERIODS
from ..dialogs import InputsDialog, ScriptEditDialog, ScriptRunDialog
from ..script_meta import inputs_of
from ..icons import icon
from ..paths import data_dir, resource_dir, set_data_dir
from ..widgets import Card, actions_cell, fit_widget_columns, icon_button, label, make_table
from .base import Page


class SettingsPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.header("Ayarlar", "Profil, klasörler, Python betikleri ve check-list")

        grid = QGridLayout()
        grid.setSpacing(16)

        prof = Card("Profil")
        f = QFormLayout(); f.setSpacing(10)
        self.user_name = QLineEdit(); self.user_title = QLineEdit()
        self.cats = QLineEdit(); self.cats.setPlaceholderText("Virgülle ayırın")
        f.addRow("Ad Soyad", self.user_name)
        f.addRow("Unvan", self.user_title)
        f.addRow("Kategoriler", self.cats)
        prof.lay.addLayout(f)
        save = QPushButton("Kaydet"); save.setObjectName("primary"); save.clicked.connect(self._save_profile)
        prof.lay.addWidget(save, 0, Qt.AlignmentFlag.AlignRight)
        prof.lay.addStretch()
        grid.addWidget(prof, 0, 0)

        env = Card("Klasör ve Python")
        f2 = QFormLayout(); f2.setSpacing(10)
        drow = QHBoxLayout()
        self.data_dir = QLineEdit(); self.data_dir.setReadOnly(True)
        chg = QPushButton("Değiştir…"); chg.clicked.connect(self._change_dir)
        opn = QPushButton("Aç"); opn.clicked.connect(lambda: utils.open_path(data_dir()))
        drow.addWidget(self.data_dir); drow.addWidget(chg); drow.addWidget(opn)
        prow = QHBoxLayout()
        self.py = QLineEdit(); self.py.setPlaceholderText("Otomatik")
        self.py.setToolTip("Boş bırakılırsa otomatik bulunur")
        pb = QPushButton("Gözat…"); pb.clicked.connect(self._browse_py)
        pt = QPushButton("Test et"); pt.clicked.connect(self._test_py)
        prow.addWidget(self.py); prow.addWidget(pb); prow.addWidget(pt)
        f2.addRow("Veri klasörü", drow)
        f2.addRow("Python yolu", prow)
        self.keep = QSpinBox(); self.keep.setRange(0, 1000); self.keep.setSpecialValueText("Sınırsız")
        self.keep.setSuffix(" dosya")
        self.keep.setToolTip("Her ham data kaynağı için uygulamada saklanacak en yeni dosya sayısı. Daha eskilerin "
                             "uygulamadaki kopyaları silinir; orijinal dosyalarınıza dokunulmaz. 0 = sınırsız.")
        self.keep.editingFinished.connect(self._save_keep)
        f2.addRow("Kaynak başına sakla", self.keep)
        env.lay.addLayout(f2)
        hint = label("Betikleriniz pandas/openpyxl gibi paketleri kullanıyorsa, bu paketlerin kurulu olduğu "
                     "Python'u seçin (örn. C:\\Users\\…\\AppData\\Local\\Programs\\Python\\Python312\\python.exe).",
                     "muted", wrap=True)
        env.lay.addWidget(hint)
        env.lay.addStretch()
        grid.addWidget(env, 0, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.body.addLayout(grid)

        sc = Card("Python Betikleri")
        add = QPushButton("Betik Ekle"); add.setObjectName("primary"); add.setIcon(icon("plus", "white", 15))
        add.clicked.connect(self._add_script)
        ex = QPushButton("Örnek betiği ekle"); ex.clicked.connect(self._add_example)
        sc.header.addWidget(ex)
        sc.header.addWidget(add)
        sc.lay.addWidget(label("Mevcut rapor betiklerinizi buraya ekleyin; Raporlar ekranındaki ‘Hızlı Çalıştır’ "
                               "alanından tek tıkla çalıştırıp çıktıyı rapor olarak kaydedebilirsiniz.", "sub", wrap=True))
        self.scripts = make_table(["Ad", "Dönem", "Kategori", "Dosya", "İşlemler"], stretch_col=3)
        sc.lay.addWidget(self.scripts)
        self.body.addWidget(sc)

        tc = Card("Günlük Check-List Görevleri")
        tc.lay.addWidget(label("Görevler her gün sıfırlanır. Sağ paneldeki listeden de görev ekleyebilir, "
                               "sağ tıklayarak silebilirsiniz.", "sub", wrap=True))
        self.tasks = make_table(["Görev", "İşlemler"])
        tc.lay.addWidget(self.tasks)
        self.body.addWidget(tc)
        self.body.addStretch()

    # ------------------------------------------------------------------
    def _save_profile(self):
        self.db.set("user_name", self.user_name.text().strip() or "Semih KONAK")
        self.db.set("user_title", self.user_title.text().strip())
        self.db.set("categories", ",".join(c.strip() for c in self.cats.text().split(",") if c.strip()))
        self.db.set("python_path", self.py.text().strip())
        self.ctx.changed.emit()

    def _save_keep(self):
        self.db.set("ham_data_sakla", str(self.keep.value()))
        n = sum(services.prune_source(self.db, s["id"]) for s in self.db.sources())
        if n:
            self.ctx.toast.emit(f"{n} eski ham data kopyası silindi")
            self.ctx.changed.emit()

    def _change_dir(self):
        p = QFileDialog.getExistingDirectory(self, "Veri klasörü seçin", str(data_dir()))
        if p:
            set_data_dir(p)
            QMessageBox.information(self, "Yeniden başlatın",
                                    "Yeni veri klasörü uygulama yeniden başlatıldığında kullanılacak.\n"
                                    "Mevcut verileri taşımak isterseniz eski klasörün içeriğini yenisine kopyalayın.")
            self.data_dir.setText(p + "  (yeniden başlatınca)")

    def _browse_py(self):
        p, _ = QFileDialog.getOpenFileName(self, "python.exe seçin", "", "Python (python.exe python3 python);;Tümü (*)")
        if p:
            self.py.setText(p)
            self.db.set("python_path", p)

    def _test_py(self):
        self.db.set("python_path", self.py.text().strip())
        exe = services.python_executable(self.db)
        try:
            out = subprocess.run([exe, "-c", "import sys;print(sys.version.split()[0]);"
                                  "import importlib.util as u;print('pandas:', bool(u.find_spec('pandas')));"
                                  "print('openpyxl:', bool(u.find_spec('openpyxl')))"],
                                 capture_output=True, text=True, timeout=20,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            QMessageBox.information(self, "Python testi", f"{exe}\n\nSürüm: {out.stdout.strip() or out.stderr.strip()}")
        except Exception as e:  # noqa
            QMessageBox.critical(self, "Python bulunamadı", f"{exe}\n\n{e}")

    def _add_script(self):
        if ScriptEditDialog(self.db, None, self).exec() == QDialog.DialogCode.Accepted:
            self.ctx.changed.emit()

    def _add_example(self):
        src = resource_dir() / "ornek_betikler" / "ornek_ozet_raporu.py"
        if not src.exists():
            QMessageBox.warning(self, "Bulunamadı", str(src))
            return
        dst = data_dir() / "betikler" / src.name
        dst.write_bytes(src.read_bytes())
        if not any(Path(s["path"]) == dst for s in self.db.scripts()):
            self.db.add_script(name="Örnek Özet Raporu", path=str(dst),
                               description="Girdi Excel'indeki metin sütununa göre sayısal sütunları özetler.",
                               period="gunluk", category="Genel", needs_input=1)
        self.ctx.changed.emit()

    def _edit_script(self, sid):
        if ScriptEditDialog(self.db, sid, self).exec() == QDialog.DialogCode.Accepted:
            self.ctx.changed.emit()

    def _delete_script(self, sid):
        s = self.db.script(sid)
        if QMessageBox.question(self, "Betiği kaldır", f"“{s['name']}” listeden kaldırılsın mı?\n(Dosya silinmez.)") \
                == QMessageBox.StandardButton.Yes:
            self.db.delete_script(sid)
            self.ctx.changed.emit()

    def _test_script(self, sid):
        s = self.db.script(sid)
        inp = None
        ins = inputs_of(s["path"])
        if ins:
            pick = InputsDialog(self.db, ins, self)
            if pick.exec() != QDialog.DialogCode.Accepted:
                return
            ScriptRunDialog(self.db, sid, None, None, self, named_inputs=pick.result_paths).exec()
            return
        if s["needs_input"]:
            inp, _ = QFileDialog.getOpenFileName(self, "Test için girdi dosyası (isteğe bağlı)", "",
                                                 "Veri (*.xlsx *.xlsm *.xlsb *.xls *.csv)")
            inp = inp or None
        ScriptRunDialog(self.db, sid, inp, None, self).exec()

    def _remove_task(self, tid):
        self.db.remove_task(tid)
        self.ctx.changed.emit()

    def refresh(self):
        self.user_name.setText(self.db.get("user_name"))
        self.user_title.setText(self.db.get("user_title"))
        self.cats.setText(", ".join(self.db.categories()))
        self.py.setText(self.db.get("python_path"))
        self.keep.setValue(services.keep_per_source(self.db))
        if "(yeniden" not in self.data_dir.text():
            self.data_dir.setText(str(data_dir()))
        for le in (self.user_name, self.user_title, self.cats, self.py, self.data_dir):
            le.setCursorPosition(0)  # uzun metinlerin başı görünsün

        rows = self.db.scripts()
        self.scripts.setRowCount(0)
        for s in rows:
            i = self.scripts.rowCount()
            self.scripts.insertRow(i)
            for c, v in enumerate([s["name"], PERIODS.get(s["period"], s["period"]), s["category"] or "-", s["path"]]):
                it = QTableWidgetItem(v)
                if c == 3:
                    it.setToolTip(v)
                self.scripts.setItem(i, c, it)
            sid = s["id"]
            b1 = icon_button("play", "Test çalıştır", theme.PRIMARY); b1.clicked.connect(lambda _=False, x=sid: self._test_script(x))
            b2 = icon_button("pencil", "Düzenle"); b2.clicked.connect(lambda _=False, x=sid: self._edit_script(x))
            b3 = icon_button("code", "Betiği aç"); b3.clicked.connect(lambda _=False, p=s["path"]: utils.open_path(p))
            b4 = icon_button("trash", "Kaldır", theme.RED); b4.clicked.connect(lambda _=False, x=sid: self._delete_script(x))
            self.scripts.setCellWidget(i, 4, actions_cell([b1, b2, b3, b4]))
        fit_widget_columns(self.scripts)
        self.scripts.setFixedHeight(56 + 44 * max(len(rows), 1))

        tasks = self.db.tasks_for(dt.date.today().isoformat())
        self.tasks.setRowCount(0)
        for t in tasks:
            i = self.tasks.rowCount()
            self.tasks.insertRow(i)
            self.tasks.setItem(i, 0, QTableWidgetItem(t["title"]))
            b = icon_button("trash", "Kaldır", theme.RED)
            b.clicked.connect(lambda _=False, x=t["id"]: self._remove_task(x))
            self.tasks.setCellWidget(i, 1, actions_cell([b]))
        fit_widget_columns(self.tasks)
        self.tasks.setFixedHeight(56 + 44 * max(len(tasks), 1))
