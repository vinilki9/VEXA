"""SQL shared by the passenger card and its SQLite access-boundary tests."""
PASSENGER_LOCATION_SQL = """
SELECT loc.latitude, loc.longitude, loc.recorded_at
FROM orders AS o
JOIN driver_profiles AS p ON p.user_id = o.driver_user_id
JOIN driver_locations AS loc ON loc.driver_user_id = p.user_id
WHERE o.id = :order_id AND o.passenger_user_id = :passenger_id
  AND o.driver_user_id = :driver_id
  AND o.status IN ('assigned', 'arrived', 'in_progress')
  AND p.city_id = o.city_id
  AND (p.branch_id = o.branch_id OR p.branch_id IS NULL)
  AND loc.latitude BETWEEN -90 AND 90 AND loc.longitude BETWEEN -180 AND 180
  AND loc.recorded_at >= o.updated_at
  AND loc.recorded_at BETWEEN :oldest AND :now
"""


def position_ttl_ms(recorded, checked, limit_seconds):
    """Remaining lifetime; an invalid future timestamp is never publishable."""
    age = checked - recorded
    age_us = (age.days * 86400 + age.seconds) * 1000000 + age.microseconds
    return max(0, (limit_seconds * 1000000 - age_us) // 1000) if age_us >= 0 else 0
