"""Read-only queries for processed readings and preprocessing statistics.

Nothing here writes to the database.
"""
from sqlalchemy import func

from database.db import db
from models import AirQualityReading, FilterState, ProcessedReading

QUALITY_STATUSES = ("good", "suspect", "degraded", "poor")


def get_processed_history(sensor_id=None, start_time=None, end_time=None,
                          page=1, per_page=50, order="desc", quality_status=None):
    """A page of processed readings (Flask-SQLAlchemy Pagination object)."""
    query = ProcessedReading.query
    if sensor_id:
        query = query.filter(ProcessedReading.sensor_id == sensor_id)
    if start_time:
        query = query.filter(ProcessedReading.timestamp >= start_time)
    if end_time:
        query = query.filter(ProcessedReading.timestamp <= end_time)
    if quality_status:
        query = query.filter(ProcessedReading.quality_status == quality_status)

    if order == "asc":
        ordering = (ProcessedReading.timestamp.asc(), ProcessedReading.id.asc())
    else:
        ordering = (ProcessedReading.timestamp.desc(), ProcessedReading.id.desc())
    return query.order_by(*ordering).paginate(page=page, per_page=per_page, error_out=False)


def get_latest_processed_per_sensor(sensor_id=None):
    """The newest processed reading of every sensor that has one."""
    newest = db.session.query(
        ProcessedReading.sensor_id.label("sensor_id"),
        func.max(ProcessedReading.timestamp).label("max_timestamp"),
    )
    if sensor_id:
        newest = newest.filter(ProcessedReading.sensor_id == sensor_id)
    newest = newest.group_by(ProcessedReading.sensor_id).subquery()

    return (
        ProcessedReading.query.join(
            newest,
            (ProcessedReading.sensor_id == newest.c.sensor_id)
            & (ProcessedReading.timestamp == newest.c.max_timestamp),
        )
        .order_by(ProcessedReading.sensor_id)
        .all()
    )


def get_processing_stats(sensor_id=None):
    """Counts that describe how far preprocessing has got."""
    raw_q = db.session.query(func.count(AirQualityReading.id))
    proc_q = db.session.query(func.count(ProcessedReading.id))
    if sensor_id:
        raw_q = raw_q.filter(AirQualityReading.sensor_id == sensor_id)
        proc_q = proc_q.filter(ProcessedReading.sensor_id == sensor_id)
    raw_total = raw_q.scalar() or 0
    processed_total = proc_q.scalar() or 0

    status_q = db.session.query(ProcessedReading.quality_status, func.count())
    per_sensor_q = db.session.query(ProcessedReading.sensor_id, func.count())
    if sensor_id:
        status_q = status_q.filter(ProcessedReading.sensor_id == sensor_id)
        per_sensor_q = per_sensor_q.filter(ProcessedReading.sensor_id == sensor_id)
    by_status = {s: 0 for s in QUALITY_STATUSES}
    by_status.update(dict(status_q.group_by(ProcessedReading.quality_status).all()))
    per_sensor = dict(per_sensor_q.group_by(ProcessedReading.sensor_id).all())

    last_run = db.session.query(func.max(ProcessedReading.processing_timestamp))
    last_ts = db.session.query(func.max(ProcessedReading.timestamp))
    if sensor_id:
        last_run = last_run.filter(ProcessedReading.sensor_id == sensor_id)
        last_ts = last_ts.filter(ProcessedReading.sensor_id == sensor_id)
    last_run, last_ts = last_run.scalar(), last_ts.scalar()

    states_q = db.session.query(func.count(FilterState.id))
    if sensor_id:
        states_q = states_q.filter(FilterState.sensor_id == sensor_id)

    def iso(dt):
        return dt.isoformat() + "Z" if dt else None

    return {
        "raw_total": raw_total,
        "processed_total": processed_total,
        "unprocessed": raw_total - processed_total,
        "by_quality_status": by_status,
        "processed_per_sensor": per_sensor,
        "filter_states": states_q.scalar() or 0,
        "last_processing_time": iso(last_run),
        "last_processed_reading_time": iso(last_ts),
    }