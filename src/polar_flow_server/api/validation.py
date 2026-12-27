"""Validation shared by API routes."""

from datetime import date

from litestar.exceptions import ValidationException


def parse_path_date(value: str) -> date:
    """Validate the calendar date after the route has checked the YYYY-MM-DD pattern."""
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationException(
            detail="Invalid date. Use a calendar date in YYYY-MM-DD format."
        ) from exc
