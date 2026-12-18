"""Rapor Yönetimi: Excel tabanlı raporlar için kişisel masaüstü uygulaması."""
from __future__ import annotations

import sys
import traceback

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from app import icons, services, theme
from app.db import Database
from app.main_window import MainWindow
from app.paths import config_dir, data_dir, resource_dir


def _excepthook(etype, value, tb):
    msg = "".join(traceback.format_exception(etype, value, tb))
    try:
        (config_dir() / "hata.log").open("a", encoding="utf-8").write(msg + "\n")
    except Exception:
        pass
    QMessageBox.critical(None, "Beklenmeyen hata", f"{value}\n\nAyrıntılar: {config_dir() / 'hata.log'}")


def main() -> int:
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RaporYonetimi.App")
        except Exception:
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("Rapor Yönetimi")
    app.setStyle("Fusion")
    theme.load_fonts()
    app.setFont(theme.font(9.5))

    check_svg = config_dir() / "check.svg"
    check_svg.write_bytes(icons.svg("check", "#FFFFFF", 3.2))
    down_svg = config_dir() / "down.svg"
    down_svg.write_bytes(icons.svg("down", theme.TEXT_MUTED, 2.2))
    app.setStyleSheet(theme.stylesheet().replace("CHECK_ICON", check_svg.as_posix())
                      .replace("DOWN_ICON", down_svg.as_posix()))
    ico = resource_dir() / "assets" / "app.ico"
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))

    sys.excepthook = _excepthook
    db = Database(data_dir() / "rapor.db")
    try:
        services.seed_bundled_scripts(db)
        services.ensure_default_sources(db)
        services.refdata_whole_file_migration(db)
        services.migrate_name_keys(db)
    except Exception:  # noqa
        pass
    for job in (services.daily_backup, lambda _db: services.cleanup_temp()):
        try:
            job(db)
        except Exception:  # noqa
            pass
    w = MainWindow(db)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
