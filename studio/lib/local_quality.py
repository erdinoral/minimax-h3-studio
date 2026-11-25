"""Compatibility hook for historical local-quality job records.

Automatic upscale/refinement is disabled. Render at the requested dimensions.
"""
VERSION = 0


def apply(graph, job):
    """Keep the original graph and requested output size unchanged."""
    job.pop('local_quality', None)
    return graph
