import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestFrontendMap(unittest.TestCase):
    def test_index_pins_leaflet_1_9_4_and_has_legend_labels(self):
        html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn("https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css", html)
        self.assertIn("https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js", html)
        self.assertIn('id="shelter-map"', html)
        for label in ("Beds free (6+)", "Few beds (1–5)", "Full (0)"):
            self.assertIn(label, html)

    def test_app_js_has_osm_attribution_fallback_and_matching_thresholds(self):
        js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
        self.assertIn("https://tile.openstreetmap.org/{z}/{x}/{y}.png", js)
        self.assertIn("OpenStreetMap contributors", js)
        self.assertIn('typeof window.L === "undefined"', js)
        self.assertIn("freeBeds <= 0", js)
        self.assertIn("freeBeds <= 5", js)
        self.assertIn("Full", js)
        self.assertIn("Few beds", js)
        self.assertIn("Beds free", js)
        self.assertIn("simulated", js)

    def test_readme_credits_leaflet_and_osm_with_licences(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Leaflet 1.9.4", readme)
        self.assertIn("BSD-2-Clause", readme)
        self.assertIn("OpenStreetMap", readme)
        self.assertIn("ODbL", readme)


if __name__ == "__main__":
    unittest.main()
