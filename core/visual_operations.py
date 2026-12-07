from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import dataclass
from uuid import uuid4

from core.composition import Composition, Layer
from core.visual_grammar import VisualPattern
from core.visual_model import VisualIdentity, VisualLineage, VisualObject
from core.visual_variation import (
    VisualMotifVariation,
    VisualVariationEngine,
    VisualVariationRule,
)

MAX_OPERATION_SOURCES = 32
MAX_FRACTURE_FRAGMENTS = 16


@dataclass(frozen=True)
class VisualOperationReceipt:
    """Stable summary of one committed, lineage-preserving operation."""

    operation_id: str
    operation: str
    source_object_ids: tuple[str, ...]
    created_object_ids: tuple[str, ...]
    created_layer_ids: tuple[str, ...]
    variation_ids: tuple[str, ...] = ()


class VisualOperationEngine:
    """Create detached layer-backed realizations and commit them atomically.

    These operations are intentionally renderer-independent. Fracture creates
    spatially separated layer realizations; it does not claim to perform a
    pixel/mesh fracture. Assembly creates a coordinated set of realizations;
    it does not destructively merge source layers or create a new render type.
    """

    def __init__(
        self,
        composition: Composition,
        variation_engine: VisualVariationEngine | None = None,
    ) -> None:
        self.composition = composition
        self.variation_engine = variation_engine or VisualVariationEngine()

    def duplicate_visual_object(
        self,
        object_id: str,
        *,
        offset: tuple[float, float] = (0.035, 0.035),
    ) -> VisualOperationReceipt:
        layer, visual_object = self._source(object_id)
        source_expectations = self._source_expectations([(layer, visual_object)])
        dx, dy = self._pair(offset, "Duplicate offset", minimum=-4.0, maximum=4.0)
        changes = {"position", "z_index"} if dx or dy else {"z_index"}
        visual_object.mutation_contract.validate("duplicate", changes)
        operation_id = uuid4().hex
        position = (layer.position[0] + dx, layer.position[1] + dy)
        child_layer, child_object = self._clone_pair(
            layer,
            visual_object,
            operation="duplication",
            operation_id=operation_id,
            source_object_ids=[visual_object.object_id],
            changes={"position": position, "z_index": layer.z_index + 1},
            name=f"Copy · {layer.name}",
            operation_parameters={
                "offset_x": dx,
                "offset_y": dy,
                "z_index": layer.z_index + 1,
            },
        )
        return self._commit(
            "duplicate",
            operation_id,
            [visual_object.object_id],
            [(child_layer, child_object)],
            source_expectations=source_expectations,
        )

    def fracture_visual_object(
        self,
        object_id: str,
        *,
        fragments: list[dict[str, object]] | None = None,
    ) -> VisualOperationReceipt:
        layer, visual_object = self._source(object_id)
        source_expectations = self._source_expectations([(layer, visual_object)])
        specs = fragments if fragments is not None else self._default_fragments()
        if not isinstance(specs, list) or not 2 <= len(specs) <= MAX_FRACTURE_FRAGMENTS:
            raise ValueError(
                f"Fracture requires 2–{MAX_FRACTURE_FRAGMENTS} fragment specifications."
            )
        visual_object.mutation_contract.validate(
            "fracture",
            {"position", "scale", "rotation", "opacity", "z_index"},
        )
        operation_id = uuid4().hex
        pairs: list[tuple[Layer, VisualObject]] = []
        source_ids = [visual_object.object_id]
        for index, raw in enumerate(specs):
            if not isinstance(raw, dict):
                raise ValueError("Each fracture fragment must be an object.")
            allowed = {
                "offset",
                "scale_factor",
                "rotation_offset",
                "opacity_multiplier",
            }
            unknown = set(raw) - allowed
            if unknown:
                raise ValueError(
                    "Unknown fracture fragment fields: " + ", ".join(sorted(unknown))
                )
            offset = self._pair(
                raw.get("offset", (0.0, 0.0)),
                "Fracture offset",
                minimum=-2.0,
                maximum=2.0,
            )
            scale_factor = self._number(
                raw.get("scale_factor", 0.55),
                "Fracture scale factor",
                minimum=0.05,
                maximum=1.5,
            )
            rotation_offset = self._number(
                raw.get("rotation_offset", 0.0),
                "Fracture rotation offset",
                minimum=-3600.0,
                maximum=3600.0,
            )
            opacity_multiplier = self._number(
                raw.get("opacity_multiplier", 1.0),
                "Fracture opacity multiplier",
                minimum=0.0,
                maximum=1.0,
            )
            child_position = (
                layer.position[0] + offset[0],
                layer.position[1] + offset[1],
            )
            child_scale = (
                layer.scale[0] * scale_factor,
                layer.scale[1] * scale_factor,
            )
            child_changes = {
                "position": child_position,
                "scale": child_scale,
                "rotation": layer.rotation + rotation_offset,
                "opacity": layer.opacity * opacity_multiplier,
                "z_index": layer.z_index + index + 1,
            }
            child_layer, child_object = self._clone_pair(
                layer,
                visual_object,
                operation="fracture",
                operation_id=operation_id,
                source_object_ids=source_ids,
                changes=child_changes,
                name=f"Fragment {index + 1} · {layer.name}",
                operation_parameters={
                    "offset_x": offset[0],
                    "offset_y": offset[1],
                    "scale_factor": scale_factor,
                    "rotation_offset": rotation_offset,
                    "opacity_multiplier": opacity_multiplier,
                    "child_index": index + 1,
                    "child_count": len(specs),
                },
            )
            pairs.append((child_layer, child_object))
        return self._commit(
            "fracture",
            operation_id,
            source_ids,
            pairs,
            source_expectations=source_expectations,
        )

    def assemble_visual_objects(
        self,
        object_ids: list[str],
        *,
        positions: dict[str, tuple[float, float]] | None = None,
        motif_id: str | None = None,
    ) -> VisualOperationReceipt:
        sources = self._sources(object_ids, minimum=2)
        source_expectations = self._source_expectations(sources)
        source_ids = [visual_object.object_id for _layer, visual_object in sources]
        operation_id = uuid4().hex
        selected_motif_id = self._assembly_motif_id(sources, motif_id)
        centre = (
            sum(layer.position[0] for layer, _item in sources) / len(sources),
            sum(layer.position[1] for layer, _item in sources) / len(sources),
        )
        pairs: list[tuple[Layer, VisualObject]] = []
        for index, (layer, visual_object) in enumerate(sources):
            if positions is not None and visual_object.object_id in positions:
                position = self._pair(
                    positions[visual_object.object_id],
                    "Assembly position",
                    minimum=-4.0,
                    maximum=4.0,
                )
            else:
                position = (
                    centre[0] + (layer.position[0] - centre[0]) * 0.35,
                    centre[1] + (layer.position[1] - centre[1]) * 0.35,
                )
            changes = {"position": position, "z_index": layer.z_index + index + 1}
            visual_object.mutation_contract.validate("assemble", set(changes))
            child_layer, child_object = self._clone_pair(
                layer,
                visual_object,
                operation="assembly",
                operation_id=operation_id,
                source_object_ids=source_ids,
                changes=changes,
                name=f"Assembly · {layer.name}",
                motif_id=selected_motif_id,
                operation_parameters={
                    "position_x": position[0],
                    "position_y": position[1],
                    "z_index": layer.z_index + index + 1,
                    "source_index": index + 1,
                    "source_count": len(sources),
                },
            )
            pairs.append((child_layer, child_object))
        return self._commit(
            "assemble",
            operation_id,
            source_ids,
            pairs,
            source_expectations=source_expectations,
        )

    def motif_return(
        self,
        object_ids: list[str],
        motif_id: str,
        *,
        rules: list[VisualVariationRule] | None = None,
        pattern_id: str | None = None,
        seed_salt: int = 0,
    ) -> VisualOperationReceipt:
        sources = self._sources(object_ids)
        source_expectations = self._source_expectations(sources)
        motif = self.composition.get_visual_motif(motif_id)
        if motif is None:
            raise ValueError(f"Cannot return to unknown visual motif: {motif_id!r}")
        motif.normalize()
        pattern: VisualPattern | None = None
        if pattern_id is not None:
            pattern = self.composition.get_visual_pattern(pattern_id)
            if pattern is None:
                raise ValueError(f"Unknown visual pattern: {pattern_id!r}")
            pattern.normalize()
        selected_rules = rules or []
        if selected_rules and motif.seed is None and (
            pattern is None or pattern.seed is None
        ):
            raise ValueError(
                "Seeded motif return requires an authored motif or pattern seed."
            )
        for _layer, visual_object in sources:
            if visual_object.lineage.motif_id != motif.motif_id:
                raise ValueError(
                    f"Source object {visual_object.object_id!r} is not explicitly "
                    f"bound to motif {motif.motif_id!r}."
                )
            visual_object.mutation_contract.validate("motif_return", set())

        operation_id = uuid4().hex
        source_ids = [visual_object.object_id for _layer, visual_object in sources]
        pairs: list[tuple[Layer, VisualObject]] = []
        variation_ids: list[str] = []
        for layer, visual_object in sources:
            candidate: VisualMotifVariation | None = None
            if selected_rules:
                candidate = self.variation_engine.generate_candidate(
                    motif,
                    visual_object.object_id,
                    selected_rules,
                    pattern=pattern,
                    seed_salt=seed_salt,
                )
                variation_ids.append(candidate.variation_id)
            child_layer, child_object = self._clone_pair(
                layer,
                visual_object,
                operation="motif_return",
                operation_id=operation_id,
                source_object_ids=source_ids,
                changes={"z_index": layer.z_index + len(pairs) + 1},
                name=f"Motif return · {motif.name}",
                motif_id=motif.motif_id,
                operation_parameters={
                    "seed_salt": seed_salt,
                    "variation_rule_count": len(selected_rules),
                },
            )
            child_object.identity = VisualIdentity.from_dict(
                motif.identity.__dict__
            )
            child_object.realization_parameters = dict(motif.parameters)
            if candidate is not None:
                self._apply_variation(child_object, candidate)
            self._assert_invariants(child_object, motif)
            child_object.normalize()
            pairs.append((child_layer, child_object))
        receipt = self._commit(
            "motif_return",
            operation_id,
            source_ids,
            pairs,
            source_expectations=source_expectations,
        )
        return VisualOperationReceipt(
            operation_id=receipt.operation_id,
            operation=receipt.operation,
            source_object_ids=receipt.source_object_ids,
            created_object_ids=receipt.created_object_ids,
            created_layer_ids=receipt.created_layer_ids,
            variation_ids=tuple(variation_ids),
        )

    @staticmethod
    def _source_expectations(
        sources: list[tuple[Layer, VisualObject]],
    ) -> dict[str, tuple[str, int]]:
        """Snapshot source layer/object identity and revision before staging."""
        return {
            layer.id: (visual_object.object_id, visual_object.revision)
            for layer, visual_object in sources
        }

    def _source(self, object_id: str) -> tuple[Layer, VisualObject]:
        sources = self._sources([object_id], minimum=1)
        return sources[0]

    def _sources(
        self,
        object_ids: list[str],
        *,
        minimum: int = 1,
    ) -> list[tuple[Layer, VisualObject]]:
        if (
            not isinstance(object_ids, list)
            or not minimum <= len(object_ids) <= MAX_OPERATION_SOURCES
        ):
            raise ValueError(
                f"Visual operation requires {minimum}–{MAX_OPERATION_SOURCES} "
                "source objects."
            )
        if len(set(str(value) for value in object_ids)) != len(object_ids):
            raise ValueError("Visual operation source IDs must be unique.")
        result: list[tuple[Layer, VisualObject]] = []
        for object_id in object_ids:
            visual_object = self.composition.get_visual_object(str(object_id))
            if visual_object is None:
                raise KeyError(f"Unknown visual object: {object_id}")
            layer = self.composition.get_layer(visual_object.layer_id)
            if layer is None or layer.visual_object_id != visual_object.object_id:
                raise RuntimeError(
                    f"Visual object {visual_object.object_id!r} has no valid layer association."
                )
            if layer.locked:
                raise PermissionError(f"Layer {layer.id!r} is locked.")
            if layer.source_type == "overlay":
                raise ValueError(
                    "Overlay layers cannot be cloned by visual operations yet; "
                    "their playback runtime is owned by Application."
                )
            result.append((layer, visual_object))
        return result

    def _clone_pair(
        self,
        source_layer: Layer,
        source_object: VisualObject,
        *,
        operation: str,
        operation_id: str,
        source_object_ids: list[str],
        changes: dict[str, object],
        name: str,
        motif_id: str | None = None,
        operation_parameters: dict[str, str | int | float | bool] | None = None,
    ) -> tuple[Layer, VisualObject]:
        source_object.mutation_contract.validate(operation, set(changes))
        layer = deepcopy(source_layer)
        layer.id = uuid4().hex
        layer.visual_object_id = uuid4().hex
        layer.name = name
        layer.locked = False
        for field_name, value in changes.items():
            setattr(layer, field_name, value)
        layer.__post_init__()

        visual_object = VisualObject.from_dict(source_object.to_dict())
        visual_object.object_id = layer.visual_object_id
        visual_object.layer_id = layer.id
        visual_object.revision = source_object.revision + 1
        visual_object.lineage = VisualLineage(
            parent_object_id=source_object.object_id,
            motif_id=(
                source_object.lineage.motif_id if motif_id is None else motif_id
            ),
            origin=operation,
            source_object_ids=list(dict.fromkeys(source_object_ids)),
            operation_id=operation_id,
            transformation={
                "duplication": "duplicate",
                "fracture": "fracture",
                "assembly": "assemble",
                "motif_return": "motif_return",
            }[operation],
            operation_parameters=dict(operation_parameters or {}),
        )
        visual_object.normalize()
        return layer, visual_object

    def _commit(
        self,
        operation: str,
        operation_id: str,
        source_ids: list[str],
        pairs: list[tuple[Layer, VisualObject]],
        variation_ids: list[str] | None = None,
        *,
        source_expectations: dict[str, tuple[str, int]] | None = None,
    ) -> VisualOperationReceipt:
        if not pairs:
            raise ValueError("A visual operation must produce at least one realization.")
        objects = {item.object_id: item for _layer, item in pairs}
        if len(objects) != len(pairs):
            raise ValueError("Visual operation generated duplicate object identities.")

        # Candidate construction is detached. Revalidate every source at the
        # commit boundary so a removed/replaced/revised/locked source cannot
        # produce children based on stale state.
        for layer_id, (expected_object_id, expected_revision) in (
            source_expectations or {}
        ).items():
            current_layer = self.composition.get_layer(layer_id)
            if current_layer is None:
                raise KeyError(
                    f"Source layer was removed before commit: {layer_id}"
                )
            if current_layer.locked:
                raise PermissionError(f"Source layer {layer_id!r} is locked.")
            current_object = self.composition.get_visual_object(expected_object_id)
            if (
                current_object is None
                or current_object.layer_id != layer_id
                or current_layer.visual_object_id != expected_object_id
            ):
                raise RuntimeError(
                    f"Source layer {layer_id!r} changed its VisualObject association "
                    "while the operation was staged."
                )
            if current_object.revision != expected_revision:
                raise RuntimeError(
                    f"Source layer {layer_id!r} changed while the operation was staged."
                )

        self.composition.add_layers_atomic(
            [layer for layer, _item in pairs],
            objects,
            origin=operation,
        )
        return VisualOperationReceipt(
            operation_id=operation_id,
            operation=operation,
            source_object_ids=tuple(source_ids),
            created_object_ids=tuple(item.object_id for _layer, item in pairs),
            created_layer_ids=tuple(layer.id for layer, _item in pairs),
            variation_ids=tuple(variation_ids or ()),
        )

    def _assembly_motif_id(
        self,
        sources: list[tuple[Layer, VisualObject]],
        motif_id: str | None,
    ) -> str | None:
        if motif_id is not None:
            selected = str(motif_id).strip()
            if not selected or self.composition.get_visual_motif(selected) is None:
                raise ValueError(f"Cannot assemble into unknown visual motif: {selected!r}")
            return selected
        memberships = {item.lineage.motif_id for _layer, item in sources}
        return next(iter(memberships)) if len(memberships) == 1 else None

    @staticmethod
    def _apply_variation(
        visual_object: VisualObject,
        candidate: VisualMotifVariation,
    ) -> None:
        for path, value in candidate.values.items():
            if path.startswith("identity.traits."):
                visual_object.identity.traits[path.removeprefix("identity.traits.")] = str(
                    value
                )
            elif path.startswith("identity."):
                setattr(
                    visual_object.identity,
                    path.removeprefix("identity."),
                    str(value),
                )
            elif path.startswith("parameters."):
                visual_object.realization_parameters[
                    path.removeprefix("parameters.")
                ] = value
        visual_object.variation_id = candidate.variation_id
        visual_object.variation_seed = candidate.seed
        visual_object.variation_pattern_id = candidate.pattern_id
        visual_object.lineage.variation_values = dict(candidate.values)
        visual_object.lineage.normalize()

    @staticmethod
    def _assert_invariants(
        visual_object: VisualObject,
        motif,
    ) -> None:
        identity_values = {
            "identity.geometry_signature": visual_object.identity.geometry_signature,
            "identity.palette_identity": visual_object.identity.palette_identity,
            "identity.motion_identity": visual_object.identity.motion_identity,
            "identity.material_identity": visual_object.identity.material_identity,
        }
        identity_values.update(
            {
                f"identity.traits.{key}": value
                for key, value in visual_object.identity.traits.items()
            }
        )
        parameters = dict(visual_object.realization_parameters)
        for path, expected in motif.invariants.items():
            current = (
                identity_values.get(path)
                if path.startswith("identity.")
                else parameters.get(path.removeprefix("parameters."))
            )
            if type(current) is not type(expected) or current != expected:
                raise ValueError(
                    f"Motif return violated protected invariant {path!r}."
                )

    @staticmethod
    def _number(
        value: object,
        label: str,
        *,
        minimum: float,
        maximum: float,
    ) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{label} must be numeric.")
        result = float(value)
        if not math.isfinite(result) or not minimum <= result <= maximum:
            raise ValueError(f"{label} must be finite and in [{minimum}, {maximum}].")
        return result

    @classmethod
    def _pair(
        cls,
        value: object,
        label: str,
        *,
        minimum: float,
        maximum: float,
    ) -> tuple[float, float]:
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError(f"{label} must contain exactly two values.")
        return (
            cls._number(value[0], label, minimum=minimum, maximum=maximum),
            cls._number(value[1], label, minimum=minimum, maximum=maximum),
        )

    @staticmethod
    def _default_fragments() -> list[dict[str, object]]:
        return [
            {"offset": (-0.16, -0.11), "scale_factor": 0.55, "rotation_offset": -12.0},
            {"offset": (0.16, -0.11), "scale_factor": 0.55, "rotation_offset": 8.0},
            {"offset": (-0.16, 0.11), "scale_factor": 0.55, "rotation_offset": -7.0},
            {"offset": (0.16, 0.11), "scale_factor": 0.55, "rotation_offset": 12.0},
        ]
