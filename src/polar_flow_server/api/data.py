"""Comprehensive data API endpoints for all Polar data types."""

import json
from datetime import date, timedelta
from typing import Annotated, Any

from litestar import Router, get
from litestar.exceptions import NotFoundException
from litestar.openapi.spec import Example
from litestar.params import Parameter
from litestar.status_codes import HTTP_200_OK
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from polar_flow_server.api.validation import parse_path_date
from polar_flow_server.core.auth import per_user_api_key_guard
from polar_flow_server.models.activity import Activity
from polar_flow_server.models.activity_samples import ActivitySamples
from polar_flow_server.models.cardio_load import CardioLoad
from polar_flow_server.models.continuous_hr import ContinuousHeartRate
from polar_flow_server.models.ecg import ECG
from polar_flow_server.models.exercise import Exercise
from polar_flow_server.models.physical_info import PhysicalInfo
from polar_flow_server.models.recharge import NightlyRecharge
from polar_flow_server.models.sleepwise_alertness import SleepWiseAlertness
from polar_flow_server.models.sleepwise_bedtime import SleepWiseBedtime
from polar_flow_server.models.spo2 import SpO2
from polar_flow_server.models.temperature import BodyTemperature, SkinTemperature

# ==============================================================================
# Activity Endpoints
# ==============================================================================


@get("/users/{user_id:str}/activity", status_code=HTTP_200_OK)
async def get_activity_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=30, ge=1, le=365)] = 30,
) -> list[dict[str, Any]]:
    """Get daily activity data for a user.

    Returns steps, calories, active time, and distance for each day.
    """
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(Activity)
        .where(Activity.user_id == user_id)
        .where(Activity.date >= since_date)
        .order_by(Activity.date.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "date": str(r.date),
            "steps": r.steps,
            "calories_active": r.calories_active,
            "calories_total": r.calories_total,
            "distance_km": round(r.distance_meters / 1000, 2) if r.distance_meters else None,
            "active_minutes": round(r.active_time_seconds / 60, 1)
            if r.active_time_seconds
            else None,
            "activity_score": r.activity_score,
        }
        for r in records
    ]


@get("/users/{user_id:str}/activity/{target_date:str}", status_code=HTTP_200_OK)
async def get_activity_by_date(
    user_id: str,
    target_date: Annotated[
        str,
        Parameter(
            description="Date to retrieve activity data for (YYYY-MM-DD format)",
            pattern=r"^\d{4}-\d{2}-\d{2}$",
            examples=[
                Example(value="2026-01-20", summary="Today"),
                Example(value="2026-01-15", summary="Last week"),
            ],
        ),
    ],
    session: AsyncSession,
) -> dict[str, Any]:
    """Get activity data for a specific date."""
    stmt = select(Activity).where(
        Activity.user_id == user_id,
        Activity.date == parse_path_date(target_date),
    )
    result = await session.execute(stmt)
    r = result.scalar_one_or_none()

    if not r:
        raise NotFoundException(detail=f"No activity data for {target_date}")

    return {
        "date": str(r.date),
        "steps": r.steps,
        "calories_active": r.calories_active,
        "calories_total": r.calories_total,
        "distance_meters": r.distance_meters,
        "active_time_seconds": r.active_time_seconds,
        "activity_score": r.activity_score,
        "inactivity_alerts": r.inactivity_alerts,
    }


# ==============================================================================
# Nightly Recharge (HRV) Endpoints
# ==============================================================================


@get("/users/{user_id:str}/recharge", status_code=HTTP_200_OK)
async def get_recharge_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=30, ge=1, le=365)] = 30,
) -> list[dict[str, Any]]:
    """Get nightly recharge data (HRV, ANS charge, recovery status)."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(NightlyRecharge)
        .where(NightlyRecharge.user_id == user_id)
        .where(NightlyRecharge.date >= since_date)
        .order_by(NightlyRecharge.date.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "date": str(r.date),
            "hrv_avg": r.hrv_avg,
            "ans_charge": r.ans_charge,
            "ans_charge_status": r.ans_charge_status,
            "breathing_rate_avg": r.breathing_rate_avg,
            "heart_rate_avg": r.heart_rate_avg,
            "nightly_recharge_status": r.nightly_recharge_status,
            "beat_to_beat_avg": r.beat_to_beat_avg,
        }
        for r in records
    ]


# ==============================================================================
# Physical Info Endpoints
# ==============================================================================


@get("/users/{user_id:str}/physical-info", status_code=HTTP_200_OK)
async def get_physical_info(
    user_id: str,
    session: AsyncSession,
) -> dict[str, Any] | None:
    """Get the user's current physical information (VO2 max, HR thresholds, weight).

    Returns the most recent snapshot, plus a short history of older
    snapshots so weight / VO2 max changes over time are visible.
    """
    stmt = (
        select(PhysicalInfo)
        .where(PhysicalInfo.user_id == user_id)
        .order_by(PhysicalInfo.recorded_at.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    if not records:
        return None

    def _serialize(r: PhysicalInfo) -> dict[str, Any]:
        return {
            "recorded_at": r.recorded_at.isoformat(),
            "weight_kg": r.weight_kg,
            "height_cm": r.height_cm,
            "maximum_heart_rate": r.maximum_heart_rate,
            "resting_heart_rate": r.resting_heart_rate,
            "aerobic_threshold": r.aerobic_threshold,
            "anaerobic_threshold": r.anaerobic_threshold,
            "vo2_max": r.vo2_max,
            "weight_source": r.weight_source,
            "training_background": r.training_background,
            "typical_day": r.typical_day,
            "sleep_goal_hours": (r.sleep_goal_seconds / 3600 if r.sleep_goal_seconds else None),
        }

    return {
        **_serialize(records[0]),
        "history": [_serialize(r) for r in records[1:11]],
    }


# ==============================================================================
# Cardio Load Endpoints
# ==============================================================================


@get("/users/{user_id:str}/cardio-load", status_code=HTTP_200_OK)
async def get_cardio_load_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=30, ge=1, le=365)] = 30,
) -> list[dict[str, Any]]:
    """Get cardio load data (strain, tolerance, load ratio)."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(CardioLoad)
        .where(CardioLoad.user_id == user_id)
        .where(CardioLoad.date >= since_date)
        .order_by(CardioLoad.date.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "date": str(r.date),
            "strain": r.strain,
            "tolerance": r.tolerance,
            "cardio_load": r.cardio_load,
            "cardio_load_ratio": round(r.cardio_load_ratio, 2) if r.cardio_load_ratio else None,
            "cardio_load_status": r.cardio_load_status,
        }
        for r in records
    ]


# ==============================================================================
# Heart Rate Endpoints
# ==============================================================================


@get("/users/{user_id:str}/heart-rate", status_code=HTTP_200_OK)
async def get_heart_rate_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=30, ge=1, le=365)] = 30,
) -> list[dict[str, Any]]:
    """Get daily heart rate summaries (min/avg/max)."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(ContinuousHeartRate)
        .where(ContinuousHeartRate.user_id == user_id)
        .where(ContinuousHeartRate.date >= since_date)
        .order_by(ContinuousHeartRate.date.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "date": str(r.date),
            "hr_min": r.hr_min,
            "hr_avg": r.hr_avg,
            "hr_max": r.hr_max,
            "sample_count": r.sample_count,
        }
        for r in records
    ]


@get("/users/{user_id:str}/heart-rate/{target_date:str}/samples", status_code=HTTP_200_OK)
async def get_heart_rate_samples(
    user_id: str,
    target_date: Annotated[
        str,
        Parameter(
            description="Date to retrieve heart rate samples for (YYYY-MM-DD format)",
            pattern=r"^\d{4}-\d{2}-\d{2}$",
        ),
    ],
    session: AsyncSession,
) -> dict[str, Any]:
    """Get a day's continuous heart rate samples (~5-minute intervals).

    Each sample carries a `sample_time` and a `heart_rate` in bpm;
    zero/no-signal samples were excluded at sync time.
    """
    stmt = select(ContinuousHeartRate).where(
        ContinuousHeartRate.user_id == user_id,
        ContinuousHeartRate.date == parse_path_date(target_date),
    )
    result = await session.execute(stmt)
    r = result.scalar_one_or_none()

    if not r:
        raise NotFoundException(detail=f"No heart rate data for {target_date}")
    if not r.samples_json:
        raise NotFoundException(detail=f"Heart rate data for {target_date} has no samples")

    return {
        "date": str(r.date),
        "hr_min": r.hr_min,
        "hr_avg": r.hr_avg,
        "hr_max": r.hr_max,
        "sample_count": r.sample_count,
        "samples": json.loads(r.samples_json),
    }


# ==============================================================================
# Exercise Endpoints
# ==============================================================================


@get("/users/{user_id:str}/exercises", status_code=HTTP_200_OK)
async def get_exercises_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=30, ge=1, le=365)] = 30,
) -> list[dict[str, Any]]:
    """Get exercise/workout history."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(Exercise)
        .where(Exercise.user_id == user_id)
        .where(Exercise.start_time >= since_date)
        .order_by(Exercise.start_time.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "id": r.id,
            "polar_exercise_id": r.polar_exercise_id,
            "start_time": str(r.start_time),
            "sport": r.sport,
            "duration_minutes": round(r.duration_seconds / 60, 1) if r.duration_seconds else None,
            "distance_km": round(r.distance_meters / 1000, 2) if r.distance_meters else None,
            "calories": r.calories,
            "average_heart_rate": r.average_heart_rate,
            "max_heart_rate": r.max_heart_rate,
            "training_load": r.training_load,
        }
        for r in records
    ]


@get("/users/{user_id:str}/exercises/{exercise_id:str}", status_code=HTTP_200_OK)
async def get_exercise_detail(
    user_id: str,
    exercise_id: Annotated[
        str,
        Parameter(
            description="Exercise ID (from the exercises list endpoint)",
            examples=[
                Example(
                    value="9f2b8e4a-1c3d-4e5f-8a6b-7c8d9e0f1a2b",
                    summary="Exercise ID from the list endpoint",
                ),
            ],
        ),
    ],
    session: AsyncSession,
) -> dict[str, Any]:
    """Get detailed exercise data."""
    stmt = select(Exercise).where(
        Exercise.user_id == user_id,
        Exercise.id == exercise_id,
    )
    result = await session.execute(stmt)
    r = result.scalar_one_or_none()

    if not r:
        raise NotFoundException(detail=f"Exercise {exercise_id} not found")

    return {
        "id": r.id,
        "polar_exercise_id": r.polar_exercise_id,
        "start_time": str(r.start_time),
        "sport": r.sport,
        "duration_seconds": r.duration_seconds,
        "distance_meters": r.distance_meters,
        "calories": r.calories,
        "average_heart_rate": r.average_heart_rate,
        "max_heart_rate": r.max_heart_rate,
        "average_speed_mps": r.average_speed_mps,
        "max_speed_mps": r.max_speed_mps,
        "average_cadence": r.average_cadence,
        "max_cadence": r.max_cadence,
        "average_power": r.average_power,
        "max_power": r.max_power,
        "training_load": r.training_load,
        "ascent_meters": r.ascent_meters,
        "descent_meters": r.descent_meters,
        "notes": r.notes,
        "running_index": r.running_index,
        "training_load_pro": (
            json.loads(r.training_load_pro_json) if r.training_load_pro_json else None
        ),
        "heart_rate_zones": (
            json.loads(r.heart_rate_zones_json) if r.heart_rate_zones_json else None
        ),
        "has_samples": r.samples_json is not None,
        "has_route_data": r.route_json is not None,
    }


@get("/users/{user_id:str}/exercises/{exercise_id:str}/samples", status_code=HTTP_200_OK)
async def get_exercise_samples(
    user_id: str,
    exercise_id: str,
    session: AsyncSession,
) -> dict[str, Any]:
    """Get an exercise's raw sample series (HR, speed, cadence, altitude, ...).

    Each series has a sample_type, recording_rate (seconds between samples),
    and the values list.
    """
    stmt = select(Exercise).where(
        Exercise.user_id == user_id,
        Exercise.id == exercise_id,
    )
    result = await session.execute(stmt)
    r = result.scalar_one_or_none()

    if not r:
        raise NotFoundException(detail=f"Exercise {exercise_id} not found")
    if not r.samples_json:
        raise NotFoundException(detail=f"Exercise {exercise_id} has no sample data")

    return {
        "exercise_id": r.id,
        "sport": r.sport,
        "start_time": str(r.start_time),
        "samples": json.loads(r.samples_json),
    }


@get("/users/{user_id:str}/exercises/{exercise_id:str}/route", status_code=HTTP_200_OK)
async def get_exercise_route(
    user_id: str,
    exercise_id: str,
    session: AsyncSession,
) -> dict[str, Any]:
    """Get an exercise's GPS route as structured points.

    Each point has latitude, longitude, time offset from exercise start
    (ISO 8601 duration), satellites, and fix quality.
    """
    stmt = select(Exercise).where(
        Exercise.user_id == user_id,
        Exercise.id == exercise_id,
    )
    result = await session.execute(stmt)
    r = result.scalar_one_or_none()

    if not r:
        raise NotFoundException(detail=f"Exercise {exercise_id} not found")
    if not r.route_json:
        raise NotFoundException(detail=f"Exercise {exercise_id} has no route data")

    points = json.loads(r.route_json)
    return {
        "exercise_id": r.id,
        "sport": r.sport,
        "start_time": str(r.start_time),
        "point_count": len(points),
        "route": points,
    }


# ==============================================================================
# SleepWise Endpoints
# ==============================================================================


@get("/users/{user_id:str}/sleepwise/alertness", status_code=HTTP_200_OK)
async def get_alertness_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=7, ge=1, le=30)] = 7,
) -> list[dict[str, Any]]:
    """Get SleepWise alertness predictions."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(SleepWiseAlertness)
        .where(SleepWiseAlertness.user_id == user_id)
        .where(SleepWiseAlertness.period_start_time >= since_date)
        .order_by(SleepWiseAlertness.period_start_time.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "period_start_time": str(r.period_start_time),
            "period_end_time": str(r.period_end_time),
            "grade": r.grade,
            "grade_classification": r.grade_classification,
        }
        for r in records
    ]


@get("/users/{user_id:str}/sleepwise/bedtime", status_code=HTTP_200_OK)
async def get_bedtime_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=7, ge=1, le=30)] = 7,
) -> list[dict[str, Any]]:
    """Get SleepWise circadian bedtime recommendations."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(SleepWiseBedtime)
        .where(SleepWiseBedtime.user_id == user_id)
        .where(SleepWiseBedtime.period_start_time >= since_date)
        .order_by(SleepWiseBedtime.period_start_time.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "period_start_time": str(r.period_start_time),
            "period_end_time": str(r.period_end_time),
            "preferred_sleep_start": str(r.preferred_sleep_start),
            "preferred_sleep_end": str(r.preferred_sleep_end),
            "sleep_gate_start": str(r.sleep_gate_start),
            "sleep_gate_end": str(r.sleep_gate_end),
            "quality": r.quality,
        }
        for r in records
    ]


# ==============================================================================
# Activity Samples Endpoints
# ==============================================================================


@get("/users/{user_id:str}/activity-samples", status_code=HTTP_200_OK)
async def get_activity_samples_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=7, ge=1, le=30)] = 7,
) -> list[dict[str, Any]]:
    """Get minute-by-minute activity samples."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(ActivitySamples)
        .where(ActivitySamples.user_id == user_id)
        .where(ActivitySamples.date >= since_date)
        .order_by(ActivitySamples.date.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "date": str(r.date),
            "sample_count": r.sample_count,
            "total_steps": r.total_steps,
            "has_samples": r.samples_json is not None,
        }
        for r in records
    ]


@get("/users/{user_id:str}/activity-samples/{target_date:str}", status_code=HTTP_200_OK)
async def get_activity_samples_by_date(
    user_id: str,
    target_date: Annotated[
        str,
        Parameter(
            description="Date to retrieve activity samples for (YYYY-MM-DD format)",
            pattern=r"^\d{4}-\d{2}-\d{2}$",
        ),
    ],
    session: AsyncSession,
) -> dict[str, Any]:
    """Get a day's minute-by-minute step samples.

    `interval_ms` is the spacing between samples (60000 = 1 minute); each
    sample carries a timestamp and the steps recorded in that interval.
    """
    stmt = select(ActivitySamples).where(
        ActivitySamples.user_id == user_id,
        ActivitySamples.date == parse_path_date(target_date),
    )
    result = await session.execute(stmt)
    r = result.scalar_one_or_none()

    if not r:
        raise NotFoundException(detail=f"No activity samples for {target_date}")
    if not r.samples_json:
        raise NotFoundException(detail=f"Activity data for {target_date} has no samples")

    return {
        "date": str(r.date),
        "total_steps": r.total_steps,
        "interval_ms": r.interval_ms,
        "sample_count": r.sample_count,
        "samples": json.loads(r.samples_json),
    }


# ==============================================================================
# Biosensing Endpoints (SpO2, ECG, Temperature)
# ==============================================================================


@get("/users/{user_id:str}/spo2", status_code=HTTP_200_OK)
async def get_spo2_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=30, ge=1, le=365)] = 30,
) -> list[dict[str, Any]]:
    """Get SpO2 (blood oxygen) measurements."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(SpO2)
        .where(SpO2.user_id == user_id)
        .where(SpO2.test_time >= since_date)
        .order_by(SpO2.test_time.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "test_time": str(r.test_time),
            "blood_oxygen_percent": r.blood_oxygen_percent,
            "spo2_class": r.spo2_class,
            "avg_heart_rate": r.avg_heart_rate,
            "hrv_ms": r.hrv_ms,
            "altitude_meters": r.altitude_meters,
        }
        for r in records
    ]


@get("/users/{user_id:str}/ecg", status_code=HTTP_200_OK)
async def get_ecg_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=30, ge=1, le=365)] = 30,
) -> list[dict[str, Any]]:
    """Get ECG measurement summaries."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(ECG)
        .where(ECG.user_id == user_id)
        .where(ECG.test_time >= since_date)
        .order_by(ECG.test_time.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "id": r.id,
            "test_time": str(r.test_time),
            "avg_heart_rate": r.avg_heart_rate,
            "hrv_ms": r.hrv_ms,
            "hrv_level": r.hrv_level,
            "rri_ms": r.rri_ms,
            "duration_seconds": r.duration_seconds,
            "sample_count": r.sample_count,
            "has_samples": r.samples_json is not None,
        }
        for r in records
    ]


@get("/users/{user_id:str}/ecg/{ecg_id:int}", status_code=HTTP_200_OK)
async def get_ecg_detail(
    user_id: str,
    ecg_id: int,
    session: AsyncSession,
) -> dict[str, Any]:
    """Get one ECG test's full detail including the waveform samples.

    `samples` is the raw ECG waveform; `quality` carries the per-segment
    quality measurements when the device recorded them.
    """
    stmt = select(ECG).where(
        ECG.user_id == user_id,
        ECG.id == ecg_id,
    )
    result = await session.execute(stmt)
    r = result.scalar_one_or_none()

    if not r:
        raise NotFoundException(detail=f"ECG test {ecg_id} not found")

    return {
        "id": r.id,
        "test_time": str(r.test_time),
        "device_id": r.device_id,
        "avg_heart_rate": r.avg_heart_rate,
        "hrv_ms": r.hrv_ms,
        "hrv_level": r.hrv_level,
        "rri_ms": r.rri_ms,
        "ptt_systolic_ms": r.ptt_systolic_ms,
        "ptt_diastolic_ms": r.ptt_diastolic_ms,
        "ptt_quality_index": r.ptt_quality_index,
        "duration_seconds": r.duration_seconds,
        "sample_count": r.sample_count,
        "samples": json.loads(r.samples_json) if r.samples_json else None,
        "quality": json.loads(r.quality_json) if r.quality_json else None,
    }


@get("/users/{user_id:str}/temperature/body", status_code=HTTP_200_OK)
async def get_body_temperature_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=30, ge=1, le=365)] = 30,
) -> list[dict[str, Any]]:
    """Get body temperature measurements."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(BodyTemperature)
        .where(BodyTemperature.user_id == user_id)
        .where(BodyTemperature.start_time >= since_date)
        .order_by(BodyTemperature.start_time.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "start_time": str(r.start_time),
            "end_time": str(r.end_time),
            "measurement_type": r.measurement_type,
            "sensor_location": r.sensor_location,
            "temp_min": r.temp_min,
            "temp_avg": r.temp_avg,
            "temp_max": r.temp_max,
            "sample_count": r.sample_count,
        }
        for r in records
    ]


@get("/users/{user_id:str}/temperature/skin", status_code=HTTP_200_OK)
async def get_skin_temperature_list(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=30, ge=1, le=365)] = 30,
) -> list[dict[str, Any]]:
    """Get skin temperature measurements."""
    since_date = date.today() - timedelta(days=days)
    stmt = (
        select(SkinTemperature)
        .where(SkinTemperature.user_id == user_id)
        .where(SkinTemperature.sleep_date >= since_date)
        .order_by(SkinTemperature.sleep_date.desc())
    )
    result = await session.execute(stmt)
    records = result.scalars().all()

    return [
        {
            "sleep_date": str(r.sleep_date),
            "temperature_celsius": r.temperature_celsius,
            "deviation_from_baseline": r.deviation_from_baseline,
            "is_elevated": r.is_elevated,
        }
        for r in records
    ]


# ==============================================================================
# Export Endpoints (CSV/JSON)
# ==============================================================================


@get("/users/{user_id:str}/export/summary", status_code=HTTP_200_OK)
async def export_summary(
    user_id: str,
    session: AsyncSession,
    days: Annotated[int, Parameter(query="days", default=30, ge=1, le=365)] = 30,
) -> dict[str, Any]:
    """Export summary of all data for a user.

    Returns counts and date ranges for all data types.
    Useful for generating export manifests.
    """
    since_date = date.today() - timedelta(days=days)

    # Get counts for all data types
    from sqlalchemy import func

    from polar_flow_server.models.sleep import Sleep

    counts: dict[str, int] = {}

    # Sleep
    stmt = select(func.count(Sleep.id)).where(Sleep.user_id == user_id, Sleep.date >= since_date)
    counts["sleep"] = (await session.execute(stmt)).scalar() or 0

    # Activity
    stmt = select(func.count(Activity.id)).where(
        Activity.user_id == user_id, Activity.date >= since_date
    )
    counts["activity"] = (await session.execute(stmt)).scalar() or 0

    # Recharge
    stmt = select(func.count(NightlyRecharge.id)).where(
        NightlyRecharge.user_id == user_id, NightlyRecharge.date >= since_date
    )
    counts["recharge"] = (await session.execute(stmt)).scalar() or 0

    # Cardio Load
    stmt = select(func.count(CardioLoad.id)).where(
        CardioLoad.user_id == user_id, CardioLoad.date >= since_date
    )
    counts["cardio_load"] = (await session.execute(stmt)).scalar() or 0

    # Heart Rate
    stmt = select(func.count(ContinuousHeartRate.id)).where(
        ContinuousHeartRate.user_id == user_id, ContinuousHeartRate.date >= since_date
    )
    counts["heart_rate"] = (await session.execute(stmt)).scalar() or 0

    # Exercises
    stmt = select(func.count(Exercise.id)).where(
        Exercise.user_id == user_id, Exercise.start_time >= since_date
    )
    counts["exercises"] = (await session.execute(stmt)).scalar() or 0

    return {
        "user_id": user_id,
        "days": days,
        "from_date": str(since_date),
        "to_date": str(date.today()),
        "record_counts": counts,
        "total_records": sum(counts.values()),
    }


# Router with all endpoints - protected by API key authentication
data_router = Router(
    path="/",
    guards=[per_user_api_key_guard],
    route_handlers=[
        # Activity
        get_activity_list,
        get_activity_by_date,
        # Recharge
        get_recharge_list,
        # Physical Info
        get_physical_info,
        # Cardio Load
        get_cardio_load_list,
        # Heart Rate
        get_heart_rate_list,
        get_heart_rate_samples,
        # Exercises
        get_exercises_list,
        get_exercise_detail,
        get_exercise_samples,
        get_exercise_route,
        # SleepWise
        get_alertness_list,
        get_bedtime_list,
        # Activity Samples
        get_activity_samples_list,
        get_activity_samples_by_date,
        # Biosensing
        get_spo2_list,
        get_ecg_list,
        get_ecg_detail,
        get_body_temperature_list,
        get_skin_temperature_list,
        # Export
        export_summary,
    ],
    tags=["Data"],
)
