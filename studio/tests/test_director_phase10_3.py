"""Phase 10.3 scene and action continuity.

Test stories stay in this file. They are not written to a live project
and they are not rendered. Object names in the stories are examples;
the rules themselves must not hardcode those names.
"""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from studio.lib import cinematic_craft, director_plan, film_rules, scene_continuity

ROOT = Path(__file__).resolve().parents[1]
CRAFT = (ROOT / "lib" / "cinematic_craft.py").read_text(encoding="utf-8")
PLANNER = (ROOT / "lib" / "cinema_planner.py").read_text(encoding="utf-8")
REWRITE = (ROOT / "server.py").read_text(encoding="utf-8")


def shot(shot_id, text, *, duration=5, mode="t2v", location="", action="", beats="",
         opening="", ending="", camera="", extra=None):
    structured = {
        "title": shot_id,
        "location": location,
        "action": action or text,
        "camera": camera or "eye-level medium shot",
        "beats": beats,
        "opening_frame": opening,
        "ending_frame": ending,
        "dialogue": "",
    }
    if extra:
        structured.update(extra)
    return {
        "id": shot_id,
        "text": text,
        "mode": mode,
        "durationSec": duration,
        "chapter": "Bölüm 1",
        "structured": structured,
    }


def correct_story():
    return {
        "film_id": "continuity-ok",
        "duration": 5,
        "shots": [
            shot("b1", "She leaves the bathroom and turns toward the kitchen.",
                 location="bathroom doorway", action="walks out of the bathroom toward the kitchen",
                 opening="standing in the bathroom doorway",
                 ending="in the hall, facing the kitchen, empty hands",
                 beats="0-1 s | opens the bathroom door\n1-3 s | steps into the hall\n3-5 s | faces the kitchen"),
            shot("b2", "She walks from the hall into the kitchen.",
                 mode="continue", location="hall to kitchen",
                 action="walks forward into the kitchen",
                 opening="in the hall, facing the kitchen, empty hands",
                 ending="at the kitchen counter, empty hands",
                 beats="0-2 s | walks to the counter\n2-5 s | stops at the counter"),
            shot("b3", "She fills a cup and sets it on the table.",
                 location="kitchen", action="fills the cup, then places it on the table",
                 opening="at the kitchen counter, empty hands",
                 ending="cup full on the table, both hands free",
                 extra={"held": "", "object_id": "cup", "object_place": "table", "process": "filled", "complete": True},
                 beats="0-2 s | fills the cup\n2-4 s | carries it to the table\n4-5 s | sets the cup down"),
            shot("b4", "She cooks an egg in a separate pan and plates it.",
                 location="kitchen", action="cooks the egg in a pan, then slides it onto a plate",
                 opening="cup full on the table, both hands free",
                 ending="egg on a plate, cup still on the table",
                 extra={"object_id": "egg", "object_place": "plate", "process": "plated", "complete": True},
                 beats="0-2 s | egg cooks in the pan\n2-4 s | slides the egg onto the plate\n4-5 s | plate rests beside the cup"),
            shot("b5", "At the table she eats the egg and drinks from the cup.",
                 location="kitchen table", action="eats the egg, then drinks from the cup",
                 opening="egg on a plate, cup still on the table",
                 ending="she holds the cup, egg partly eaten",
                 extra={"held": "cup", "held_hand": "right", "object_place": "hand"},
                 beats="0-2 s | eats the egg\n2-5 s | drinks from the cup"),
            shot("b6", "Three controlled weight repetitions.",
                 location="training corner", action="three controlled repetitions",
                 extra={"repetitions": 3, "rep_phases": ["start", "loaded", "peak", "return"]},
                 beats="0-1 s | start\n1-2 s | loaded\n2-3 s | peak\n3-4 s | return"),
            shot("b7", "From outside, water runs on the icy shower door, then stops.",
                 location="shower exterior", action="water hits the icy door, then the water stops",
                 extra={"time_jump": True},
                 beats="0-3 s | water on the icy door\n3-5 s | water stops"),
            shot("b8", "She exits dressed and dries her hair while a phone vibrates.",
                 location="bedroom", action="exits dressed, dries hair, phone vibrates",
                 extra={"time_jump": True},
                 beats="0-2 s | dressed exit\n2-4 s | dries hair\n4-5 s | phone vibrates"),
            shot("b9", "She looks at the phone.",
                 mode="continue", location="bedroom", action="looks down at the vibrating phone",
                 opening="drying hair, phone vibrating nearby",
                 ending="eyes on the phone",
                 beats="0-5 s | looks at the phone"),
            shot("b10", "Eye-level point of view of the phone.",
                 location="bedroom", action="eye-level POV of the phone screen",
                 camera="eye-level POV",
                 opening="eyes on the phone",
                 ending="phone screen fills the view",
                 extra={"camera_variation": True, "events": ["look at phone", "see screen"],
                        "object_place": "hand"},
                 beats="0-5 s | phone screen at eye level"),
        ],
    }


def contradictory_story():
    film = correct_story()
    film["film_id"] = "continuity-bad"
    shots = film["shots"]
    shots[1]["structured"]["opening_frame"] = "still inside the bathroom"
    shots[1]["structured"]["location"] = "bathroom"
    shots[1]["text"] = "She is still in the bathroom and already holds a full cup."
    shots[2]["structured"]["object_place"] = "hand"
    shots[2]["text"] = "The cup is already on the table with no one placing it, then she fills it."
    shots[3]["text"] = "The egg appears on the plate without cooking."
    shots[3]["structured"]["process"] = "plated"
    shots[3]["structured"]["complete"] = True
    shots[4]["durationSec"] = 5
    shots[4]["text"] = (
        "She finishes the egg, drinks, washes the pan, and walks to the shower in this five seconds."
    )
    shots[5]["structured"]["rep_phases"] = ["peak"]
    shots[5]["text"] = "Three weight repetitions with no start or return."
    shots[6]["structured"]["static_background"] = True
    shots[6]["text"] = "Forced curtain motion and steam from a cold empty cup. Keep the background still."
    shots[8]["text"] = "She looks at the phone again from the start, replaying the hair drying."
    shots[8]["structured"]["action"] = "starts again from the start drying hair"
    shots[9]["structured"]["events"] = ["see screen", "look at phone"]
    shots[9]["structured"]["object_place"] = "floor"
    return film


class ContinuityTrackTests(unittest.TestCase):
    def test_rules_do_not_hardcode_example_objects(self):
        source = Path(scene_continuity.__file__).read_text(encoding="utf-8")
        for banned in ("bathroom", "kitchen", "egg", "coffee", "icy shower", "FoxFur"):
            self.assertNotIn(banned, source)

    def test_next_shot_uses_previous_exit_state(self):
        film = correct_story()
        tracked = scene_continuity.track_film(film)
        first_exit = tracked[0]["exit"]
        second_entry = tracked[1]["entry"]
        self.assertEqual(first_exit.get("location"), second_entry.get("location") or first_exit.get("location"))
        self.assertTrue(first_exit.get("goal") or first_exit.get("position") or first_exit.get("move_dir"))
        for key in scene_continuity.TRACK_FIELDS:
            self.assertIn(key, first_exit)

    def test_correct_story_has_fewer_warnings_than_contradictory(self):
        good = scene_continuity.review_film(correct_story())
        bad = scene_continuity.review_film(contradictory_story())
        self.assertTrue(bad["warnings"])
        self.assertLess(len(good["warnings"]), len(bad["warnings"]))
        joined = " ".join(
            f"{item.get('shot_id')} {item.get('second')} {item.get('detail')}" for item in bad["warnings"]
        )
        self.assertTrue(any(item.get("shot_id") for item in bad["warnings"]))
        self.assertTrue(any(item.get("second") is not None for item in bad["warnings"]))
        self.assertTrue(any("object" in str(item.get("code") or "") or "place" in joined.lower()
                            or "replay" in str(item.get("code") or "") for item in bad["warnings"]))

    def test_review_does_not_change_duration_edit_or_finished_shots(self):
        film = contradictory_story()
        film["shots"][0]["selected_job"] = "done-1"
        before = copy.deepcopy(film)
        scene_continuity.review_film(film)
        self.assertEqual(film, before)
        self.assertEqual(film["shots"][4]["durationSec"], 5)
        suggestion = scene_continuity.review_film(film)
        duration_notes = [item for item in suggestion["warnings"] if item.get("code") == "duration_short"]
        self.assertTrue(duration_notes)
        self.assertTrue(any("shot" in str(item.get("suggest") or "").lower()
                            or "cut" in str(item.get("suggest") or "").lower()
                            or "kes" in str(item.get("suggest") or "").lower()
                            for item in duration_notes))

    def test_repetitions_need_four_phases_and_are_not_reported_as_verified_video(self):
        report = scene_continuity.review_film(contradictory_story())
        reps = [item for item in report["warnings"] if item.get("code") == "repetition_phase"]
        self.assertTrue(reps)
        self.assertFalse(report.get("video_verified"))
        self.assertNotIn("verified in the video", json.dumps(report).lower())

    def test_static_background_and_justified_ambient_motion(self):
        still = scene_continuity.ambient_plan({
            "location": "room",
            "static_background": True,
            "text": "Keep the background still.",
        })
        self.assertEqual(still["motions"], [])
        hot = scene_continuity.ambient_plan({
            "location": "table",
            "text": "A hot cup sits on the table.",
            "objects": [{"id": "cup", "hot": True}],
        })
        self.assertTrue(any("steam" in str(item).lower() or "buhar" in str(item).lower() for item in hot["motions"]))
        self.assertLessEqual(len(hot["motions"]), 2)
        self.assertTrue(hot.get("light_dir"))

    def test_camera_variation_keeps_event_order_and_object_place(self):
        report = scene_continuity.review_film(contradictory_story())
        codes = {item.get("code") for item in report["warnings"]}
        self.assertTrue({"event_order", "object_moved"} & codes or "camera_state" in codes)

    def test_craft_planner_director_and_rewrite_bind_the_same_review(self):
        warnings = cinematic_craft.continuity_warnings(
            {"ending_frame": "cup on the table", "location": "kitchen", "action": "sets the cup down",
             "object_place": "table"},
            {"opening_frame": "cup on the table", "location": "kitchen",
             "action": "the cup is in her hand with no pickup", "object_place": "hand"},
            mode="continue",
        )
        self.assertTrue(warnings)
        self.assertIn("scene_continuity", CRAFT)
        film = contradictory_story()
        plan_warnings = director_plan.consistency_report(film).get("warnings") or []
        self.assertTrue(any(item.get("code") in ("continuity", "object_moved", "duration_short",
                                                 "repetition_phase", "action_result")
                            or item.get("code") == "continuity" for item in plan_warnings)
                        or any("continuity" in str(item) for item in plan_warnings))
        reviewed = film_rules.review(correct_story())
        self.assertIn("scene_continuity", reviewed)
        self.assertIn("select_packs", PLANNER)
        self.assertIn('select_packs("rewrite")', REWRITE)
        packs = cinematic_craft.select_packs("rewrite")
        self.assertIn("continuity", packs.lower())
        self.assertEqual(packs.count("CINEMATIC CRAFT"), 1)

    def test_source_text_is_preserved(self):
        film = correct_story()
        original = [item["text"] for item in film["shots"]]
        scene_continuity.review_film(film)
        self.assertEqual([item["text"] for item in film["shots"]], original)
