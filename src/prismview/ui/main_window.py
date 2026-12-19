"""Main application window for PrismView."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QThreadPool, QTimer
from PySide6.QtGui import QAction, QDragEnterEvent, QDropEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QTextEdit,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from prismview.core.cache import DecodedImageCache, ThumbnailCache
from prismview.core.converter import EXPORT_FORMATS, save_qimage
from prismview.core.directory import DirectoryEntry, SortField, filter_and_sort, scan_directory
from prismview.core.models import DecodedImage, DecodeError
from prismview.core.registry import file_dialog_filter
from prismview.core.settings import SettingsManager
from prismview.core.transforms import flip_qimage, rotate_qimage
from prismview.core.workers import DecodeWorker
from prismview.ui.batch_dialog import BatchDialog
from prismview.ui.canvas import ImageCanvas
from prismview.ui.compare_dialog import CompareDialog
from prismview.ui.edit_dialog import EditImageDialog
from prismview.ui.filmstrip import FilmstripWidget
from prismview.ui.info_panel import InfoPanel
from prismview.ui.themes import DARK_THEME, LIGHT_THEME, make_palette


class MainWindow(QMainWindow):
    """PrismView primary desktop window."""

    def __init__(self, initial_paths: list[Path] | None = None, *, fullscreen: bool = False, slideshow: bool = False) -> None:
        super().__init__()
        self.setWindowTitle("PrismView")

        # Multi-monitor aware default sizing
        screen_geom = self.screen().availableGeometry() if self.screen() else None
        if screen_geom:
            self.resize(int(screen_geom.width() * 0.8), int(screen_geom.height() * 0.82))
        else:
            self.resize(1280, 820)

        self._settings_mgr = SettingsManager()
        self._image_cache = DecodedImageCache(max_bytes=512 * 1024 * 1024)
        self._thumb_cache = ThumbnailCache(thumb_size=160)
        self._pool = QThreadPool.globalInstance()
        self._pool.setMaxThreadCount(max(4, min(8, self._pool.maxThreadCount())))

        self._all_entries: list[DirectoryEntry] = []
        self._entries: list[DirectoryEntry] = []
        self._current_index: int = -1
        self._current_path: Path | None = None
        self._current_decoded: DecodedImage | None = None
        self._current_edited_qimage = None
        self._generation_id = 0
        self._fullscreen_prev_state: dict[str, bool] | None = None
        self.setAcceptDrops(True)

        self._slideshow_timer = QTimer(self)
        self._slideshow_timer.timeout.connect(self.next_image)

        self._build_ui()
        self._apply_theme(self._settings_mgr.settings.theme)
        self.canvas.set_background_mode(
            self._settings_mgr.settings.background_mode,
            self._settings_mgr.settings.custom_bg_color,
        )

        if initial_paths:
            self.open_paths(initial_paths)
        if fullscreen:
            self.toggle_fullscreen(True)
        if slideshow:
            self.toggle_slideshow(True)

    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.canvas = ImageCanvas(self)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.files_dropped.connect(self.open_paths)
        self.canvas.context_menu_requested.connect(self._show_context_menu)
        root.addWidget(self.canvas, 1)

        # Compact filter/sort bar above filmstrip
        self._browse_bar = QWidget(self)
        browse_layout = QHBoxLayout(self._browse_bar)
        browse_layout.setContentsMargins(8, 4, 8, 4)
        browse_layout.setSpacing(6)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search images in folder (Ctrl+F)...")
        self._search_edit.textChanged.connect(self._refilter_directory)
        self._search_edit.installEventFilter(self)
        browse_layout.addWidget(self._search_edit, 1)

        self._sort_combo = QComboBox()
        self._sort_combo.addItem("Sort: Name", SortField.NAME)
        self._sort_combo.addItem("Sort: Size", SortField.SIZE)
        self._sort_combo.addItem("Sort: Date", SortField.DATE)
        self._sort_combo.addItem("Sort: Format", SortField.FORMAT)
        saved_sort = self._settings_mgr.settings.sort_by
        for idx in range(self._sort_combo.count()):
            if self._sort_combo.itemData(idx) == SortField(saved_sort):
                self._sort_combo.setCurrentIndex(idx)
                break
        self._sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        browse_layout.addWidget(self._sort_combo)

        self._sort_dir_btn = QToolButton()
        self._sort_dir_btn.setCheckable(True)
        self._sort_dir_btn.setChecked(self._settings_mgr.settings.sort_descending)
        self._sort_dir_btn.setText("Desc" if self._sort_dir_btn.isChecked() else "Asc")
        self._sort_dir_btn.setToolTip("Toggle sort direction")
        self._sort_dir_btn.toggled.connect(self._on_sort_dir_toggled)
        browse_layout.addWidget(self._sort_dir_btn)

        root.addWidget(self._browse_bar)

        self.filmstrip = FilmstripWidget(self._thumb_cache, self._pool, self)
        self.filmstrip.image_selected.connect(self._open_single_from_filmstrip)
        root.addWidget(self.filmstrip)

        self.setCentralWidget(central)

        self.info_panel = InfoPanel(self)
        self.info_panel._filter_edit.installEventFilter(self)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.info_panel)
        self.info_panel.setVisible(self._settings_mgr.settings.show_info_panel)

        self._set_filmstrip_visible(self._settings_mgr.settings.show_filmstrip)

        self._build_toolbar()
        self._build_shortcuts()

        self._status_file = QLabel("Ready")
        self._status_zoom = QLabel("100%")
        self.statusBar().addWidget(self._status_file, 1)
        self.statusBar().addPermanentWidget(self._status_zoom)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main Toolbar", self)
        tb.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self._toolbar = tb

        self._act_open = self._add_action(tb, "Open", self.open_file_dialog, "Ctrl+O")
        self._act_open_dir = self._add_action(tb, "Folder", self.open_folder_dialog, "Ctrl+Shift+O")
        tb.addSeparator()
        self._act_prev = self._add_action(tb, "Prev", self.prev_image)
        self._act_next = self._add_action(tb, "Next", self.next_image)
        tb.addSeparator()
        self._act_zoom_out = self._add_action(tb, "Zoom -", lambda: self.canvas.zoom_by(1.0 / 1.2))
        self._act_zoom_in = self._add_action(tb, "Zoom +", lambda: self.canvas.zoom_by(1.2))
        self._act_fit = self._add_action(tb, "Fit", self.canvas.fit_to_window, "F")
        self._act_actual = self._add_action(tb, "100%", self.canvas.actual_size, "1")
        tb.addSeparator()
        self._act_rot_l = self._add_action(tb, "Rotate L", lambda: self.rotate_current(-90), "[")
        self._act_rot_r = self._add_action(tb, "Rotate R", lambda: self.rotate_current(90), "]")
        self._act_flip_h = self._add_action(tb, "Flip H", lambda: self.flip_current(horizontal=True), "H")
        self._act_flip_v = self._add_action(tb, "Flip V", lambda: self.flip_current(vertical=True), "V")
        tb.addSeparator()

        self._act_fav = self._add_action(tb, "Favorite", self.toggle_favorite, "B", checkable=True)
        self._act_slideshow = self._add_action(tb, "Slideshow", self.toggle_slideshow, "F5", checkable=True)
        self._act_info = self._add_action(tb, "Info", self.toggle_info_panel, "I", checkable=True)
        self._act_info.setChecked(self._settings_mgr.settings.show_info_panel)
        self._act_filmstrip = self._add_action(tb, "Filmstrip", self.toggle_filmstrip, "T", checkable=True)
        self._act_filmstrip.setChecked(self._settings_mgr.settings.show_filmstrip)
        self._act_fullscreen = self._add_action(tb, "Fullscreen", self.toggle_fullscreen, "F11", checkable=True)

        # More menu
        more_btn = QToolButton(self)
        more_btn.setText("More ▾")
        more_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more_menu = QMenu(more_btn)

        # Window-level actions keep menu shortcuts (including Ctrl+C / E)
        # active regardless of whether the popup menu has been opened.
        self._act_save = QAction("Save As / Export...", self)
        self._act_save.setShortcut(QKeySequence("Ctrl+S"))
        self._act_save.triggered.connect(self.save_as_dialog)
        self.addAction(self._act_save)

        self._act_edit = QAction("Edit (Crop / Resize / Adjust)...", self)
        self._act_edit.setShortcut(QKeySequence("E"))
        self._act_edit.triggered.connect(self.open_edit_dialog)
        self.addAction(self._act_edit)

        self._act_copy = QAction("Copy Image to Clipboard", self)
        self._act_copy.setShortcut(QKeySequence("Ctrl+C"))
        self._act_copy.triggered.connect(self._copy_or_copy_text)
        self.addAction(self._act_copy)

        more_menu.addAction(self._act_save)
        more_menu.addAction(self._act_edit)
        more_menu.addAction(self._act_copy)
        more_menu.addSeparator()
        more_menu.addAction("Compare Side-by-Side...", self.open_compare_dialog)
        more_menu.addAction("Batch Convert & Resize...", self.open_batch_dialog)
        more_menu.addSeparator()

        self._recent_menu = more_menu.addMenu("Recent Files")
        self._favorites_menu = more_menu.addMenu("Favorites")
        more_menu.aboutToShow.connect(self._populate_dynamic_menus)

        bg_menu = more_menu.addMenu("Canvas Background")
        bg_menu.addAction("Checkerboard", lambda: self._set_bg("checkerboard"))
        bg_menu.addAction("Dark", lambda: self._set_bg("dark"))
        bg_menu.addAction("Light", lambda: self._set_bg("light"))
        bg_menu.addAction("Custom Color...", self._pick_custom_bg)

        theme_menu = more_menu.addMenu("Theme")
        theme_menu.addAction("Dark Theme", lambda: self._apply_theme("dark"))
        theme_menu.addAction("Light Theme", lambda: self._apply_theme("light"))

        more_btn.setMenu(more_menu)
        tb.addWidget(more_btn)

    @staticmethod
    def _add_action(tb: QToolBar, text: str, slot, shortcut: str | None = None, *, checkable: bool = False) -> QAction:
        act = QAction(text, tb)
        act.setCheckable(checkable)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
        act.triggered.connect(slot)
        tb.addAction(act)
        return act

    def _build_shortcuts(self) -> None:
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, self.next_image)
        QShortcut(QKeySequence(Qt.Key.Key_Space), self, self.next_image)
        QShortcut(QKeySequence(Qt.Key.Key_PageDown), self, self.next_image)
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, self.prev_image)
        QShortcut(QKeySequence(Qt.Key.Key_PageUp), self, self.prev_image)
        QShortcut(QKeySequence(Qt.Key.Key_Plus), self, lambda: self.canvas.zoom_by(1.2))
        QShortcut(QKeySequence(Qt.Key.Key_Equal), self, lambda: self.canvas.zoom_by(1.2))
        QShortcut(QKeySequence(Qt.Key.Key_Minus), self, lambda: self.canvas.zoom_by(1.0 / 1.2))
        QShortcut(QKeySequence(Qt.Key.Key_0), self, self.canvas.fit_to_window)
        QShortcut(QKeySequence("Ctrl+F"), self, self._focus_search)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self._handle_escape)

    def _handle_escape(self) -> None:
        if self.isFullScreen():
            self.toggle_fullscreen(False)
        elif self._slideshow_timer.isActive():
            self.toggle_slideshow(False)

    def eventFilter(self, obj, event) -> bool:  # type: ignore[override]
        """Keep single-key window shortcuts from hijacking typing in text fields."""
        info_panel = getattr(self, "info_panel", None)
        guarded = (
            getattr(self, "_search_edit", None),
            getattr(info_panel, "_filter_edit", None),
        )
        if obj in guarded and event.type() == QEvent.Type.ShortcutOverride:
            mods = event.modifiers()
            key = event.key()
            ctrl = Qt.KeyboardModifier.ControlModifier
            if mods in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
                event.accept()
                return True
            # Preserve standard text-editing shortcuts; let Ctrl+F reach the search shortcut.
            if (mods & ctrl) and key in (
                Qt.Key.Key_A, Qt.Key.Key_C, Qt.Key.Key_V, Qt.Key.Key_X,
                Qt.Key.Key_Z, Qt.Key.Key_Y, Qt.Key.Key_Backspace, Qt.Key.Key_Delete,
            ):
                event.accept()
                return True
        return super().eventFilter(obj, event)

    def _apply_theme(self, theme: str) -> None:
        self._settings_mgr.settings.theme = theme
        self._settings_mgr.save()
        app = QApplication.instance()
        if app is not None:
            app.setPalette(make_palette(theme))
            app.setStyleSheet(LIGHT_THEME if theme == "light" else DARK_THEME)

    def _set_bg(self, mode: str) -> None:
        self._settings_mgr.settings.background_mode = mode
        self._settings_mgr.save()
        self.canvas.set_background_mode(mode, self._settings_mgr.settings.custom_bg_color)

    def _pick_custom_bg(self) -> None:
        color = QColorDialog.getColor(parent=self)
        if color.isValid():
            self._settings_mgr.settings.custom_bg_color = color.name()
            self._set_bg("custom")

    def _populate_dynamic_menus(self) -> None:
        self._recent_menu.clear()
        for p_str in self._settings_mgr.settings.recent_files:
            p = Path(p_str)
            self._recent_menu.addAction(p.name.replace("&", "&&"), lambda checked=False, target=p: self.open_paths([target]))
        if not self._settings_mgr.settings.recent_files:
            self._recent_menu.addAction("(Empty)").setEnabled(False)

        self._favorites_menu.clear()
        for p_str in self._settings_mgr.settings.favorites:
            p = Path(p_str)
            self._favorites_menu.addAction(p.name.replace("&", "&&"), lambda checked=False, target=p: self.open_paths([target]))
        if not self._settings_mgr.settings.favorites:
            self._favorites_menu.addAction("(Empty)").setEnabled(False)

    def open_file_dialog(self) -> None:
        start_dir = str(self._current_path.parent) if self._current_path else str(Path.home() / "Pictures")
        path_str, _ = QFileDialog.getOpenFileName(self, "Open Image", start_dir, file_dialog_filter())
        if path_str:
            self.open_paths([Path(path_str)])

    def _focus_search(self) -> None:
        """Reveal and focus the search bar even when the filmstrip is hidden."""
        if not self._browse_bar.isVisible():
            self._browse_bar.show()
        self._search_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._search_edit.selectAll()

    def open_folder_dialog(self) -> None:
        start_dir = str(self._current_path.parent) if self._current_path else str(Path.home() / "Pictures")
        dir_str = QFileDialog.getExistingDirectory(self, "Open Folder", start_dir)
        if dir_str:
            self.open_paths([Path(dir_str)])

    def open_paths(self, paths: list[Path]) -> None:
        if not paths:
            return
        first = paths[0].expanduser().resolve()
        if first.is_dir():
            self._load_directory(first, select_path=None)
            if self._entries:
                self._load_entry(0)
            else:
                self.canvas.show_message(f"No supported images found in {first.name}.")
            return

        if first.is_file():
            self._load_directory(first.parent, select_path=first)
            if self._current_index >= 0:
                self._load_entry(self._current_index)
            else:
                # Open directly even if extension wasn't in directory filter
                self._load_direct_file(first)
        else:
            self.canvas.show_message(f"File not found: {first}", is_error=True)

    def _load_directory(self, directory: Path, select_path: Path | None) -> None:
        self._all_entries = scan_directory(directory)
        self._refilter_directory(select_path=select_path)

    def _on_sort_changed(self, _index: int = -1) -> None:
        sort_by = self._sort_combo.currentData() or SortField.NAME
        self._settings_mgr.settings.sort_by = sort_by.value if isinstance(sort_by, SortField) else str(sort_by)
        self._settings_mgr.save()
        self._refilter_directory()

    def _on_sort_dir_toggled(self, checked: bool) -> None:
        self._sort_dir_btn.setText("Desc" if checked else "Asc")
        self._settings_mgr.settings.sort_descending = checked
        self._settings_mgr.save()
        self._refilter_directory()

    def _refilter_directory(self, _arg=None, select_path: Path | None = None) -> None:
        target = select_path or self._current_path
        sort_by: SortField = self._sort_combo.currentData() or SortField.NAME
        desc = self._sort_dir_btn.isChecked()
        self._entries = filter_and_sort(
            self._all_entries,
            query=self._search_edit.text(),
            sort_by=sort_by,
            descending=desc,
        )
        self._current_index = -1
        if target is not None:
            for idx, entry in enumerate(self._entries):
                if entry.path.resolve() == target.resolve():
                    self._current_index = idx
                    break
        elif self._entries:
            self._current_index = 0

        self.filmstrip.set_entries(self._entries, self._entries[self._current_index].path if self._current_index >= 0 else None)
        if (
            not self._search_edit.text().strip()
            and self.filmstrip.isHidden()
            and not self.isFullScreen()
            and self._fullscreen_prev_state is None
        ):
            self._browse_bar.hide()

    def _open_single_from_filmstrip(self, path: Path) -> None:
        for idx, entry in enumerate(self._entries):
            if entry.path == path:
                self._load_entry(idx)
                return

    def _load_entry(self, index: int) -> None:
        if index < 0 or index >= len(self._entries):
            return
        self._current_index = index
        entry = self._entries[index]
        self.filmstrip.select_path(entry.path)
        self._start_decode(entry.path, entry.mtime)
        self._prefetch_neighbors(index)

    def _load_direct_file(self, path: Path) -> None:
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0.0
        self._start_decode(path, mtime)

    def _start_decode(self, path: Path, mtime: float) -> None:
        self._generation_id += 1
        gen = self._generation_id
        self._current_path = path
        self._current_edited_qimage = None
        self._status_file.setText(f"Loading {path.name}...")
        self._act_fav.setChecked(self._settings_mgr.is_favorite(path))

        cached = self._image_cache.get(path, mtime)
        if cached is not None:
            self._on_decode_finished(gen, path, cached)
            return

        worker = DecodeWorker(path, mtime, gen, self._image_cache, is_prefetch=False)
        worker.signals.finished.connect(self._on_decode_finished)
        worker.signals.failed.connect(self._on_decode_failed)
        self._pool.start(worker)

    def _prefetch_neighbors(self, index: int) -> None:
        for offset in (1, -1):
            n_idx = index + offset
            if 0 <= n_idx < len(self._entries):
                e = self._entries[n_idx]
                if self._image_cache.get(e.path, e.mtime) is None:
                    w = DecodeWorker(e.path, e.mtime, self._generation_id, self._image_cache, is_prefetch=True)
                    self._pool.start(w)

    def _on_decode_finished(self, gen: int, path: Path, decoded: DecodedImage) -> None:
        if gen != self._generation_id:
            return
        self._current_decoded = decoded
        self._current_edited_qimage = None
        self.canvas.set_frames(decoded.frames, reset_view=True)
        self.info_panel.update_metadata(decoded.metadata)
        self._settings_mgr.add_recent(path)

        m = decoded.metadata
        pos_str = f"[{self._current_index + 1}/{len(self._entries)}] " if self._current_index >= 0 else ""
        self._status_file.setText(f"{pos_str}{path.name} — {m.width}×{m.height} • {m.format_name} • {m.decoder_backend}")
        self.setWindowTitle(f"{path.name} — PrismView")

    def _on_decode_failed(self, gen: int, path: Path, err: DecodeError) -> None:
        if gen != self._generation_id:
            return
        self._current_decoded = None
        self.info_panel.update_metadata(None)
        detail = f"\n\nDetails: {err.technical_detail}" if err.technical_detail else ""
        self.canvas.show_message(f"{err.user_message}{detail}", is_error=True)
        self._status_file.setText(f"Error: {path.name}")

    def next_image(self) -> None:
        if not self._entries:
            return
        nxt = (self._current_index + 1) % len(self._entries)
        self._load_entry(nxt)

    def prev_image(self) -> None:
        if not self._entries:
            return
        prv = (self._current_index - 1) % len(self._entries)
        self._load_entry(prv)

    def _active_qimage(self):
        if self._current_edited_qimage is not None:
            return self._current_edited_qimage
        if self._current_decoded is not None:
            return self._current_decoded.primary_image
        return None

    def rotate_current(self, degrees: int) -> None:
        qimg = self._active_qimage()
        if qimg is None:
            return
        self._current_edited_qimage = rotate_qimage(qimg, degrees)
        self.canvas.set_single_image(self._current_edited_qimage, reset_view=False)

    def flip_current(self, *, horizontal: bool = False, vertical: bool = False) -> None:
        qimg = self._active_qimage()
        if qimg is None:
            return
        self._current_edited_qimage = flip_qimage(qimg, horizontal=horizontal, vertical=vertical)
        self.canvas.set_single_image(self._current_edited_qimage, reset_view=False)

    def toggle_favorite(self) -> None:
        if self._current_path is None:
            self._act_fav.setChecked(False)
            return
        fav = self._settings_mgr.toggle_favorite(self._current_path)
        self._act_fav.setChecked(fav)

    def toggle_slideshow(self, checked: bool | None = None) -> None:
        active = checked if checked is not None else not self._slideshow_timer.isActive()
        self._act_slideshow.setChecked(active)
        if active:
            self._slideshow_timer.start(self._settings_mgr.settings.slideshow_interval_ms)
        else:
            self._slideshow_timer.stop()

    def toggle_info_panel(self, checked: bool | None = None) -> None:
        vis = checked if checked is not None else not self.info_panel.isHidden()
        self.info_panel.setVisible(vis)
        self._act_info.setChecked(vis)
        self._settings_mgr.settings.show_info_panel = vis
        self._settings_mgr.save()

    def _set_filmstrip_visible(self, visible: bool) -> None:
        self.filmstrip.setVisible(visible)
        self._browse_bar.setVisible(visible)

    def toggle_filmstrip(self, checked: bool | None = None) -> None:
        vis = checked if checked is not None else not self.filmstrip.isHidden()
        self._set_filmstrip_visible(vis)
        self._act_filmstrip.setChecked(vis)
        self._settings_mgr.settings.show_filmstrip = vis
        self._settings_mgr.save()

    def toggle_fullscreen(self, checked: bool | None = None) -> None:
        go_fs = checked if checked is not None else not self.isFullScreen()
        if go_fs:
            if not self.isFullScreen() and self._fullscreen_prev_state is None:
                self._fullscreen_prev_state = {
                    "toolbar": not self._toolbar.isHidden(),
                    "statusbar": not self.statusBar().isHidden(),
                    "filmstrip": not self.filmstrip.isHidden(),
                    "browse": not self._browse_bar.isHidden(),
                    "info": not self.info_panel.isHidden(),
                }
            self._toolbar.hide()
            self.statusBar().hide()
            self.filmstrip.hide()
            self._browse_bar.hide()
            self.info_panel.hide()
            self._act_fullscreen.setChecked(True)
            self.showFullScreen()
        else:
            self.showNormal()
            prev = self._fullscreen_prev_state or {
                "toolbar": True,
                "statusbar": True,
                "filmstrip": self._settings_mgr.settings.show_filmstrip,
                "browse": self._settings_mgr.settings.show_filmstrip,
                "info": self._settings_mgr.settings.show_info_panel,
            }
            self._toolbar.setVisible(bool(prev.get("toolbar", True)))
            self.statusBar().setVisible(bool(prev.get("statusbar", True)))
            self._set_filmstrip_visible(bool(prev.get("filmstrip", True)))
            self._browse_bar.setVisible(bool(prev.get("browse", prev.get("filmstrip", True))))
            self.info_panel.setVisible(bool(prev.get("info", False)))
            self._act_info.setChecked(not self.info_panel.isHidden())
            self._act_filmstrip.setChecked(not self.filmstrip.isHidden())
            self._fullscreen_prev_state = None
            self._act_fullscreen.setChecked(False)
            self.raise_()
            self.activateWindow()
            self.canvas.fit_to_window()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
            paths = [p for p in paths if p.exists()]
            if paths:
                self.open_paths(paths)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    def _copy_or_copy_text(self) -> None:
        """Ctrl+C copies selected text when an editor has focus, else the image."""
        fw = QApplication.focusWidget()
        if isinstance(fw, QLineEdit) and fw.hasSelectedText():
            fw.copy()
            return
        if isinstance(fw, (QPlainTextEdit, QTextEdit)) and fw.textCursor().hasSelection():
            fw.copy()
            return
        self.copy_to_clipboard()

    def copy_to_clipboard(self) -> None:
        qimg = self._active_qimage()
        if qimg is None:
            return
        QApplication.clipboard().setImage(qimg)
        self._status_file.setText("Copied image to clipboard.")

    def save_as_dialog(self) -> None:
        qimg = self._active_qimage()
        if qimg is None:
            return
        filters = ";;".join(f"{k} (*{v})" for k, v in EXPORT_FORMATS.items())
        default_name = str(self._current_path.with_suffix(".png")) if self._current_path else "export.png"
        dest_str, _ = QFileDialog.getSaveFileName(self, "Save As / Export Image", default_name, filters)
        if not dest_str:
            return
        try:
            save_qimage(qimg, Path(dest_str))
            self._status_file.setText(f"Saved: {Path(dest_str).name}")
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", f"Failed to save image:\n{exc}")

    def open_edit_dialog(self) -> None:
        qimg = self._active_qimage()
        if qimg is None:
            return
        dlg = EditImageDialog(qimg, self)
        if dlg.exec():
            self._current_edited_qimage = dlg.result_image
            self.canvas.set_single_image(self._current_edited_qimage, reset_view=False)

    def open_compare_dialog(self) -> None:
        right = self._entries[self._current_index + 1].path if (self._current_index >= 0 and self._current_index + 1 < len(self._entries)) else None
        dlg = CompareDialog(self._current_path, right, self)
        dlg.exec()

    def open_batch_dialog(self) -> None:
        files = [e.path for e in self._entries] if self._entries else ([self._current_path] if self._current_path else [])
        dlg = BatchDialog(files, self)
        dlg.exec()

    def _show_context_menu(self, global_pos) -> None:
        menu = QMenu(self)
        menu.addAction("Next Image", self.next_image)
        menu.addAction("Previous Image", self.prev_image)
        menu.addSeparator()
        menu.addAction("Zoom In", lambda: self.canvas.zoom_by(1.2))
        menu.addAction("Zoom Out", lambda: self.canvas.zoom_by(1.0 / 1.2))
        menu.addAction("Fit to Screen", self.canvas.fit_to_window)
        menu.addAction("Actual Size (100%)", self.canvas.actual_size)
        menu.addSeparator()
        menu.addAction("Rotate Left", lambda: self.rotate_current(-90))
        menu.addAction("Rotate Right", lambda: self.rotate_current(90))
        menu.addAction("Flip Horizontal", lambda: self.flip_current(horizontal=True))
        menu.addAction("Flip Vertical", lambda: self.flip_current(vertical=True))
        menu.addSeparator()
        menu.addAction("Copy Image", self.copy_to_clipboard)
        menu.addAction("Edit (Crop / Resize / Adjust)...", self.open_edit_dialog)
        menu.addAction("Save As / Export...", self.save_as_dialog)
        menu.addAction("Compare Side-by-Side...", self.open_compare_dialog)
        menu.addSeparator()
        menu.addAction("Toggle Info & EXIF", lambda: self.toggle_info_panel())
        menu.addAction("Toggle Fullscreen", lambda: self.toggle_fullscreen())
        menu.exec(global_pos.toPoint())

    def _on_zoom_changed(self, factor: float) -> None:
        self._status_zoom.setText(f"{round(factor * 100)}%")
