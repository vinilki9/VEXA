import json
import unittest
from app.integration_policy153 import Actor, AccessDenied, ChangeBlocked, inventory, validate_change

ADMIN = Actor(True, True)

class PolicyTests(unittest.TestCase):
    def test_denies_anonymous(self):
        with self.assertRaises(AccessDenied): inventory(Actor(False, True))
    def test_denies_non_platform_admin(self):
        with self.assertRaises(AccessDenied): inventory(Actor(True, False))
    def test_denies_client_role_payload(self):
        with self.assertRaises(AccessDenied): inventory({'authenticated': True, 'platform_admin': True})
    def test_denies_non_boolean_roles(self):
        with self.assertRaises(AccessDenied): inventory(Actor(1, 'true'))
    def test_catalog_unique(self):
        rows = inventory(ADMIN)
        self.assertEqual(len(rows), 8)
        self.assertEqual(len({r['id'] for r in rows}), 8)
    def test_no_live_claim(self):
        for row in inventory(ADMIN):
            self.assertEqual(row['live_status'], 'not_verified')
            self.assertFalse(row['management_enabled'])
    def test_deferred_services(self):
        self.assertEqual({r['id'] for r in inventory(ADMIN) if r['activation_deferred']}, {'payments','payouts','sms'})
    def test_response_allowlist(self):
        for row in inventory(ADMIN):
            self.assertEqual(set(row), {'id','title','preparation','live_status','management_enabled','activation_deferred'})
        self.assertNotIn('secret', json.dumps(inventory(ADMIN)))
    def test_fresh_results(self):
        result = inventory(ADMIN); result[0]['live_status'] = 'connected'
        self.assertEqual(inventory(ADMIN)[0]['live_status'], 'not_verified')
    def test_no_real_activation(self):
        for r in inventory(ADMIN):
            for enabled in (True, False):
                with self.subTest(id=r['id'], enabled=enabled), self.assertRaises(ChangeBlocked):
                    validate_change(ADMIN, r['id'], {'enabled':enabled})
    def test_change_access_before_input_validation(self):
        with self.assertRaises(AccessDenied): validate_change(Actor(True,False), 'unknown', {})
    def test_unknown_service(self):
        with self.assertRaises(ValueError): validate_change(ADMIN, 'unknown', {'enabled':True})
    def test_invalid_requests(self):
        for data in ({}, {'enabled':1}, {'enabled':'true'}, {'enabled':True,'api_key':'secret'}, None):
            with self.subTest(data=data), self.assertRaises(ValueError): validate_change(ADMIN, 'map', data)

if __name__ == '__main__': unittest.main()
