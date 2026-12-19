"""Batch conversion and batch resizing dialog."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from prismview.core.converter import EXPORT_FORMATS, BatchResult, run_batch_convert
from prismview.core.registry import file_dialog_filter


class _BatchThread(QThread):
    progress = Signal(int, int, str)
    done = Signal(object)

    def __init__(
        self,
        files: list[Path],
        out_dir: Path,
        ext: str,
        quality: int,
        rw: int | None,
        rh: int | None,
        keep_aspect: bool,
    ) -> None:
        super().__init__()
        self.files = files
        self.out_dir = out_dir
        self.ext = ext
        self.quality = quality
        self.rw = rw
        self.rh = rh
        self.keep_aspect = keep_aspect

    def run(self) -> None:
        try:
            res = run_batch_convert(
                self.files,
                self.out_dir,
                self.ext,
                quality=self.quality,
                resize_width=self.rw,
                resize_height=self.rh,
                keep_aspect=self.keep_aspect,
                on_progress=lambda i, n, p: self.progress.emit(i, n, p.name),
            )
        except Exception as exc:  # pragma: no cover - defensive
            res = BatchResult(succeeded=0, failed=[(self.out_dir, str(exc))])
        self.done.emit(res)


class BatchDialog(QDialog):
    """Dialog to convert and/or resize multiple images in one batch."""

    def __init__(self, initial_files: list[Path] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Batch Convert & Resize")
        self.resize(640, 520)
        self._files: list[Path] = list(initial_files or [])
        self._thread: _BatchThread | None = None

        root = QVBoxLayout(self)

        file_btns = QHBoxLayout()
        add_btn = QPushButton("Add Images...")
        clear_btn = QPushButton("Clear")
        add_btn.clicked.connect(self._add_files)
        clear_btn.clicked.connect(self._clear_files)
        file_btns.addWidget(add_btn)
        file_btns.addWidget(clear_btn)
        file_btns.addStretch()
        root.addLayout(file_btns)

        self._list = QListWidget()
        for f in self._files:
            self._list.addItem(str(f))
        root.addWidget(self._list, 1)

        form = QFormLayout()
        self._fmt_combo = QComboBox()
        for label, ext in EXPORT_FORMATS.items():
            self._fmt_combo.addItem(label, ext)
        form.addRow("Target Format:", self._fmt_combo)

        self._quality_spin = QSpinBox()
        self._quality_spin.setRange(1, 100)
        self._quality_spin.setValue(92)
        form.addRow("Quality (lossy):", self._quality_spin)

        self._resize_chk = QCheckBox("Resize during batch")
        self._res_w = QSpinBox()
        self._res_h = QSpinBox()
        self._res_w.setRange(1, 16384)
        self._res_h.setRange(1, 16384)
        self._res_w.setValue(1920)
        self._res_h.setValue(1080)
        self._keep_aspect = QCheckBox("Keep Aspect Ratio")
        self._keep_aspect.setChecked(True)
        res_row = QHBoxLayout()
        res_row.addWidget(self._resize_chk)
        res_row.addWidget(QLabel("W:"))
        res_row.addWidget(self._res_w)
        res_row.addWidget(QLabel("H:"))
        res_row.addWidget(self._res_h)
        res_row.addWidget(self._keep_aspect)
        form.addRow("Resize:", res_row)

        out_row = QHBoxLayout()
        default_out = str(self._files[0].parent / "converted") if self._files else str(Path.home() / "Pictures")
        self._out_edit = QLineEdit(default_out)
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self._browse_out)
        out_row.addWidget(self._out_edit, 1)
        out_row.addWidget(browse_btn)
        form.addRow("Output Folder:", out_row)

        root.addLayout(form)

        self._progress = QProgressBar()
        self._progress.setRange(0, max(1, len(self._files)))
        self._status_lbl = QLabel("Ready")
        root.addWidget(self._progress)
        root.addWidget(self._status_lbl)

        bottom = QHBoxLayout()
        bottom.addStretch()
        self._run_btn = QPushButton("Start Batch")
        self._run_btn.setObjectName("primaryButton")
        self._close_btn = QPushButton("Close")
        self._run_btn.clicked.connect(self._start)
        self._close_btn.clicked.connect(self.close)
        bottom.addWidget(self._run_btn)
        bottom.addWidget(self._close_btn)
        root.addLayout(bottom)

    def _is_busy(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def _warn_busy(self) -> None:
        QMessageBox.information(
            self,
            "Batch Running",
            "A batch conversion is still running. Please wait for it to finish before closing this dialog.",
        )

    def reject(self) -> None:
        if self._is_busy():
            self._warn_busy()
            return
        super().reject()

    def closeEvent(self, event) -> None:
        if self._is_busy():
            event.ignore()
            self._warn_busy()
            return
        super().closeEvent(event)

    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add Images", "", file_dialog_filter())
        for p in paths:
            path = Path(p)
            if path not in self._files:
                self._files.append(path)
                self._list.addItem(str(path))

    def _clear_files(self) -> None:
        self._files.clear()
        self._list.clear()

    def _browse_out(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Output Directory", self._out_edit.text())
        if d:
            self._out_edit.setText(d)

    def _start(self) -> None:
        if self._is_busy():
            return
        if not self._files:
            QMessageBox.information(self, "Batch Convert", "Add at least one image first.")
            return
        out_text = self._out_edit.text().strip()
        if not out_text:
            QMessageBox.warning(self, "Batch Convert", "Please choose an output folder.")
            return
        out_dir = Path(out_text).expanduser()
        ext = self._fmt_combo.currentData()
        rw = self._res_w.value() if self._resize_chk.isChecked() else None
        rh = self._res_h.value() if self._resize_chk.isChecked() else None

        self._run_btn.setEnabled(False)
        self._close_btn.setEnabled(False)
        self._progress.setRange(0, len(self._files))
        self._progress.setValue(0)
        self._status_lbl.setText("Starting batch...")
        self._thread = _BatchThread(
            list(self._files),
            out_dir,
            ext,
            self._quality_spin.value(),
            rw,
            rh,
            self._keep_aspect.isChecked(),
        )
        self._thread.progress.connect(self._on_progress)
        self._thread.done.connect(self._on_done)
        self._thread.finished.connect(self._on_thread_finished)
        self._thread.start()

    def _on_progress(self, idx: int, total: int, name: str) -> None:
        self._progress.setValue(idx)
        self._status_lbl.setText(f"Processing {idx}/{total}: {name}")

    def _on_done(self, res: BatchResult) -> None:
        msg = f"Completed: {res.succeeded} succeeded, {len(res.failed)} failed."
        self._status_lbl.setText(msg)
        if res.failed:
            details = "\n".join(f"{p.name}: {err}" for p, err in res.failed[:10])
            QMessageBox.warning(self, "Batch Completed with Errors", f"{msg}\n\n{details}")
        else:
            QMessageBox.information(self, "Batch Complete", msg)

    def _on_thread_finished(self) -> None:
        if self._thread is not None:
            self._thread.deleteLater()
        self._thread = None
        self._run_btn.setEnabled(True)
        self._close_btn.setEnabled(True)
