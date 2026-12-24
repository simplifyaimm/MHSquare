"""Celery tasks for Story Studio (registered via celery_app include)."""

from app.storystudio import pipeline
from app.workers.celery_app import celery_app


@celery_app.task(name="story.stage", acks_late=True, soft_time_limit=4 * 3600, time_limit=4 * 3600 + 60)
def story_stage(story_id: str, stage: str, only: list[str] | None = None, resume: bool = False) -> None:
    pipeline.run_stage(story_id, stage, only, resume)


@celery_app.task(name="story.batch_poll", acks_late=False, soft_time_limit=900, time_limit=960)
def story_batch_poll(story_id: str) -> None:
    pipeline.poll_batch(story_id)


@celery_app.task(name="story.survey", acks_late=False, soft_time_limit=1800, time_limit=1860)
def story_survey() -> None:
    from app.storystudio import casting

    casting.survey()


@celery_app.task(name="story.blind_test", acks_late=False, soft_time_limit=1800, time_limit=1860)
def story_blind_test(channel: str, test_id: str) -> None:
    from app.storystudio import blindtest

    blindtest.run(channel, test_id)
