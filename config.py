"""
DS2 Permadeath Mod — Configurazione
====================================
Gestisce tutte le impostazioni della mod.
"""

import os
import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    """Configurazione della mod Permadeath."""

    # Versione del gioco
    ds2_version: str = "sotfs"  # "sotfs" o "vanilla"

    # Nome processo
    process_name: str = "DarkSoulsII.exe"

    # Rilevamento morte
    capture_fps: int = 10
    consecutive_frames_required: int = 2
    screen_darkness_threshold: int = 50
    red_ratio_min: float = 0.005
    red_ratio_max: float = 0.35
    match_threshold: float = 0.70

    # Comportamento alla morte
    auto_backup: bool = True
    play_sound: bool = True
    show_notification: bool = True
    force_borderless: bool = False
    permadeath_active: bool = False

    # Directory
    backup_dir: str = ""

    def __post_init__(self):
        if not self.backup_dir:
            self.backup_dir = str(Path(__file__).parent / "backups")

    @property
    def save_filename(self) -> str:
        """Nome del file di salvataggio basato sulla versione del gioco."""
        if self.ds2_version == "sotfs":
            return "DS2SOFS0000.sl2"
        return "DARKSII0000.sl2"

    @property
    def save_base_dir(self) -> Path:
        """Directory base dei salvataggi DS2."""
        return Path(os.environ["APPDATA"]) / "DarkSoulsII"

    @property
    def config_path(self) -> Path:
        """Path del file di configurazione."""
        return Path(__file__).parent / "config.json"

    def save_config(self) -> None:
        """Salva la configurazione su file JSON."""
        data = {
            "ds2_version": self.ds2_version,
            "capture_fps": self.capture_fps,
            "consecutive_frames_required": self.consecutive_frames_required,
            "screen_darkness_threshold": self.screen_darkness_threshold,
            "red_ratio_min": self.red_ratio_min,
            "red_ratio_max": self.red_ratio_max,
            "match_threshold": self.match_threshold,
            "auto_backup": self.auto_backup,
            "play_sound": self.play_sound,
            "show_notification": self.show_notification,
            "backup_dir": self.backup_dir,
            "force_borderless": self.force_borderless,
            "permadeath_active": self.permadeath_active,
        }
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    @classmethod
    def load(cls) -> "Config":
        """Carica la configurazione da file JSON, o crea una nuova."""
        config_path = Path(__file__).parent / "config.json"
        if config_path.exists():
            try:
                with open(config_path, encoding="utf-8") as f:
                    data = json.load(f)
                return cls(**{k: v for k, v in data.items()
                             if k in cls.__dataclass_fields__})
            except (json.JSONDecodeError, TypeError):
                pass
        return cls()
