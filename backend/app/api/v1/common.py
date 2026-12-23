"""Small helpers shared by v1 routers."""

from __future__ import annotations

from typing import Any

from app.repositories.common import Page


def page_payload(page: Page, items: list[Any]) -> dict[str, Any]:
    """Shape a repository :class:`Page` into the API pagination envelope."""
    return {
        "items": items,
        "total": page.total,
        "page": page.page,
        "page_size": page.page_size,
        "pages": page.pages,
    }
