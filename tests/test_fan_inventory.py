import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'console'))
from fan_inventory import fan_inventory


class FanInventoryTests(unittest.TestCase):
    def test_reported_mapping_does_not_claim_rpm(self):
        config = {'fan_inventory': [{'header': 'FAN1', 'fan': 'Noctua', 'sensor_id': 'x'}]}
        result = fan_inventory(config, [{'id': 'x', 'rpm': 1200}])[0]
        self.assertIsNone(result['rpm'])
        self.assertEqual(result['zone_status'], 'Unverified')

    def test_verified_sensor_is_exact_and_missing_is_unknown(self):
        config = {'fan_inventory': [{'header': 'FAN1', 'sensor_id': 'x', 'sensor_verified': True}]}
        self.assertEqual(fan_inventory(config, [{'id': 'x', 'rpm': 1200}])[0]['rpm'], 1200)
        self.assertIsNone(fan_inventory(config, [{'id': 'y', 'rpm': 1200}])[0]['rpm'])

    def test_empty_and_invalid(self):
        self.assertEqual(fan_inventory({}, []), [])
        self.assertEqual(fan_inventory({'fan_inventory': [None, {}]}, []), [])


if __name__ == '__main__':
    unittest.main()
