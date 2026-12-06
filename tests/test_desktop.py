from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from bookmend.desktop import BenchWindow


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.window = BenchWindow(self.root)
        for leaf in self.window.job.placements:
            self.window.job.set_orientation(leaf, "head")
        self.window._refresh()
        self.root.update()

    def test_real_widget_flow_blocks_thick_guard_and_exports_corrected_blank(self):
        window = self.window
        self.assertTrue(self.root.winfo_ismapped())
        self.assertEqual(window.result.get(), "Trial fits · ready to cut")
        self.assertGreater(len(window.canvas.find_all()), 10)

        window.stock_picker.set("strong")
        window.guard_button.invoke()
        self.assertTrue(window.export_button.instate(["disabled"]))
        self.assertIn("accepted", window.parts.item("G06", "values")[-1])

        left, span = window._axis()
        window.canvas.event_generate("<Button-1>", x=round(left + span * 70 / 180), y=123)
        self.root.update()
        self.assertIn("67–74 mm", window.notice.get())
        self.assertIn("margin -270 µm", window.notice.get())

        window.stock_picker.set("kozo")
        window.guard_button.invoke()
        self.assertFalse(window.export_button.instate(["disabled"]))
        with TemporaryDirectory() as directory:
            filename = Path(directory) / "cut.svg"
            with patch("bookmend.desktop.filedialog.asksaveasfilename", return_value=str(filename)):
                window.export_button.invoke()
            root = ET.parse(filename).getroot()
            ns = {"s": "http://www.w3.org/2000/svg"}
            self.assertEqual(root.find("s:g[@id='G06']/s:rect", ns).attrib["height"], "34")

    def test_window_switches_samples_and_applies_trial_clearance(self):
        window = self.window
        window.sample_picker.current(1)
        window.sample_picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertEqual(window.loss_key.get(), "G03")
        self.assertEqual(window.fit.survey.height, 210)
        self.assertEqual(len(window.parts.get_children()), 5)

        window.trial_gap.set("240")
        window.reading_button.invoke()
        self.assertEqual(window.fit.survey.readings[0].before_um, 700)
        self.assertEqual(window.fit.survey.readings[0].trial_um, 240)
        self.assertIn("blocked", window.result.get())

    def test_unconfirmed_leaf_blocks_cutting_until_orientation_is_confirmed(self):
        from bookmend.workshop.orientation import OrientationPane

        window = self.window
        # A freshly reopened trial starts with every leaf unconfirmed.
        window.sample_picker.current(0)
        window.sample_picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertTrue(window.export_button.instate(["disabled"]))
        self.assertIn("awaiting orientation", window.detail.get())
        guard = window.parts.item("G06", "values")[-1]
        self.assertIn("orientation", guard.lower())

        pane = OrientationPane(window)
        self.root.update()
        pane.leaf.set("Leaf 06")
        pane.load_leaf()
        pane.choice.set("tail")
        pane.apply_orientation()
        self.root.update()
        # Leaf 06 is released and its loss is mirrored, while other leaves still gate.
        self.assertTrue(window.export_button.instate(["disabled"]))
        self.assertNotIn("orientation", window.parts.item("G06", "values")[-1].lower())
        hand = window.job.measured_losses["G06"]
        placed = next(loss for loss in window.job.survey.losses if loss.key == "G06")
        self.assertEqual(placed.start, window.job.survey.height - hand.end)
        pane.destroy()

        for leaf in window.job.placements:
            window.job.set_orientation(leaf, "head")
        window._refresh()
        self.root.update()
        self.assertFalse(window.export_button.instate(["disabled"]))
