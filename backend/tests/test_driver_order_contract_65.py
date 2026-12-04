"""Public driver payload regression checks without importing optional API providers."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest


class OrderFixture(SimpleNamespace):
    def __getattr__(self, _):
        return None


class DriverOrderContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).resolve().parents[1] / "app" / "driver_api.py"
        fn = next(n for n in ast.parse(source.read_text()).body if getattr(n, "name", "") == "driver_order_response")
        fn.decorator_list.clear()
        fn.args.defaults.clear()
        for arg in fn.args.args:
            arg.annotation = None
        env = {}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source), "exec"), env)
        cls.response = staticmethod(env["driver_order_response"])

    def test_requirements_comment_and_kopecks_are_preserved(self):
        order = OrderFixture(id=1, child_seat=True, animal_transport=True,
                             comment="Вход со двора", price_kopecks=32551, price_rub=326)
        payload = self.response(order, None)
        self.assertIs(payload["child_seat"], True)
        self.assertIs(payload["animal_transport"], True)
        self.assertEqual(payload["comment"], "Вход со двора")
        self.assertEqual(payload["price_kopecks"], 32551)

    def test_dynamic_pricing_snapshot_is_exposed_to_driver(self):
        order = OrderFixture(
            id=5,
            price_kopecks=24000,
            price_rub=240,
            dynamic_pricing_multiplier="1.25",
            dynamic_driver_distance_km="3.40",
            fare_dynamic_adjustment_kopecks=4000,
            dynamic_pricing_breakdown={"reasons": ["Высокий спрос"]},
            fare_base_price_kopecks=10000,
            fare_distance_price_kopecks=8000,
            fare_time_price_kopecks=2000,
            fare_limit_adjustment_kopecks=0,
        )
        payload = self.response(order, None)
        self.assertEqual(payload["dynamic_pricing_multiplier"], "1.25")
        self.assertEqual(payload["dynamic_driver_distance_km"], "3.40")
        self.assertEqual(payload["fare_dynamic_adjustment_kopecks"], 4000)
        self.assertEqual(payload["dynamic_pricing_breakdown"], {"reasons": ["Высокий спрос"]})
        self.assertEqual(payload["fare_base_price_kopecks"], 10000)

    def test_missing_legacy_requirements_become_false(self):
        payload = self.response(OrderFixture(id=1), None)
        self.assertIs(payload["child_seat"], False)
        self.assertIs(payload["animal_transport"], False)
        self.assertIsNone(payload["cargo"])

    def test_cargo_keeps_description_and_loaders(self):
        order = OrderFixture(id=2, cargo_vehicle="Фургон", cargo_description="Два шкафа", cargo_loaders=2,
                             child_seat=False, animal_transport=False)
        payload = self.response(order, None)
        self.assertEqual(payload["cargo"]["description"], "Два шкафа")
        self.assertEqual(payload["cargo"]["loaders"], 2)

    def test_vehicle_identity_is_preserved(self):
        car = SimpleNamespace(id=3, make="Lada", model="Vesta", color="Белый", license_plate="А123ВС")
        self.assertEqual(self.response(OrderFixture(id=1), car)["vehicle"]["license_plate"], "А123ВС")
