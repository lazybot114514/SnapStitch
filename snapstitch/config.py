"""Persistent JSON configuration for SnapStitch."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


def _is_dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".snapstitch_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def get_runtime_base_dir() -> Path:
    """Return executable directory when packaged (portable), else repository root."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if _is_dir_writable(exe_dir):
            return exe_dir
        appdata = Path(os.environ.get("APPDATA") or Path.home())
        return appdata / "SnapStitch"
    return Path(__file__).resolve().parent.parent


def get_default_save_dir(base_dir: Path) -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if _is_dir_writable(exe_dir):
            return exe_dir / "captures"
        return Path.home() / "Pictures" / "SnapStitch"
    return base_dir / "captures"


BASE_DIR = get_runtime_base_dir()
DEFAULT_CONFIG_PATH = BASE_DIR / "config.json"
DEFAULT_SAVE_DIR = get_default_save_dir(BASE_DIR)


@dataclass
class AppConfig:
    hotkey_capture: str = "Ctrl+A"
    hotkey_collage: str = "Alt+P"
    hotkeys_enabled: bool = True
    save_dir: str = str(DEFAULT_SAVE_DIR)
    auto_scroll_wheel_delta: int = -360
    auto_scroll_interval_ms: int = 280
    scroll_poll_interval_ms: int = 110
    collage_padding: int = 24
    collage_gap: int = 16
    collage_radius: int = 12
    collage_shadow: bool = True
    collage_bg_color: str = "#FFFFFF"
    show_startup_toast: bool = True

    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        cfg_path = path or DEFAULT_CONFIG_PATH
        if cfg_path.exists():
            try:
                raw = json.loads(cfg_path.read_text(encoding="utf-8"))
                valid_fields = {f for f in cls.__dataclass_fields__}
                filtered = {k: v for k, v in raw.items() if k in valid_fields}
                return cls(**filtered)
            except Exception:
                pass
        cfg = cls()
        cfg.ensure_save_dir()
        return cfg

    def save(self, path: Path | None = None) -> None:
        cfg_path = path or DEFAULT_CONFIG_PATH
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def ensure_save_dir(self) -> Path:
        p = Path(self.save_dir)
        try:
            p.mkdir(parents=True, exist_ok=True)
            return p
        except Exception:
            fallback = Path.home() / "Pictures" / "SnapStitch"
            fallback.mkdir(parents=True, exist_ok=True)
            self.save_dir = str(fallback)
            return fallback
