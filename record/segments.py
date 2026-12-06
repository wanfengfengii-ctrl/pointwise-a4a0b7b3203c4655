from dataclasses import dataclass

from record.provenance import SegmentOrigin, resolve_origin


@dataclass(frozen=True)
class AudibleSegment:
    kind: str
    start: int
    end: int
    origin: SegmentOrigin


def project_segments(db, room, actions):
    segments = []
    source = None
    origin = None
    for expected_air_id, action in enumerate(actions, start=1):
        if action.room != room or action.air_id != expected_air_id:
            raise ValueError('air actions must be consecutive and belong to one room')
        if action.before != source or action.after == source:
            raise ValueError('air actions do not describe continuous sound changes')
        next_origin = resolve_origin(db, action)
        if origin is not None:
            segments.append(AudibleSegment(source.kind, origin.air_id, action.air_id, origin))
        source = action.after
        origin = next_origin
    if source is not None:
        raise ValueError('the last audible segment has no closing action')
    return segments
