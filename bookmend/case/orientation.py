"""Orientation of a loose leaf when it is laid back onto the volume spine.

Hand measurements of a loss and of its registration marks are read on the bench
in the loose leaf's own head-to-tail frame. The reading only maps onto the
volume's head-to-tail spine frame once the conservator has confirmed which edge
of the leaf meets the spine head. Until then the hand values are retained and
the leaf is held back from cutting.
"""

from dataclasses import dataclass

from bookmend.casework import Loss


# The leaf's head edge is not yet matched to either spine edge.
UNKNOWN = "unknown"
# The leaf's head edge meets the spine head (0 mm).
HEAD = "head"
# The leaf's head edge meets the spine tail (the leaf is turned end for end).
TAIL = "tail"

ORIENTATIONS = (UNKNOWN, HEAD, TAIL)


@dataclass(frozen=True)
class LeafMark:
    """A registration tick measured from the loose leaf's own head edge."""

    key: str
    position_mm: int

    def validate(self, height: int) -> None:
        if not 0 <= self.position_mm <= height:
            raise ValueError("Registration mark must lie within the leaf height.")


@dataclass(frozen=True)
class LeafPlacement:
    """Orientation decision for one loose leaf, with its hand-read marks."""

    leaf: str
    orientation: str = UNKNOWN
    marks: tuple[LeafMark, ...] = ()

    def validate(self) -> None:
        if self.orientation not in ORIENTATIONS:
            raise ValueError("Choose a known leaf orientation.")
        if len({mark.key for mark in self.marks}) != len(self.marks):
            raise ValueError("Registration mark keys must be unique.")

    @property
    def confirmed(self) -> bool:
        return self.orientation in (HEAD, TAIL)


def mirror(position: int, height: int) -> int:
    """Map a leaf-frame position onto the spine frame after an end-for-end turn."""
    return height - position


def place_loss(loss: Loss, orientation: str, height: int) -> Loss:
    """Map a hand-measured loss into the volume's head-to-tail frame.

    An unconfirmed leaf keeps its hand values untouched. A head-confirmed leaf
    needs no transform. A tail-confirmmed leaf is turned end for end, which swaps
    the two spine positions while leaving the missing-edge depth unchanged.
    """
    if orientation not in ORIENTATIONS:
        raise ValueError("Choose a known leaf orientation.")
    if orientation != TAIL:
        return loss
    start = mirror(loss.end, height)
    end = mirror(loss.start, height)
    placed = Loss(loss.key, loss.leaf, start, end, loss.depth)
    placed.validate(height)
    return placed


def place_mark(mark: LeafMark, orientation: str, height: int) -> LeafMark:
    """Map a hand-read registration tick onto the volume's head-to-tail frame."""
    if orientation not in ORIENTATIONS:
        raise ValueError("Choose a known leaf orientation.")
    if orientation != TAIL:
        return mark
    position = mirror(mark.position_mm, height)
    placed = LeafMark(mark.key, position)
    placed.validate(height)
    return placed
