def __getattr__(name: str):
    if name == "compute_tamil_panchangam":
        from .tamil_calendar import compute_tamil_panchangam

        return compute_tamil_panchangam
    if name in (
        "compute_daily_dual_panchangam",
        "compute_gocharam_payload",
        "compute_monthly_dual_calendar",
    ):
        from . import calendar_builder

        return getattr(calendar_builder, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "compute_tamil_panchangam",
    "compute_daily_dual_panchangam",
    "compute_gocharam_payload",
    "compute_monthly_dual_calendar",
]
