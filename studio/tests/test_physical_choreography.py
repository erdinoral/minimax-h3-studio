import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from studio.lib import cinema, director_identity, director_phase3, film_rules, physical_choreography
from studio.lib import cinema_planner as planner
from studio.tests.test_film_rules import FakeContinuumProducer

ROOT = Path(__file__).resolve().parents[1]


def _event(**overrides):
    row = {
        "id": "exchange-01",
        "start": 0.4,
        "at": 1.6,
        "end": 3.2,
        "trigger": "Kyo steps in and swings toward Rei",
        "actor_id": "kyo",
        "target_id": "rei",
        "action": "sword_swing",
        "effector": "right hand holding sword",
        "target_area": "left shoulder",
        "outcome": "block",
        "contact_surface": "Rei's sword",
        "direction": "screen right to left",
        "reaction": "Rei braces, her blade gives slightly and her rear foot slides in snow",
        "recovery": "Blades separate. Rei regains balance, Kyo draws back",
        "environment": "Powder trails behind the sliding heel",
        "held": "sword",
    }
    row.update(overrides)
    return row


def _duel(outcome="hit", **event_overrides):
    event = _event(outcome=outcome, **event_overrides)
    if outcome == "hit":
        event["contact_surface"] = ""
        event["reaction"] = "Rei turns with the hit and her left shoulder drops"
        event["result_damage"] = "left shoulder cut"
    elif outcome == "miss":
        event["contact_surface"] = ""
        event["reaction"] = "Rei stays on her line as the blade passes beside her"
        event["recovery"] = "Kyo draws the sword back. Rei keeps her feet."
    elif outcome == "evade":
        event["contact_surface"] = ""
        event["reaction"] = "Rei steps off the line before the blade arrives"
        event["recovery"] = "Rei resets her stance. Kyo recovers the swing."
    elif outcome == "parry":
        event["contact_surface"] = "Rei's sword"
        event["reaction"] = "Rei turns the blade aside and keeps her feet"
    return {
        "film_id": "duel",
        "duration": 5,
        "audio": {"mode": "silent"},
        "characters": [
            {"id": "kyo", "kind": "character", "name": "Kyo"},
            {"id": "rei", "kind": "character", "name": "Rei"},
        ],
        "shots": [{
            "id": "clash",
            "mode": "t2v",
            "durationSec": 5,
            "text": "Kyo and Rei face each other in the snow.",
            "structured": {
                "character": "Kyo, Rei",
                "action": "Kyo and Rei face each other in the snow.",
                "camera": "wide yard view",
                "beats": "\n".join(f"{i}–{i+1} s | hold the yard" for i in range(5)),
            },
            "physical_events": [event],
        }],
    }


class PhysicalChoreographyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.patches = [
            patch.object(cinema, "CINEMA_FILE", root / "film.json"),
            patch.object(cinema, "LIBRARY_FILE", root / "library.json"),
            patch.object(cinema, "FILMS_DIR", root / "films"),
            patch.object(cinema, "REFS_DIR", root / "refs"),
            patch.object(cinema, "_archive_film"),
        ]
        for item in self.patches:
            item.start()
        (root / "refs").mkdir()
        (root / "films").mkdir()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def _prompts(self, outcome):
        lib = film_rules.apply(_duel(outcome))
        shot = lib["shots"][0]
        prompt = director_identity.prompt_for_shot(shot, lib, silent=True)
        return prompt

    def test_hit_block_miss_and_evade_reach_distinct_prompts(self):
        prompts = {name: self._prompts(name) for name in ("hit", "block", "parry", "miss", "evade")}
        self.assertIn("lands on Rei at left shoulder", prompts["hit"])
        self.assertIn("contact sound", prompts["hit"])
        block_contact = prompts["block"].split("CONTACT:")[1].split("RECOVER:")[0]
        self.assertIn("contact surface is Rei's sword", block_contact)
        self.assertNotIn("lands on", block_contact)
        self.assertNotIn("shoulder hit", prompts["block"].casefold())
        self.assertNotIn("contact sound", prompts["miss"])
        self.assertNotIn("lands on", prompts["miss"])
        self.assertIn("Nothing is struck", prompts["miss"])
        self.assertNotIn("contact sound", prompts["evade"])
        self.assertIn("leaves the line", prompts["evade"])
        self.assertIn("turned aside", prompts["parry"])
        self.assertNotIn("PHYSICAL ACTION: preparation, then contact", prompts["miss"])
        self.assertNotIn('"physical_events"', prompts["hit"])
        self.assertIn("DIALOGUE: none", prompts["hit"])
        self.assertIn("starts the defense before the approach", prompts["evade"])
        self.assertIn("does not have to move", prompts["miss"])
        self.assertIn("changes direction", prompts["parry"])
        self.assertIn("After contact, weight transfers", prompts["hit"])
        self.assertNotIn("After contact", prompts["evade"])
        self.assertEqual(len(set(prompts.values())), 5)
        self.hit_prompt = prompts["hit"]
        self.miss_prompt = prompts["miss"]

    def test_carry_writes_contact_once_and_keeps_one_job(self):
        lib = _duel("hit")
        lib["shots"] = [
            {
                "id": "a",
                "mode": "t2v",
                "durationSec": 5,
                "text": "Kyo starts the swing.",
                "physical_events": [_event(
                    id="late-swing",
                    start=4.8,
                    at=5.4,
                    end=6.2,
                    outcome="hit",
                    contact_surface="",
                    reaction="Rei turns with the hit",
                    result_damage="left shoulder cut",
                )],
            },
            {"id": "b", "mode": "continue", "durationSec": 5, "text": "The swing finishes."},
            {"id": "c", "mode": "continue", "durationSec": 5, "text": "They settle."},
        ]
        lib = film_rules.apply(lib)
        first = lib["shots"][0]["production_prompt"]
        second = lib["shots"][1]["production_prompt"]
        third = lib["shots"][2]["production_prompt"]
        self.assertIn("still unfinished", first)
        self.assertNotIn("CONTACT:", first)
        self.assertEqual(second.count("CONTACT:"), 1)
        self.assertIn("0.4s CONTACT", second)
        self.assertNotIn("CONTACT:", third)
        self.assertIn("Do not replay the previous action", second)
        self.assertEqual(lib["shots"][1]["entry_state"]["rei"]["damage"], "")
        self.assertIn("left shoulder cut", lib["shots"][1]["exit_state"]["rei"]["damage"])

    def test_bell_vehicle_creature_and_release(self):
        lib = {
            "film_id": "props",
            "duration": 5,
            "characters": [{"id": "kyo", "kind": "character", "name": "Kyo"}],
            "creatures": [{"id": "ox", "kind": "creature", "name": "Ox"}],
            "vehicles": [{"id": "cart", "kind": "vehicle", "name": "Cart"}],
            "shots": [{
                "id": "yard",
                "mode": "t2v",
                "durationSec": 5,
                "text": "The yard mechanism runs.",
                "local_objects": [{"id": "bell", "name": "Bell"}, {"id": "rope", "name": "Rope"}],
                "physical_events": [
                    _event(id="foot", start=0.2, at=0.6, end=0.9, actor_id="kyo", target_id="rope", action="catch", effector="left foot", target_area="", outcome="", contact_surface="rope", reaction="the rope tightens", recovery="", environment="the rope draws taut", held=""),
                    _event(id="pin", start=0.9, at=1.2, end=1.5, actor_id="rope", target_id="bell", action="pull_pin", effector="rope", outcome="", contact_surface="pin", reaction="the pin leaves", environment="the hammer is released", held=""),
                    _event(id="ring", start=1.5, at=2.0, end=2.4, actor_id="bell", target_id="bell", action="strike", effector="hammer", outcome="", contact_surface="bronze", reaction="the bronze rings", environment="snow falls from the eave", held=""),
                    _event(id="brake", start=2.4, at=2.6, end=2.9, actor_id="cart", target_id="cart", action="brake", effector="brake shoe", outcome="", reaction="the wheels slow", environment="", held=""),
                    _event(id="slide", start=2.9, at=3.2, end=3.6, actor_id="cart", target_id="cart", action="slide", effector="wheels", outcome="", reaction="the cart slides", environment="snow sprays", held=""),
                    _event(id="stop", start=3.6, at=3.9, end=4.2, actor_id="cart", target_id="cart", action="stop", effector="wheels", outcome="", reaction="the cart stops", environment="", held=""),
                    _event(id="step", start=0.4, at=2.2, end=4.0, actor_id="ox", target_id="ox", action="heavy_step", effector="left foreleg", outcome="", reaction="the ground takes the weight", environment="snow packs under the hoof", support="right hind hoof", held=""),
                    _event(id="drop", start=4.0, at=4.3, end=4.6, actor_id="kyo", target_id="kyo", action="drop", effector="right hand holding sword", outcome="", reaction="the hand opens", recovery="the hand stays empty", held="sword"),
                ],
            }],
        }
        applied = film_rules.apply(lib)
        prompt = applied["shots"][0]["production_prompt"]
        self.assertLess(prompt.find("rope draws taut"), prompt.find("pin leaves"))
        self.assertLess(prompt.find("pin leaves"), prompt.find("bronze rings"))
        self.assertLess(prompt.find("brake"), prompt.find("slides"))
        self.assertLess(prompt.find("slides"), prompt.find("cart stops"))
        self.assertIn("ground takes the weight", prompt)
        self.assertIn("leaves the hand", prompt)
        self.assertEqual(applied["shots"][0]["exit_state"]["kyo"]["held"], "")

    def test_edit_delete_disable_recompute_and_stable_save(self):
        lib = film_rules.apply(_duel("hit"))
        self.assertIn("left shoulder cut", lib["shots"][0]["exit_state"]["rei"]["damage"])
        lib["shots"][0]["physical_events"][0]["outcome"] = "miss"
        lib["shots"][0]["physical_events"][0]["result_damage"] = ""
        lib["shots"][0]["physical_events"][0]["reaction"] = "Rei stays on her line"
        lib = film_rules.apply(lib)
        self.assertEqual(lib["shots"][0]["exit_state"]["rei"]["damage"], "")
        lib["shots"][0]["physical_events"][0]["enabled"] = False
        lib = film_rules.apply(lib)
        self.assertEqual(lib["shots"][0]["exit_state"]["rei"]["damage"], "")
        lib["shots"][0]["physical_events"] = []
        lib = film_rules.apply(lib)
        self.assertFalse(film_rules.direction_active(lib))
        again = film_rules.apply(_duel("block"))
        second = film_rules.apply(deepcopy(again))
        self.assertEqual(again["shots"][0]["production_prompt"], second["shots"][0]["production_prompt"])
        self.assertEqual(again["shots"][0]["physical_events"], second["shots"][0]["physical_events"])

    def test_copied_ids_validation_and_manual_conflict(self):
        lib = _duel("miss")
        lib["shots"].append({
            "id": "copy",
            "mode": "t2v",
            "durationSec": 5,
            "text": "A second angle.",
            "physical_events": [_event(outcome="miss", contact_surface="", reaction="the blade passes")],
        })
        lib = film_rules.apply(lib)
        ids = [event["id"] for shot in lib["shots"] for event in shot["physical_events"]]
        self.assertEqual(len(ids), len(set(ids)))
        bad = _duel("miss")
        bad["shots"][0]["physical_events"][0]["contact_surface"] = "Rei"
        bad["shots"][0]["physical_events"][0]["reaction"] = "Rei recoils from the impact"
        report = film_rules.review(bad)
        self.assertTrue(report["physical_errors"])
        unknown = _duel("hit")
        unknown["shots"][0]["physical_events"][0]["actor_id"] = "ghost"
        self.assertTrue(film_rules.review(unknown)["physical_errors"])
        conflict = _duel("hit")
        conflict["shots"][0]["physical_events"] = [_event(
            id="drop",
            action="drop",
            outcome="",
            contact_surface="",
            held="sword",
            at=1.0,
            end=1.4,
            reaction="the hand opens",
        )]
        conflict["shots"][0]["state_events"] = [{
            "at": 1.2,
            "character": "kyo",
            "field": "held",
            "value": "sword",
            "ends": "change",
        }]
        self.assertTrue(film_rules.review(conflict)["physical_warnings"])
        quality = director_phase3.quality_review(bad)
        self.assertTrue(any(item["kind"] == "physical_error" for item in quality["issues"]))
        self.assertFalse(quality["visual_analysis_ran"])

    def test_json_round_trip_and_planner_keep_events(self):
        cinema.save(_duel("block"))
        loaded = cinema.load()
        self.assertEqual(loaded["shots"][0]["physical_events"][0]["outcome"], "block")
        exported = cinema.export_project_json()
        self.assertEqual(exported["sections"][0]["physical_events"][0]["id"], "exchange-01")
        cinema.import_project_json(exported, new_film=True)
        again = cinema.load()
        self.assertEqual(again["shots"][0]["physical_events"][0]["outcome"], "block")
        for name in ("h3-cinema-v1.example.json", "h3-cinema-seamless-v1.example.json"):
            payload = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
            result = cinema.import_project_json(payload, new_film=True)
            self.assertFalse(film_rules.direction_active(result["cinema"]))
        current = {
            "characters": [{"name": "Kyo", "notes": "n"}, {"name": "Rei", "notes": "n"}],
            "locations": [{"name": "Yard", "notes": "snow"}],
            "creatures": [],
            "vehicles": [],
        }
        section = {key: "" for key in planner.SECTION_FIELDS}
        section.update(
            mode="t2v",
            title="Clash",
            location="Yard",
            character="Kyo, Rei",
            action="Kyo swings and Rei blocks.",
            camera="Wide yard.",
            opening_frame="They face.",
            ending_frame="Blades apart.",
            physical_events=[_event()],
        )
        package = {
            "schema": "h3-cinema/v1",
            "title": "Duel",
            "logline": "A block.",
            "characters": [],
            "locations": [],
            "sections": [section],
        }
        cleaned = planner.validate_package(package, current, 1)
        self.assertEqual(cleaned["sections"][0]["physical_events"][0]["outcome"], "block")

    def test_stale_marks_changed_shot_and_continue_only(self):
        lib = _duel("hit")
        lib["shots"].append({"id": "next", "mode": "continue", "durationSec": 5, "text": "They separate."})
        lib["shots"].append({"id": "later", "mode": "t2v", "durationSec": 5, "text": "A quiet cut."})
        lib = film_rules.apply(lib)
        for shot in lib["shots"]:
            shot["selected_job"] = "job-" + shot["id"]
            shot["produced_direction_signature"] = shot["direction_signature"]
        lib["shots"][0]["physical_events"][0]["outcome"] = "miss"
        lib["shots"][0]["physical_events"][0]["result_damage"] = ""
        lib["shots"][0]["physical_events"][0]["contact_surface"] = ""
        lib["shots"][0]["physical_events"][0]["reaction"] = "the blade passes"
        lib = film_rules.apply(lib)
        self.assertTrue(lib["shots"][0].get("stale"))
        self.assertTrue(lib["shots"][1].get("stale"))
        self.assertTrue(lib["shots"][2].get("stale"))
        for shot in lib["shots"]:
            shot["produced_direction_signature"] = shot["direction_signature"]
            shot.pop("stale", None)
        lib["shots"][0]["physical_events"][0]["reaction"] = "the blade passes wide"
        lib = film_rules.apply(lib)
        self.assertTrue(lib["shots"][0].get("stale"))
        self.assertFalse(lib["shots"][2].get("stale"))


class PhysicalContinuumJobTests(FakeContinuumProducer):
    async def test_three_physical_sections_stay_one_fifteen_second_job(self):
        shots = [
            dict(id="a", mode="t2v", text="A", physical_events=[_event(start=4.8, at=5.4, end=6.2)]),
            dict(id="b", mode="continue", text="B"),
            dict(id="c", mode="continue", text="C"),
        ]
        calls, result = await self.queue(shots)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["jobs"][0]["planned_duration"], 15)
        self.assertEqual(result["jobs"][0]["continuum_scene_ids"], ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
