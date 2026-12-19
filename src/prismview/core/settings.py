"""Persistent user settings, recent files, and favorites/bookmarks."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class UserSettings:
    theme: str = "dark"
    background_mode: str = "checkerboard"  # checkerboard | dark | light | custom
    custom_bg_color: str = "#1e1e1e"
    slideshow_interval_ms: int = 3000
    show_filmstrip: bool = True
    show_info_panel: bool = False
    sort_by: str = "name"
    sort_descending: bool = False
    recent_files: list[str] = field(default_factory=list)
    favorites: list[str] = field(default_factory=list)


class SettingsManager:
    """Load and save UserSettings in XDG_CONFIG_HOME/prismview/settings.json."""

    def __init__(self, config_path: Path | None = None) -> None:
        if config_path is None:
            xdg_cfg = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            config_path = xdg_cfg / "prismview" / "settings.json"
        self.config_path = config_path
        self.settings = self.load()

    def load(self) -> UserSettings:
        if not self.config_path.exists():
            return UserSettings()
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            defaults = asdict(UserSettings())
            defaults.update({k: v for k, v in data.items() if k in defaults})
            return UserSettings(**defaults)
        except Exception:
            return UserSettings()

    def save(self) -> None:
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(
                json.dumps(asdict(self.settings), indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def add_recent(self, file_path: Path, limit: int = 20) -> None:
        s = str(file_path.resolve())
        recent = [p for p in self.settings.recent_files if p != s]
        recent.insert(0, s)
        self.settings.recent_files = recent[:limit]
        self.save()

    def toggle_favorite(self, file_path: Path) -> bool:
        s = str(file_path.resolve())
        if s in self.settings.favorites:
            self.settings.favorites.remove(s)
            self.save()
            return False
        self.settings.favorites.append(s)
        self.save()
        return True

    def is_favorite(self, file_path: Path) -> bool:
        return str(file_path.resolve()) in self.settings.favorites
