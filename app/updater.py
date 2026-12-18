"""GitHub'dan güncelleme denetleme ve uygulama (git pull + gerekiyorsa pip install)."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QThread, Signal
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
                               QVBoxLayout)

from . import theme
from .paths import resource_dir

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def repo_dir() -> Path | None:
    d = resource_dir()
    return d if (d / ".git").exists() else None


def git_exe() -> str | None:
    found = shutil.which("git")
    if found:
        return found
    for p in (r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files (x86)\Git\cmd\git.exe"):
        if Path(p).exists():
            return p
    return None


def _run(args: list[str], cwd: Path, timeout=180) -> tuple[int, str]:
    try:
        r = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=NO_WINDOW)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:  # noqa
        return 1, str(e)


class _Worker(QObject):
    done = Signal(dict)

    def __init__(self, action: str):
        super().__init__()
        self.action = action

    def run(self):
        try:
            self.done.emit(self.check() if self.action == "check" else self.apply())
        except Exception as e:  # noqa
            self.done.emit({"error": str(e)})

    def check(self) -> dict:
        repo, git = repo_dir(), git_exe()
        if not repo:
            return {"error": "Uygulama bir git klasöründen çalışmıyor; güncelleme düğmesi yalnızca "
                             "GitHub'dan indirilen (git clone) kopyada çalışır."}
        if not git:
            return {"error": "Git bulunamadı. PowerShell'de 'winget install --id Git.Git -e' ile kurun."}
        code, out = _run([git, "fetch", "--quiet", "origin"], repo)
        if code:
            return {"error": "GitHub'a bağlanılamadı:\n" + out}
        _, branch = _run([git, "rev-parse", "--abbrev-ref", "HEAD"], repo)
        upstream = f"origin/{branch}"
        _, cnt = _run([git, "rev-list", "--count", f"HEAD..{upstream}"], repo)
        _, log = _run([git, "log", "--pretty=format:• %s  (%cd)", "--date=format:%d.%m.%Y %H:%M",
                       f"HEAD..{upstream}"], repo)
        _, req = _run([git, "diff", "--name-only", f"HEAD..{upstream}", "--", "requirements.txt"], repo)
        return {"count": int(cnt or 0) if cnt.isdigit() else 0, "log": log, "branch": branch,
                "deps": bool(req.strip())}

    def apply(self) -> dict:
        repo, git = repo_dir(), git_exe()
        info = self.check()
        if "error" in info:
            return info
        lines = []
        code, out = _run([git, "pull", "--ff-only", "origin", info["branch"]], repo)
        lines.append(out)
        if code:
            return {"error": "Güncelleme uygulanamadı:\n" + out +
                             "\n\nKlasördeki dosyaları elle değiştirdiyseniz PowerShell'de 'git status' ile kontrol edin."}
        if info["deps"]:
            py = sys.executable
            if py.lower().endswith("pythonw.exe"):
                cand = Path(py).with_name("python.exe")
                py = str(cand) if cand.exists() else py
            code, out = _run([py, "-m", "pip", "install", "-r", "requirements.txt"], repo, timeout=900)
            lines.append(out[-1500:])
            if code:
                return {"error": "Kod güncellendi ama paketler kurulamadı:\n" + out[-1500:]}
        return {"ok": True, "log": "\n".join(l for l in lines if l)}


_RUNNING: list = []  # çalışan iş parçacıkları; pencere kapansa da iş bitene kadar yaşar


def run_async(parent: QObject, action: str, callback) -> None:
    """İşi arka planda çalıştırır. İş parçacığı pencereye bağlı değildir: pencere iş sürerken kapatılsa
    bile iş parçacığı yok edilmez (önceden 'QThread destroyed while running' ile uygulama kapanıyordu)."""
    th = QThread()
    w = _Worker(action)
    w.moveToThread(th)
    th.started.connect(w.run)
    w.done.connect(callback)
    w.done.connect(th.quit)
    entry = (th, w)
    _RUNNING.append(entry)

    def _cleanup():
        if entry in _RUNNING:
            _RUNNING.remove(entry)
        w.deleteLater()
        th.deleteLater()

    th.finished.connect(_cleanup)
    th.start()


def busy() -> bool:
    return any(th.isRunning() for th, _ in _RUNNING)


def wait_all(ms: int = 5000) -> None:
    """Uygulama kapanırken süren denetim/güncelleme işlerinin bitmesini bekler."""
    for th, _ in list(_RUNNING):
        th.wait(ms)


def restart_app() -> None:
    QProcess.startDetached(sys.executable, [str(resource_dir() / "main.py")], str(resource_dir()))
    QApplication.quit()


class UpdateDialog(QDialog):
    def __init__(self, parent=None, info: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle("Güncellemeler")
        self.setMinimumSize(560, 360)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        self.title = QLabel("Güncellemeler denetleniyor…")
        self.title.setObjectName("h2")
        self.sub = QLabel("")
        self.sub.setObjectName("sub")
        self.sub.setWordWrap(True)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setVisible(False)
        lay.addWidget(self.title)
        lay.addWidget(self.sub)
        lay.addWidget(self.log, 1)
        row = QHBoxLayout()
        row.addStretch()
        self.close_btn = QPushButton("Kapat")
        self.close_btn.clicked.connect(self.reject)
        self.action_btn = QPushButton("Güncelle")
        self.action_btn.setObjectName("primary")
        self.action_btn.setVisible(False)
        self.action_btn.clicked.connect(self._apply)
        row.addWidget(self.close_btn)
        row.addWidget(self.action_btn)
        lay.addLayout(row)
        self._applying = False
        if info:
            self._checked(info)
        else:
            run_async(self, "check", self._checked)

    def reject(self):
        # Güncelleme uygulanırken (git pull / pip) pencere kapatılamaz; yarım güncelleme olmasın.
        if self._applying:
            return
        super().reject()

    def closeEvent(self, e):
        if self._applying:
            e.ignore()
            return
        super().closeEvent(e)

    def _fail(self, msg: str):
        self._applying = False
        self.title.setText("Güncelleme yapılamadı")
        self.title.setStyleSheet(f"color:{theme.RED};")
        self.sub.setText(msg)
        self.action_btn.setVisible(False)
        self.close_btn.setEnabled(True)

    def _checked(self, info: dict):
        if "error" in info:
            return self._fail(info["error"])
        if not info["count"]:
            self.title.setText("Uygulama güncel ✓")
            self.title.setStyleSheet(f"color:{theme.GREEN};")
            self.sub.setText("GitHub'daki en son sürümü kullanıyorsunuz.")
            return
        self.title.setText(f"{info['count']} yeni güncelleme var")
        extra = " Yeni paketler de kurulacak, bu birkaç dakika sürebilir." if info["deps"] else ""
        self.sub.setText("Güncelledikten sonra uygulama yeniden başlatılır. Verileriniz etkilenmez." + extra)
        self.log.setPlainText(info["log"])
        self.log.setVisible(True)
        self.action_btn.setVisible(True)

    def _apply(self):
        self.action_btn.setEnabled(False)
        self.close_btn.setEnabled(False)
        self.title.setText("Güncelleniyor…")
        self.sub.setText("Lütfen bekleyin, bu pencere işlem bitince kapatılabilir.")
        self._applying = True
        run_async(self, "apply", self._applied)

    def _applied(self, res: dict):
        self._applying = False
        if "error" in res:
            return self._fail(res["error"])
        self.title.setText("Güncelleme tamamlandı ✓")
        self.title.setStyleSheet(f"color:{theme.GREEN};")
        self.sub.setText("Yeni sürümü kullanmak için uygulamayı yeniden başlatın.")
        self.log.setPlainText(res.get("log", ""))
        self.action_btn.setText("Yeniden başlat")
        self.action_btn.setEnabled(True)
        self.action_btn.clicked.disconnect()
        self.action_btn.clicked.connect(restart_app)
        self.close_btn.setEnabled(True)
        self.close_btn.setText("Sonra")
