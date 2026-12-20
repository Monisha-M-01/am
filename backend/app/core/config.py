"""Application settings loaded from environment variables / .env file."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Typed configuration for the Ambulance Green Corridor backend."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Ambulance Green Corridor"
    app_version: str = "1.0.0"

    # Server
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Eclipse SUMO & TraCI
    sumo_home: str = Field(default_factory=lambda: os.environ.get("SUMO_HOME", ""))
    sumo_binary: str = "sumo"
    sumo_step_length: float = 1.0
    simulation_tick_delay_sec: float = 0.25
    sumo_default_scenario: str = "city_corridor_green_wave"
    simulation_dir: str = "simulation"

    # Green Corridor preemption controller safety parameters
    preemption_enabled: bool = True
    preemption_lookahead_meters: float = 300.0
    preemption_min_green_sec: float = 6.0
    preemption_yellow_interval_sec: float = 3.0
    preemption_all_red_clearance_sec: float = 2.0
    preemption_pedestrian_clearance_sec: float = 3.0
    preemption_emergency_green_duration_sec: float = 18.0
    preemption_max_priority_duration_sec: float = 45.0
    preemption_hold_buffer_sec: float = 3.0
    preemption_clearance_distance_m: float = 25.0
    pickup_duration_sec: float = 8.0
    driver_alert_radius_meters: float = 150.0
    driver_alert_cooldown_sec: float = 30.0
    ambulance_type_id: str = "ambulance"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def simulation_path(self) -> Path:
        raw = Path(self.simulation_dir)
        return raw if raw.is_absolute() else (PROJECT_ROOT / raw).resolve()

    @property
    def network_file(self) -> Path:
        return self.simulation_path / "networks" / "corridor.net.xml"

    @property
    def scenarios_catalog_file(self) -> Path:
        return self.simulation_path / "scenarios" / "scenarios.json"

    @property
    def signal_config_file(self) -> Path:
        return self.simulation_path / "signals" / "signal_config.json"

    def resolve_sumo_home(self) -> Path | None:
        candidates: list[Path] = []
        if self.sumo_home:
            candidates.append(Path(self.sumo_home))
        env_home = os.environ.get("SUMO_HOME")
        if env_home:
            candidates.append(Path(env_home))
        candidates.extend(
            [
                Path(r"C:\Program Files\SUMO"),
                Path(r"C:\Program Files (x86)\Eclipse\Sumo"),
                Path("/usr/share/sumo"),
                Path("/opt/homebrew/share/sumo"),
            ]
        )
        for candidate in candidates:
            if candidate.exists() and (candidate / "tools").exists():
                return candidate
        return None

    def resolve_sumo_binary(self) -> str | None:
        found = shutil.which(self.sumo_binary)
        if found:
            return found
        home = self.resolve_sumo_home()
        if home is not None:
            for name in (self.sumo_binary, f"{self.sumo_binary}.exe"):
                candidate = home / "bin" / name
                if candidate.exists():
                    return str(candidate)
        return None

    def ensure_sumo_tools_on_path(self) -> Path | None:
        home = self.resolve_sumo_home()
        if home is not None:
            tools_dir = home / "tools"
            if tools_dir.exists() and str(tools_dir) not in sys.path:
                sys.path.append(str(tools_dir))
            os.environ.setdefault("SUMO_HOME", str(home))
        return home


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
