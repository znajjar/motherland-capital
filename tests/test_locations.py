import base64
import json
import os
import tempfile
import unittest
from pathlib import Path

from app.locations import load_locations_from_env, parse_locations_json

EXAMPLE_PATH = Path(__file__).resolve().parent.parent / "locations.example.json"


class LocationsTests(unittest.TestCase):
    def tearDown(self) -> None:
        for key in ("LOCATIONS_FILE", "LOCATIONS_JSON_B64", "LOCATIONS_JSON"):
            os.environ.pop(key, None)

    def test_parse_example_dataset(self) -> None:
        raw = EXAMPLE_PATH.read_text(encoding="utf-8")
        out = json.loads(parse_locations_json(raw))
        self.assertEqual(len(out["members"]), 3)
        self.assertEqual(len(out["eras"]), 2)
        self.assertEqual(out["eras"][1]["idx"], 1)

    def test_synthesizes_default_era_when_omitted(self) -> None:
        raw = json.dumps({"members": [{"id": "a", "name": "Alice", "lat": 51.5, "lon": -0.1}]})
        out = json.loads(parse_locations_json(raw))
        self.assertEqual(len(out["eras"]), 1)
        self.assertIsNone(out["eras"][0]["moverId"])

    def test_rejects_invalid_payloads(self) -> None:
        with self.assertRaises(ValueError):
            parse_locations_json('{"members": []}')
        with self.assertRaises(ValueError):
            parse_locations_json('{"members": [{"id": "a", "name": "A", "lat": 999, "lon": 0}]}')
        with self.assertRaises(ValueError):
            parse_locations_json(
                json.dumps(
                    {
                        "members": [{"id": "a", "name": "A", "lat": 10, "lon": 10}],
                        "eras": [{"moverId": "missing", "from": {"lat": 1, "lon": 1}}],
                    }
                )
            )

    def test_load_from_env_modes(self) -> None:
        raw = EXAMPLE_PATH.read_text(encoding="utf-8")
        expected = parse_locations_json(raw)

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            tf.write(raw)
            tmp_path = tf.name
        try:
            os.environ["LOCATIONS_FILE"] = tmp_path
            self.assertEqual(load_locations_from_env(), expected)
            os.environ.pop("LOCATIONS_FILE")

            os.environ["LOCATIONS_JSON_B64"] = base64.b64encode(expected).decode("ascii")
            self.assertEqual(load_locations_from_env(), expected)
            os.environ.pop("LOCATIONS_JSON_B64")

            os.environ["LOCATIONS_JSON"] = raw
            self.assertEqual(load_locations_from_env(), expected)
            os.environ.pop("LOCATIONS_JSON")

            with self.assertRaises(ValueError):
                load_locations_from_env()
        finally:
            os.unlink(tmp_path)


if __name__ == "__main__":
    unittest.main()
