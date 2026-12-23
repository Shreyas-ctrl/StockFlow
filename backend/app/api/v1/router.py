"""Aggregate all v1 routers."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import auth, dashboard, inventory, orders, products, users, warehouses

v1_router = APIRouter()
v1_router.include_router(auth.router)
v1_router.include_router(users.router)
v1_router.include_router(products.router)
v1_router.include_router(warehouses.router)
v1_router.include_router(inventory.router)
v1_router.include_router(orders.router)
v1_router.include_router(dashboard.router)
