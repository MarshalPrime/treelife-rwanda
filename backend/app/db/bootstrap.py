"""Safe database error labels; schema changes run only through Alembic jobs."""


def database_failure(exc: BaseException) -> str:
    origin = getattr(exc, "orig", None)
    code = getattr(origin, "sqlstate", None) or getattr(origin, "pgcode", None)
    label = exc.__class__.__name__
    return f"{label}:{code}" if code else label
