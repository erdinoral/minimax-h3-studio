import json
import unittest
from pathlib import Path

from studio.lib import cinema
from studio.lib import cinema_planner as planner
from studio.lib.director import (
    ALLOWED_PURPOSES,
    format_project_bible,
    normalize_purpose,
    purpose_direction_line,
)
ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"


class AdDirectionTests(unittest.TestCase):
    def test_product_demo_is_a_purpose(self):
        self.assertIn("product_demo", ALLOWED_PURPOSES)
        self.assertIn("ad", ALLOWED_PURPOSES)
        self.assertEqual(normalize_purpose("product_demo"), "product_demo")
        for raw in ("ürün demosu", "product demo", "Produktdemo", "démo produit"):
            self.assertEqual(normalize_purpose("", raw), "product_demo", raw)
        self.assertEqual(normalize_purpose("", "reklam filmi"), "ad")
        self.assertEqual(normalize_purpose("", "nasıl çalışır"), "explainer")

    def test_setup_hints_and_director_prompt(self):
        self.assertIn("product_demo", cinema.SETUP_HINTS["purpose"])
        self.assertIn("held", cinema.SETUP_HINTS["purpose"]["ad"])
        prompt = (ROOT / "prompts" / "director_system.md").read_text(encoding="utf-8")
        self.assertIn("`product_demo`", prompt)
        self.assertIn("sesi kapalı izleyen", prompt)
        self.assertIn("gerçek bir kullanım", prompt)
        self.assertIn("dokunulacak parça", prompt)
        self.assertNotIn("ad-direction.md", prompt)
        self.assertNotIn("craft-process.md", prompt)
        guide = (SKILLS / "h3-studio-production" / "references" / "ad-direction.md").read_text(encoding="utf-8")
        self.assertIn("first two seconds", guide)
        self.assertIn("Product demonstration", guide)
        self.assertIn("do not open it", guide)
        self.assertNotIn("Remotion", guide)

    def test_bible_carries_the_purpose(self):
        bible = format_project_bible({"purpose": "ad", "visualStyle": "realistic", "logline": "A kettle"})
        self.assertIn("one connected use", bible)
        self.assertIn("muted viewer", purpose_direction_line("ad"))
        self.assertNotIn("ad-direction.md", purpose_direction_line("ad"))
        self.assertIn("held changed state", purpose_direction_line("product_demo"))
        self.assertEqual(purpose_direction_line(""), "")

    def test_schema_and_ui_expose_product_demo(self):
        schema = json.loads((ROOT / "schemas" / "h3-cinema-v1.example.json").read_text(encoding="utf-8"))
        purpose = schema["_instructions"]["field_guide"]["production_purpose"]
        self.assertIn("product_demo", purpose)
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('data-purpose="product_demo"'), 2)
        self.assertIn('<option value="product_demo">', html)
        app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn('"product_demo"', app)
        self.assertIn("product_demo: [\"product_minimal\", \"commercial\"]", app)

    def test_planner_prompt_follows_ad_direction(self):
        current = {
            "setup": {"purpose": "product_demo"},
            "characters": [],
            "locations": [],
            "creatures": [],
            "vehicles": [],
        }
        messages = planner.planning_messages(current, {}, "show the kettle pouring", 3, 5, "tr")
        system = messages[0]["content"]
        self.assertNotIn("ad-direction.md", system)
        self.assertIn("Product demo", system)
        self.assertIn("part the user will touch", system)
        handmade = planner.planning_messages(
            {**current, "setup": {"purpose": "handmade"}},
            {},
            "shape a clay cup",
            3,
            5,
            "tr",
        )[0]["content"]
        self.assertNotIn("craft-process.md", handmade)
        self.assertIn("true raw material", handmade)
        self.assertIn("do not drop a stage", handmade)


if __name__ == "__main__":
    unittest.main()
