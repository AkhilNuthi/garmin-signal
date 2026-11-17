"""HTTP routers, one per domain.

Each router carries its full ``/api/...`` prefix so request logs record the complete
route template (FastAPI only reports the prefix of the router a route is defined on).
"""
from fastapi import APIRouter

from . import routes_sync, routes_system

ROUTERS: tuple[APIRouter, ...] = (routes_system.router, routes_sync.router)
