"""Shared repository helpers: pagination and safe sorting."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session


@dataclass
class Page:
    items: list[Any]
    total: int
    page: int
    page_size: int

    @property
    def pages(self) -> int:
        return ceil(self.total / self.page_size) if self.page_size else 0


def paginate(session: Session, stmt: Select, *, page: int = 1, page_size: int = 20) -> Page:
    """Execute ``stmt`` with LIMIT/OFFSET and return a :class:`Page` plus total count."""
    page = max(page, 1)
    page_size = max(min(page_size, 100), 1)

    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = session.scalar(count_stmt) or 0

    items = list(
        session.scalars(stmt.limit(page_size).offset((page - 1) * page_size)).unique().all()
    )
    return Page(items=items, total=total, page=page, page_size=page_size)


def sort_column(model: Any, field: str | None, allowed: dict[str, Any], default: str) -> Any:
    """Resolve a whitelisted sort field to a column, falling back to ``default``."""
    if field and field in allowed:
        return allowed[field]
    return allowed[default]


def apply_order(stmt: Select, column: Any, order: str) -> Select:
    return stmt.order_by(column.desc() if order.lower() == "desc" else column.asc())
