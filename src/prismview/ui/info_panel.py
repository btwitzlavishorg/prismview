"""Collapsible right sidebar displaying image properties and EXIF metadata."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDockWidget,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from prismview.core.metadata import format_dpi
from prismview.core.models import ImageMetadata


def _human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{size:.1f} TB"


class InfoPanel(QDockWidget):
    """Inspector dock widget for file properties, color space, and EXIF tags."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Image Info & EXIF", parent)
        self.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.LeftDockWidgetArea)
        self.setMinimumWidth(290)

        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        self._summary_label = QLabel("No image loaded")
        self._summary_label.setWordWrap(True)
        self._summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self._summary_label)

        self._filter_edit = QLineEdit()
        self._filter_edit.setPlaceholderText("Filter EXIF / properties...")
        self._filter_edit.textChanged.connect(self._apply_filter)
        layout.addWidget(self._filter_edit)

        self._table = QTableWidget(0, 2)
        self._table.setHorizontalHeaderLabels(["Property", "Value"])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table)

        self.setWidget(container)
        self._rows: list[tuple[str, str]] = []

    def update_metadata(self, meta: ImageMetadata | None) -> None:
        if meta is None:
            self._summary_label.setText("No image loaded")
            self._rows = []
            self._populate_table([])
            return

        anim_text = f" • {meta.frame_count} frames" if meta.is_animated else ""
        self._summary_label.setText(
            f"<b>{meta.file_path.name}</b><br>"
            f"{meta.width} × {meta.height} px • {_human_size(meta.file_size)}<br>"
            f"{meta.format_name} ({meta.support_tier.value}) • {meta.decoder_backend}{anim_text}"
        )

        rows: list[tuple[str, str]] = [
            ("File Name", meta.file_path.name),
            ("Directory", str(meta.file_path.parent)),
            ("Dimensions", f"{meta.width} × {meta.height} px"),
            ("Resolution", format_dpi(meta.dpi)),
            ("File Size", f"{_human_size(meta.file_size)} ({meta.file_size:,} bytes)"),
            ("Format", meta.format_name),
            ("MIME Type", meta.mime_type),
            ("Support Tier", meta.support_tier.value),
            ("Decoder", meta.decoder_backend),
            ("Bit Depth", f"{meta.bit_depth}-bit"),
            ("Color Space", meta.color_space),
            ("ICC Profile", meta.icc_profile_name or "None"),
            ("Alpha Channel", "Yes" if meta.has_alpha else "No"),
            ("Animated", f"Yes ({meta.frame_count} frames)" if meta.is_animated else "No"),
        ]
        if meta.warnings:
            rows.append(("Warnings", "; ".join(meta.warnings)))
        for k, v in sorted(meta.exif.items()):
            rows.append((k, str(v)))

        self._rows = rows
        self._apply_filter(self._filter_edit.text())

    def _apply_filter(self, text: str) -> None:
        q = text.strip().lower()
        if not q:
            self._populate_table(self._rows)
            return
        filtered = [(k, v) for k, v in self._rows if q in k.lower() or q in v.lower()]
        self._populate_table(filtered)

    def _populate_table(self, rows: list[tuple[str, str]]) -> None:
        self._table.setRowCount(len(rows))
        for r, (k, v) in enumerate(rows):
            self._table.setItem(r, 0, QTableWidgetItem(k))
            self._table.setItem(r, 1, QTableWidgetItem(v))
