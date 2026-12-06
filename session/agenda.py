from dataclasses import dataclass

from session.store import identifier


@dataclass(frozen=True)
class Agenda:
    title: str


def normalize_agenda(value):
    return Agenda(identifier(value, 'agenda', 200))
