import json
from pathlib import Path

import pytest

from core.music_intelligence import MusicEvent, MusicIntelligenceService
from core.osc_protocol import OSCProtocolAdapter


def _fixture():
    path = (
        Path(__file__).parent
        / "fixtures"
        / "music_intelligence"
        / "sonata_expanded_semantic_trace.json"
    )
    return json.loads(path.read_text(encoding="utf-8"))


def test_sonata_expanded_trace_keeps_legacy_routes_and_adds_authored_events():
    fixture = _fixture()
    adapter = OSCProtocolAdapter()
    decoded = []
    events = []

    for sequence, packet in enumerate(fixture["packets"], start=1):
        args = [
            fixture["session_id"],
            sequence,
            *packet.get("arguments", []),
        ]
        if "event" in packet:
            args.append(json.dumps(packet["event"], separators=(",", ":")))
        item = adapter.decode(
            f"/eli_lab/v1/{packet['route']}",
            tuple(args),
        )
        decoded.append(item.kind)
        if item.kind == "music.event":
            events.append(MusicEvent.from_json(item.payload["event_json"]))

    assert decoded == [
        "transport.start",
        "transport.tempo",
        "clock.bar",
        "music.event",
        "music.event",
        "clock.bar",
        "music.event",
        "music.event",
        "music.event",
        "music.event",
        "music.event",
    ]
    assert [item.event_kind for item in events] == [
        "section_enter",
        "phrase_enter",
        "tempo_change",
        "transport_pause",
        "transport_resume",
        "transport_rewind",
        "phrase_enter",
    ]
    assert events[0].payload["section_id"] == "in"
    assert events[1].payload["phrase_id"] == "sonata-phrase-1"
    assert events[2].payload["bpm"] == 124.0
    assert all(item.source_id == "sonata_expanded" for item in events[:3])
    assert all(item.source_class == "performer_action" for item in events[3:6])
    assert events[5].replay_policy == "never"
    assert events[6].event_id == events[1].event_id


def test_sonata_repeated_phrase_event_is_rejected_by_duplicate_identity():
    fixture = _fixture()
    events = [
        MusicEvent.from_json(json.dumps(packet["event"]))
        for packet in fixture["packets"]
        if packet["route"] == "music/event"
    ]
    service = MusicIntelligenceService()

    first = service.ingest(events[1], received_at=10.0, now=10.0)
    with pytest.raises(ValueError, match="Duplicate music event ID"):
        service.ingest(events[6], received_at=10.1, now=10.1)

    assert first is not None
    assert first.event_id == "sonata-expanded-test-20261207_phrase_4"
