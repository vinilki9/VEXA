from datetime import datetime, timezone, timedelta
from unittest.mock import Mock
from app.trip_wait53 import waiting_elapsed
from uuid import uuid4


def test_waiting():
    db = Mock()
    now = datetime.now(timezone.utc)
    db.scalar.return_value = now - timedelta(seconds=91)
    assert waiting_elapsed(db, uuid4(), now) == 91
    db.scalar.return_value = None
    assert waiting_elapsed(db, uuid4(), now) is None
    db.scalar.return_value = now + timedelta(seconds=5)
    assert waiting_elapsed(db, uuid4(), now) == 0
