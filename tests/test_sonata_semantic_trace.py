import json
from pathlib import Path

from core.music_intelligence import MusicEvent, MusicIntelligenceService
from core.osc_protocol import OSCProtocolAdapter


def _fixture():
    path = (
        Path(__file__).parent
        / "fixtures"
        / "m7_c3"
        / "sonata_expanded_semantic_trace.json"
    )
    return json.loads(path.read_text(encoding="utf-8"))


def test_sonata_expanded_semantic_trace_decodes_with_legacy_routes_unchanged():
    fixture = _fixture()
    adapter = OSCProtocolAdapter()
    decoded = []
    semantic_events = []

    for sequence, packet in enumerate(fixture["packets"], start=1):
        args = [
            fixture["session_id"],
            sequence,
            *packet.get("arguments", []),
        ]
        if "event" in packet:
            args.append(json.dumps(packet["event"], separators=(",", ":")))
        decoded_event = adapter.decode(
            f"/eli_lab/v1/{packet['route']}",
            tuple(args),
        )
        decoded.append(decoded_event.kind)
        if decoded_event.kind == "music.event":
            semantic_events.append(
                MusicEvent.from_json(decoded_event.payload["event_json"])
            )

    assert decoded[:3] == [
        "transport.start",
        "transport.tempo",
        "clock.bar",
    ]
    assert decoded[3:] == ["music.event"] * 8
    assert [item.event_kind for item in semantic_events] == [
        "section_enter",
        "phrase_enter",
        "tempo_change",
        "transport_pause",
        "transport_resume",
        "transport_rewind",
        "phrase_enter",
        "phrase_enter",
    ]
    assert semantic_events[0].payload["section_id"] == "in"
    assert semantic_events[1].payload["phrase_id"] == "sonata-phrase-1"
    assert semantic_events[2].payload["bpm"] == 124.0
    assert all(item.source_id == "sonata_expanded" for item in semantic_events[:3])
    assert all(item.source_class == "performer_action" for item in semantic_events[3:6])
    assert semantic_events[5].replay_policy == "never"
    assert semantic_events[6].event_id == semantic_events[1].event_id


def test_sonata_repeated_phrase_identity_is_rejected_by_music_event_ingest():
    fixture = _fixture()
    semantic = [
        MusicEvent.from_dict(packet["event"])
        for packet in fixture["packets"]
        if packet["route"] == "music/event"
    ]
    service = MusicIntelligenceService()
    first = service.ingest(semantic[1], received_at=10.0, now=10.0)
    duplicate = service.ingest(semantic[6], received_at=10.1, now=10.1)

    assert first is not None
    assert first.event_id == "sonata-expanded-test-20261207_phrase_4"
    assert duplicate is None
