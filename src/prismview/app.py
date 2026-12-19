"""PrismView CLI and Qt6 application entrypoint."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from prismview import __app_id__, __app_name__, __version__
from prismview.ui.main_window import MainWindow


def _parse_input_arg(raw: str) -> Path:
    """Normalize local file paths and file:// URIs (handling spaces and special chars)."""
    if raw.startswith("file://"):
        parsed = urlparse(raw)
        return Path(unquote(parsed.path))
    return Path(raw)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prismview",
        description="PrismView — Universal, high-performance Linux image viewer",
    )
    parser.add_argument("paths", nargs="*", help="Image file(s) or directory to open")
    parser.add_argument("-f", "--fullscreen", action="store_true", help="Start in fullscreen mode")
    parser.add_argument("-s", "--slideshow", action="store_true", help="Start in slideshow mode")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication([sys.argv[0]])
    app.setStyle("Fusion")
    app.setApplicationName(__app_name__)
    app.setApplicationDisplayName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(__app_id__)

    paths = [_parse_input_arg(p) for p in args.paths]
    win = MainWindow(paths or None, fullscreen=args.fullscreen, slideshow=args.slideshow)
    if args.fullscreen:
        win.showFullScreen()
    else:
        win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
