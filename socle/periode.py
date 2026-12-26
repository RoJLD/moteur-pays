"""When something is in force: an institution, a power, a relation, a rule."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Periode:
    """From `debut` included to `fin` excluded, so that a successor can start the day its predecessor ends.

    Without `debut`, the start is unknown and taken as earlier than any date asked for. Without `fin`, it is still in force.
    """

    debut: date | None = None
    fin: date | None = None

    def __post_init__(self):
        for x in (self.debut, self.fin):
            if x is not None and type(x) is not date:  # a datetime is a date too, but the two do not compare
                raise ValueError(f"{x!r} is not a date")
        if self.debut and self.fin and self.fin <= self.debut:
            raise ValueError(f"ends on {self.fin}, before it starts on {self.debut}")

    def contient(self, jour: date) -> bool:
        return (self.debut or date.min) <= jour < (self.fin or date.max)

    def chevauche(self, autre: "Periode") -> bool:
        return (self.debut or date.min) < (autre.fin or date.max) and (autre.debut or date.min) < (self.fin or date.max)

    def deborde(self, autre: "Periode") -> bool:
        """Whether part of this period is known to fall outside the other. An unknown start proves nothing."""
        trop_tot = self.debut is not None and autre.debut is not None and self.debut < autre.debut
        return trop_tot or (self.fin or date.max) > (autre.fin or date.max)
