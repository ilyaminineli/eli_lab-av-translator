from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

MAX_SPATIAL_RESOLUTION = 64
MAX_SPATIAL_INSTANCES = 16
MAX_SPATIAL_PIXELS = 2_073_600
MAX_SPATIAL_OUTPUT = (1920, 1080)

_VERTEX_SHADER = """#version 330
in vec2 in_position;
uniform mat4 u_mvp;
uniform mat4 u_model;
uniform float u_time;
uniform float u_displacement;
uniform float u_frequency;
uniform float u_rotation_phase;
uniform int u_seed;
uniform int u_instance_count;
uniform int u_instance_columns;
uniform float u_instance_spacing;
uniform vec3 u_color_a;
uniform vec3 u_color_b;
out vec3 v_normal;
out vec3 v_color;

float surface_height(vec2 p) {
    float phase = u_rotation_phase + u_time * 0.18
        + float(u_seed % 997) * 0.0062831853;
    return sin(p.x * u_frequency + phase)
        * cos(p.y * u_frequency * 0.73 - phase)
        * u_displacement;
}

void main() {
    int columns = max(1, u_instance_columns);
    int rows = max(1, (u_instance_count + columns - 1) / columns);
    int index = gl_InstanceID;
    vec2 cell = vec2(float(index % columns), float(index / columns));
    vec2 offset = (
        cell - vec2(float(columns - 1) * 0.5, float(rows - 1) * 0.5)
    ) * u_instance_spacing;
    vec2 p = in_position + offset;
    float phase = u_rotation_phase + u_time * 0.18
        + float(u_seed % 997) * 0.0062831853;
    float sx = sin(p.x * u_frequency + phase);
    float cx = cos(p.x * u_frequency + phase);
    float sy = sin(p.y * u_frequency * 0.73 - phase);
    float cy = cos(p.y * u_frequency * 0.73 - phase);
    float height = sx * cy * u_displacement;
    float dx = cx * cy * u_frequency * u_displacement;
    float dy = -sx * sy * u_frequency * 0.73 * u_displacement;
    vec4 local_position = vec4(p, height, 1.0);
    gl_Position = u_mvp * local_position;
    v_normal = normalize(mat3(u_model) * normalize(vec3(-dx, -dy, 1.0)));
    float ridge = 0.5 + 0.5 * sin((p.x + p.y) * u_frequency * 0.7 + phase);
    v_color = mix(u_color_a, u_color_b, ridge);
}
"""

_FRAGMENT_SHADER = """#version 330
in vec3 v_normal;
in vec3 v_color;
out vec4 frag_color;

void main() {
    vec3 normal = normalize(v_normal);
    vec3 light_direction = normalize(vec3(-0.35, 0.55, 0.76));
    float diffuse = max(dot(normal, light_direction), 0.0);
    float light = 0.24 + diffuse * 0.76;
    frag_color = vec4(v_color * light, 1.0);
}
"""


@dataclass(frozen=True)
class SpatialCapabilities:
    """Capabilities required by the bounded OpenGL 3.3 spatial prototype."""

    version_code: int
    supports_gl33: bool
    supports_depth_buffer: bool
    supports_instancing: bool


def detect_spatial_capabilities(context: Any) -> SpatialCapabilities:
    """Inspect the active per-output context without requiring newer GL features."""
    version = getattr(context, "version_code", 0)
    try:
        version_code = int(version or 0)
    except (TypeError, ValueError, OverflowError):
        version_code = 0
    if version_code <= 0:
        info = getattr(context, "info", {}) or {}
        try:
            version_code = int(info.get("GL_VER_CODE", 0))
        except (AttributeError, TypeError, ValueError, OverflowError):
            version_code = 0
    supports = version_code >= 330
    return SpatialCapabilities(
        version_code=version_code,
        supports_gl33=supports,
        supports_depth_buffer=supports,
        supports_instancing=supports,
    )


def grid_vertices(resolution: int) -> np.ndarray:
    """Build a static indexed-as-triangles XY grid; shader owns displacement."""
    resolution = max(2, min(MAX_SPATIAL_RESOLUTION, int(resolution)))
    axis = np.linspace(-0.34, 0.34, resolution + 1, dtype=np.float32)
    vertices = np.empty((resolution * resolution * 6, 2), dtype=np.float32)
    cursor = 0
    for row in range(resolution):
        for column in range(resolution):
            a = (axis[column], axis[row])
            b = (axis[column + 1], axis[row])
            c = (axis[column], axis[row + 1])
            d = (axis[column + 1], axis[row + 1])
            vertices[cursor : cursor + 6] = (a, b, c, b, d, c)
            cursor += 6
    return np.ascontiguousarray(vertices)


def _perspective(fov_degrees: float, aspect: float, near: float, far: float) -> np.ndarray:
    f = 1.0 / math.tan(math.radians(fov_degrees) / 2.0)
    matrix = np.zeros((4, 4), dtype=np.float32)
    matrix[0, 0] = f / max(aspect, 1e-6)
    matrix[1, 1] = f
    matrix[2, 2] = (far + near) / (near - far)
    matrix[2, 3] = (2.0 * far * near) / (near - far)
    matrix[3, 2] = -1.0
    return matrix


def _look_at(eye: np.ndarray, target: np.ndarray) -> np.ndarray:
    forward = target - eye
    forward /= max(float(np.linalg.norm(forward)), 1e-8)
    side = np.cross(forward, np.array([0.0, 1.0, 0.0], dtype=np.float32))
    side /= max(float(np.linalg.norm(side)), 1e-8)
    up = np.cross(side, forward)
    matrix = np.identity(4, dtype=np.float32)
    matrix[0, :3] = side
    matrix[1, :3] = up
    matrix[2, :3] = -forward
    matrix[0, 3] = -np.dot(side, eye)
    matrix[1, 3] = -np.dot(up, eye)
    matrix[2, 3] = np.dot(forward, eye)
    return matrix


def _rotation_model(rotation_degrees: float, pitch_degrees: float = -24.0) -> np.ndarray:
    yaw = math.radians(rotation_degrees)
    pitch = math.radians(pitch_degrees)
    rotate_y = np.array(
        [
            [math.cos(yaw), 0.0, math.sin(yaw), 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [-math.sin(yaw), 0.0, math.cos(yaw), 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float32,
    )
    rotate_x = np.array(
        [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, math.cos(pitch), -math.sin(pitch), 0.0],
            [0.0, math.sin(pitch), math.cos(pitch), 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float32,
    )
    return rotate_y @ rotate_x


def _color(value: object, fallback: tuple[float, float, float]) -> tuple[float, float, float]:
    raw = str(value or "").strip().lstrip("#")
    if len(raw) == 8:
        raw = raw[:6]
    if len(raw) != 6:
        return fallback
    try:
        return tuple(int(raw[index : index + 2], 16) / 255.0 for index in (0, 2, 4))
    except ValueError:
        return fallback


class SpatialMeshRenderer:
    """Per-Compositor 3D renderer. Its texture, depth buffer and mesh are never shared."""

    def __init__(self, context: Any) -> None:
        self.ctx = context
        self.capabilities = detect_spatial_capabilities(context)
        self.available = bool(self.capabilities.supports_gl33)
        self.last_error: str | None = None
        self.program = None
        self.vertex_buffer = None
        self.vertex_array = None
        self.resolution = 0
        self.texture = None
        self.depth = None
        self.framebuffer = None
        self.size = (0, 0)
        if not self.available:
            return
        self.program = context.program(
            vertex_shader=_VERTEX_SHADER,
            fragment_shader=_FRAGMENT_SHADER,
        )

    def _ensure_mesh(self, resolution: int) -> None:
        if self.vertex_array is not None and self.resolution == resolution:
            return
        if self.vertex_array is not None:
            self.vertex_array.release()
            self.vertex_array = None
        if self.vertex_buffer is not None:
            self.vertex_buffer.release()
            self.vertex_buffer = None
        vertices = grid_vertices(resolution)
        self.vertex_buffer = self.ctx.buffer(vertices.tobytes())
        self.vertex_array = self.ctx.vertex_array(
            self.program,
            [(self.vertex_buffer, "2f", "in_position")],
        )
        self.resolution = resolution

    def _ensure_target(self, width: int, height: int) -> None:
        width, height = max(1, int(width)), max(1, int(height))
        scale = min(
            1.0,
            MAX_SPATIAL_OUTPUT[0] / width,
            MAX_SPATIAL_OUTPUT[1] / height,
            math.sqrt(MAX_SPATIAL_PIXELS / float(width * height)),
        )
        size = (max(1, int(width * scale)), max(1, int(height * scale)))
        if self.size == size:
            return
        self._release_target()
        import moderngl

        self.texture = self.ctx.texture(size, 4, dtype="f1")
        self.texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.texture.repeat_x = False
        self.texture.repeat_y = False
        self.depth = self.ctx.depth_renderbuffer(size)
        self.framebuffer = self.ctx.framebuffer(
            color_attachments=[self.texture],
            depth_attachment=self.depth,
        )
        self.size = size

    def _release_target(self) -> None:
        if self.framebuffer is not None:
            self.framebuffer.release()
            self.framebuffer = None
        if self.depth is not None:
            self.depth.release()
            self.depth = None
        if self.texture is not None:
            self.texture.release()
            self.texture = None
        self.size = (0, 0)

    def render(
        self,
        settings: dict[str, Any],
        width: int,
        height: int,
        time_seconds: float,
    ):
        """Render a displaced instanced surface; return a context-local color texture."""
        if not self.available or self.program is None:
            return None
        try:
            resolution = max(
                8, min(MAX_SPATIAL_RESOLUTION, int(settings.get("resolution", 32)))
            )
            instances = max(
                1, min(MAX_SPATIAL_INSTANCES, int(settings.get("instance_count", 1)))
            )
            self._ensure_mesh(resolution)
            self._ensure_target(width, height)
            if self.framebuffer is None or self.vertex_array is None:
                return None

            target_width, target_height = self.size
            self.framebuffer.use()
            self.ctx.viewport = (0, 0, target_width, target_height)
            self.framebuffer.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
            import moderngl

            self.ctx.enable(moderngl.DEPTH_TEST)
            camera_distance = max(
                1.5, min(8.0, float(settings.get("camera_distance", 3.4)))
            )
            model_rotation = (
                float(settings.get("rotation", 0.0))
                + float(time_seconds) * float(settings.get("rotation_speed", 7.0))
            )
            model = _rotation_model(model_rotation)
            view = _look_at(
                np.array([0.0, 0.0, camera_distance], dtype=np.float32),
                np.array([0.0, 0.0, 0.0], dtype=np.float32),
            )
            projection = _perspective(
                43.0, target_width / max(1.0, float(target_height)), 0.1, 40.0
            )
            mvp = projection @ view @ model
            self.program["u_mvp"].write(
                np.ascontiguousarray(mvp.T, dtype=np.float32).tobytes()
            )
            self.program["u_model"].write(
                np.ascontiguousarray(model.T, dtype=np.float32).tobytes()
            )
            self.program["u_time"].value = float(time_seconds)
            self.program["u_displacement"].value = max(
                0.0, min(0.6, float(settings.get("displacement", 0.16)))
            )
            self.program["u_frequency"].value = max(
                0.1, min(12.0, float(settings.get("frequency", 3.2)))
            )
            self.program["u_rotation_phase"].value = math.radians(
                max(-360.0, min(360.0, float(settings.get("phase", 0.0))))
            )
            self.program["u_seed"].value = max(
                0, min(2**31 - 1, int(settings.get("seed", 1138)))
            )
            columns = max(1, int(math.ceil(math.sqrt(instances))))
            self.program["u_instance_count"].value = instances
            self.program["u_instance_columns"].value = columns
            self.program["u_instance_spacing"].value = max(
                0.55, min(1.1, float(settings.get("instance_spacing", 0.82)))
            )
            self.program["u_color_a"].value = _color(
                settings.get("primary_color"), (0.91, 0.89, 0.84)
            )
            self.program["u_color_b"].value = _color(
                settings.get("secondary_color"), (0.47, 0.34, 0.64)
            )
            self.vertex_array.render(mode=moderngl.TRIANGLES, instances=instances)
            self.ctx.disable(moderngl.DEPTH_TEST)
            self.last_error = None
            return self.texture
        except Exception as exc:
            self.last_error = str(exc)
            try:
                import moderngl

                self.ctx.disable(moderngl.DEPTH_TEST)
            except Exception:
                pass
            return None

    def release(self) -> None:
        self._release_target()
        if self.vertex_array is not None:
            self.vertex_array.release()
            self.vertex_array = None
        if self.vertex_buffer is not None:
            self.vertex_buffer.release()
            self.vertex_buffer = None
        if self.program is not None:
            self.program.release()
            self.program = None
        self.resolution = 0
        self.available = False


class SpatialRendererRegistry:
    """Own one spatial renderer per Layer inside exactly one output context.

    A registry is constructed by one Compositor. Preview and projector must
    construct separate registries, even when their Layer IDs are identical.
    Renderer construction can be injected in tests to verify owner isolation
    and lifecycle without requiring a native GL context.
    """

    MAX_RENDERERS = 4

    def __init__(
        self,
        context: Any,
        *,
        max_renderers: int = MAX_RENDERERS,
        renderer_factory: Callable[[Any], SpatialMeshRenderer] | None = None,
    ) -> None:
        self.context = context
        self.max_renderers = max(1, min(self.MAX_RENDERERS, int(max_renderers)))
        self._factory = renderer_factory or SpatialMeshRenderer
        self.renderers: dict[str, SpatialMeshRenderer] = {}
        self.failed: set[str] = set()

    def acquire(self, layer_id: str) -> SpatialMeshRenderer | None:
        """Get or create this output's renderer for one Layer, respecting caps."""
        key = str(layer_id)
        if not key or key in self.failed:
            return None
        existing = self.renderers.get(key)
        if existing is not None:
            return existing
        if len(self.renderers) >= self.max_renderers:
            return None
        renderer = self._factory(self.context)
        if not renderer.available:
            renderer.release()
            self.failed.add(key)
            return None
        self.renderers[key] = renderer
        return renderer

    def mark_failed(self, layer_id: str) -> None:
        """Disable one failed Layer renderer and release its owned GL objects."""
        key = str(layer_id)
        self.failed.add(key)
        renderer = self.renderers.pop(key, None)
        if renderer is not None:
            renderer.release()

    def prune(self, retained_ids: set[str], visible_ids: set[str]) -> None:
        """Release hidden/removed/over-budget renderers and forget hidden failures."""
        for layer_id in tuple(self.renderers):
            if layer_id not in retained_ids:
                self.renderers.pop(layer_id).release()
        self.failed.intersection_update(visible_ids)

    def release(self) -> None:
        """Release every resource belonging to this output context."""
        for renderer in self.renderers.values():
            renderer.release()
        self.renderers.clear()
        self.failed.clear()
