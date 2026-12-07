class Conflict(Exception):
    """The action changed, was already decided, or expired. Maps to HTTP 409 (Phase 9)."""
