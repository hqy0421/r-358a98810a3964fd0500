"""Confirm loose-leaf orientation before mapping hand measurements into the volume.

Hand values for losses and registration marks stay in the leaf's own head-to-tail
frame until the conservator confirms which leaf edge meets the spine head. An
unconfirmed leaf is held back from cutting; every turn recomputes the in-volume
geometry from the initial hand reading.
"""

import tkinter as tk
from tkinter import ttk

from bookmend.case.orientation import HEAD, TAIL, UNKNOWN, LeafMark, LeafPlacement, ORIENTATIONS
from bookmend.workshop.panes import Pane


ORIENTATION_LABELS = {
    UNKNOWN: "Unconfirmed · hold from cutting",
    HEAD: "Leaf head → spine head",
    TAIL: "Leaf head → spine tail (turned)",
}


class OrientationPane(Pane):
    def __init__(self, owner):
        super().__init__(
            owner, "Loose leaf orientation",
            "Confirm which edge of each loose leaf meets the spine head. "
            "Loss and registration-mark readings stay in the leaf frame until confirmed; "
            "an unconfirmed leaf keeps its hand values but is held back from cutting.",
            "940x640",
        )
        self.owner = owner
        self.job = owner.job
        surface = self.surface

        selector = self.row()
        leaves = tuple(self.job.placements)
        self.leaf, self.leaf_picker = self.selection(
            selector, "Loose leaf", leaves, value=leaves[0] if leaves else "", width=22,
        )
        self.leaf_picker.bind("<<ComboboxSelected>>", lambda event: self.load_leaf())
        self.button(selector, "Refresh from bench", self.reload)

        controls = self.row()
        ttk.Label(controls, text="Confirmed orientation", style="Field.TLabel").pack(side="left", padx=(0, 6))
        self.choice = tk.StringVar()
        for value in ORIENTATIONS:
            ttk.Radiobutton(
                controls, text=ORIENTATION_LABELS[value], value=value,
                variable=self.choice, command=self.apply_orientation,
            ).pack(side="left", padx=(0, 12))

        marks = self.row()
        self.mark_key = self.entry(marks, "Mark key", "pin", 12)
        self.mark_position = self.entry(marks, "Hand position mm (from leaf head)", 0, 22)
        self.button(marks, "Record mark", self.add_mark)
        self.button(marks, "Remove selected mark", self.remove_mark)

        self.status_text = tk.StringVar()
        self.status = ttk.Label(surface, textvariable=self.status_text, style="Section.TLabel")
        self.status.pack(anchor="w", pady=(8, 2))
        self.mapping_text = tk.StringVar()
        self.mapping = ttk.Label(surface, textvariable=self.mapping_text, style="Field.TLabel", justify="left")
        self.mapping.pack(anchor="w", pady=(0, 6))

        self.grid = self.tree(surface, (
            ("Loss", 70), ("Hand start–end mm", 130), ("In-volume start–end mm", 150),
            ("Depth mm", 80), ("Orientation", 210), ("Cutting", 200),
        ), 6)
        self.mark_grid = self.tree(surface, (
            ("Mark", 110), ("Hand position mm", 140), ("In-volume position mm", 160),
        ), 4)
        self.load_leaf()
        self.paint_all()

    def reload(self):
        self.job = self.owner.job
        self.leaf_picker.configure(values=tuple(self.job.placements))
        self.load_leaf()
        self.paint_all()

    def current_leaf(self):
        return self.leaf.get()

    def leaf_losses(self):
        return [loss for loss in self.job.survey.losses if loss.leaf == self.current_leaf()]

    def hand_loss(self, key):
        return self.job.measured_losses[key]

    def load_leaf(self):
        leaf = self.current_leaf()
        if leaf not in self.job.placements:
            return
        self.choice.set(self.job.placements[leaf].orientation)
        self.paint_all()

    def apply_orientation(self):
        self.command(lambda: self.job.set_orientation(self.current_leaf(), self.choice.get()))
        self.owner.sync_orientation()
        self.paint_all()

    def add_mark(self):
        def action():
            mark = LeafMark(self.mark_key.get().strip(), int(self.mark_position.get()))
            self.job.set_mark(self.current_leaf(), mark)
        self.command(action)
        self.paint_all()

    def remove_mark(self):
        def action():
            selected = self.mark_grid.selection()
            if not selected:
                raise ValueError("Choose a registration mark to remove.")
            placement = self.job.placements[self.current_leaf()]
            key = selected[0]
            marks = tuple(mark for mark in placement.marks if mark.key != key)
            self.job.placements[self.current_leaf()] = LeafPlacement(
                placement.leaf, placement.orientation, marks,
            )
        self.command(action)
        self.paint_all()

    def paint_all(self):
        leaf = self.current_leaf()
        if leaf not in self.job.placements:
            return
        placement = self.job.placements[leaf]
        fit = self.job.preview()
        problems = {part.key: part.problems for part in fit.parts}

        rows = []
        for loss in self.leaf_losses():
            hand = self.hand_loss(loss.key)
            blocked = any("orientation" in issue.lower() for issue in problems.get(loss.key, ()))
            rows.append((loss.key, (
                loss.key,
                f"{hand.start}–{hand.end}",
                f"{loss.start}–{loss.end}",
                loss.depth,
                ORIENTATION_LABELS[placement.orientation],
                "Held back" if blocked else "Released",
            )))
        self.paint_rows(self.grid, rows)

        mapped = {mark.key: mark for mark in self.job.mapped_marks(leaf)}
        mark_rows = [
            (mark.key, (mark.key, mark.position_mm, mapped[mark.key].position_mm))
            for mark in placement.marks
        ]
        self.paint_rows(self.mark_grid, mark_rows)

        unconfirmed = sum(not item.confirmed for item in self.job.placements.values())
        if placement.confirmed:
            self.status_text.set(f"{leaf} · orientation confirmed ({ORIENTATION_LABELS[placement.orientation]})")
        else:
            self.status_text.set(f"{leaf} · orientation unconfirmed — cutting is held back")
        self.mapping_text.set(
            f"Hand measurements are read from the leaf's own head edge. "
            f"{unconfirmed} leaf(ves) across this case still need confirmation."
        )
