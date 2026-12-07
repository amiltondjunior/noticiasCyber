from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
    Text,
    create_engine,
    desc,
    func,
)
from sqlalchemy.orm import Session, declarative_base, sessionmaker

logger = logging.getLogger(__name__)

Base = declarative_base()
_engine = None
_SessionLocal = None

DB_PATH = Path(__file__).parent.parent / "data" / "noticias.db"


class Article(Base):
    __tablename__ = "articles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guid = Column(String(500), unique=True, nullable=False, index=True)
    title = Column(String(500), nullable=False)
    summary = Column(Text, default="")
    url = Column(String(1000), nullable=False)
    source_name = Column(String(200), nullable=False)
    source_icon = Column(String(10), default="📰")
    category = Column(String(50), nullable=False, index=True)
    published_at = Column(DateTime, nullable=True)
    fetched_at = Column(DateTime, default=datetime.utcnow)
    is_read = Column(Boolean, default=False)
    is_favorite = Column(Boolean, default=False)
    image_url = Column(String(1000), default="")


class NotificationLog(Base):
    __tablename__ = "notification_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    sent_at = Column(DateTime, default=datetime.utcnow)
    article_count = Column(Integer, default=0)
    schedule_time = Column(String(10), default="")


def get_engine():
    global _engine, _SessionLocal
    if _engine is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(f"sqlite:///{DB_PATH}", echo=False)
        Base.metadata.create_all(_engine)
        _SessionLocal = sessionmaker(bind=_engine)
    return _engine


def get_session() -> Session:
    get_engine()
    return _SessionLocal()


def upsert_article(session: Session, article: dict) -> bool:
    existing = session.query(Article).filter_by(guid=article["guid"]).first()
    if existing:
        return False
    session.add(Article(**article))
    session.commit()
    return True


def get_articles(
    session: Session,
    category: str | None = None,
    source: str | None = None,
    only_unread: bool = False,
    only_favorites: bool = False,
    search: str | None = None,
    page: int = 1,
    page_size: int = 30,
    days: int | None = None,
) -> tuple[list[Article], int]:
    q = session.query(Article)

    if category:
        q = q.filter(Article.category == category)
    if source:
        q = q.filter(Article.source_name == source)
    if only_unread:
        q = q.filter(Article.is_read == False)
    if only_favorites:
        q = q.filter(Article.is_favorite == True)
    if search:
        term = f"%{search}%"
        q = q.filter((Article.title.ilike(term)) | (Article.summary.ilike(term)))
    if days:
        cutoff = datetime.utcnow() - timedelta(days=days)
        q = q.filter(Article.published_at >= cutoff)

    total = q.count()
    articles = (
        q.order_by(desc(Article.published_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return articles, total


def mark_read(session: Session, article_id: int) -> None:
    art = session.query(Article).get(article_id)
    if art:
        art.is_read = True
        session.commit()


def mark_all_read(session: Session, category: str | None = None) -> int:
    q = session.query(Article).filter(Article.is_read == False)
    if category:
        q = q.filter(Article.category == category)
    count = q.update({Article.is_read: True})
    session.commit()
    return count


def toggle_favorite(session: Session, article_id: int) -> bool:
    art = session.query(Article).get(article_id)
    if art:
        art.is_favorite = not art.is_favorite
        session.commit()
        return art.is_favorite
    return False


def count_unread(session: Session, category: str | None = None) -> int:
    q = session.query(func.count(Article.id)).filter(Article.is_read == False)
    if category:
        q = q.filter(Article.category == category)
    return q.scalar() or 0


def get_sources(session: Session) -> list[dict]:
    rows = (
        session.query(
            Article.source_name,
            Article.source_icon,
            Article.category,
            func.count(Article.id),
        )
        .group_by(Article.source_name, Article.source_icon, Article.category)
        .all()
    )
    return [
        {"name": r[0], "icon": r[1], "category": r[2], "count": r[3]}
        for r in rows
    ]


def get_today_articles(session: Session) -> list[Article]:
    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        session.query(Article)
        .filter(Article.fetched_at >= today)
        .order_by(desc(Article.published_at))
        .all()
    )


def log_notification(session: Session, count: int, schedule_time: str) -> None:
    session.add(NotificationLog(article_count=count, schedule_time=schedule_time))
    session.commit()
