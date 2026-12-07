#!/usr/bin/env python3
"""NoticiasIA — News Monitor for CyberSecurity & AI"""
import uvicorn
from src.config import load_config, get_config

if __name__ == "__main__":
    load_config()
    cfg = get_config()
    print(f"\n📰 NoticiasIA — CyberSecurity & AI News Monitor")
    print(f"🌐 http://{cfg.dashboard.host}:{cfg.dashboard.port}")
    print(f"📡 Auto-fetch: every {cfg.fetch_interval_minutes} min")
    print(f"🔔 Notifications: {', '.join(s.time for s in cfg.notification.schedules if s.enabled)}")
    print()
    uvicorn.run(
        "src.api.app:app",
        host=cfg.dashboard.host,
        port=cfg.dashboard.port,
        log_level="info",
    )
