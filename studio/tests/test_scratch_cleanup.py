import asyncio
import unittest
import httpx
from lib.scratch_cleanup import collect


class ScratchCleanupTests(unittest.TestCase):
    def check(self, state, post_status=200, get_status=200):
        calls = []
        def handler(request):
            calls.append(request.method)
            if request.method == 'GET':
                return httpx.Response(get_status, json=state)
            self.assertEqual(request.url.path, '/h3-continuum/storage/cleanup')
            self.assertEqual(request.content, b'{}')
            return httpx.Response(post_status, json={'roots': []})
        async def scenario():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                return await collect(client, 'http://localhost:8188/')
        result = asyncio.run(scenario())
        return calls, result

    def test_only_collects_deletable_scratch(self):
        calls, result = self.check({'roots': [{'deletable_bytes': 100}]})
        self.assertEqual(calls, ['GET', 'POST'])
        self.assertEqual(result, {'roots': []})

    def test_keeps_live_unknown_and_empty_storage(self):
        for state in ({'busy': True}, {'read_only': True},
                      {'roots': [{'in_use_bytes': 100, 'unknown_bytes': 500}]}):
            calls, result = self.check(state)
            self.assertEqual(calls, ['GET'])
            self.assertIsNone(result)

    def test_render_starting_between_requests_is_skipped(self):
        calls, result = self.check({'roots': [{'deletable_bytes': 100}]}, post_status=409)
        self.assertEqual(calls, ['GET', 'POST'])
        self.assertIsNone(result)

    def test_older_backend_remains_usable(self):
        self.assertEqual(self.check({}, get_status=404), (['GET'], None))
