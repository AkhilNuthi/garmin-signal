"""Anonymised payloads mirroring the real Garmin Personal API shapes (no IDs, names or GPS)."""
from __future__ import annotations

import copy

SUMMARY = {
    "calendarDate": "2026-11-01",
    "userProfilePK": 999,
    "movement": {"steps": {"goal": 9140, "value": 6413, "distanceInMeters": 5518.0},
                 "floorsAscended": {"goal": 10, "value": 5, "distanceInMeters": 16.56}},
    "heartRate": {"minValue": 42, "maxValue": 173, "restingValue": 43},
    "stress": {"avgLevel": 20, "maxLevel": 82, "qualifier": "calm"},
    "calories": {"burnedResting": 1784, "burnedActive": 707, "burnedTotal": 2491},
    "intensityMinutes": {"goal": 150, "moderate": 22, "vigorous": 61},
    "bodyBattery": {"minValue": 5, "maxValue": 82, "chargedValue": 84, "drainedValue": 55, "latestValue": 34},
    "respiration": {"avgValue": 14},
}
SLEEP = {
    "calendarDate": "2026-11-01",
    "sleepTimeSeconds": 24960, "deepSleepSeconds": 4200, "lightSleepSeconds": 15000, "remSleepSeconds": 5760, "awakeSleepSeconds": 600,
    "sleepScores": {"overall": {"value": 76, "qualifierKey": "FAIR"}},
    "sleepNeed": {"baseline": 480, "actual": 540, "userProfilePk": 999},
    "averageSpO2Value": 95, "averageRespirationValue": 13.5,
    "status": "SLEPT",
}
HRV = {
    "calendarDate": "2026-11-01", "lastNightAvg": 92, "weeklyAvg": 86,
    "baseline": {"lowUpper": 80, "balancedLow": 83, "balancedUpper": 97}, "status": "BALANCED",
}
BODY_BATTERY = {"date": "2026-11-01", "charged": 84, "drained": 55}
STEPS_STATS = {"calendarDate": "2026-11-01", "totalSteps": 6413, "stepGoal": 9140, "totalDistance": 5518}
VO2MAX = {"generic": {"calendarDate": "2026-11-01", "vo2MaxPreciseValue": 51.3, "vo2MaxValue": 51}}

ACTIVITY_RUN = {
    "activityId": 101, "activityName": "Morning Run", "activityType": {"typeKey": "running"},
    "startTimeLocal": "2026-11-01 06:12:00", "duration": 1830.5, "distance": 5210.0, "averageHR": 152, "maxHR": 176,
    "averageSpeed": 2.85, "maxSpeed": 4.1, "calories": 410, "aerobicTrainingEffect": 3.4, "anaerobicTrainingEffect": 1.2,
    "trainingEffectLabel": "TEMPO", "activityTrainingLoad": 82.57,
    "hrTimeInZone_1": 60.0, "hrTimeInZone_2": 172.8, "hrTimeInZone_3": 900.0, "hrTimeInZone_4": 600.0, "hrTimeInZone_5": 97.0,
    "steps": 4970, "averageRunningCadenceInStepsPerMinute": 161.8, "avgStrideLength": 100.1, "elevationGain": 34.0,
    "locationName": "Somewhere", "isPR": True,
    "ownerId": 999, "ownerFullName": "Private Person", "ownerDisplayName": "private", "ownerProfileImageUrlSmall": "https://x",
}


def legacy_flat_day() -> dict:
    """How v0.1 stored a day: every endpoint merged into one dict (HRV ``status`` overwrote sleep's)."""
    merged: dict = {}
    for row in (SLEEP, HRV, SUMMARY, BODY_BATTERY):
        merged.update(copy.deepcopy(row))
    return merged
