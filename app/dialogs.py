"""İletişim pencereleri: yeni rapor, betik çalıştırma, düzenleme."""
from __future__ import annotations

import datetime as dt
import os
import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import QDate, QProcess, QProcessEnvironment, Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QRadioButton, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import services, theme, utils
from .db import PERIODS, STATUSES, Database
from .paths import data_dir, resource_dir
from .script_meta import find_latest, inputs_of
from .widgets import PathEdit


def ask_export_path(parent, default_name: str, allow_excel=True) -> str | None:
    folder = data_dir() / "disa_aktarim"
    filters = "Excel (*.xlsx);;PDF (*.pdf)" if allow_excel else "PDF (*.pdf)"
    path, flt = QFileDialog.getSaveFileName(parent, "Dışa Aktar", str(folder / utils.slug(default_name)), filters)
    if not path:
        return None
    if not path.lower().endswith((".xlsx", ".pdf")):
        path += ".pdf" if "pdf" in flt.lower() else ".xlsx"
    return path


def _combo(items: dict | list, current=None) -> QComboBox:
    c = QComboBox()
    if isinstance(items, dict):
        for k, v in items.items():
            c.addItem(v, k)
    else:
        for v in items:
            c.addItem(str(v), v)
    if current is not None:
        i = c.findData(current)
        if i >= 0:
            c.setCurrentIndex(i)
    return c


def _dialog_buttons(dlg: QDialog, ok_text: str) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addStretch()
    cancel = QPushButton("Vazgeç")
    cancel.clicked.connect(dlg.reject)
    ok = QPushButton(ok_text)
    ok.setObjectName("primary")
    ok.setDefault(True)
    row.addWidget(cancel)
    row.addWidget(ok)
    dlg.ok_button = ok
    return row


class NewReportDialog(QDialog):
    def __init__(self, db: Database, parent=None, period="gunluk", dataset_id=None, script_id=None):
        super().__init__(parent)
        self.db = db
        self.created_id: int | None = None
        self.setWindowTitle("Yeni Rapor Oluştur")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)
        t = QLabel("Yeni Rapor Oluştur")
        t.setObjectName("h2")
        lay.addWidget(t)

        form = QFormLayout()
        form.setSpacing(10)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Örn. Günlük satış özeti")
        self.period = _combo(PERIODS, period)
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems(db.categories())
        self.status = _combo(STATUSES, "taslak")
        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd.MM.yyyy")
        form.addRow("Rapor adı", self.name)
        form.addRow("Dönem", self.period)
        form.addRow("Kategori / Departman", self.category)
        form.addRow("Durum", self.status)
        form.addRow("Rapor tarihi", self.date)
        lay.addLayout(form)

        src_lbl = QLabel("Kaynak")
        src_lbl.setStyleSheet("font-weight:600;")
        lay.addWidget(src_lbl)
        radios = QHBoxLayout()
        self.group = QButtonGroup(self)
        for i, txt in enumerate(["Python betiği çalıştır", "Ham data setinden", "Hazır dosya ekle"]):
            rb = QRadioButton(txt)
            self.group.addButton(rb, i)
            radios.addWidget(rb)
        radios.addStretch()
        lay.addLayout(radios)

        self.stack = QStackedWidget()
        # 0: betik
        w0 = QWidget(); f0 = QFormLayout(w0); f0.setContentsMargins(0, 0, 0, 0)
        self.script = QComboBox()
        for s in db.scripts():
            self.script.addItem(s["name"], s["id"])
        self.script_input = QComboBox()
        self.script_input.addItem("(Girdi yok)", None)
        self.script_input.addItem("Dosya seç…", "file")
        for d in db.datasets():
            self.script_input.addItem(f"Ham data: {d['name']}", d["id"])
        self.script_input_file: str | None = None
        self.script_input.activated.connect(self._pick_script_input)
        f0.addRow("Betik", self.script)
        f0.addRow("Girdi", self.script_input)
        self.f0 = f0
        self.inputs_hint = QLabel("")
        self.inputs_hint.setObjectName("muted"); self.inputs_hint.setWordWrap(True)
        f0.addRow("", self.inputs_hint)
        hint = QLabel("Betik listesi Ayarlar › Python Betikleri bölümünden yönetilir.")
        hint.setObjectName("muted")
        f0.addRow("", hint)
        # 1: ham data
        w1 = QWidget(); f1 = QFormLayout(w1); f1.setContentsMargins(0, 0, 0, 0)
        self.dataset = QComboBox()
        for d in db.datasets():
            self.dataset.addItem(f"{d['name']}  ({d['rows']} satır)", d["id"])
        f1.addRow("Ham data seti", self.dataset)
        h1 = QLabel("Özet sayfası ve biçimlendirilmiş veri sayfası içeren bir Excel raporu üretilir.")
        h1.setObjectName("muted"); h1.setWordWrap(True)
        f1.addRow("", h1)
        # 2: dosya
        w2 = QWidget(); f2 = QHBoxLayout(w2); f2.setContentsMargins(0, 0, 0, 0)
        self.file_edit = QLineEdit(); self.file_edit.setPlaceholderText("Excel, PDF veya Word dosyası")
        b = QPushButton("Gözat…"); b.clicked.connect(self._pick_file)
        f2.addWidget(self.file_edit); f2.addWidget(b)
        for w in (w0, w1, w2):
            self.stack.addWidget(w)
        lay.addWidget(self.stack)
        self.group.idToggled.connect(lambda i, on: on and self.stack.setCurrentIndex(i))

        if dataset_id is not None:
            self.group.button(1).setChecked(True)
            i = self.dataset.findData(dataset_id)
            if i >= 0:
                self.dataset.setCurrentIndex(i)
        elif script_id is not None or self.script.count():
            self.group.button(0).setChecked(True)
            if script_id is not None:
                i = self.script.findData(script_id)
                if i >= 0:
                    self.script.setCurrentIndex(i)
        elif self.dataset.count():
            self.group.button(1).setChecked(True)
        else:
            self.group.button(2).setChecked(True)
        self.script.currentIndexChanged.connect(self._script_changed)
        self._script_changed()

        lay.addStretch()
        lay.addLayout(_dialog_buttons(self, "Oluştur"))
        self.ok_button.clicked.connect(self._create)

    def _script_changed(self):
        sid = self.script.currentData()
        if sid is None:
            return
        s = self.db.script(sid)
        ins = inputs_of(s["path"])
        self.f0.setRowVisible(self.script_input, not ins)
        self.inputs_hint.setVisible(bool(ins))
        self.inputs_hint.setText(f"Bu betik {len(ins)} girdi dosyası kullanır; bir sonraki adımda dosyalar "
                                 f"otomatik bulunup onayınıza sunulur." if ins else "")
        if not self.name.text().strip():
            self.name.setText(s["name"])
        i = self.period.findData(s["period"])
        if i >= 0:
            self.period.setCurrentIndex(i)
        if s["category"]:
            self.category.setCurrentText(s["category"])

    def _pick_script_input(self):
        if self.script_input.currentData() == "file":
            p, _ = QFileDialog.getOpenFileName(self, "Girdi dosyası", "", "Veri (*.xlsx *.xlsm *.xlsb *.xls *.csv);;Tümü (*)")
            if p:
                self.script_input_file = p
                self.script_input.setItemText(1, f"Dosya: {Path(p).name}")
            else:
                self.script_input.setCurrentIndex(0)

    def _pick_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Rapor dosyası", "", "Raporlar (*.xlsx *.xlsm *.xlsb *.xls *.csv *.pdf *.docx);;Tümü (*)")
        if p:
            self.file_edit.setText(p)
            if not self.name.text().strip():
                self.name.setText(Path(p).stem)

    def _create(self):
        name = self.name.text().strip()
        if not name:
            QMessageBox.warning(self, "Eksik bilgi", "Lütfen bir rapor adı girin.")
            return
        kw = dict(name=name, period=self.period.currentData(), category=self.category.currentText().strip() or "Genel",
                  status=self.status.currentData(), author=self.db.get("user_name"),
                  report_date=self.date.date().toPython())
        src = self.group.checkedId()
        try:
            if src == 1:
                if self.dataset.currentData() is None:
                    raise ValueError("Önce Ham Data sayfasından bir veri seti yükleyin.")
                self.created_id = services.report_from_dataset(self.db, self.dataset.currentData(), **kw)
            elif src == 2:
                if not Path(self.file_edit.text()).is_file():
                    raise ValueError("Geçerli bir dosya seçin.")
                self.created_id = services.report_from_file(self.db, self.file_edit.text(), **kw)
            else:
                sid = self.script.currentData()
                if sid is None:
                    raise ValueError("Kayıtlı betik yok. Ayarlar › Python Betikleri bölümünden ekleyin.")
                inp = self.script_input.currentData()
                if inp == "file":
                    inp_path = self.script_input_file
                elif inp is None:
                    inp_path = None
                else:
                    inp_path = self.db.dataset(inp)["file_path"]
                named = None
                ins = inputs_of(self.db.script(sid)["path"])
                if ins:
                    pick = InputsDialog(self.db, ins, self)
                    if pick.exec() != QDialog.DialogCode.Accepted:
                        return
                    named, inp_path, inp = pick.result_paths, None, None
                run = ScriptRunDialog(self.db, sid, inp_path, kw, self,
                                      dataset_id=inp if isinstance(inp, int) else None, named_inputs=named)
                if run.exec() != QDialog.DialogCode.Accepted:
                    return
                self.created_id = run.created_id
        except Exception as e:  # noqa
            QMessageBox.critical(self, "Rapor oluşturulamadı", str(e))
            return
        self.accept()


class ScriptRunDialog(QDialog):
    """Betiği QProcess ile çalıştırır, çıktıyı canlı gösterir, başarılıysa raporu kaydeder."""

    def __init__(self, db: Database, script_id: int, input_path: str | None, report_kw: dict | None,
                 parent=None, dataset_id=None, named_inputs: dict | None = None):
        super().__init__(parent)
        self.db = db
        self.script = db.script(script_id)
        self.kw = report_kw
        self.dataset_id = dataset_id
        self.created_id = None
        self._cancelled = False
        self.setWindowTitle(f"Betik çalışıyor: {self.script['name']}")
        self.resize(680, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        self.status = QLabel("Başlatılıyor…")
        self.status.setObjectName("h2")
        lay.addWidget(self.status)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setStyleSheet("font-family: Consolas, 'Cascadia Mono', monospace; font-size: 12px;")
        lay.addWidget(self.log, 1)
        row = QHBoxLayout()
        row.addStretch()
        self.stop_btn = QPushButton("Durdur")
        self.stop_btn.setObjectName("danger")
        self.close_btn = QPushButton("Kapat")
        self.close_btn.setEnabled(False)
        row.addWidget(self.stop_btn)
        row.addWidget(self.close_btn)
        lay.addLayout(row)

        period = (report_kw or {}).get("period", self.script["period"])
        rdate = (report_kw or {}).get("report_date", dt.date.today())
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="rapor_"))
        self.output = str(self.tmp_dir / f"{utils.slug(self.script['name'])}.xlsx")
        prog, args = services.script_command(db, self.script["path"], input_path, self.output, period, rdate,
                                             named_inputs)

        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("RAPOR_CIKTI", self.output)
        env.insert("RAPOR_GIRDI", input_path or "")
        env.insert("RAPOR_DONEM", period)
        env.insert("RAPOR_TARIH", rdate.isoformat())
        env.insert("RAPOR_SABIT_JSON", str(services.write_refdata_manifest(db)))
        for k, v in (named_inputs or {}).items():
            env.insert(f"RAPOR_GIRDI_{k.upper()}", v)
        for r in db.refdatas():
            env.insert(f"RAPOR_SABIT_{r['key'].upper()}", r["path"])
        lib = str(resource_dir() / "betik_kutuphanesi")
        old = env.value("PYTHONPATH", "")
        env.insert("PYTHONPATH", lib + (os.pathsep + old if old else ""))
        self.proc.setProcessEnvironment(env)
        self.proc.setWorkingDirectory(str(Path(self.script["path"]).parent))
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._finished)
        self.proc.errorOccurred.connect(self._error)
        self.stop_btn.clicked.connect(self._stop)
        self.close_btn.clicked.connect(self._close)
        self.log.appendPlainText(f"> {prog} {' '.join(args)}\n")
        self.status.setText("Betik çalışıyor…")
        self.proc.start(prog, args)

    def _read(self):
        self.log.appendPlainText(bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace").rstrip())

    def _error(self, err):
        if err == QProcess.ProcessError.FailedToStart:
            self.status.setText("Betik başlatılamadı")
            self.status.setStyleSheet(f"color:{theme.RED};")
            self.log.appendPlainText("\nPython yorumlayıcısı bulunamadı. Ayarlar › Python yolu alanını kontrol edin.")
            self.stop_btn.setEnabled(False)
            self.close_btn.setEnabled(True)

    def _running(self) -> bool:
        return self.proc.state() != QProcess.ProcessState.NotRunning

    def _stop(self):
        """Betiği durdurur; durdurulan betiğin çıktısı rapor olarak kaydedilmez."""
        if self._running():
            self._cancelled = True
            self.proc.kill()
            self.proc.waitForFinished(3000)

    def reject(self):
        # Esc ya da pencere kapatma: betik arka planda sürüp raporu sessizce kaydetmesin.
        if self._running():
            if QMessageBox.question(self, "Betik çalışıyor",
                                    "Betik hâlâ çalışıyor. Durdurup pencereyi kapatmak istiyor musunuz?\n"
                                    "Durdurulursa rapor kaydedilmez.") != QMessageBox.StandardButton.Yes:
                return
            self._stop()
        super().reject()

    def _cleanup_tmp(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _finished(self, code, status):
        self.stop_btn.setEnabled(False)
        self.close_btn.setEnabled(True)
        if self._cancelled or status == QProcess.ExitStatus.CrashExit:
            self.status.setText("Betik durduruldu, rapor kaydedilmedi")
            self.status.setStyleSheet(f"color:{theme.RED};")
            self._cleanup_tmp()
            return
        produced = [p for p in self.tmp_dir.iterdir() if p.is_file()] if self.tmp_dir.exists() else []
        out = Path(self.output) if Path(self.output).exists() else (produced[0] if produced else None)
        if code == 0 and out is not None:
            if self.kw:
                try:
                    self.created_id = services.report_from_file(
                        self.db, str(out), script_id=self.script["id"], dataset_id=self.dataset_id,
                        move=True, **self.kw)
                    self.status.setText("Rapor oluşturuldu ✓")
                    self.status.setStyleSheet(f"color:{theme.GREEN};")
                    self.close_btn.setText("Kapat")
                    self.stop_btn.setText("Raporu aç")
                    self.stop_btn.setObjectName("primary")
                    self.stop_btn.setStyleSheet(f"background:{theme.PRIMARY}; color:white; border-color:{theme.PRIMARY};")
                    self.stop_btn.clicked.disconnect()
                    self.stop_btn.clicked.connect(self._open_report)
                    self.stop_btn.setEnabled(True)
                    self._cleanup_tmp()
                    return
                except Exception as e:  # noqa
                    self.log.appendPlainText(f"\nKayıt hatası: {e}")
            else:
                self.status.setText("Betik başarıyla çalıştı ✓")
                self.status.setStyleSheet(f"color:{theme.GREEN};")
                self.log.appendPlainText(f"\nÇıktı: {out}")
                return
        msg = f"Betik hata ile bitti (çıkış kodu {code})" if code else "Betik çıktı dosyası üretmedi"
        self.status.setText(msg)
        self.status.setStyleSheet(f"color:{theme.RED};")
        if code == 0:
            self.log.appendPlainText("\nBetik, --cikti argümanıyla verilen yola (veya RAPOR_CIKTI ortam "
                                     "değişkenine) bir dosya yazmalı.")

    def _open_report(self):
        r = self.db.report(self.created_id)
        if r and r["file_path"]:
            utils.open_path(r["file_path"])
        self.accept()

    def _close(self):
        if self.created_id or (self.kw is None and self.proc.exitCode() == 0):
            self.accept()
        else:
            self.reject()

    def closeEvent(self, e):
        if self._running():
            e.ignore()
            self.reject()
            return
        super().closeEvent(e)


class EditReportDialog(QDialog):
    def __init__(self, db: Database, rid: int, parent=None):
        super().__init__(parent)
        self.db, self.rid = db, rid
        r = db.report(rid)
        self.setWindowTitle("Raporu Düzenle")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        t = QLabel("Raporu Düzenle"); t.setObjectName("h2"); lay.addWidget(t)
        form = QFormLayout(); form.setSpacing(10)
        self.name = QLineEdit(r["name"])
        self.period = _combo(PERIODS, r["period"])
        self.category = QComboBox(); self.category.setEditable(True)
        self.category.addItems(db.categories()); self.category.setCurrentText(r["category"] or "")
        self.status = _combo(STATUSES, r["status"])
        self.date = QDateEdit(QDate.fromString(r["report_date"] or "", "yyyy-MM-dd") if r["report_date"] else QDate.currentDate())
        self.date.setCalendarPopup(True); self.date.setDisplayFormat("dd.MM.yyyy")
        self.author = QLineEdit(r["author"] or "")
        self.notes = QPlainTextEdit(r["notes"] or ""); self.notes.setFixedHeight(80)
        for k, w in [("Rapor adı", self.name), ("Dönem", self.period), ("Kategori", self.category),
                     ("Durum", self.status), ("Rapor tarihi", self.date), ("Hazırlayan", self.author),
                     ("Notlar", self.notes)]:
            form.addRow(k, w)
        lay.addLayout(form)
        lay.addLayout(_dialog_buttons(self, "Kaydet"))
        self.ok_button.clicked.connect(self._save)

    def _save(self):
        if not self.name.text().strip():
            return
        self.db.update_report(self.rid, name=self.name.text().strip(), period=self.period.currentData(),
                              category=self.category.currentText().strip(), status=self.status.currentData(),
                              report_date=self.date.date().toString("yyyy-MM-dd"), author=self.author.text(),
                              notes=self.notes.toPlainText())
        self.accept()


class ScriptEditDialog(QDialog):
    def __init__(self, db: Database, sid: int | None = None, parent=None):
        super().__init__(parent)
        self.db, self.sid = db, sid
        s = db.script(sid) if sid else None
        self.setWindowTitle("Betik" + (" Düzenle" if s else " Ekle"))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        t = QLabel(self.windowTitle()); t.setObjectName("h2"); lay.addWidget(t)
        form = QFormLayout(); form.setSpacing(10)
        self.name = QLineEdit(s["name"] if s else "")
        prow = QHBoxLayout()
        self.path = PathEdit(s["path"] if s else "")
        b = QPushButton("Gözat…"); b.setMinimumWidth(92); b.clicked.connect(self._browse)
        prow.addWidget(self.path); prow.addWidget(b)
        self.desc = QLineEdit(s["description"] if s else "")
        self.period = _combo(PERIODS, s["period"] if s else "gunluk")
        self.category = QComboBox(); self.category.setEditable(True); self.category.addItems(db.categories())
        if s:
            self.category.setCurrentText(s["category"] or "")
        self.needs_input = QCheckBox("Girdi olarak Excel/CSV dosyası alır")
        self.needs_input.setChecked(bool(s["needs_input"]) if s else True)
        form.addRow("Ad", self.name)
        form.addRow("Betik dosyası (.py)", prow)
        form.addRow("Açıklama", self.desc)
        form.addRow("Varsayılan dönem", self.period)
        form.addRow("Kategori", self.category)
        form.addRow("", self.needs_input)
        lay.addLayout(form)
        info = QLabel("Uygulama betiği şu argümanlarla çalıştırır: <b>--cikti</b> &lt;xlsx yolu&gt; "
                      "<b>--girdi</b> &lt;veri dosyası&gt; <b>--donem</b> gunluk|haftalik|aylik <b>--tarih</b> YYYY-AA-GG. "
                      "Aynı değerler RAPOR_CIKTI, RAPOR_GIRDI, RAPOR_DONEM, RAPOR_TARIH ortam değişkenlerinde de bulunur.")
        info.setObjectName("muted"); info.setWordWrap(True); info.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(info)
        lay.addLayout(_dialog_buttons(self, "Kaydet"))
        self.ok_button.clicked.connect(self._save)

    def _browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "Python betiği", "", "Python (*.py *.pyw)")
        if p:
            self.path.set_path(p)
            if not self.name.text().strip():
                self.name.setText(Path(p).stem.replace("_", " ").title())

    def _save(self):
        if not self.name.text().strip() or not Path(self.path.path()).is_file():
            QMessageBox.warning(self, "Eksik bilgi", "Ad ve geçerli bir .py dosyası gerekli.")
            return
        kw = dict(name=self.name.text().strip(), path=self.path.path(), description=self.desc.text(),
                  period=self.period.currentData(), category=self.category.currentText().strip(),
                  needs_input=int(self.needs_input.isChecked()))
        if self.sid:
            self.db.update_script(self.sid, **kw)
        else:
            self.db.add_script(**kw)
        self.accept()


class RefDataDialog(QDialog):
    """Sabit veri (bağlı Excel dosyası) ekleme / düzenleme."""

    def __init__(self, db: Database, rid: int | None = None, parent=None):
        super().__init__(parent)
        self.db, self.rid = db, rid
        r = db.refdata(rid) if rid else None
        self.setWindowTitle("Sabit Veriyi Düzenle" if r else "Sabit Veri Ekle")
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        t = QLabel(self.windowTitle()); t.setObjectName("h2"); lay.addWidget(t)
        info = QLabel("Dosyanın kopyası alınmaz; bilgisayarınızdaki asıl dosyaya bağlanılır. "
                      "Excel'de güncellediğinizde uygulama ve betikler yeni hâlini kullanır.")
        info.setObjectName("muted"); info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout(); form.setSpacing(10)
        prow = QHBoxLayout()
        self.path = PathEdit(r["path"] if r else "")
        b = QPushButton("Gözat…"); b.setMinimumWidth(92); b.clicked.connect(self._browse)
        prow.addWidget(self.path); prow.addWidget(b)
        self.name = QLineEdit(r["name"] if r else "")
        self.name.setPlaceholderText("Örn. Mağaza Bilgileri")
        self.key = QLineEdit(r["key"] if r else "")
        self.key.setPlaceholderText("Örn. magazalar")
        self._key_edited = bool(r)
        self.key.textEdited.connect(lambda _: setattr(self, "_key_edited", True))
        self.name.textChanged.connect(self._auto_key)
        self.sheet_info = QLabel("Dosya seçildiğinde sayfalar burada görünür.")
        self.sheet_info.setObjectName("muted"); self.sheet_info.setWordWrap(True)
        self.header = QSpinBox(); self.header.setRange(1, 50); self.header.setValue(r["header_row"] if r else 1)
        self.header.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.desc = QLineEdit(r["description"] if r else "")
        form.addRow("Excel dosyası", prow)
        form.addRow("Ad", self.name)
        form.addRow("Anahtar (betikler için)", self.key)
        form.addRow("Sayfalar", self.sheet_info)
        form.addRow("Başlık satırı", self.header)
        form.addRow("Açıklama", self.desc)
        lay.addLayout(form)
        hint = QLabel("Dosyanın tüm sayfaları birlikte bağlanır. Betikte bir sayfa için "
                      "<code>sabit_veri(\"anahtar\", sayfa=\"Sayfa Adı\")</code>, tüm sayfalar için "
                      "<code>sabit_veri_tumu(\"anahtar\")</code>")
        hint.setObjectName("muted"); hint.setWordWrap(True); hint.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(hint)
        lay.addLayout(_dialog_buttons(self, "Kaydet"))
        self.ok_button.clicked.connect(self._save)
        if r:
            self._load_sheets(r["path"], r["sheet"])

    def _auto_key(self, text):
        if not self._key_edited:
            self.key.setText(services.refdata_key(text))

    def _load_sheets(self, path, current=None):
        names = utils.sheet_names(path)
        if not names:
            self.sheet_info.setText("Sayfalar okunamadı.")
        else:
            self.sheet_info.setText(f"Tüm dosya alınır ({len(names)} sayfa): " + ", ".join(names))

    def _browse(self):
        start = self.path.path() or str(Path.home() / "Desktop")
        p, _ = QFileDialog.getOpenFileName(self, "Excel dosyası seçin", start, "Excel (*.xlsx *.xlsm *.xlsb *.xls)")
        if p:
            self.path.set_path(p)
            if not self.name.text().strip():
                self.name.setText(Path(p).stem.replace("_", " "))
            self._load_sheets(p)

    def _save(self):
        path, name = self.path.path(), self.name.text().strip()
        key = services.refdata_key(self.key.text() or name)
        if not Path(path).is_file() or not name:
            QMessageBox.warning(self, "Eksik bilgi", "Bir Excel dosyası seçin ve ad girin.")
            return
        try:
            if self.rid:
                other = self.db.refdata_by_key(key)
                if other and other["id"] != self.rid:
                    raise ValueError(f"“{key}” anahtarı zaten kullanılıyor.")
                self.db.update_refdata(self.rid, path=path, name=name, key=key, sheet=None,
                                       header_row=self.header.value(), description=self.desc.text())
                services.refresh_refdata(self.db, self.rid)
            else:
                self.rid = services.add_refdata(self.db, path, name, key, None,
                                                self.header.value(), self.desc.text())
        except Exception as e:  # noqa
            QMessageBox.critical(self, "Kaydedilemedi", str(e))
            return
        self.accept()


class InputsDialog(QDialog):
    """Betiğin RAPOR_GIRDILERI listesindeki dosyaları klasörde bulur ve onaya sunar."""

    def __init__(self, db: Database, inputs: list[dict], parent=None):
        super().__init__(parent)
        self.db, self.inputs = db, inputs
        self.result_paths: dict[str, str] = {}
        self.setWindowTitle("Girdi Dosyaları")
        self.setMinimumWidth(760)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        t = QLabel("Girdi Dosyaları"); t.setObjectName("h2"); lay.addWidget(t)
        sub = QLabel("Dosyalar arama klasöründe adlarına göre bulundu; her biri için en yeni dosya seçildi. "
                     "Kontrol edip gerekirse değiştirin.")
        sub.setObjectName("muted"); sub.setWordWrap(True)
        lay.addWidget(sub)
        frow = QHBoxLayout()
        self.folder = QLineEdit(db.get("girdi_klasoru") or str(Path.home() / "Desktop"))
        self.folder.setReadOnly(True)
        fb = QPushButton("Klasör…"); fb.clicked.connect(self._pick_folder)
        frow.addWidget(QLabel("Arama klasörü")); frow.addWidget(self.folder, 1); frow.addWidget(fb)
        lay.addLayout(frow)
        form = QFormLayout(); form.setSpacing(8)
        self.edits: dict[str, QLineEdit] = {}
        self.infos: dict[str, QLabel] = {}
        self.paths: dict[str, str] = {}
        for i in inputs:
            row = QHBoxLayout()
            e = QLineEdit(); e.setReadOnly(True)
            b = QPushButton("Seç…"); b.setMinimumWidth(72); b.clicked.connect(lambda _=False, x=i: self._pick_file(x))
            row.addWidget(e, 1); row.addWidget(b)
            box = QVBoxLayout(); box.setSpacing(2); box.addLayout(row)
            info = QLabel(""); info.setObjectName("muted"); box.addWidget(info)
            form.addRow(i.get("etiket") or i["ad"], box)
            self.edits[i["ad"]], self.infos[i["ad"]] = e, info
        lay.addLayout(form)
        lay.addLayout(_dialog_buttons(self, "Çalıştır"))
        self.ok_button.clicked.connect(self._ok)
        self._scan()

    def _set(self, ad: str, path: Path | None, auto: bool):
        e, info = self.edits[ad], self.infos[ad]
        if path is None:
            self.paths.pop(ad, None)
            e.setText("")
            info.setText("Bulunamadı. ‘Seç…’ ile dosyayı gösterin.")
            info.setStyleSheet(f"color:{theme.RED};")
            return
        self.paths[ad] = str(path)
        e.setText(path.name)
        e.setToolTip(str(path))
        e.setCursorPosition(0)
        t = dt.datetime.fromtimestamp(path.stat().st_mtime)
        age = (dt.datetime.now() - t).days
        info.setText(f"{'Otomatik bulundu' if auto else 'Elle seçildi'} · {t:%d.%m.%Y %H:%M}"
                     + (f"  ·  {age} gün önce, eski olabilir" if age >= 2 else ""))
        info.setStyleSheet(f"color:{theme.AMBER if age >= 2 else theme.TEXT_MUTED};")

    def _scan(self):
        for i in self.inputs:
            self._set(i["ad"], find_latest(self.folder.text(), i.get("desen", "")), True)

    def _pick_folder(self):
        p = QFileDialog.getExistingDirectory(self, "Arama klasörü", self.folder.text())
        if p:
            self.folder.setText(p)
            self.db.set("girdi_klasoru", p)
            self._scan()

    def _pick_file(self, i):
        start = self.paths.get(i["ad"]) or self.folder.text()
        p, _ = QFileDialog.getOpenFileName(self, i.get("etiket") or i["ad"], start,
                                           "Veri (*.xlsx *.xlsm *.xlsb *.xls *.csv);;Tümü (*)")
        if p:
            self._set(i["ad"], Path(p), False)

    def _ok(self):
        missing = [i.get("etiket") or i["ad"] for i in self.inputs if not Path(self.paths.get(i["ad"], "")).is_file()]
        if missing:
            QMessageBox.warning(self, "Eksik dosya", "Şu girdiler seçilmedi:\n• " + "\n• ".join(missing))
            return
        self.result_paths = dict(self.paths)
        self.accept()


class SourceDialog(QDialog):
    """Ham data kaynağı ekleme / düzenleme."""

    def __init__(self, db: Database, sid: int | None = None, parent=None, example_file: str | None = None):
        super().__init__(parent)
        self.db, self.sid = db, sid
        s = db.source(sid)
        self.setWindowTitle("Kaynağı Düzenle" if s else "Yeni Ham Data Kaynağı")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        t = QLabel(self.windowTitle()); t.setObjectName("h2"); lay.addWidget(t)
        info = QLabel("Kaynak, aynı türden gelen günlük/haftalık dosyaların grubudur (örn. “Teknosa satış”). "
                      "Bir dosyayı bir kez bu kaynağa yüklediğinizde, benzer adlı dosyalar sonraki seferlerde "
                      "otomatik olarak bu kaynağa önerilir.")
        info.setObjectName("muted"); info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout(); form.setSpacing(10)
        self.name = QLineEdit(s["name"] if s else "")
        self.name.setPlaceholderText("Örn. Teknosa satış ve stok")
        self.pattern = QLineEdit(s["pattern"] if s else "")
        self.pattern.setPlaceholderText("İsteğe bağlı, örn. Teknosa*.xlsb")
        if not s and example_file:
            from .services import name_key
            self.name.setText(name_key(example_file).title())
        self.header = QSpinBox(); self.header.setRange(1, 50)
        self.header.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.header.setValue(s["header_row"] if s else 1)
        self.desc = QLineEdit(s["description"] if s else "")
        form.addRow("Kaynak adı", self.name)
        form.addRow("Dosya adı kalıbı", self.pattern)
        form.addRow("Başlık satırı", self.header)
        form.addRow("Açıklama", self.desc)
        lay.addLayout(form)
        hint = QLabel("Kalıpta * herhangi bir metin demektir. Birden çok kalıbı ; ile ayırabilirsiniz. "
                      "Boş bırakırsanız uygulama dosya adlarını yüklediğiniz dosyalardan öğrenir.")
        hint.setObjectName("muted"); hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addLayout(_dialog_buttons(self, "Kaydet"))
        self.ok_button.clicked.connect(self._save)

    def _save(self):
        name = self.name.text().strip()
        if not name:
            QMessageBox.warning(self, "Eksik bilgi", "Kaynak adı gerekli.")
            return
        other = self.db.one("SELECT id FROM sources WHERE name=?", (name,))
        if other and other["id"] != self.sid:
            QMessageBox.warning(self, "Aynı ad", f"“{name}” adında bir kaynak zaten var.")
            return
        kw = dict(name=name, pattern=self.pattern.text().strip(), header_row=self.header.value(),
                  description=self.desc.text().strip())
        if self.sid:
            self.db.update_source(self.sid, **kw)
        else:
            self.sid = self.db.add_source(**kw)
        self.accept()


NEW_SOURCE = "__new__"


def source_combo(db: Database, current=None, allow_none=True) -> QComboBox:
    c = QComboBox()
    if allow_none:
        c.addItem("(Kaynaksız)", None)
    for s in db.sources():
        c.addItem(s["name"], s["id"])
    c.addItem("+ Yeni kaynak…", NEW_SOURCE)
    i = c.findData(current)
    c.setCurrentIndex(max(i, 0))
    c._last = c.currentData()

    def changed(_i):
        if c.currentData() != NEW_SOURCE:
            c._last = c.currentData()
            return
        dlg = SourceDialog(db, None, c.window(), getattr(c, "_example", None))
        if dlg.exec() == QDialog.DialogCode.Accepted:
            c.blockSignals(True)
            c.insertItem(c.count() - 1, db.source(dlg.sid)["name"], dlg.sid)
            c.setCurrentIndex(c.findData(dlg.sid))
            c.blockSignals(False)
            c._last = dlg.sid
        else:
            c.setCurrentIndex(max(c.findData(c._last), 0))
    c.currentIndexChanged.connect(changed)
    return c


class UploadDialog(QDialog):
    """Yüklenecek her dosya için kaynak (ve gerekiyorsa sayfa) seçimi. Kaynak hafızadan önceden seçilir."""

    def __init__(self, db: Database, paths: list[str], parent=None):
        super().__init__(parent)
        self.db = db
        self.paths = paths
        self.result: list[tuple[str, str | None, int | None]] = []
        self.setWindowTitle("Ham Data Yükle")
        self.setMinimumWidth(760)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        t = QLabel(f"{len(paths)} dosya yüklenecek"); t.setObjectName("h2"); lay.addWidget(t)
        sub = QLabel("Her dosyanın hangi kaynağa ait olduğunu seçin. Seçiminiz hatırlanır; "
                     "benzer adlı dosyalar sonraki seferlerde kendiliğinden bu kaynağa önerilir.")
        sub.setObjectName("muted"); sub.setWordWrap(True)
        lay.addWidget(sub)
        grid = QFormLayout(); grid.setSpacing(8)
        self.rows = []
        for p in paths:
            guess = services.guess_source(db, p)
            row = QHBoxLayout()
            combo = source_combo(db, guess)
            combo._example = p
            combo.setMinimumWidth(260)
            row.addWidget(combo, 1)
            sheets = utils.sheet_names(p)
            sheet = None
            if len(sheets) > 1:
                sheet = QComboBox()
                for s in sheets:
                    sheet.addItem(f"Sayfa: {s}", s)
                sheet.addItem("Tüm sayfalar", "__all__")
                row.addWidget(sheet)
            name = QLabel(Path(p).name)
            name.setToolTip(p)
            if guess:
                name.setText(f"{Path(p).name}  ✓")
            grid.addRow(name, row)
            self.rows.append((p, combo, sheet, sheets))
        lay.addLayout(grid)
        lay.addLayout(_dialog_buttons(self, "Yükle"))
        self.ok_button.clicked.connect(self._ok)

    def _ok(self):
        out = []
        for p, combo, sheet, sheets in self.rows:
            sid = combo.currentData() if combo.currentData() != NEW_SOURCE else None
            if sheet is None:
                out.append((p, None, sid))
            elif sheet.currentData() == "__all__":
                out += [(p, s, sid) for s in sheets]
            else:
                out.append((p, sheet.currentData(), sid))
        self.result = out
        self.accept()


class SourceMapDialog(QDialog):
    """Raporun girdilerini ham data kaynaklarına bağlar (bir kez sorulur, hatırlanır)."""

    def __init__(self, db: Database, rdef: dict, parent=None):
        super().__init__(parent)
        self.db, self.rdef = db, rdef
        self.setWindowTitle(rdef["name"])
        self.setMinimumWidth(720)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        t = QLabel(f"{rdef['name']} · Kaynak seçimi"); t.setObjectName("h2"); lay.addWidget(t)
        sub = QLabel("Rapor her girdisini hangi ham data kaynağından alsın? Bu seçim hatırlanır; "
                     "Ham Data ekranından istediğiniz zaman değiştirebilirsiniz.")
        sub.setObjectName("muted"); sub.setWordWrap(True)
        lay.addWidget(sub)
        form = QFormLayout(); form.setSpacing(8)
        self.combos = {}
        for i in rdef["inputs"]:
            c = source_combo(db, i.get("source_id"), allow_none=False)
            c.setMinimumWidth(280)
            form.addRow(i.get("etiket") or i["ad"], c)
            self.combos[i["ad"]] = c
        lay.addLayout(form)
        lay.addLayout(_dialog_buttons(self, "Kaydet"))
        self.ok_button.clicked.connect(self._ok)

    def _ok(self):
        for ad, c in self.combos.items():
            if c.currentData() in (None, NEW_SOURCE):
                QMessageBox.warning(self, "Eksik", "Her girdi için bir kaynak seçin.")
                return
        for ad, c in self.combos.items():
            self.db.set_input_source(self.rdef["script_id"], ad, c.currentData())
            for i in self.rdef["inputs"]:
                if i["ad"] == ad:
                    i["source_id"] = c.currentData()
        self.accept()
