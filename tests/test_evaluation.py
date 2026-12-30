import unittest

from castle_search.matching import spatial_match, temporal_matches
from castle_search.planning import Frame, RankedFrame, Region
from evaluate import image_metrics


class EvaluationTests(unittest.TestCase):
    def test_frame_gap_includes_boundary_and_checks_order(self):
        target = RankedFrame(Frame.from_path(1, "12_635.jpg"), 1)
        clue = RankedFrame(Frame.from_path(2, "12_595.jpg"), 2)
        self.assertEqual(temporal_matches([target], [clue], "after", 40), [(target, clue)])
        self.assertFalse(temporal_matches([target], [clue], "after", 30))
        self.assertFalse(temporal_matches([target], [clue], "before", 40))
        self.assertTrue(temporal_matches([clue], [target], "before", 40))

    def test_regions_must_be_distinct_and_in_order(self):
        a = Region(vector_id=1, score=.7, bbox=(.316, .437, .106, .24))
        b = Region(vector_id=2, score=.8, bbox=(.419, 0, .065, .164))
        self.assertIsNotNone(spatial_match([a], [b], "left_of"))
        self.assertIsNone(spatial_match([a], [b], "right_of"))
        self.assertIsNone(spatial_match([a], [a], "overlaps"))

    def test_repeated_answer_counts_once(self):
        result = image_metrics(["x", "a", "a", "b"], {"a", "b"}, 3)
        self.assertEqual(result["precision"], 1 / 3)
        self.assertEqual(result["recall"], .5)
        self.assertEqual(result["average_precision"], .25)
        self.assertEqual(result["reciprocal_rank"], .5)
