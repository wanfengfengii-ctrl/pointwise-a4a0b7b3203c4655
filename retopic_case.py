import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected

from tests.fixture import LiveFixture


def post(live, room, operation, code=200, **payload):
    reply = live.call(operation, room=room, **payload)
    assert reply.status == code, (operation, code, reply)
    return reply.body


def opening(live, room):
    post(live, room, "open_room", request_id="open-" + room, agenda="照明",
         seats=[{"seat_id": "a", "name": "甲"}])
    turn = post(live, room, "start_turn", request_id="s", seat_id="a")["turn_id"]
    host = post(live, room, "interrupt", request_id="h", turn_id=turn)
    return turn, host["interruption_id"]


def change(live, room, turn, request_id, topic):
    receipt = post(live, room, "retopic", request_id=request_id, turn_id=turn, topic=topic)
    for key, value in (("room", room), ("turn_id", turn), ("request_id", request_id),
                       ("topic", topic), ("status", "applied")):
        assert receipt[key] == value, receipt
    assert type(receipt["boundary"]) is int and receipt["boundary"] > 0, receipt
    return receipt


def origin(receipt):
    return {"kind": "retopic", "request_id": receipt["request_id"], "boundary": receipt["boundary"]}


def run_case(live, timing, feature):
    room = timing
    turn, interruption = opening(live, room)
    if feature and timing == "before":
        change(live, room, turn, "g0", "坡道")
        hosted = post(live, room, "air")
        assert hosted["source"] == {"kind": "chair", "source_id": interruption}, hosted
        assert hosted["topic"] == "照明" and hosted["topic_origin"] == {"kind": "agenda"}, hosted

    gate = live.controls.hold(room, "y", "restore")
    live.controls.drop_reply(room, "y")
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(live.call, "yield", room=room, request_id="y", interruption_id=interruption)
        try:
            gate.wait()
            assert post(live, room, "air")["source"] is None
            if feature and timing == "before":
                first = change(live, room, turn, "g", "无障碍")
                silent = post(live, room, "air")
                assert silent["source"] is None and silent["topic"] is None, silent
        finally:
            gate.release.set()
        try:
            pending.result(timeout=12)
        except RemoteDisconnected:
            pass
        else:
            raise AssertionError("expected the original return reply to be lost")

    restored = post(live, room, "air")
    assert restored["source"] == {"kind": "resident", "source_id": turn}, restored
    if feature:
        if timing == "after":
            first = change(live, room, turn, "g", "无障碍")
        air = post(live, room, "air")
        assert air["topic"] == "无障碍" and air["topic_origin"] == origin(first), air
        second = change(live, room, turn, "j", "公交")
        air = post(live, room, "air")
        assert air["source"] == restored["source"] and air["actions"] == restored["actions"], air
        assert air["topic"] == "公交" and air["topic_origin"] == origin(second), air
        live.reopen()
        assert change(live, room, turn, "g", "无障碍") == first
        assert post(live, room, "air") == air
        post(live, room, "retopic", 409, turn_id=turn, request_id="g", topic="公交")

    confirmed = post(live, room, "status", request_id="y")
    assert confirmed["status"] == "restored", confirmed
    post(live, room, "end_turn", request_id="e", turn_id=turn)
    sealed = post(live, room, "seal_room", request_id="c")
    live.reopen()
    read = post(live, room, "read_record", record_id=sealed["record_id"])
    assert read == sealed, read
    segments = read["segments"]
    assert read["agenda"] == "照明", read
    if feature:
        expected = [("照明", "s", None), ("照明", "h", None)]
        if timing == "after":
            expected.append(("照明", "y", None))
        expected.extend([("无障碍", "y", first), ("公交", "y", second)])
        assert len(segments) == len(expected), read
        for segment, (topic, opener, evidence) in zip(segments, expected):
            assert segment["topic"] == topic and segment["origin"]["request_id"] == opener, segment
            assert segment["topic_origin"] == (origin(evidence) if evidence else {"kind": "agenda"}), segment
            if opener == "y":
                assert segment["origin"]["air_id"] == confirmed["air_id"], segment
        resumed = [row for row in segments if row["origin"]["request_id"] == "y"]
        for earlier, later in zip(resumed, resumed[1:]):
            assert earlier["end"] == later["start"] == later["topic_origin"]["boundary"], read
        assert change(live, room, turn, "j", "公交") == second
    else:
        assert [(row["kind"], row["start"], row["end"], row["origin"]["request_id"])
                for row in segments] == [("resident", 1, 2, "s"), ("chair", 2, 3, "h"),
                                         ("resident", 4, 5, "y")], read
    return read


def check_ended(live):
    room = "ended"
    turn, interruption = opening(live, room)
    live.controls.pause_evidence(room)
    post(live, room, "end_turn", 202, request_id="e", turn_id=turn)
    live.controls.resume_evidence(room)
    before = post(live, room, "air")
    post(live, room, "retopic", 409, request_id="g", turn_id=turn, topic="公交")
    assert post(live, room, "air") == before
    post(live, room, "end_turn", request_id="e", turn_id=turn)
    result = post(live, room, "yield", request_id="y", interruption_id=interruption)
    assert result["status"] == "not_restored", result
    sealed = post(live, room, "seal_room", request_id="c")
    assert [segment["kind"] for segment in sealed["segments"]] == ["resident", "chair"], sealed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("baseline", "feature"))
    args = parser.parse_args()
    feature = args.mode == "feature"
    with LiveFixture() as live:
        for timing in ("before", "after"):
            print(json.dumps(run_case(live, timing, feature), ensure_ascii=False, indent=2))
        if feature:
            check_ended(live)


if __name__ == "__main__":
    main()
