from __future__ import annotations

import copy
import json

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.visual_perception import (
    PerceptualCandidate,
    PerceptualContext,
    VisualPerceptionEngine,
)


class PerceptualContextPanel(QWidget):
    """Author perceptual objectives and inspect bounded composition estimates."""

    composition_changed = Signal()

    def __init__(self, application, parent=None) -> None:
        super().__init__(parent)
        self.application = application
        self._build_ui()
        self.refresh()

    def _number(self, *, minimum: float = 0.0, maximum: float = 1.0) -> QDoubleSpinBox:
        widget = QDoubleSpinBox(self)
        widget.setRange(minimum, maximum)
        widget.setDecimals(3)
        widget.setSingleStep(0.05)
        return widget

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        description = QLabel(
            "AUTHOR THE SCENE'S PERCEPTUAL INTENTION. Estimates are metadata-based "
            "proxies, not measurements of the rendered pixels or audience attention."
        )
        description.setWordWrap(True)
        description.setObjectName("mutedLabel")
        layout.addWidget(description)

        form = QFormLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(5)

        self.attention_mode = QComboBox(self)
        self.attention_mode.addItems(
            ["unconstrained", "focused", "hierarchical", "distributed", "ambiguous", "overload"]
        )
        form.addRow("Attention hierarchy", self.attention_mode)

        density_row = QHBoxLayout()
        self.density_min = self._number()
        self.density_max = self._number()
        density_row.addWidget(QLabel("Min"))
        density_row.addWidget(self.density_min)
        density_row.addWidget(QLabel("Max"))
        density_row.addWidget(self.density_max)
        form.addRow("Density target", density_row)

        self.minimum_negative_space = self._number()
        form.addRow("Minimum negative space", self.minimum_negative_space)

        self.maximum_motion_activity = self._number()
        form.addRow("Maximum motion proxy", self.maximum_motion_activity)

        self.maximum_foreground_figures = QSpinBox(self)
        self.maximum_foreground_figures.setRange(0, 256)
        self.maximum_foreground_figures.setSpecialValueText("No limit")
        form.addRow("Foreground figure limit", self.maximum_foreground_figures)

        safe_region_row = QHBoxLayout()
        self.safe_x = self._number()
        self.safe_y = self._number()
        self.safe_w = self._number(minimum=0.01)
        self.safe_h = self._number(minimum=0.01)
        for widget in (self.safe_x, self.safe_y, self.safe_w, self.safe_h):
            safe_region_row.addWidget(widget)
        form.addRow("Safe region x / y / w / h", safe_region_row)

        self.minimum_safe_clearance = self._number()
        form.addRow("Required safe-region coverage", self.minimum_safe_clearance)

        self.require_safe_region = QCheckBox(
            "Treat safe-region violations as a hard candidate rejection", self
        )
        form.addRow("", self.require_safe_region)

        self.allow_overload = QCheckBox(
            "Allow intentional overload as an authored mode", self
        )
        form.addRow("", self.allow_overload)

        layout.addLayout(form)

        buttons = QHBoxLayout()
        self.apply_button = QPushButton("APPLY PERCEPTUAL INTENT")
        self.analyze_button = QPushButton("ANALYZE / RANK")
        self.apply_button.clicked.connect(self.apply_context)
        self.analyze_button.clicked.connect(self.analyze_and_rank)
        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.analyze_button)
        layout.addLayout(buttons)

        self.status = QLabel("Unconstrained · no universal sparsity target")
        self.status.setWordWrap(True)
        self.status.setObjectName("mutedLabel")
        layout.addWidget(self.status)

        self.report = QPlainTextEdit(self)
        self.report.setReadOnly(True)
        self.report.setPlaceholderText(
            "Current estimate and detached hold/subtraction candidate scores appear here."
        )
        self.report.setMinimumHeight(240)
        layout.addWidget(self.report, 1)

    def refresh(self) -> None:
        context = self.application.composition.perceptual_context
        context.normalize()
        self.attention_mode.setCurrentText(context.attention_mode)
        self.density_min.setValue(context.density_min)
        self.density_max.setValue(context.density_max)
        self.minimum_negative_space.setValue(context.minimum_negative_space)
        self.maximum_motion_activity.setValue(context.maximum_motion_activity)
        self.maximum_foreground_figures.setValue(context.maximum_foreground_figures)
        self.safe_x.setValue(context.safe_region[0])
        self.safe_y.setValue(context.safe_region[1])
        self.safe_w.setValue(context.safe_region[2])
        self.safe_h.setValue(context.safe_region[3])
        self.minimum_safe_clearance.setValue(context.minimum_safe_region_clearance)
        self.require_safe_region.setChecked(context.require_safe_region_clearance)
        self.allow_overload.setChecked(context.allow_intentional_overload)
        if context.has_authored_constraints:
            self.status.setText(
                f"Authored perceptual intent · revision {context.revision} · "
                f"{context.attention_mode}"
            )
        else:
            self.status.setText("Unconstrained · no universal sparsity target")

    def apply_context(self) -> None:
        current = self.application.composition.perceptual_context
        candidate = PerceptualContext(
            density_min=self.density_min.value(),
            density_max=self.density_max.value(),
            attention_mode=self.attention_mode.currentText(),
            minimum_negative_space=self.minimum_negative_space.value(),
            maximum_motion_activity=self.maximum_motion_activity.value(),
            safe_region=(
                self.safe_x.value(),
                self.safe_y.value(),
                self.safe_w.value(),
                self.safe_h.value(),
            ),
            minimum_safe_region_clearance=self.minimum_safe_clearance.value(),
            require_safe_region_clearance=self.require_safe_region.isChecked(),
            maximum_foreground_figures=self.maximum_foreground_figures.value(),
            allow_intentional_overload=self.allow_overload.isChecked(),
            revision=current.revision + 1,
        )
        try:
            candidate.normalize()
        except ValueError as exc:
            self.status.setText(f"Perceptual intent not applied · {exc}")
            return

        self.application.composition.perceptual_context = candidate
        self.application.events.publish(
            "visual.perception.context.updated",
            context=candidate.to_dict(),
        )
        self.composition_changed.emit()
        self.status.setText(
            f"Perceptual intent applied · revision {candidate.revision} · "
            f"{candidate.attention_mode}"
        )
        self.analyze_and_rank()

    def analyze_and_rank(self) -> None:
        composition = self.application.composition
        context = composition.perceptual_context
        engine = self.application.visual_perception_engine
        estimate = engine.analyze(composition)

        candidates = [
            PerceptualCandidate("hold", "hold", estimate),
        ]
        subtractable = []
        for layer in composition.layers:
            if layer.locked or not layer.visible:
                continue
            item = composition.visual_object_for_layer(layer.id)
            role = str(getattr(item, "role", "unassigned"))
            if role == "foreground_anchor":
                continue
            subtractable.append((layer, item))

        # Evaluate a small deterministic set of one-object subtractions. These
        # are previews only; no layer visibility or registry state is changed.
        subtractable.sort(
            key=lambda pair: (
                pair[0].z_index,
                pair[0].id,
            )
        )
        for layer, _visual_object in subtractable[:16]:
            shadow = copy.deepcopy(composition)
            shadow_layer = shadow.get_layer(layer.id)
            shadow_layer.visible = False
            candidates.append(
                PerceptualCandidate(
                    f"subtract:{layer.id}",
                    f"subtraction · {layer.name}",
                    engine.analyze(shadow),
                )
            )

        ranked = engine.rank_candidates(candidates, context)
        report = {
            "source": estimate.source,
            "confidence": estimate.confidence,
            "resolution": estimate.resolution,
            "visible_object_count": estimate.visible_object_count,
            "screen_coverage": estimate.screen_coverage,
            "overlap": estimate.overlap,
            "negative_space": estimate.negative_space,
            "role_distribution": estimate.role_distribution,
            "foreground_figure_count": estimate.foreground_figure_count,
            "luminance_range": estimate.luminance_range,
            "contrast_range": estimate.contrast_range,
            "edge_texture_activity": estimate.edge_texture_activity,
            "transform_activity": estimate.transform_activity,
            "motion_activity": estimate.motion_activity,
            "dominant_object_id": estimate.dominant_object_id,
            "dominant_salience": estimate.dominant_salience,
            "salience_competition": estimate.salience_competition,
            "safe_region_clearance": estimate.safe_region_clearance,
            "safe_region_violations": estimate.safe_region_violations,
            "text_legibility_estimate": estimate.text_legibility_estimate,
            "density_score": estimate.density_score,
            "metric_confidence": estimate.metric_confidence,
            "truncated": estimate.truncated,
            "candidate_ranking": [
                {
                    "candidate_id": item.candidate_id,
                    "action": item.action,
                    "score": item.score,
                    "accepted": item.accepted,
                    "components": item.component_scores,
                    "hard_violations": item.hard_violations,
                }
                for item in ranked
            ],
        }
        self.report.setPlainText(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
        )
        best = ranked[0]
        self.status.setText(
            f"Best candidate · {best.action} · score {best.score:.3f} · "
            f"metadata confidence {estimate.confidence:.2f} · "
            f"{len(candidates) - 1} subtraction preview(s)"
        )
