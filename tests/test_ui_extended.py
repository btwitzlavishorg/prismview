"""Extended GUI tests for MainWindow behavior, dialogs, canvas, and filmstrip."""

from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QThreadPool, QUrl
from PySide6.QtGui import QCloseEvent, QColor, QDragEnterEvent, QDropEvent, QImage, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

import prismview.ui.batch_dialog as batch_dialog
from prismview.core.cache import ThumbnailCache
from prismview.core.converter import BatchResult
from prismview.core.models import ImageFrame
from prismview.core.registry import decode_image
from prismview.core.settings import SettingsManager
from prismview.ui import themes
from prismview.ui.batch_dialog import BatchDialog
from prismview.ui.canvas import ImageCanvas
from prismview.ui.compare_dialog import CompareDialog, _CompareDecodeWorker
from prismview.ui.edit_dialog import EditImageDialog
from prismview.ui.filmstrip import FilmstripWidget
from prismview.ui.info_panel import InfoPanel
from prismview.ui.main_window import MainWindow


def _wait_loaded(qtbot, win: MainWindow, path: Path | None = None, timeout: int = 8000):
    qtbot.waitUntil(
        lambda: win._current_decoded is not None
        and (path is None or win._current_path == path)
        and win._current_decoded.metadata.file_path == win._current_path,
        timeout=timeout,
    )


def _make_rgb(path: Path, size=(48, 32), color=(200, 80, 40)):
    Image.new("RGB", size, color).save(path)
    return path


def test_fullscreen_hides_and_restores_chrome_and_escape(qtbot, sample_images):
    win = MainWindow([sample_images["png"]])
    qtbot.addWidget(win)
    win.show()
    _wait_loaded(qtbot, win)
    win.activateWindow()
    qtbot.wait(10)

    assert win.isVisible()
    assert not win._toolbar.isHidden()
    assert not win.statusBar().isHidden()
    assert not win.filmstrip.isHidden()
    assert not win._browse_bar.isHidden()
    assert win.info_panel.isHidden()
    assert win._settings_mgr.settings.show_filmstrip is True
    assert win._settings_mgr.settings.show_info_panel is False

    win.toggle_fullscreen(True)
    qtbot.waitUntil(lambda: win.isFullScreen(), timeout=2000)
    assert win._toolbar.isHidden()
    assert win.statusBar().isHidden()
    assert win.filmstrip.isHidden()
    assert win._browse_bar.isHidden()
    assert win.info_panel.isHidden()
    assert win._act_fullscreen.isChecked()
    # Entering fullscreen must not persist hidden chrome as user preferences.
    saved = json.loads(win._settings_mgr.config_path.read_text())
    assert saved["show_filmstrip"] is True and saved["show_info_panel"] is False

    win.toggle_fullscreen(False)
    qtbot.waitUntil(lambda: not win.isFullScreen(), timeout=2000)
    assert not win._toolbar.isHidden()
    assert not win.statusBar().isHidden()
    assert not win.filmstrip.isHidden()
    assert not win._browse_bar.isHidden()
    assert win.info_panel.isHidden()
    assert win._fullscreen_prev_state is None
    assert not win._act_fullscreen.isChecked()
    assert win._settings_mgr.settings.show_filmstrip is True
    assert win._settings_mgr.settings.show_info_panel is False

    # Existing preferences (hidden filmstrip, visible info) survive a fullscreen round-trip.
    win.toggle_info_panel(True)
    win.toggle_filmstrip(False)
    assert win.info_panel.isVisible() and win.filmstrip.isHidden()
    win.toggle_fullscreen(True)
    win.toggle_fullscreen(False)
    assert win.info_panel.isVisible() and win.filmstrip.isHidden()
    assert win._settings_mgr.settings.show_info_panel is True
    assert win._settings_mgr.settings.show_filmstrip is False

    # Escape leaves fullscreen.
    win.toggle_fullscreen(True)
    qtbot.waitUntil(lambda: win.isFullScreen(), timeout=2000)
    win.activateWindow()
    qtbot.wait(10)
    QTest.keyClick(win, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not win.isFullScreen(), timeout=2000)


def test_drag_and_drop_file_and_canvas(qtbot, tmp_path: Path):
    img1 = _make_rgb(tmp_path / "drop one.png", color=(255, 0, 0))
    img2 = _make_rgb(tmp_path / "drop two.jpg", color=(0, 255, 0))
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    qtbot.wait(20)

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(img1))])
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        enter = QDragEnterEvent(
            QPoint(10, 10), Qt.DropAction.CopyAction, mime,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
    win.dragEnterEvent(enter)
    assert enter.isAccepted()
    drop = QDropEvent(
        QPointF(10, 10), Qt.DropAction.CopyAction, mime,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
    )
    win.dropEvent(drop)
    assert drop.isAccepted()
    _wait_loaded(qtbot, win, img1.resolve())
    assert sorted(e.name for e in win._entries) == ["drop one.png", "drop two.jpg"]

    # Dropping on the canvas emits files_dropped, which MainWindow opens.
    mime2 = QMimeData()
    mime2.setUrls([QUrl.fromLocalFile(str(img2))])
    emitted: list[list[Path]] = []
    win.canvas.files_dropped.connect(lambda paths: emitted.append(list(paths)))
    drop2 = QDropEvent(
        QPointF(5, 5), Qt.DropAction.CopyAction, mime2,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
    )
    win.canvas.dropEvent(drop2)
    assert emitted == [[img2]]
    _wait_loaded(qtbot, win, img2.resolve())

    # Missing path shows an error overlay rather than crashing.
    win.open_paths([tmp_path / "does-not-exist.png"])
    assert "File not found" in win.canvas._overlay.text()


def test_search_shortcuts_sort_persistence_and_favorites(qtbot, tmp_path: Path):
    for name in ("img2.png", "img10.png", "photo.jpg", "rock & roll.png"):
        _make_rgb(tmp_path / name)
    # Distinct sizes/dates for deterministic sort testing
    (tmp_path / "img2.png").write_bytes((tmp_path / "img2.png").read_bytes() + b"\x00" * 5000)
    import os
    os.utime(tmp_path / "img2.png", (1000, 1000))
    os.utime(tmp_path / "img10.png", (3000, 3000))
    os.utime(tmp_path / "photo.jpg", (2000, 2000))
    os.utime(tmp_path / "rock & roll.png", (2500, 2500))

    win = MainWindow([tmp_path])
    qtbot.addWidget(win)
    win.show()
    _wait_loaded(qtbot, win)
    # Natural name sort: img2 before img10, while directories/names are filtered to images.
    assert [e.name for e in win._entries] == [
        "img2.png", "img10.png", "photo.jpg", "rock & roll.png",
    ]

    win.toggle_filmstrip(False)
    assert win.filmstrip.isHidden() and win._browse_bar.isHidden()
    win.activateWindow()
    win.raise_()
    qtbot.wait(10)
    QTest.keyClick(win, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: win._search_edit.hasFocus(), timeout=2000)
    assert not win._browse_bar.isHidden()

    # Single-letter shortcuts must not fire while typing in the search field.
    edit_triggered: list[int] = []
    filmstrip_triggered: list[int] = []
    win._act_edit.triggered.connect(lambda: edit_triggered.append(1))
    win._act_filmstrip.triggered.connect(lambda: filmstrip_triggered.append(1))
    QTest.keyClicks(win._search_edit, "Et")
    assert win._search_edit.text() == "Et"
    assert edit_triggered == [] and filmstrip_triggered == []
    win._search_edit.setText("")

    QTest.keyClicks(win._search_edit, "photo")
    qtbot.waitUntil(lambda: len(win._entries) == 1, timeout=2000)
    assert win._entries[0].name == "photo.jpg"
    assert win.filmstrip.count() == 1
    win._search_edit.setText("")
    qtbot.waitUntil(lambda: len(win._entries) == 4, timeout=2000)
    assert win._browse_bar.isHidden()  # cleared search + hidden filmstrip hides browse bar

    # Changing sort updates the order and persists immediately.
    win._search_edit.setText("")  # ensure no filter
    win._sort_combo.setCurrentIndex(win._sort_combo.findData(win._sort_combo.itemData(1)))
    win._sort_dir_btn.setChecked(True)
    qtbot.wait(10)
    assert [e.name for e in win._entries][0] == "img2.png"  # largest file first
    saved = json.loads(win._settings_mgr.config_path.read_text())
    assert saved["sort_by"] == "size" and saved["sort_descending"] is True
    assert win._sort_dir_btn.text() == "Desc"

    # A fresh window restores the persisted sort settings.
    win2 = MainWindow([])
    qtbot.addWidget(win2)
    assert win2._sort_combo.currentData() == "size"
    assert win2._sort_dir_btn.isChecked() is True

    # Format sort changes ordering by extension
    from prismview.core.directory import SortField
    win._sort_combo.setCurrentIndex(win._sort_combo.findData(SortField.FORMAT))
    win._sort_dir_btn.setChecked(False)
    qtbot.wait(10)
    assert [e.ext for e in win._entries] == ["JPG", "PNG", "PNG", "PNG"]

    # Favorites and recent menus escape '&' in filenames.
    rock = tmp_path / "rock & roll.png"
    win.open_paths([rock])
    _wait_loaded(qtbot, win, rock.resolve())
    win.toggle_favorite()
    assert win._settings_mgr.is_favorite(rock)
    assert win._act_fav.isChecked()
    win._populate_dynamic_menus()
    fav_texts = [a.text() for a in win._favorites_menu.actions()]
    recent_texts = [a.text() for a in win._recent_menu.actions()]
    assert "rock && roll.png" in fav_texts
    assert "rock && roll.png" in recent_texts

    # Info panel filter field is also protected from single-key shortcuts.
    win.activateWindow()
    win.toggle_info_panel(True)
    win.info_panel._filter_edit.setFocus()
    qtbot.wait(10)
    text_before = win.info_panel._filter_edit.text()
    QTest.keyClicks(win.info_panel._filter_edit, "T")
    assert win.info_panel._filter_edit.text() == text_before + "T"
    assert win.filmstrip.isHidden()  # T shortcut did not toggle filmstrip


def test_shortcuts_background_theme_slideshow_clipboard_and_save(qtbot, tmp_path: Path, monkeypatch):
    a = _make_rgb(tmp_path / "a.png", color=(255, 0, 0))
    b = _make_rgb(tmp_path / "b.jpg", color=(0, 255, 0))
    win = MainWindow([a])
    qtbot.addWidget(win)
    win.show()
    _wait_loaded(qtbot, win, a.resolve())
    win.activateWindow()
    win.raise_()
    win.canvas.setFocus()
    qtbot.wait(10)

    # Next / previous keyboard navigation
    QTest.keyClick(win, Qt.Key.Key_Right)
    _wait_loaded(qtbot, win, b.resolve())
    QTest.keyClick(win, Qt.Key.Key_Left)
    _wait_loaded(qtbot, win, a.resolve())

    # Zoom shortcuts
    assert abs(win.canvas.zoom_factor - 1.0) < 0.2  # fit for 48x32 image is 1.0
    QTest.keyClick(win, Qt.Key.Key_Plus)
    qtbot.waitUntil(lambda: win.canvas.zoom_factor > 1.0, timeout=2000)
    QTest.keyClick(win, Qt.Key.Key_1)
    assert abs(win.canvas.zoom_factor - 1.0) < 1e-3
    QTest.keyClick(win, Qt.Key.Key_Minus)
    assert win.canvas.zoom_factor < 1.0

    # Slideshow timer navigation
    win._settings_mgr.settings.slideshow_interval_ms = 40
    win.toggle_slideshow(True)
    assert win._slideshow_timer.isActive() and win._act_slideshow.isChecked()
    qtbot.waitUntil(lambda: win._current_path == b.resolve(), timeout=2500)
    _wait_loaded(qtbot, win, b.resolve())
    win.toggle_slideshow(False)
    assert not win._slideshow_timer.isActive() and not win._act_slideshow.isChecked()

    # Background modes persist
    win._settings_mgr.settings.custom_bg_color = "#123456"
    win._set_bg("dark")
    assert win.canvas._bg_mode == "dark"
    win._set_bg("light")
    assert win.canvas._bg_mode == "light"
    win._set_bg("custom")
    assert win.canvas._custom_bg.name() == "#123456"
    cfg = json.loads(win._settings_mgr.config_path.read_text())
    assert cfg["background_mode"] == "custom" and cfg["custom_bg_color"] == "#123456"

    # Theme application updates settings, stylesheet and palette
    win._apply_theme("light")
    assert win._settings_mgr.settings.theme == "light"
    assert QApplication.instance().styleSheet() == themes.LIGHT_THEME
    assert QApplication.instance().palette().window().color().name() == "#f5f6f8"
    win._apply_theme("dark")
    assert win._settings_mgr.settings.theme == "dark"
    assert QApplication.instance().styleSheet() == themes.DARK_THEME
    assert QApplication.instance().palette().window().color().name() == "#141619"

    # Clipboard: image copy from canvas, text copy from search field
    QApplication.clipboard().clear()
    win.canvas.setFocus()
    qtbot.wait(10)
    QTest.keyClick(win, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: not QApplication.clipboard().image().isNull(), timeout=2000)
    clip = QApplication.clipboard().image()
    assert (clip.width(), clip.height()) == (48, 32)
    assert "Copied image" in win._status_file.text()

    win._focus_search()
    win._search_edit.setText("copy this text")
    win._search_edit.selectAll()
    QApplication.clipboard().clear()
    QTest.keyClick(win._search_edit, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: QApplication.clipboard().text() == "copy this text", timeout=2000)
    assert QApplication.clipboard().image().isNull()
    win._search_edit.setText("")

    # Save As uses the current edited/active image
    export_path = tmp_path / "exported.jpg"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda *a, **k: (str(export_path), "JPEG (*.jpg)")),
    )
    win.save_as_dialog()
    assert export_path.exists()
    assert decode_image(export_path).metadata.width == 48
    assert "Saved:" in win._status_file.text()


def test_decode_error_display_and_recovery(qtbot, sample_images):
    win = MainWindow([sample_images["corrupt"]])
    qtbot.addWidget(win)
    win.show()
    qtbot.waitUntil(lambda: "Error:" in win._status_file.text(), timeout=5000)
    assert win._current_decoded is None
    assert "Failed to decode" in win.canvas._overlay.text()
    assert "No image loaded" in win.info_panel._summary_label.text()

    win.open_paths([sample_images["png"]])
    _wait_loaded(qtbot, win, sample_images["png"].resolve())
    assert win._current_decoded.metadata.format_name == "PNG"
    assert "PNG" in win.info_panel._summary_label.text()


def test_edit_dialog_large_preview_lazy_result_and_reset(qtbot):
    src = QImage(2000, 1000, QImage.Format.Format_RGB32)
    src.fill(QColor(200, 100, 50))
    dlg = EditImageDialog(src)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.wait(20)

    assert dlg._preview_source.width() == 960
    assert dlg._preview_source.height() == 480
    assert abs(dlg._preview_scale - 0.48) < 1e-6
    assert dlg._result_image is None  # preview computation must not build final image
    assert not dlg._preview.pixmap().isNull()

    dlg._bright_slider.setValue(150)
    assert dlg._result_image is None
    assert dlg._preview_timer.isActive()
    qtbot.wait(60)
    assert not dlg._preview.pixmap().isNull()

    dlg._crop_x.setValue(100)
    dlg._crop_y.setValue(50)
    dlg._crop_w.setValue(600)
    dlg._crop_h.setValue(400)
    res = dlg.result_image
    assert (res.width(), res.height()) == (600, 400)
    assert dlg._source.size().width() == 2000  # source untouched

    dlg._res_enable.setChecked(True)
    dlg._res_keep.setChecked(True)
    dlg._res_w.setValue(300)
    dlg._res_h.setValue(300)
    res2 = dlg.result_image
    assert (res2.width(), res2.height()) == (300, 200)

    dlg._reset_all()
    assert dlg._result_image is None
    assert dlg._bright_slider.value() == 100
    assert not dlg._res_enable.isChecked()
    assert (dlg.result_image.width(), dlg.result_image.height()) == (2000, 1000)

    # Accept materialises the result; reject does not compute it.
    dlg_accept = EditImageDialog(src)
    qtbot.addWidget(dlg_accept)
    dlg_accept._res_enable.setChecked(True)
    dlg_accept._res_keep.setChecked(False)
    dlg_accept._res_w.setValue(50)
    dlg_accept._res_h.setValue(40)
    assert dlg_accept._result_image is None
    dlg_accept.accept()
    assert (dlg_accept._result_image.width(), dlg_accept._result_image.height()) == (50, 40)
    assert dlg_accept.result() == dlg_accept.DialogCode.Accepted

    dlg_reject = EditImageDialog(src)
    qtbot.addWidget(dlg_reject)
    dlg_reject._bright_slider.setValue(50)
    dlg_reject.reject()
    assert dlg_reject._result_image is None
    assert dlg_reject.result() == dlg_reject.DialogCode.Rejected

    # Brightness/saturation effects are reflected in the computed result
    small = QImage(32, 32, QImage.Format.Format_RGB32)
    small.fill(QColor(200, 40, 40))
    dlg_adj = EditImageDialog(small)
    qtbot.addWidget(dlg_adj)
    dlg_adj._bright_slider.setValue(50)
    dim = dlg_adj.result_image.pixelColor(1, 1)
    assert dim.red() < 150
    dlg_adj._reset_all()
    dlg_adj._sat_slider.setValue(0)
    gray = dlg_adj.result_image.pixelColor(1, 1)
    assert gray.red() == gray.green() == gray.blue()


def test_info_panel_rows_resolution_filter_and_warnings(qtbot, sample_images):
    panel = InfoPanel()
    qtbot.addWidget(panel)
    panel.update_metadata(None)
    assert "No image loaded" in panel._summary_label.text()
    assert panel._table.rowCount() == 0

    meta = decode_image(sample_images["jpeg"]).metadata
    meta.dpi = (300.0, 300.0)
    meta.exif["Make"] = "PrismCam"
    meta.warnings = ["Example warning"]
    panel.update_metadata(meta)
    rows = {panel._table.item(r, 0).text(): panel._table.item(r, 1).text() for r in range(panel._table.rowCount())}
    assert rows["Resolution"] == "300 DPI"
    assert rows["Make"] == "PrismCam"
    assert "Example warning" in rows["Warnings"]
    assert "JPEG" in panel._summary_label.text()

    panel._filter_edit.setText("resolution")
    assert panel._table.rowCount() == 1
    assert panel._table.item(0, 0).text() == "Resolution"
    panel._filter_edit.setText("no-such-row")
    assert panel._table.rowCount() == 0
    panel._filter_edit.setText("")
    assert panel._table.rowCount() == len(panel._rows)


def test_compare_dialog_async_stale_discard_error_and_sync(qtbot, sample_images, tmp_path: Path):
    left_path = sample_images["png"]
    right_path = sample_images["jpeg"]
    dlg = CompareDialog(left_path, right_path)
    qtbot.addWidget(dlg)
    dlg.show()
    assert "PNG" in dlg._left_label.text() and "loading" in dlg._left_label.text()
    assert "JPEG" in dlg._right_label.text() and "loading" in dlg._right_label.text()
    qtbot.waitUntil(
        lambda: "loading" not in dlg._left_label.text() and "loading" not in dlg._right_label.text(),
        timeout=8000,
    )
    assert "64×48" in dlg._left_label.text() and "PNG" in dlg._left_label.text()
    assert "64×48" in dlg._right_label.text() and "JPEG" in dlg._right_label.text()
    assert not dlg._left_canvas._pixmap_item.pixmap().isNull()
    assert not dlg._right_canvas._pixmap_item.pixmap().isNull()
    assert len(dlg._pending_workers) == 0

    # Synchronized zoom
    dlg._left_canvas.zoom_by(1.5)
    assert dlg._sync_chk.isChecked()
    assert abs(dlg._right_canvas.zoom_factor - dlg._left_canvas.zoom_factor) < 1e-6
    dlg._sync_chk.setChecked(False)
    before = dlg._right_canvas.zoom_factor
    dlg._left_canvas.zoom_by(1.2)
    assert abs(dlg._right_canvas.zoom_factor - before) < 1e-6

    # A newer load supersedes an earlier one even if the earlier worker finishes later.
    dlg._load_side(sample_images["jpeg"], is_left=True)
    dlg._load_side(sample_images["png"], is_left=True)
    qtbot.waitUntil(lambda: "loading" not in dlg._left_label.text(), timeout=8000)
    assert "sample.png" in dlg._left_label.text()
    assert "PNG" in dlg._left_label.text()

    # Decode error is reported in the pane label/overlay.
    dlg._load_side(sample_images["corrupt"], is_left=False)
    qtbot.waitUntil(lambda: "error" in dlg._right_label.text(), timeout=8000)
    assert "Failed to decode" in dlg._right_canvas._overlay.text()

    # Closing invalidates pending callbacks.
    dlg.close()
    label_before = dlg._left_label.text()
    decoded = decode_image(left_path)
    worker_stub = _CompareDecodeWorker(right_path, True, 0)
    dlg._on_side_loaded(True, dlg._generation_left, left_path, decoded, worker_stub)
    assert dlg._left_label.text() == label_before


def test_batch_dialog_busy_protection_completion_and_validation(qtbot, sample_images, tmp_path: Path, monkeypatch):
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(
        batch_dialog.QMessageBox, "information",
        staticmethod(lambda parent, title, text, *a, **k: messages.append((title, text))),
    )
    monkeypatch.setattr(
        batch_dialog.QMessageBox, "warning",
        staticmethod(lambda parent, title, text, *a, **k: messages.append((title, text))),
    )
    monkeypatch.setattr(
        batch_dialog.QMessageBox, "critical",
        staticmethod(lambda parent, title, text, *a, **k: messages.append((title, text))),
    )

    # Empty file list / empty output directory validation
    empty_dlg = BatchDialog([], None)
    qtbot.addWidget(empty_dlg)
    empty_dlg.show()
    empty_dlg._start()
    assert empty_dlg._thread is None
    assert messages and "Add at least one image" in messages[-1][1]
    empty_dlg.close()

    out_dlg = BatchDialog([sample_images["png"]], None)
    qtbot.addWidget(out_dlg)
    out_dlg.show()
    out_dlg._out_edit.setText("   ")
    out_dlg._start()
    assert out_dlg._thread is None
    assert "choose an output folder" in messages[-1][1].lower()
    out_dlg.close()

    # Normal completion with a short-running real batch
    started = threading.Event()
    release = threading.Event()
    real_run = batch_dialog.run_batch_convert
    calls: list[tuple] = []

    def slow_run(*args, **kwargs):
        calls.append((args, kwargs))
        started.set()
        assert release.wait(5)
        return real_run(*args, **kwargs)

    monkeypatch.setattr(batch_dialog, "run_batch_convert", slow_run)
    other = tmp_path / "other.jpg"
    shutil.copy2(sample_images["jpeg"], other)
    dlg = BatchDialog([sample_images["png"], other], None)
    qtbot.addWidget(dlg)
    dlg.show()
    out_dir = tmp_path / "batch_out"
    dlg._out_edit.setText(str(out_dir))
    dlg._resize_chk.setChecked(True)
    dlg._res_w.setValue(24)
    dlg._res_h.setValue(24)
    dlg._start()
    assert started.wait(3)
    assert dlg._is_busy()
    assert not dlg._run_btn.isEnabled()
    assert not dlg._close_btn.isEnabled()

    before_count = len(messages)
    dlg.reject()
    assert len(messages) == before_count + 1 and "still running" in messages[-1][1]
    assert dlg.isVisible()
    dlg.close()  # closeEvent must be ignored while busy
    assert len(messages) == before_count + 2 and "still running" in messages[-1][1]
    assert dlg.isVisible()

    release.set()
    qtbot.waitUntil(lambda: dlg._thread is None, timeout=8000)
    assert dlg._run_btn.isEnabled() and dlg._close_btn.isEnabled()
    assert "Completed: 2 succeeded, 0 failed." in dlg._status_lbl.text()
    assert any(title == "Batch Complete" for title, _ in messages)
    assert (out_dir / "sample.png").exists()
    assert (out_dir / "other.png").exists()
    converted = decode_image(out_dir / "sample.png")
    # Keep Aspect Ratio is on by default: 64x48 -> 24x18.
    assert (converted.metadata.width, converted.metadata.height) == (24, 18)
    assert calls and calls[0][1]["resize_width"] == 24

    # Failure summary warning
    dlg._on_done(BatchResult(succeeded=1, failed=[(sample_images["corrupt"], "boom")]))
    assert any(title == "Batch Completed with Errors" for title, _ in messages)
    dlg.close()
    assert not dlg.isVisible()


def test_canvas_animation_background_and_overlay(qtbot):
    canvas = ImageCanvas()
    qtbot.addWidget(canvas)
    canvas.resize(400, 300)
    canvas.show()
    frames = [
        ImageFrame(image=QImage(32, 32, QImage.Format.Format_RGB32), duration_ms=25),
        ImageFrame(image=QImage(32, 32, QImage.Format.Format_RGB32), duration_ms=25),
        ImageFrame(image=QImage(32, 32, QImage.Format.Format_RGB32), duration_ms=25),
    ]
    frames[0].image.fill(QColor(255, 0, 0))
    frames[1].image.fill(QColor(0, 255, 0))
    frames[2].image.fill(QColor(0, 0, 255))
    canvas.set_frames(frames)
    assert canvas._overlay.isHidden()
    qtbot.waitUntil(lambda: canvas._frame_idx == 1, timeout=1000)
    qtbot.waitUntil(lambda: canvas._frame_idx == 2, timeout=1000)
    assert not canvas._pixmap_item.pixmap().isNull()

    canvas.set_background_mode("light")
    assert canvas._bg_mode == "light"
    canvas.set_background_mode("custom", "#abcdef")
    assert canvas._custom_bg.name() == "#abcdef"
    canvas.actual_size()
    assert abs(canvas.zoom_factor - 1.0) < 1e-6
    canvas.zoom_by(1.5)
    assert canvas.zoom_factor > 1.4
    canvas.zoom_by(100.0)  # exceeds max zoom; ignored
    assert canvas.zoom_factor < 40.0
    canvas.fit_to_window()

    # Context menu requests are forwarded as a signal
    requested: list[QPointF] = []
    canvas.context_menu_requested.connect(requested.append)
    canvas.contextMenuEvent(type("Ev", (), {"globalPos": lambda self: QPoint(12, 34)})())
    assert requested and requested[0] == QPoint(12, 34)

    canvas.show_message("problem", is_error=True)
    assert canvas._overlay.text() == "problem"
    assert canvas._frames == []


def test_filmstrip_lazy_thumbnails_and_selection(qtbot, sample_images):
    entries = []
    from prismview.core.directory import DirectoryEntry

    for key in ("png", "jpeg", "webp"):
        p = sample_images[key]
        entries.append(DirectoryEntry(p, p.name, p.suffix.lstrip(".").upper(), p.stat().st_size, p.stat().st_mtime))

    film = FilmstripWidget(ThumbnailCache(thumb_size=96), QThreadPool.globalInstance())
    qtbot.addWidget(film)
    film.resize(600, 120)
    film.show()
    selected: list[Path] = []
    film.image_selected.connect(selected.append)
    film.set_entries(entries, entries[1].path)
    assert film.count() == 3
    assert film.currentRow() == 1
    assert selected == []  # programmatic population/selection is silent
    assert film.item(0).data(Qt.ItemDataRole.UserRole) == entries[0].path

    qtbot.waitUntil(
        lambda: all(film._thumb_cache.get(e.path, e.mtime) is not None for e in entries),
        timeout=8000,
    )
    # Wait for thumbnail-ready signals to update icons
    qtbot.waitUntil(lambda: not film.item(0).icon().isNull(), timeout=2000)
    film.setCurrentRow(2)
    assert selected == [entries[2].path]
    film.select_path(entries[0].path)
    assert film.currentRow() == 0
    assert selected == [entries[2].path]  # suppress signal on path select
