"""Celery tasks for the Kids Studio (separate module; registered via celery_app include)."""

from app.kidsniche import pipeline
from app.workers.celery_app import celery_app


@celery_app.task(name="kids.stage", acks_late=True, soft_time_limit=4 * 3600, time_limit=4 * 3600 + 60)
def kids_stage(episode_id: str, stage: str, redo: bool = False, only: list[str] | None = None) -> None:
    pipeline.run_stage(episode_id, stage, redo, only)


@celery_app.task(name="kids.shorts", acks_late=True, soft_time_limit=3600, time_limit=3660)
def kids_shorts(episode_id: str) -> None:
    pipeline.make_shorts(episode_id)


@celery_app.task(name="kids.thumbs", acks_late=True, soft_time_limit=1800, time_limit=1860)
def kids_thumbs(episode_id: str) -> None:
    pipeline.remake_thumbnails(episode_id)
