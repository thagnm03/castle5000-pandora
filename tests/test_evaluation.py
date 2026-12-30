import unittest

from castle_search.matching import spatial_match, temporal_matches
from castle_search.planning import Frame, RankedFrame, Region
from contest_scores import summarize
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

    def test_contest_mean_weights_each_task_equally(self):
        rows = [
            {"team": "A", "group": "KIS", "task": "KIS1", "score": "0"},
            {"team": "A", "group": "KIS", "task": "KIS2", "score": "30"},
            {"team": "A", "group": "QA", "task": "QA1", "score": "90"},
        ]
        [team] = summarize(rows)
        self.assertEqual(team["overall"], 40)
        self.assertEqual(team["KIS_positive"], 1)
        with self.assertRaises(ValueError):
            summarize(rows + rows[:1])
