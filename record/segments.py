from dataclasses import dataclass

from output.topic import topic_origin
from record.provenance import SegmentOrigin, resolve_origin


@dataclass(frozen=True)
class AudibleSegment:
    kind: str
    start: int
    end: int
    origin: SegmentOrigin
    topic: str | None = None
    topic_origin: dict | None = None


def project_segments(db, room, actions, topic_changes=(), agenda=None):
    """Project real sound changes into audible segments.

    Topic changes share the same room-wide ordering coordinate as air actions.
    A topic change while its turn is audible splits the segment immediately;
    one made during silence or while another source is on air only takes effect
    when that turn next speaks, so it never creates a segment of its own.
    """
    changes = sorted(topic_changes, key=lambda change: change.boundary)
    if changes and agenda is None:
        raise ValueError('topic changes require the room agenda')
    segments = []
    source = None
    origin = None
    start = None
    active_topic = None
    active_topic_origin = None
    change_index = 0

    def close_segment(end):
        if origin is None:
            return
        if changes:
            segments.append(AudibleSegment(
                source.kind, start, end, origin, active_topic, active_topic_origin,
            ))
        else:
            segments.append(AudibleSegment(source.kind, start, end, origin))

    last_coordinate = 0
    for action in actions:
        if action.room != room or action.air_id <= last_coordinate:
            raise ValueError('air actions must be ordered and belong to one room')
        while change_index < len(changes) and changes[change_index].boundary < action.air_id:
            change = changes[change_index]
            if (source is not None and source.kind == 'resident'
                    and source.source_id == change.turn_id):
                close_segment(change.boundary)
                start = change.boundary
                active_topic = change.topic
                active_topic_origin = topic_origin(change)
            change_index += 1
        if action.before != source or action.after == source:
            raise ValueError('air actions do not describe continuous sound changes')
        close_segment(action.air_id)
        next_origin = resolve_origin(db, action)
        source = action.after
        origin = next_origin
        if source is not None:
            start = action.air_id
            if source.kind == 'chair' or not changes:
                active_topic = agenda if changes else None
                active_topic_origin = {'kind': 'agenda'} if changes else None
            else:
                active_change = _latest_change_at(changes, change_index, source.source_id)
                if active_change is None:
                    active_topic = agenda
                    active_topic_origin = {'kind': 'agenda'}
                else:
                    active_topic = active_change.topic
                    active_topic_origin = topic_origin(active_change)
        last_coordinate = action.air_id
    if source is not None:
        raise ValueError('the last audible segment has no closing action')
    # Changes made during a trailing silent period never become audible segments.
    return segments


def _latest_change_at(changes, change_index, turn_id):
    latest = None
    for change in changes[:change_index]:
        if change.turn_id == turn_id:
            latest = change
    return latest
