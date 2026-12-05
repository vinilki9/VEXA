import pytest
from fastapi import HTTPException

from app.platform_admin_cities import normalize_timezone


def test_city_timezone_accepts_russian_iana_zones():
    assert normalize_timezone("Europe/Moscow") == "Europe/Moscow"
    assert normalize_timezone("Asia/Vladivostok") == "Asia/Vladivostok"


def test_city_timezone_rejects_unknown_zone():
    with pytest.raises(HTTPException) as error:
        normalize_timezone("Not/A_Timezone")
    assert error.value.status_code == 400
