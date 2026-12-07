from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel


class FeedEntry(BaseModel):
    name: str
    url: str
    icon: str = "📰"


class DashboardConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8500


class ScheduleEntry(BaseModel):
    time: str = "09:00"
    enabled: bool = True


class NotificationConfig(BaseModel):
    enabled: bool = True
    schedules: list[ScheduleEntry] = [ScheduleEntry()]


class AppConfig(BaseModel):
    dashboard: DashboardConfig = DashboardConfig()
    fetch_interval_minutes: int = 30
    notification: NotificationConfig = NotificationConfig()
    feeds: dict[str, list[FeedEntry]] = {}


_config: AppConfig | None = None


def load_config(path: str | None = None) -> AppConfig:
    global _config
    if path is None:
        path = Path(__file__).parent.parent / "config.yaml"
    else:
        path = Path(path)

    data = {}
    if path.exists():
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

    _config = AppConfig(**data)
    return _config


def get_config() -> AppConfig:
    global _config
    if _config is None:
        return load_config()
    return _config


def save_config(cfg: AppConfig, path: str | None = None) -> None:
    if path is None:
        path = Path(__file__).parent.parent / "config.yaml"
    else:
        path = Path(path)

    data = cfg.model_dump()
    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
