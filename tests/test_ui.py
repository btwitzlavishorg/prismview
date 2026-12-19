"""GUI tests for PrismView MainWindow and dialogs using pytest-qt."""

from __future__ import annotations

from prismview.ui.compare_dialog import CompareDialog
from prismview.ui.edit_dialog import EditImageDialog
from prismview.ui.main_window import MainWindow


def test_main_window_open_navigate_zoom_rotate(qtbot, sample_images):
    win = MainWindow([sample_images["png"]])
    qtbot.addWidget(win)
    win.show()

    # Wait for async decode worker to complete
    qtbot.waitUntil(lambda: win._current_decoded is not None, timeout=5000)
    assert win._current_decoded.metadata.format_name == "PNG"

    # Zoom & Fit
    win.canvas.actual_size()
    assert abs(win.canvas.zoom_factor - 1.0) < 1e-3
    win.canvas.zoom_by(1.5)
    assert win.canvas.zoom_factor > 1.4
    win.canvas.fit_to_window()

    # Rotate & Flip
    orig_w = win._active_qimage().width()
    orig_h = win._active_qimage().height()
    win.rotate_current(90)
    assert win._active_qimage().width() == orig_h
    assert win._active_qimage().height() == orig_w
    win.flip_current(horizontal=True)

    # Toggle Info panel & Filmstrip
    win.toggle_info_panel(True)
    assert win.info_panel.isVisible()
    win.toggle_filmstrip(False)
    assert not win.filmstrip.isVisible()

    # Navigate Next
    prev_path = win._current_path
    win.next_image()
    qtbot.waitUntil(lambda: win._current_path != prev_path and win._current_decoded is not None, timeout=5000)


def test_compare_and_edit_dialogs(qtbot, sample_images):
    cmp_dlg = CompareDialog(sample_images["png"], sample_images["jpeg"])
    qtbot.addWidget(cmp_dlg)
    assert "PNG" in cmp_dlg._left_label.text()
    assert "JPEG" in cmp_dlg._right_label.text()

    from prismview.core.registry import decode_image

    img = decode_image(sample_images["jpeg"]).primary_image
    edit_dlg = EditImageDialog(img)
    qtbot.addWidget(edit_dlg)
    edit_dlg._res_enable.setChecked(True)
    edit_dlg._res_w.setValue(32)
    edit_dlg._res_h.setValue(24)
    assert edit_dlg.result_image.width() == 32
