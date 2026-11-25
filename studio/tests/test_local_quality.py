import copy
import unittest
from lib import local_quality


class LocalQualityTest(unittest.TestCase):
    def test_requested_dimensions_and_graph_are_preserved(self):
        for width, height in ((768, 1344), (1344, 768), (1088, 1920)):
            for version in (0, 1, 2):
                graph = {'sampler': {'class_type': 'Sampler', 'inputs': {'width': width, 'height': height}}}
                original = copy.deepcopy(graph)
                job = dict(width=width, height=height, quality='768', local_quality_version=version)
                self.assertIs(local_quality.apply(graph, job), graph)
                self.assertEqual(graph, original)
                self.assertEqual((job['width'], job['height']), (width, height))

    def test_stale_automatic_pass_metadata_is_removed(self):
        job = {'width': 768, 'height': 1344, 'local_quality': {'enabled': True}}
        local_quality.apply({}, job)
        self.assertNotIn('local_quality', job)
        self.assertEqual(local_quality.VERSION, 0)
