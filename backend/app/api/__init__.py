"""HTTP routers, one per domain.

Each router carries its full ``/api/...`` prefix so request logs record the complete
route template (FastAPI only reports the prefix of the router a route is defined on).
"""
from fastapi import APIRouter

from . import (
    routes_activities,
    routes_agent,
    routes_ai,
    routes_ask,
    routes_auth,
    routes_backup,
    routes_explorer,
    routes_export,
    routes_home,
    routes_journal,
    routes_journey,
    routes_ml,
    routes_predictions,
    routes_recovery,
    routes_reports,
    routes_sync,
    routes_system,
    routes_today,
    routes_training,
    routes_updates,
    routes_weather,
)

ROUTERS: tuple[APIRouter, ...] = tuple(
    module.router for module in (
        routes_system, routes_auth, routes_sync, routes_today, routes_journal, routes_training, routes_activities, routes_recovery, routes_journey, routes_home, routes_export, routes_predictions, routes_ml,
        routes_backup, routes_updates, routes_agent, routes_weather, routes_ask, routes_ai, routes_reports, routes_explorer,
    )
)
