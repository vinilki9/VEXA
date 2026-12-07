"""SQL statements for consent-based passenger location sharing.

Kept separate from FastAPI/security imports so SQLite contract tests can exercise
all visibility boundaries without loading the complete application stack.
"""

PASSENGER_LOCATION_UPSERT_SQL = """
INSERT INTO passenger_order_locations
    (order_id, passenger_user_id, driver_user_id, latitude, longitude, accuracy_meters, updated_at)
VALUES
    (:order_id, :passenger_id, :driver_id, :latitude, :longitude, :accuracy, :updated_at)
ON CONFLICT (order_id) DO UPDATE SET
    passenger_user_id = excluded.passenger_user_id,
    driver_user_id = excluded.driver_user_id,
    latitude = excluded.latitude,
    longitude = excluded.longitude,
    accuracy_meters = excluded.accuracy_meters,
    updated_at = excluded.updated_at
"""

PASSENGER_LOCATION_DELETE_ORDER_SQL = """
DELETE FROM passenger_order_locations WHERE order_id = :order_id
"""

PASSENGER_LOCATION_DELETE_OWNER_SQL = """
DELETE FROM passenger_order_locations
WHERE order_id = :order_id AND passenger_user_id = :passenger_id
"""

DRIVER_PASSENGER_LOCATION_SQL = """
SELECT loc.latitude, loc.longitude, loc.accuracy_meters, loc.updated_at
FROM passenger_order_locations AS loc
JOIN orders AS o ON o.id = loc.order_id
JOIN driver_profiles AS dp ON dp.user_id = o.driver_user_id
WHERE o.id = :order_id
  AND o.driver_user_id = :driver_id
  AND o.status IN ('assigned', 'arrived', 'in_progress')
  AND loc.passenger_user_id = o.passenger_user_id
  AND loc.driver_user_id = o.driver_user_id
  AND dp.city_id = o.city_id
  AND (dp.branch_id = o.branch_id OR dp.branch_id IS NULL)
  AND loc.latitude BETWEEN -90 AND 90
  AND loc.longitude BETWEEN -180 AND 180
  AND loc.updated_at >= o.updated_at
  AND loc.updated_at BETWEEN :oldest AND :now
"""

DISPATCH_PASSENGER_LOCATIONS_SQL = """
SELECT o.id AS order_id, o.public_number, loc.latitude, loc.longitude,
       loc.accuracy_meters, loc.updated_at
FROM passenger_order_locations AS loc
JOIN orders AS o ON o.id = loc.order_id
JOIN cities AS c ON c.id = o.city_id
WHERE o.city_id = :city_id
  AND (:branch_id IS NULL OR o.branch_id = :branch_id)
  AND o.status IN ('assigned', 'arrived', 'in_progress')
  AND loc.passenger_user_id = o.passenger_user_id
  AND loc.driver_user_id = o.driver_user_id
  AND loc.latitude BETWEEN -90 AND 90
  AND loc.longitude BETWEEN -180 AND 180
  AND loc.updated_at BETWEEN :oldest AND :now
  AND loc.updated_at >= o.updated_at
  AND EXISTS (
      SELECT 1 FROM driver_profiles AS dp
      WHERE dp.user_id = o.driver_user_id
        AND dp.city_id = o.city_id
        AND (dp.branch_id = o.branch_id OR dp.branch_id IS NULL)
  )
ORDER BY loc.updated_at DESC
LIMIT 200
"""
