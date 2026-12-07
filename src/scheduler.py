"""Scheduler for periodic feed fetching and notifications."""
from __future__ import annotations

import logging
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .config import get_config
from .database import count_unread, get_session, get_today_articles, log_notification
from .fetcher import fetch_all_feeds

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def _send_digest(schedule_time: str) -> None:
    logger.info(f"Sending digest for schedule {schedule_time}...")
    session = get_session()
    try:
        articles = get_today_articles(session)
        if not articles:
            logger.info("No articles today, skipping notification.")
            return

        cyber = [a for a in articles if a.category == "cybersecurity" and not a.is_read]
        ai = [a for a in articles if a.category == "ai" and not a.is_read]

        title = f"📰 NoticiasIA — {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        body_parts = []
        if cyber:
            body_parts.append(f"🔒 {len(cyber)} notícia(s) de Segurança")
        if ai:
            body_parts.append(f"🤖 {len(ai)} notícia(s) de IA")
        if not body_parts:
            body_parts.append("Nenhuma notícia nova não lida.")

        body = " | ".join(body_parts)

        try:
            from plyer import notification as plyer_notif
            plyer_notif.notify(
                title=title,
                message=body,
                app_name="NoticiasIA",
                timeout=15,
            )
            logger.info(f"Desktop notification sent: {body}")
        except Exception as e:
            logger.warning(f"Desktop notification failed: {e}")

        log_notification(session, len(articles), schedule_time)
    finally:
        session.close()


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    config = get_config()

    _scheduler = BackgroundScheduler()

    _scheduler.add_job(
        fetch_all_feeds,
        trigger=IntervalTrigger(minutes=config.fetch_interval_minutes),
        id="feed_fetch",
        name=f"Fetch feeds (every {config.fetch_interval_minutes}min)",
        replace_existing=True,
    )

    if config.notification.enabled:
        for i, sched in enumerate(config.notification.schedules):
            if not sched.enabled:
                continue
            parts = sched.time.split(":")
            hour, minute = int(parts[0]), int(parts[1])
            _scheduler.add_job(
                _send_digest,
                trigger=CronTrigger(hour=hour, minute=minute),
                id=f"digest_{i}",
                name=f"Daily digest at {sched.time}",
                replace_existing=True,
                args=[sched.time],
            )
            logger.info(f"Notification scheduled at {sched.time}")

    _scheduler.start()
    logger.info(
        f"Scheduler started: fetching every {config.fetch_interval_minutes}min"
    )
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")


def get_scheduler() -> BackgroundScheduler | None:
    return _scheduler


def update_notification_schedules(schedules: list[dict]) -> None:
    global _scheduler
    if not _scheduler:
        return

    for job in _scheduler.get_jobs():
        if job.id.startswith("digest_"):
            _scheduler.remove_job(job.id)

    for i, sched in enumerate(schedules):
        if not sched.get("enabled", True):
            continue
        parts = sched["time"].split(":")
        hour, minute = int(parts[0]), int(parts[1])
        _scheduler.add_job(
            _send_digest,
            trigger=CronTrigger(hour=hour, minute=minute),
            id=f"digest_{i}",
            name=f"Daily digest at {sched['time']}",
            replace_existing=True,
            args=[sched["time"]],
        )
        logger.info(f"Notification rescheduled at {sched['time']}")
