"""Dashboard service: composes real, database-derived summary figures."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.repositories.dashboard import DashboardRepository


class DashboardService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.dashboard = DashboardRepository(session)

    def summary(self) -> dict:
        return {
            "active_products": self.dashboard.count_active_products(),
            "active_warehouses": self.dashboard.count_active_warehouses(),
            "pending_orders": self.dashboard.count_pending_orders(),
            "low_stock_products": self.dashboard.low_stock_positions(),
            "stock_by_warehouse": self.dashboard.stock_by_warehouse(),
            "recent_movements": self.dashboard.recent_movements(),
        }
