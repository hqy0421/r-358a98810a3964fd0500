"""Own repair choices and produce a fresh fit for every use of the trial plan."""

from dataclasses import dataclass, replace

from bookmend.casework import RESERVE_UM, Loss, Material, Survey
from bookmend.case.orientation import (
    UNKNOWN,
    LeafMark,
    LeafPlacement,
    ORIENTATIONS,
    place_loss,
    place_mark,
)
from bookmend.cutting import cut_guard, cut_lining
from bookmend.fitting import Fit, compare


# A guard whose leaf orientation is not confirmed is held back from cutting.
ORIENTATION_PROBLEM = "Leaf orientation is not confirmed; the piece is held back from cutting."


@dataclass(frozen=True)
class GuardChoice:
    stock: str = "kozo"
    lap: int = 5


class Job:
    def __init__(self, survey: Survey, catalog: dict[str, Material]):
        self.original = survey
        self.catalog = catalog
        self.guards = {loss.key: GuardChoice() for loss in survey.losses}
        # Hand measurements in the loose leaf's own frame. They are retained even
        # while orientation is unconfirmed, and every orientation turn recomputes
        # the working geometry from these initial readings rather than from a
        # previously mapped value.
        self.measured_losses = {loss.key: loss for loss in survey.losses}
        # One orientation decision per leaf; a fresh trial starts unconfirmed.
        self.placements = {
            loss.leaf: LeafPlacement(loss.leaf, UNKNOWN) for loss in survey.losses
        }
        self.lining = "tissue"
        self.tension = "normal"
        self.reversible = True
        # Readings are edited directly on the working survey and survive turns.
        # The working losses are always derived from the hand readings plus the
        # current orientation decisions.
        self.survey = self._derive_survey()

    def _leaf_of(self, key: str) -> str:
        return self.measured_losses[key].leaf

    def orientation_of(self, key: str) -> str:
        return self.placements[self._leaf_of(key)].orientation

    def _derive_survey(self) -> Survey:
        # Always restart from the frozen hand readings, never from a value that
        # was already mapped into the volume frame, so repeated turns cannot drift.
        template = self.survey if hasattr(self, "survey") else self.original
        losses = tuple(
            place_loss(
                self.measured_losses[key],
                self.orientation_of(key),
                template.height,
            )
            for key in self.measured_losses
        )
        return replace(template, losses=losses)

    def configure(self, lining: str, tension: str, reversible: bool) -> None:
        if lining not in self.catalog or tension not in RESERVE_UM:
            raise ValueError("Choose a known lining and tension.")
        self.lining = lining
        self.tension = tension
        self.reversible = reversible

    def change_guard(self, key: str, start: int, end: int, depth: int, stock: str, lap: int) -> None:
        if key not in self.guards or stock not in self.catalog:
            raise ValueError("Choose a known loss and guard stock.")
        if not 0 <= lap <= 30:
            raise ValueError("Lap must be 0–30 mm.")
        old = self.measured_losses[key]
        updated: Loss = replace(old, start=start, end=end, depth=depth)
        updated.validate(self.survey.height)
        self.measured_losses[key] = updated
        # Recompute the in-volume position from the hand reading under the
        # current orientation instead of editing a mapped value in place.
        self.survey = self._derive_survey()
        self.guards[key] = GuardChoice(stock, lap)

    def set_orientation(self, leaf: str, orientation: str) -> None:
        if leaf not in self.placements:
            raise ValueError("Choose a known loose leaf.")
        if orientation not in ORIENTATIONS:
            raise ValueError("Choose a known leaf orientation.")
        current = self.placements[leaf]
        self.placements[leaf] = LeafPlacement(leaf, orientation, current.marks)
        # Every turn restarts from the initial hand readings.
        self.survey = self._derive_survey()

    def set_mark(self, leaf: str, mark: LeafMark) -> None:
        if leaf not in self.placements:
            raise ValueError("Choose a known loose leaf.")
        mark.validate(self.survey.height)
        current = self.placements[leaf]
        marks = tuple(item for item in current.marks if item.key != mark.key) + (mark,)
        self.placements[leaf] = LeafPlacement(leaf, current.orientation, marks)

    def mapped_marks(self, leaf: str) -> tuple[LeafMark, ...]:
        placement = self.placements[leaf]
        return tuple(
            place_mark(mark, placement.orientation, self.survey.height)
            for mark in placement.marks
        )

    def change_trial_reading(self, index: int, clearance: int) -> None:
        readings = list(self.survey.readings)
        item = replace(readings[index], trial_um=clearance)
        item.validate()
        readings[index] = item
        self.survey = replace(self.survey, readings=tuple(readings))

    def preview(self) -> Fit:
        parts = []
        if self.lining:
            parts.append(cut_lining(
                self.survey, self.catalog[self.lining], self.tension, self.reversible,
            ))
        for loss in self.survey.losses:
            choice = self.guards[loss.key]
            part = cut_guard(
                self.survey, loss, self.catalog[choice.stock], choice.lap,
                self.tension, self.reversible,
            )
            if self.orientation_of(loss.key) == UNKNOWN:
                part = replace(part, problems=part.problems + (ORIENTATION_PROBLEM,))
            parts.append(part)
        return compare(self.survey, tuple(parts), self.tension)
