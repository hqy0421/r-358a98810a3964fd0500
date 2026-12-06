import unittest
from dataclasses import asdict
from tempfile import TemporaryDirectory
from pathlib import Path

from bookmend.case.documents import open_case, write_case
from bookmend.case.orientation import (
    HEAD,
    TAIL,
    UNKNOWN,
    LeafMark,
    LeafPlacement,
    place_loss,
    place_mark,
)
from bookmend.casework import load_bench
from bookmend.case.job import Job, ORIENTATION_PROBLEM


class OrientationMappingTests(unittest.TestCase):
    def setUp(self):
        catalog, surveys = load_bench()
        self.height = surveys[0].height
        self.loss = next(loss for loss in surveys[0].losses if loss.key == "G06")

    def test_head_and_unknown_keep_hand_values(self):
        for orientation in (UNKNOWN, HEAD):
            with self.subTest(orientation=orientation):
                self.assertEqual(place_loss(self.loss, orientation, self.height), self.loss)

    def test_tail_mirrors_around_spine_height_and_keeps_depth(self):
        turned = place_loss(self.loss, TAIL, self.height)
        self.assertEqual(turned.start, self.height - self.loss.end)
        self.assertEqual(turned.end, self.height - self.loss.start)
        self.assertEqual(turned.depth, self.loss.depth)
        self.assertEqual(turned.key, self.loss.key)
        self.assertEqual(turned.leaf, self.loss.leaf)
        # A second end-for-end turn restores the original hand interval.
        again = place_loss(turned, TAIL, self.height)
        self.assertEqual((again.start, again.end), (self.loss.start, self.loss.end))

    def test_marks_follow_the_same_frame_as_losses(self):
        mark = LeafMark("tick-a", 40)
        self.assertEqual(place_mark(mark, HEAD, self.height), mark)
        self.assertEqual(place_mark(mark, TAIL, self.height), LeafMark("tick-a", self.height - 40))

    def test_invalid_orientation_is_rejected(self):
        with self.assertRaises(ValueError):
            place_loss(self.loss, "sideways", self.height)
        with self.assertRaises(ValueError):
            LeafPlacement("Leaf 06", "sideways").validate()


class JobOrientationTests(unittest.TestCase):
    def setUp(self):
        catalog, surveys = load_bench()
        self.job = Job(surveys[0], catalog)
        self.height = surveys[0].height
        self.hand = next(loss for loss in surveys[0].losses if loss.key == "G06")

    def working_loss(self, key="G06"):
        return next(loss for loss in self.job.survey.losses if loss.key == key)

    def test_fresh_trial_starts_unconfirmed_and_retains_hand_values(self):
        self.assertEqual(self.job.orientation_of("G06"), UNKNOWN)
        self.assertEqual(self.working_loss(), self.hand)

    def test_unconfirmed_piece_is_held_back_but_hand_measurement_remains(self):
        fit = self.job.preview()
        guard = next(part for part in fit.parts if part.key == "G06")
        self.assertIn(ORIENTATION_PROBLEM, guard.problems)
        self.assertIn("G06", fit.uncovered)
        self.assertFalse(fit.ready)
        # The hand values are still on the working survey, unmapped.
        self.assertEqual(self.working_loss(), self.hand)

    def test_confirming_head_unblocks_the_same_loss_key(self):
        self.job.set_orientation("Leaf 06", HEAD)
        fit = self.job.preview()
        guard = next(part for part in fit.parts if part.key == "G06")
        self.assertNotIn(ORIENTATION_PROBLEM, guard.problems)
        self.assertEqual(self.working_loss(), self.hand)
        # Other leaves are still held back.
        self.assertFalse(fit.ready)
        self.assertIn("G19", fit.uncovered)

    def test_tail_orientation_maps_hand_loss_into_volume_frame(self):
        self.job.set_orientation("Leaf 06", TAIL)
        placed = self.working_loss()
        self.assertEqual(placed.start, self.height - self.hand.end)
        self.assertEqual(placed.end, self.height - self.hand.start)
        # Guard and cut piece keep the original loss identity, with the lap still
        # extending both ends of the mapped loss.
        self.assertEqual(self.job.guards["G06"].stock, "kozo")
        guard = next(part for part in self.job.preview().parts if part.key == "G06")
        lap = self.job.guards["G06"].lap
        self.assertEqual((guard.start, guard.end), (placed.start - lap, placed.end + lap))

    def test_repeated_turns_recompute_from_initial_reading_without_drift(self):
        self.job.set_orientation("Leaf 06", TAIL)
        first = self.working_loss()
        self.job.set_orientation("Leaf 06", HEAD)
        self.assertEqual(self.working_loss(), self.hand)
        self.job.set_orientation("Leaf 06", TAIL)
        self.job.set_orientation("Leaf 06", TAIL)
        # Every turn restarts from the hand reading, so the result is stable.
        self.assertEqual(self.working_loss(), first)
        self.job.set_orientation("Leaf 06", HEAD)
        self.assertEqual(self.working_loss(), self.hand)

    def test_guard_edit_under_tail_remaps_the_new_hand_reading(self):
        self.job.set_orientation("Leaf 06", TAIL)
        self.job.change_guard("G06", 50, 80, 4, "kozo", 5)
        placed = self.working_loss()
        self.assertEqual((placed.start, placed.end, placed.depth),
                         (self.height - 80, self.height - 50, 4))
        # The stored hand reading itself is in the leaf frame.
        self.assertEqual((self.job.measured_losses["G06"].start,
                          self.job.measured_losses["G06"].end), (50, 80))

    def test_dry_fit_and_cut_piece_follow_the_same_loss_after_turn(self):
        self.job.set_orientation("Leaf 06", HEAD)
        before = self.job.preview()
        before_guard = next(part for part in before.parts if part.key == "G06")
        self.job.set_orientation("Leaf 06", TAIL)
        after = self.job.preview()
        after_guard = next(part for part in after.parts if part.key == "G06")
        self.assertEqual(before_guard.key, after_guard.key)
        self.assertEqual(after_guard.start, self.height - before_guard.end)
        self.assertEqual(after_guard.end, self.height - before_guard.start)
        self.assertEqual(after_guard.width, before_guard.width)

    def test_registration_marks_map_with_orientation(self):
        self.job.set_mark("Leaf 06", LeafMark("pin", 30))
        self.assertEqual(self.job.mapped_marks("Leaf 06"), (LeafMark("pin", 30),))
        self.job.set_orientation("Leaf 06", TAIL)
        self.assertEqual(self.job.mapped_marks("Leaf 06"), (LeafMark("pin", self.height - 30),))

    def test_unknown_leaf_blocks_export_even_when_clearance_passes(self):
        for leaf in self.job.placements:
            self.job.set_orientation(leaf, HEAD)
        self.assertTrue(self.job.preview().ready)
        self.job.set_orientation("Leaf 06", UNKNOWN)
        self.assertFalse(self.job.preview().ready)


class OrientationPersistenceTests(unittest.TestCase):
    def setUp(self):
        catalog, surveys = load_bench()
        self.job = Job(surveys[0], catalog)
        self.height = surveys[0].height
        from bookmend.case.documents import CaseNotes
        self.notes = CaseNotes("Archive 203", "Bench worker", "2026-12-04", "Orientation case")

    def test_orientation_marks_and_turn_round_trip_through_case(self):
        self.job.set_mark("Leaf 06", LeafMark("pin", 30))
        self.job.set_orientation("Leaf 06", TAIL)
        self.job.set_orientation("Leaf 19", HEAD)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "case.json"
            write_case(path, self.notes, self.job)
            _, restored = open_case(path)
            self.assertEqual(restored.orientation_of("G06"), TAIL)
            self.assertEqual(restored.orientation_of("G19"), HEAD)
            self.assertEqual(restored.mapped_marks("Leaf 06"),
                             (LeafMark("pin", self.height - 30),))
            self.assertEqual(restored.preview(), self.job.preview())
            # A later turn still starts from the initial hand reading.
            restored.set_orientation("Leaf 06", HEAD)
            hand = next(loss for loss in self.job.original.losses if loss.key == "G06")
            self.assertEqual(next(loss for loss in restored.survey.losses if loss.key == "G06"), hand)

    def test_unconfirmed_orientation_is_persisted_and_keeps_export_blocked(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "case.json"
            write_case(path, self.notes, self.job)
            _, restored = open_case(path)
            self.assertEqual(restored.orientation_of("G06"), UNKNOWN)
            self.assertFalse(restored.preview().ready)

    def test_legacy_v1_case_opens_with_leaves_treated_as_head_confirmed(self):
        from bookmend.case.documents import CaseNotes
        for leaf in self.job.placements:
            self.job.set_orientation(leaf, HEAD)
        payload = {
            "format": "bookmend-case", "version": 1, "notes": asdict(self.notes),
            "source": asdict(self.job.original), "working": asdict(self.job.survey),
            "stock": [asdict(item) for item in self.job.catalog.values()],
            "guards": {key: asdict(choice) for key, choice in self.job.guards.items()},
            "settings": {"lining": "tissue", "tension": "normal", "reversible": True},
        }
        import json
        with TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            _, restored = open_case(path)
            self.assertEqual(restored.orientation_of("G06"), HEAD)
            self.assertTrue(restored.preview().ready)


if __name__ == "__main__":
    unittest.main()
