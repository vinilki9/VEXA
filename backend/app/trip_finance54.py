"""Waiting settlement from signed quote and server status timestamps."""
from decimal import Decimal
from app.trip_wait53 import waiting_elapsed
from app.operational_pricing import calculate_operational_charge


def waiting_preview(db, order, now=None):
    if order.status != "arrived" or order.wait_free_minutes_snapshot is None or order.wait_rate_snapshot is None:
        return None
    elapsed = waiting_elapsed(db, order.id, now)
    if elapsed is None:
        return None
    free = Decimal(str(order.wait_free_minutes_snapshot))
    rate = order.wait_rate_snapshot
    charge = calculate_operational_charge(actual_wait_minutes=Decimal(elapsed)/60,
        free_wait_minutes=free, waiting_price_per_minute_kopecks=rate,
        extra_stops=0, stop_price_kopecks=0)
    return {"elapsed_seconds": elapsed, "free_seconds": int(free*60),
            "rate_kopecks_per_minute": rate, "estimate_kopecks": charge.waiting_charge_kopecks,
            "included_in_total": False}


def finalize_waiting(db, order, now):
    # Caller holds the order row lock and commits with the status transition.
    if order.waiting_final_seconds is not None:
        return
    preview = waiting_preview(db, order, now)
    if preview is None or order.price_kopecks is None:
        return  # Legacy orders without disclosed terms are never surcharged.
    order.waiting_final_seconds = preview["elapsed_seconds"]
    order.waiting_charge_kopecks = preview["estimate_kopecks"]
    order.price_kopecks += order.waiting_charge_kopecks
    order.price_rub = (order.price_kopecks + 50) // 100
