from __future__ import annotations

import pytest

from rendering.compositor import _COMPOSITE_FRAG
from rendering.layer_feedback import LayerFeedbackBank


class _FakeTexture:
    def __init__(self, ctx, size, components, dtype="f1", payload=b"") -> None:
        self.ctx = ctx
        self.size = size
        self.components = components
        self.dtype = dtype
        self.payload = payload
        self.released = False
        self.glo = id(self)
        self.filter = None
        self.repeat_x = True
        self.repeat_y = True

    def release(self) -> None:
        self.released = True


class _FakeFramebuffer:
    def __init__(self, source) -> None:
        self.source = source
        self.released = False

    def release(self) -> None:
        self.released = True


class _FakeContext:
    LINEAR = 1

    def __init__(self) -> None:
        self.copies = 0
        self.framebuffers = 0
        self.textures: list[_FakeTexture] = []

    def texture(self, size, components, dtype="f1"):
        texture = _FakeTexture(self, size, components, dtype)
        self.textures.append(texture)
        return texture

    def framebuffer(self, color_attachments):
        self.framebuffers += 1
        return _FakeFramebuffer(color_attachments[0])

    def copy_framebuffer(self, destination, source_framebuffer) -> None:
        self.copies += 1
        destination.payload = bytes(source_framebuffer.source.payload)


def _source(context: _FakeContext, value: int, size=(4, 4), components=4):
    return _FakeTexture(
        context,
        size,
        components,
        "f1",
        bytes([value]) * (size[0] * size[1] * components),
    )


def test_gpu_layer_feedback_is_delayed_and_uses_gpu_copies() -> None:
    context = _FakeContext()
    bank = LayerFeedbackBank(context, max_frames=3, max_total_bytes=1024)
    first = _source(context, 11)
    second = _source(context, 22)

    assert bank.record("layer-a", first, 1.0)
    assert bank.texture("layer-a", 1).payload[0] == 11
    assert bank.record("layer-a", second, 2.0)
    assert bank.texture("layer-a", 1).payload[0] == 22
    assert bank.texture("layer-a", 2).payload[0] == 11
    assert context.copies == 2
    assert bank.total_bytes == 2 * 4 * 4 * 4


def test_gpu_layer_feedback_rejects_duplicate_or_out_of_order_timestamps() -> None:
    context = _FakeContext()
    bank = LayerFeedbackBank(context)
    source = _source(context, 4)

    assert bank.record("layer-a", source, 2.0)
    assert not bank.record("layer-a", source, 2.0)
    assert not bank.record("layer-a", source, 1.0)
    assert bank.frame_count("layer-a") == 1
    assert context.copies == 1


def test_gpu_layer_feedback_is_output_local_and_releases_textures() -> None:
    preview_context = _FakeContext()
    projector_context = _FakeContext()
    preview = LayerFeedbackBank(preview_context)
    projector = LayerFeedbackBank(projector_context)
    source_preview = _source(preview_context, 31)
    source_projector = _source(projector_context, 32)

    assert preview.record("same-layer", source_preview, 1.0)
    assert projector.record("same-layer", source_projector, 1.0)
    assert preview.texture("same-layer") is not projector.texture("same-layer")
    assert preview.texture("same-layer").ctx is preview_context
    assert projector.texture("same-layer").ctx is projector_context

    preview_texture = preview.texture("same-layer")
    projector_texture = projector.texture("same-layer")
    preview.release()
    projector.release()
    assert preview_texture.released
    assert projector_texture.released
    assert preview.total_bytes == projector.total_bytes == 0


def test_gpu_layer_feedback_resets_on_source_size_change() -> None:
    context = _FakeContext()
    bank = LayerFeedbackBank(context)
    assert bank.record("layer-a", _source(context, 1), 1.0)
    old_texture = bank.texture("layer-a", 1)

    assert bank.record("layer-a", _source(context, 2, size=(8, 4)), 2.0)
    assert old_texture.released
    assert bank.frame_count("layer-a") == 1
    assert bank.texture("layer-a", 1).size == (8, 4)


def test_gpu_layer_feedback_enforces_layer_and_memory_caps() -> None:
    context = _FakeContext()
    bank = LayerFeedbackBank(
        context,
        max_layers=2,
        max_frames=2,
        max_frame_bytes=64,
        max_total_bytes=128,
    )
    first = _source(context, 1)
    second = _source(context, 2)
    third = _source(context, 3)

    assert bank.record("a", first, 1.0)
    assert bank.record("a", second, 2.0)
    assert bank.total_bytes == 128
    assert bank.record("b", third, 3.0)
    assert bank.total_bytes == 128
    assert bank.layer_count <= 2
    assert not bank.record("too-large", _source(context, 4, size=(8, 8)), 4.0)


def test_gpu_layer_feedback_rejects_cross_context_source_texture() -> None:
    first_context = _FakeContext()
    second_context = _FakeContext()
    bank = LayerFeedbackBank(first_context)
    with pytest.raises(ValueError, match="different GL context"):
        bank.record("layer", _source(second_context, 1), 1.0)


def test_gpu_layer_feedback_invalidates_source_framebuffer_and_history() -> None:
    context = _FakeContext()
    bank = LayerFeedbackBank(context)
    source = _source(context, 61)

    assert bank.record("layer", source, 1.0)
    old_feedback = bank.texture("layer", 1)
    assert old_feedback is not None
    assert context.framebuffers == 1

    bank.invalidate_source(source)
    assert old_feedback.released
    assert bank.texture("layer", 1) is None
    assert bank.frame_count("layer") == 0


def test_gpu_layer_feedback_reuses_source_framebuffer_for_same_source() -> None:
    context = _FakeContext()
    bank = LayerFeedbackBank(context)
    source = _source(context, 8)

    assert bank.record("layer", source, 1.0)
    assert bank.record("layer", source, 2.0)
    assert context.framebuffers == 1
    assert context.copies == 2


def test_gpu_layer_feedback_default_budget_holds_five_full_hd_rgba_frames() -> None:
    from rendering.layer_feedback import MAX_LAYER_FEEDBACK_TOTAL_BYTES

    one_frame = 1920 * 1080 * 4
    assert MAX_LAYER_FEEDBACK_TOTAL_BYTES >= one_frame * 5


def test_compositor_shader_exposes_layer_echo_and_stutter_routes() -> None:
    assert "uniform sampler2D u_layer_history;" in _COMPOSITE_FRAG
    assert "uniform int u_layer_history_valid;" in _COMPOSITE_FRAG
    assert "stage_type == 14 || stage_type == 15" in _COMPOSITE_FRAG
    assert "u_layer_history_mode == 14" in _COMPOSITE_FRAG
    assert "u_layer_history_mode == 15" in _COMPOSITE_FRAG
    assert "u_fx_stage_decay[i]" in _COMPOSITE_FRAG
