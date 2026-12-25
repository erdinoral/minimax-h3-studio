import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock

sys.path.insert(0, str(Path(__file__).parents[1]))
import server
from lib import story_memory as m


class MemoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.film = dict(film_id="A", shots=[dict(text="özel mühür", chapter="Bölüm 1", review="approved")]
                         + [dict(text="walk") for _ in range(30)])
        for p in (patch.object(server, "DATA", self.root), patch.object(server.cinema, "load", return_value=self.film)):
            p.start()
            self.addCleanup(p.stop)
        self.body = server.StoryMemoryBody(film_id="A", revision=0, rules="winter", events="lost",
                                          knowledge="only Ada knows", threads="key")

    async def test_versions_and_film_isolation(self):
        await server.put_story_memory(self.body)
        self.assertEqual((await server.get_story_memory("A"))["revision"], 1)
        self.assertEqual(m.read(self.root, "B")["rules"], "")
        with self.assertRaises(server.HTTPException) as stale:
            await server.put_story_memory(self.body)
        self.assertEqual(stale.exception.status_code, 409)
        self.film["film_id"] = "B"
        with self.assertRaises(server.HTTPException):
            await server.get_story_memory("A")
        with self.assertRaises(server.HTTPException):
            await server.put_story_memory(self.body)

    async def test_recall_and_context_reset(self):
        await server.put_story_memory(self.body)
        async def capture(body, film):
            return server._story_context.get()
        with patch.object(server, "_director_chat_turn", capture):
            msg = server.DirectorChatBody(cinema_studio=True, message="MÜHÜR", expected_film_id="A")
            context = await server.director_chat(msg)
            for value in ("özel mühür", "Bölüm 1", "only Ada knows", '"number": 31', '"approved": true'):
                self.assertIn(value, context)
            self.assertEqual(server._story_context.get(), "")
            msg.cinema_studio = False
            self.assertEqual(await server.director_chat(msg), "")
            msg.cinema_studio = True
            msg.session_id = "old"
            with patch.dict(server._sessions, {"old": {"memory_film_id":"B"}}):
                with self.assertRaises(server.HTTPException):
                    await server.director_chat(msg)

    async def test_planner_receives_memory(self):
        await server.put_story_memory(self.body)
        with patch.object(server.llm, "healthy", AsyncMock(return_value=True)), patch.object(
                server.llm, "resolve_model", AsyncMock(return_value="test")), patch.object(
                server.cinema_planner, "generate_package", AsyncMock(return_value={})) as generate:
            await server.cinema_ai_plan(server.CinemaAIPlanBody(story="mühür", film_id="A"))
            prompt = generate.await_args.args[2][0]["content"]
            self.assertIn("only Ada knows", prompt)
            self.assertIn("özel mühür", prompt)

    def test_disabled_and_long_history(self):
        self.film["shots"].append(dict(text="hidden", enabled=False))
        self.assertNotIn("hidden", m.context(self.root, self.film, "hidden"))
        self.assertEqual(m.context(self.root, {"film_id":"B"}, "x"), "")
        self.assertEqual(m.context(self.root, {}, "x"), "")
