"""Stage 7: register intent inside stage 6; publish only after its outer commit."""

from app.core.cache import invalidate_after_commit


def prepare_refresh(scopes: set[str]) -> None:
    """No HTTP or publication here; rollback discards the registered intent."""
    invalidate_after_commit(scopes)
