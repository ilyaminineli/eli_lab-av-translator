from __future__ import annotations

import hashlib
import math
from copy import deepcopy
from dataclasses import dataclass
from uuid import uuid4

from core.composition import Layer
from core.layer_manager import LayerManager
from core.visual_grammar import VisualPattern
from core.visual_model import VisualEvent, VisualLineage, VisualObject
from core.visual_variation import (
    VisualMotifVariation,
    VisualVariationEngine,
    VisualVariationRule,
)
from generators.catalog import normalize_settings

MAX_VISUAL_OPERATION_OBJECTS = 32
MAX_FRACTURE_SPREAD = 0.5
_MAX_LAYER_ID_LENGTH = 128
_UINT64_MAX = 18_446_744_073_709_551_615


@dataclass(frozen=True)
class VisualOperationResult:
    """Inspectable receipt for one committed visual composition operation."""

    operation_id: str
    operation: str
    created_layers: tuple[Layer, ...]
    source_object_ids: tuple[str, ...]
    variation: VisualMotifVariation | None = None

    @property
    def created_object_ids(self) -> tuple[str, ...]:
        return tuple(layer.visual_object_id for layer in self.created_layers)


class VisualCompositionOperations:
    """Detached, lineage-preserving operations over Layer-backed visual objects.

    Candidate construction is pure with respect to the live composition. The
    LayerManager rechecks source identity/revision/locks at the commit boundary,
    and Composition commits the complete layer/object batch or none of it.
    """

    def __init__(
        self,
        layer_manager: LayerManager,
        *,
        variation_engine: VisualVariationEngine | None = None,
    ) -> None:
        self.layer_manager = layer_manager
        self.variation_engine = variation_engine or VisualVariationEngine()

    @property
    def composition(self):
        return self.layer_manager.composition

    def set_layer_manager(self, layer_manager: LayerManager) -> None:
        """Rebind after project/session replacement."""
        self.layer_manager = layer_manager

    def execute_visual_event(self, event: VisualEvent) -> tuple[bool, str]:
        """Execute the existing safe VisualEvent subset through LayerManager.

        This is an application-tick action, not a scheduler. Timing and rewind
        semantics remain owned by PerformanceTimeline.
        """
        if not isinstance(event, VisualEvent):
            raise TypeError("Visual event execution requires a VisualEvent.")
        event.normalize()
        if event.time_domain != "bar_beat":
            return (
                False,
                "motif operations accept timeline-authored bar/beat events only",
            )
        if not event.object_id:
            return False, "visual event requires an explicit object target"
        target = self.composition.get_visual_object(event.object_id)
        if target is None:
            return False, "target visual object no longer exists"
        layer = self.composition.get_layer(target.layer_id)
        if layer is None:
            return False, "target layer no longer exists"
        if layer.locked:
            return False, "target layer is locked"

        payload = event.payload
        if event.event_type == "reveal":
            changes = {"visible": True}
        elif event.event_type == "conceal":
            changes = {"visible": False}
        elif event.event_type == "fade":
            opacity = self._bounded_range(
                payload.get("opacity", 0.0), 0.0, 1.0, "fade opacity"
            )
            changes = {"opacity": opacity}
        elif event.event_type == "move":
            position = payload.get("position")
            if not isinstance(position, (list, tuple)) or len(position) != 2:
                return False, "move event requires a two-value position"
            changes = {
                "position": (
                    self._bounded_range(position[0], 0.0, 1.0, "move x"),
                    self._bounded_range(position[1], 0.0, 1.0, "move y"),
                )
            }
        elif event.event_type == "rotate":
            rotation = payload.get("rotation", 0.0)
            changes = {
                "rotation": self._bounded_range(
                    rotation, -3600.0, 3600.0, "rotation"
                )
            }
        else:
            return False, f"event type {event.event_type!r} is not yet executable"
        try:
            self.layer_manager.update_layer(
                target.layer_id,
                operation="transform",
                respect_lock=True,
                **changes,
            )
        except (AttributeError, PermissionError, TypeError, ValueError) as exc:
            return False, str(exc)
        return True, f"{event.event_type} applied to {target.layer_id}"

    def duplicate(
        self,
        source_layer_id: str,
        *,
        name: str | None = None,
    ) -> VisualOperationResult:
        layer, visual_object = self._source(source_layer_id, operation="duplicate")
        expectations = {
            layer.id: (visual_object.object_id, visual_object.revision)
        }
        operation_id = uuid4().hex
        candidate_layer = self._copy_layer(layer, name=name)
        candidate_object = self._child_object(
            candidate_layer,
            visual_object,
            operation="duplicate",
            operation_id=operation_id,
            sources=[visual_object.object_id],
        )
        return self._commit(
            "duplicate",
            operation_id,
            [candidate_layer],
            [candidate_object],
            expectations,
        )

    def fracture(
        self,
        source_layer_id: str,
        count: int,
        *,
        spread: float = 0.14,
        seed: int = 0,
    ) -> VisualOperationResult:
        layer, visual_object = self._source(source_layer_id, operation="fracture")
        expectations = {
            layer.id: (visual_object.object_id, visual_object.revision)
        }
        if isinstance(count, bool) or not isinstance(count, int):
            raise ValueError("Fracture count must be an integer.")
        if not 2 <= count <= MAX_VISUAL_OPERATION_OBJECTS:
            raise ValueError(
                f"Fracture count must be between 2 and {MAX_VISUAL_OPERATION_OBJECTS}."
            )
        spread_value = self._bounded_number(spread, "Fracture spread")
        if not 0.0 <= spread_value <= MAX_FRACTURE_SPREAD:
            raise ValueError(
                f"Fracture spread must be between 0 and {MAX_FRACTURE_SPREAD}."
            )
        seed_value = self._seed(seed)
        operation_id = uuid4().hex
        candidates: list[Layer] = []
        objects: list[VisualObject] = []
        base_scale = max(0.15, min(0.95, 1.35 / math.sqrt(count)))

        # The index is the authored child order. A per-child hash adds bounded
        # deterministic phase/radius variation without depending on global RNG.
        for index in range(count):
            digest = hashlib.sha256(
                f"{seed_value}:{visual_object.object_id}:{index}".encode("utf-8")
            ).digest()
            sample = int.from_bytes(digest[:8], "big") / _UINT64_MAX
            angle = (
                (2.0 * math.pi * index / count)
                + (sample - 0.5) * (2.0 * math.pi / count * 0.2)
            )
            radius = spread_value * (0.72 + 0.28 * sample)
            x = min(1.0, max(0.0, layer.position[0] + math.cos(angle) * radius))
            y = min(1.0, max(0.0, layer.position[1] + math.sin(angle) * radius))

            child = self._copy_layer(
                layer,
                name=f"{layer.name} · {index + 1:02d}/{count:02d}",
            )
            child.position = (x, y)
            child.scale = (
                max(0.001, layer.scale[0] * base_scale),
                max(0.001, layer.scale[1] * base_scale),
            )
            child.__post_init__()
            candidates.append(child)
            objects.append(
                self._child_object(
                    child,
                    visual_object,
                    operation="fracture",
                    operation_id=operation_id,
                    sources=[visual_object.object_id],
                    operation_parameters={
                        "seed": seed_value,
                        "spread": spread_value,
                        "child_index": index + 1,
                        "child_count": count,
                    },
                )
            )

        return self._commit(
            "fracture",
            operation_id,
            candidates,
            objects,
            expectations,
        )

    def assemble(
        self,
        source_layer_ids: list[str],
        layer_template: Layer,
        *,
        name: str | None = None,
        motif_id: str | None = None,
    ) -> VisualOperationResult:
        sources = self._sources(source_layer_ids, minimum=2)
        expectations = {
            layer.id: (visual_object.object_id, visual_object.revision)
            for layer, visual_object in sources
        }
        if not isinstance(layer_template, Layer):
            raise TypeError("Assembly requires an explicit result Layer template.")
        selected_motif_id = None if motif_id is None else str(motif_id).strip()
        if selected_motif_id:
            motif = self.composition.get_visual_motif(selected_motif_id)
            if motif is None:
                raise ValueError(
                    f"Cannot explicitly bind assembly to unknown motif {selected_motif_id!r}."
                )
        elif motif_id is not None:
            raise ValueError("An explicit assembly motif ID cannot be empty.")

        operation_id = uuid4().hex
        candidate_layer = self._copy_template(layer_template, name=name)
        result_object = VisualObject.from_layer(
            candidate_layer,
            origin="assemble",
        )
        result_object.lineage = VisualLineage(
            parent_object_id=None,
            motif_id=selected_motif_id,
            origin="assemble",
            source_object_ids=[item[1].object_id for item in sources],
            operation_id=operation_id,
            transformation="assemble",
        )
        if selected_motif_id:
            result_object.identity = deepcopy(
                self.composition.get_visual_motif(selected_motif_id).identity
            )
        result_object.revision = 1
        result_object.normalize()
        return self._commit(
            "assemble",
            operation_id,
            [candidate_layer],
            [result_object],
            expectations,
        )

    def motif_return(
        self,
        motif_id: str,
        source_object_id: str,
        layer_template: Layer,
        *,
        rules: list[VisualVariationRule] | None = None,
        pattern_id: str | None = None,
        seed_salt: int = 0,
        name: str | None = None,
    ) -> VisualOperationResult:
        motif_key = str(motif_id).strip()
        motif = self.composition.get_visual_motif(motif_key)
        if motif is None:
            raise ValueError(f"Cannot return unresolved visual motif {motif_key!r}.")
        source_object = self.composition.get_visual_object(source_object_id)
        if source_object is None:
            raise KeyError(f"Unknown source visual object: {source_object_id}")
        source_layer = self.composition.get_layer(source_object.layer_id)
        if source_layer is None:
            raise RuntimeError(
                f"Source visual object {source_object_id!r} no longer has a Layer."
            )
        if source_layer.locked:
            raise PermissionError(f"Source layer {source_layer.id!r} is locked.")
        source_object.mutation_contract.validate("motif_return", set())
        if source_object.lineage.motif_id != motif_key:
            raise ValueError(
                "Motif return requires a source object explicitly bound to that motif."
            )
        expectations = {
            source_layer.id: (source_object.object_id, source_object.revision)
        }
        if not isinstance(layer_template, Layer):
            raise TypeError("Motif return requires an explicit result Layer template.")

        pattern = None
        if pattern_id is not None:
            pattern = self.composition.get_visual_pattern(str(pattern_id))
            if pattern is None:
                raise ValueError(f"Unknown visual pattern: {pattern_id}")
        operation_id = uuid4().hex
        candidate_layer = self._copy_template(layer_template, name=name)

        variation: VisualMotifVariation | None = None
        varied_motif = type(motif).from_dict(motif.to_dict())
        normalized_rules = list(rules or [])
        if normalized_rules:
            variation = self.variation_engine.generate_candidate(
                motif,
                source_object.object_id,
                normalized_rules,
                pattern=pattern,
                seed_salt=self._seed(seed_salt),
            )
            self._apply_variation_to_motif(varied_motif, variation)
            self._apply_variation_to_layer(candidate_layer, variation)
        elif rules is not None:
            raise ValueError("Motif return variation rules cannot be an empty list.")
        varied_motif.normalize()

        result_object = VisualObject.from_layer(
            candidate_layer,
            origin="motif_return",
        )
        result_object.identity = deepcopy(varied_motif.identity)
        result_object.lineage = VisualLineage(
            parent_object_id=source_object.object_id,
            motif_id=motif_key,
            origin="motif_return",
            source_object_ids=[source_object.object_id],
            operation_id=operation_id,
            transformation="motif_return",
            variation_id=variation.variation_id if variation else None,
            variation_seed=variation.seed if variation else None,
            variation_values=dict(variation.values) if variation else {},
        )
        result_object.role = source_object.role
        result_object.material = source_object.material
        result_object.mutation_contract = deepcopy(source_object.mutation_contract)
        result_object.revision = source_object.revision + 1
        result_object.normalize()
        return self._commit(
            "motif_return",
            operation_id,
            [candidate_layer],
            [result_object],
            expectations,
            variation=variation,
        )

    def _source(
        self, layer_id: str, *, operation: str
    ) -> tuple[Layer, VisualObject]:
        layer = self.composition.get_layer(str(layer_id))
        if layer is None:
            raise KeyError(f"Unknown source layer: {layer_id}")
        if layer.locked:
            raise PermissionError(f"Source layer {layer.id!r} is locked.")
        visual_object = self.composition.visual_object_for_layer(layer.id)
        if visual_object is None or visual_object.layer_id != layer.id:
            raise RuntimeError(
                f"Source layer {layer.id!r} has no resolvable VisualObject association."
            )
        visual_object.mutation_contract.validate(operation, set())
        return layer, visual_object

    def _sources(
        self,
        layer_ids: list[str],
        *,
        minimum: int,
    ) -> list[tuple[Layer, VisualObject]]:
        if (
            not isinstance(layer_ids, list)
            or not minimum <= len(layer_ids) <= MAX_VISUAL_OPERATION_OBJECTS
        ):
            raise ValueError(
                "A visual operation requires "
                f"{minimum}–{MAX_VISUAL_OPERATION_OBJECTS} source layers."
            )
        if len(set(str(item) for item in layer_ids)) != len(layer_ids):
            raise ValueError("A source layer may only be declared once per operation.")
        result = []
        for layer_id in layer_ids:
            layer = self.composition.get_layer(str(layer_id))
            if layer is None:
                raise KeyError(f"Unknown source layer: {layer_id}")
            if layer.locked:
                raise PermissionError(f"Source layer {layer.id!r} is locked.")
            visual_object = self.composition.visual_object_for_layer(layer.id)
            if visual_object is None or visual_object.layer_id != layer.id:
                raise RuntimeError(
                    "Source layer "
                    f"{layer.id!r} has no resolvable VisualObject association."
                )
            visual_object.mutation_contract.validate("assemble", set())
            result.append((layer, visual_object))
        return result

    def _copy_layer(self, source: Layer, *, name: str | None = None) -> Layer:
        candidate = deepcopy(source)
        candidate.id = uuid4().hex
        candidate.visual_object_id = uuid4().hex
        candidate.locked = False
        if name is not None:
            candidate.name = self._layer_name(name)
        candidate.__post_init__()
        return candidate

    def _copy_template(self, template: Layer, *, name: str | None = None) -> Layer:
        candidate = deepcopy(template)
        candidate.id = uuid4().hex
        candidate.visual_object_id = uuid4().hex
        candidate.locked = False
        if name is not None:
            candidate.name = self._layer_name(name)
        candidate.__post_init__()
        return candidate

    def _child_object(
        self,
        layer: Layer,
        source: VisualObject,
        *,
        operation: str,
        operation_id: str,
        sources: list[str],
        operation_parameters: dict[str, str | int | float | bool] | None = None,
    ) -> VisualObject:
        candidate = VisualObject.from_layer(layer, origin=operation)
        candidate.role = source.role
        candidate.material = source.material
        candidate.identity = deepcopy(source.identity)
        candidate.mutation_contract = deepcopy(source.mutation_contract)
        candidate.lineage = VisualLineage(
            parent_object_id=source.object_id,
            motif_id=source.lineage.motif_id,
            origin=operation,
            source_object_ids=list(sources),
            operation_id=operation_id,
            transformation=operation,
            operation_parameters=dict(operation_parameters or {}),
        )
        candidate.revision = source.revision + 1
        candidate.normalize()
        return candidate

    def _commit(
        self,
        operation: str,
        operation_id: str,
        layers: list[Layer],
        objects: list[VisualObject],
        source_expectations: dict[str, tuple[str, int]],
        *,
        variation: VisualMotifVariation | None = None,
    ) -> VisualOperationResult:
        expectations = dict(source_expectations)
        source_ids = tuple(
            object_id
            for object_id, _revision in expectations.values()
        )
        committed = self.layer_manager.create_layers_atomic(
            layers,
            objects,
            source_expectations=expectations,
            respect_lock=True,
        )
        return VisualOperationResult(
            operation_id=operation_id,
            operation=operation,
            created_layers=tuple(committed),
            source_object_ids=source_ids,
            variation=variation,
        )

    @staticmethod
    def _apply_variation_to_motif(motif, variation: VisualMotifVariation) -> None:
        for path, value in variation.values.items():
            if path.startswith("identity."):
                field = path.removeprefix("identity.")
                if field.startswith("traits."):
                    trait = field.removeprefix("traits.")
                    motif.identity.traits[trait] = str(value)
                elif field in {
                    "geometry_signature",
                    "palette_identity",
                    "motion_identity",
                    "material_identity",
                }:
                    setattr(motif.identity, field, str(value))
                else:
                    raise ValueError(
                        f"Unsupported motif identity variation path: {path}"
                    )
            elif path.startswith("parameters."):
                parameter = path.removeprefix("parameters.")
                motif.parameters[parameter] = value
            else:
                raise ValueError(f"Unsupported motif variation path: {path}")
        motif.normalize()

    @staticmethod
    def _apply_variation_to_layer(
        layer: Layer,
        variation: VisualMotifVariation,
    ) -> None:
        settings = dict(layer.generator_settings)
        settings_changed = False
        position = list(layer.position)
        scale = list(layer.scale)
        for path, value in variation.values.items():
            if not path.startswith("parameters."):
                continue
            parameter = path.removeprefix("parameters.")
            if parameter == "position_x":
                position[0] = VisualCompositionOperations._bounded_range(
                    value, 0.0, 1.0, path
                )
            elif parameter == "position_y":
                position[1] = VisualCompositionOperations._bounded_range(
                    value, 0.0, 1.0, path
                )
            elif parameter == "scale_x":
                scale[0] = VisualCompositionOperations._bounded_range(
                    value, 0.001, 100.0, path
                )
            elif parameter == "scale_y":
                scale[1] = VisualCompositionOperations._bounded_range(
                    value, 0.001, 100.0, path
                )
            elif parameter == "rotation":
                layer.rotation = VisualCompositionOperations._bounded_range(
                    value, -3600.0, 3600.0, path
                )
            elif parameter == "opacity":
                layer.opacity = VisualCompositionOperations._bounded_range(
                    value, 0.0, 1.0, path
                )
            elif parameter == "visible":
                if not isinstance(value, bool):
                    raise ValueError("The visible motif parameter must be boolean.")
                layer.visible = value
            elif parameter == "z_index":
                if isinstance(value, bool) or not isinstance(value, int):
                    raise ValueError("The z_index motif parameter must be an integer.")
                if not -1_000_000 <= value <= 1_000_000:
                    raise ValueError(
                        "The z_index motif parameter is outside its bounds."
                    )
                layer.z_index = value
            elif (
                layer.source_type == "generator"
                and layer.generator_type
                and parameter in settings
            ):
                settings[parameter] = value
                settings_changed = True
            else:
                raise ValueError(
                    "Motif parameter "
                    f"{parameter!r} has no compatible target on the return Layer."
                )
        layer.position = (position[0], position[1])
        layer.scale = (scale[0], scale[1])
        if settings_changed:
            layer.generator_settings = normalize_settings(
                str(layer.generator_type), settings
            )
        layer.__post_init__()

    @staticmethod
    def _bounded_range(
        value: object,
        minimum: float,
        maximum: float,
        label: str,
    ) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{label} must be numeric.")
        result = float(value)
        if not math.isfinite(result) or not minimum <= result <= maximum:
            raise ValueError(f"{label} must be between {minimum} and {maximum}.")
        return result

    @staticmethod
    def _bounded_number(value: object, label: str) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{label} must be a finite number.")
        result = float(value)
        if not math.isfinite(result):
            raise ValueError(f"{label} must be a finite number.")
        return result

    @staticmethod
    def _seed(value: object) -> int:
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not 0 <= value <= _UINT64_MAX
        ):
            raise ValueError("Visual operation seed must be an unsigned 64-bit integer.")
        return value

    @staticmethod
    def _layer_name(value: object) -> str:
        result = str(value).strip()
        if not result or len(result) > _MAX_LAYER_ID_LENGTH:
            raise ValueError("Layer name must contain 1–128 characters.")
        return result
