"""Edit dialog for Crop, Resize, and Brightness/Contrast/Saturation adjustments.

Interactive previews are computed on a downscaled copy of the source image so
sliders and spin boxes stay responsive even for 50-megapixel photos. The
full-resolution result is only produced lazily when the dialog is accepted or
when callers access ``result_image``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from prismview.core.transforms import adjust_bcs_qimage, crop_qimage, resize_qimage

_PREVIEW_MAX_DIM = 960


class EditImageDialog(QDialog):
    """Non-destructive preview dialog for Crop, Resize, and B/C/S adjustments."""

    def __init__(self, source: QImage, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Image — Crop, Resize & Adjustments")
        self.resize(960, 620)
        self._source = source
        self._result_image: QImage | None = None

        # Downscaled working copy used for the live preview only.
        if max(source.width(), source.height()) > _PREVIEW_MAX_DIM:
            self._preview_source = source.scaled(
                _PREVIEW_MAX_DIM,
                _PREVIEW_MAX_DIM,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._preview_scale = self._preview_source.width() / float(max(1, source.width()))
        else:
            self._preview_source = source
            self._preview_scale = 1.0

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(25)
        self._preview_timer.timeout.connect(self._update_preview)

        root = QHBoxLayout(self)

        self._preview = QLabel()
        self._preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview.setMinimumSize(480, 420)
        self._preview.setStyleSheet("background-color: #111316; border: 1px solid #2b3038;")
        root.addWidget(self._preview, 1)

        controls = QVBoxLayout()

        # Adjustments group
        adj_box = QGroupBox("Color & Tone")
        adj_form = QFormLayout(adj_box)
        self._bright_slider = self._make_slider()
        self._contrast_slider = self._make_slider()
        self._sat_slider = self._make_slider()
        adj_form.addRow("Brightness:", self._bright_slider)
        adj_form.addRow("Contrast:", self._contrast_slider)
        adj_form.addRow("Saturation:", self._sat_slider)
        controls.addWidget(adj_box)

        # Crop group
        crop_box = QGroupBox("Crop (pixels)")
        crop_form = QFormLayout(crop_box)
        self._crop_x = QSpinBox()
        self._crop_y = QSpinBox()
        self._crop_w = QSpinBox()
        self._crop_h = QSpinBox()
        self._crop_x.setRange(0, max(0, source.width() - 1))
        self._crop_y.setRange(0, max(0, source.height() - 1))
        self._crop_w.setRange(1, source.width())
        self._crop_h.setRange(1, source.height())
        self._crop_w.setValue(source.width())
        self._crop_h.setValue(source.height())
        crop_form.addRow("X:", self._crop_x)
        crop_form.addRow("Y:", self._crop_y)
        crop_form.addRow("Width:", self._crop_w)
        crop_form.addRow("Height:", self._crop_h)
        controls.addWidget(crop_box)

        # Resize group
        res_box = QGroupBox("Resize (pixels)")
        res_form = QFormLayout(res_box)
        self._res_enable = QCheckBox("Enable Resize")
        self._res_keep = QCheckBox("Keep Aspect Ratio")
        self._res_keep.setChecked(True)
        self._res_w = QSpinBox()
        self._res_h = QSpinBox()
        self._res_w.setRange(1, 32768)
        self._res_h.setRange(1, 32768)
        self._res_w.setValue(source.width())
        self._res_h.setValue(source.height())
        res_form.addRow(self._res_enable)
        res_form.addRow(self._res_keep)
        res_form.addRow("New Width:", self._res_w)
        res_form.addRow("New Height:", self._res_h)
        controls.addWidget(res_box)

        reset_btn = QPushButton("Reset All")
        reset_btn.clicked.connect(self._reset_all)
        controls.addWidget(reset_btn)
        controls.addStretch()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        controls.addWidget(buttons)

        root.addLayout(controls)

        for w in (
            self._bright_slider,
            self._contrast_slider,
            self._sat_slider,
            self._crop_x,
            self._crop_y,
            self._crop_w,
            self._crop_h,
            self._res_enable,
            self._res_keep,
            self._res_w,
            self._res_h,
        ):
            if isinstance(w, QSlider):
                w.valueChanged.connect(self._on_controls_changed)
            elif isinstance(w, QCheckBox):
                w.toggled.connect(self._on_controls_changed)
            else:
                w.valueChanged.connect(self._on_controls_changed)

        self._update_preview()

    @staticmethod
    def _make_slider() -> QSlider:
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(0, 200)
        s.setValue(100)
        return s

    def _reset_all(self) -> None:
        controls = (
            self._bright_slider,
            self._contrast_slider,
            self._sat_slider,
            self._crop_x,
            self._crop_y,
            self._crop_w,
            self._crop_h,
            self._res_enable,
            self._res_w,
            self._res_h,
        )
        for w in controls:
            w.blockSignals(True)
        try:
            self._bright_slider.setValue(100)
            self._contrast_slider.setValue(100)
            self._sat_slider.setValue(100)
            self._crop_x.setValue(0)
            self._crop_y.setValue(0)
            self._crop_w.setValue(self._source.width())
            self._crop_h.setValue(self._source.height())
            self._res_enable.setChecked(False)
            self._res_w.setValue(self._source.width())
            self._res_h.setValue(self._source.height())
        finally:
            for w in controls:
                w.blockSignals(False)
        self._on_controls_changed()

    def _on_controls_changed(self, *_args) -> None:
        self._result_image = None
        self._preview_timer.start()

    def _compute_result(self) -> QImage:
        img = self._source
        cx, cy, cw, ch = self._crop_x.value(), self._crop_y.value(), self._crop_w.value(), self._crop_h.value()
        if cx != 0 or cy != 0 or cw != img.width() or ch != img.height():
            img = crop_qimage(img, cx, cy, cw, ch)
        img = adjust_bcs_qimage(
            img,
            brightness=self._bright_slider.value() / 100.0,
            contrast=self._contrast_slider.value() / 100.0,
            saturation=self._sat_slider.value() / 100.0,
        )
        if self._res_enable.isChecked():
            img = resize_qimage(
                img,
                self._res_w.value(),
                self._res_h.value(),
                keep_aspect=self._res_keep.isChecked(),
            )
        return img

    @property
    def result_image(self) -> QImage:
        """Full-resolution edited image, computed lazily on first access."""
        if self._result_image is None:
            self._result_image = self._compute_result()
        return self._result_image

    @result_image.setter
    def result_image(self, image: QImage) -> None:
        self._result_image = image

    def accept(self) -> None:
        # Materialise the full-resolution result only when the user confirms.
        if self._result_image is None:
            self._result_image = self._compute_result()
        super().accept()

    def _update_preview(self) -> None:
        scale = self._preview_scale
        src = self._preview_source
        cx, cy, cw, ch = self._crop_x.value(), self._crop_y.value(), self._crop_w.value(), self._crop_h.value()
        if cx != 0 or cy != 0 or cw != self._source.width() or ch != self._source.height():
            px = int(round(cx * scale))
            py = int(round(cy * scale))
            pw = max(1, int(round(cw * scale)))
            ph = max(1, int(round(ch * scale)))
            preview = crop_qimage(src, px, py, pw, ph)
        else:
            preview = src
        preview = adjust_bcs_qimage(
            preview,
            brightness=self._bright_slider.value() / 100.0,
            contrast=self._contrast_slider.value() / 100.0,
            saturation=self._sat_slider.value() / 100.0,
        )
        if self._res_enable.isChecked():
            tw = max(1, int(round(self._res_w.value() * scale)))
            th = max(1, int(round(self._res_h.value() * scale)))
            preview = resize_qimage(preview, tw, th, keep_aspect=self._res_keep.isChecked())
        pm = QPixmap.fromImage(preview).scaled(
            self._preview.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._preview.setPixmap(pm)
