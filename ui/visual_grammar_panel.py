from __future__ import annotations

import json

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.application import Application


class VisualGrammarPanel(QWidget):
    """Compact inspection and one-shot audition surface for authored visual grammar."""

    def __init__(self, application: Application, parent=None) -> None:
        super().__init__(parent)
        self.application = application
        self.setMinimumWidth(250)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self.motif_combo = QComboBox(self)
        self.object_combo = QComboBox(self)
        self.pattern_combo = QComboBox(self)
        self.step_combo = QComboBox(self)
        for label, widget in (
            ("MOTIF", self.motif_combo),
            ("REALIZATION", self.object_combo),
            ("PATTERN", self.pattern_combo),
            ("STEP", self.step_combo),
        ):
            layout.addWidget(QLabel(label, self))
            layout.addWidget(widget)

        controls = QHBoxLayout()
        self.enable_button = QPushButton("ENABLE", self)
        self.enable_button.setCheckable(True)
        self.enable_button.setChecked(True)
        self.hold_button = QPushButton("HOLD", self)
        self.hold_button.setCheckable(True)
        self.freeze_button = QPushButton("FREEZE", self)
        self.freeze_button.setCheckable(True)
        controls.addWidget(self.enable_button)
        controls.addWidget(self.hold_button)
        controls.addWidget(self.freeze_button)
        layout.addLayout(controls)

        audition = QHBoxLayout()
        self.audition_button = QPushButton("AUDITION STEP", self)
        self.cancel_button = QPushButton("CANCEL / RESTORE", self)
        audition.addWidget(self.audition_button)
        audition.addWidget(self.cancel_button)
        layout.addLayout(audition)

        operations = QHBoxLayout()
        self.duplicate_button = QPushButton("DUPLICATE", self)
        self.fracture_button = QPushButton("FRACTURE ×4", self)
        self.return_button = QPushButton("MOTIF RETURN", self)
        operations.addWidget(self.duplicate_button)
        operations.addWidget(self.fracture_button)
        operations.addWidget(self.return_button)
        layout.addLayout(operations)

        self.refresh_button = QPushButton("REFRESH", self)
        layout.addWidget(self.refresh_button)

        self.status = QLabel("Select a motif, realization and pattern.", self)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.details = QPlainTextEdit(self)
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("Authored motif, gesture and pattern data")
        self.details.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.details, 1)

        self.motif_combo.currentIndexChanged.connect(self._refresh_details)
        self.object_combo.currentIndexChanged.connect(self._refresh_details)
        self.pattern_combo.currentIndexChanged.connect(self._pattern_changed)
        self.step_combo.currentIndexChanged.connect(self._refresh_details)
        self.enable_button.toggled.connect(
            lambda value: self._set_control("enabled", value)
        )
        self.hold_button.toggled.connect(
            lambda value: self._set_control("hold", value)
        )
        self.freeze_button.toggled.connect(
            lambda value: self._set_control("frozen", value)
        )
        self.refresh_button.clicked.connect(self.refresh)
        self.audition_button.clicked.connect(self._audition)
        self.cancel_button.clicked.connect(self._cancel)
        self.duplicate_button.clicked.connect(self._duplicate)
        self.fracture_button.clicked.connect(self._fracture)
        self.return_button.clicked.connect(self._return_motif)

        self.refresh()

    def refresh(self) -> None:
        composition = self.application.composition
        selected = {
            "motif": self.motif_combo.currentData(),
            "object": self.object_combo.currentData(),
            "pattern": self.pattern_combo.currentData(),
            "step": self.step_combo.currentData(),
        }
        for combo in (
            self.motif_combo,
            self.object_combo,
            self.pattern_combo,
            self.step_combo,
        ):
            combo.blockSignals(True)
            combo.clear()

        for motif_id, motif in sorted(composition.visual_motifs.items()):
            self.motif_combo.addItem(f"{motif.name} · {motif.family}", motif_id)
        for layer in composition.layers:
            visual_object = composition.visual_object_for_layer(layer.id)
            if visual_object is not None:
                self.object_combo.addItem(
                    f"{layer.name} · {visual_object.object_id[:8]}",
                    visual_object.object_id,
                )
        for pattern_id, pattern in sorted(composition.visual_patterns.items()):
            self.pattern_combo.addItem(
                f"{pattern.name} · {pattern.timing_basis}",
                pattern_id,
            )

        self._restore_combo(self.motif_combo, selected["motif"])
        self._restore_combo(self.object_combo, selected["object"])
        self._restore_combo(self.pattern_combo, selected["pattern"])
        self._populate_steps(selected["step"])
        for combo in (
            self.motif_combo,
            self.object_combo,
            self.pattern_combo,
            self.step_combo,
        ):
            combo.blockSignals(False)
        self._sync_controls()
        self._refresh_details()

    def _restore_combo(self, combo: QComboBox, value: object) -> None:
        if value is None:
            return
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _populate_steps(self, selected_step: object = None) -> None:
        self.step_combo.blockSignals(True)
        self.step_combo.clear()
        pattern_id = self.pattern_combo.currentData()
        pattern = (
            self.application.composition.get_visual_pattern(pattern_id)
            if pattern_id
            else None
        )
        if pattern is not None:
            for step in pattern.steps:
                gesture = self.application.composition.get_motion_gesture(
                    step.gesture_id
                )
                label = gesture.name if gesture is not None else step.gesture_id
                self.step_combo.addItem(
                    f"{label} · {step.start_fraction:.2f}/{step.duration_fraction:.2f}",
                    step.step_id,
                )
        self._restore_combo(self.step_combo, selected_step)
        self.step_combo.blockSignals(False)

    def _pattern_changed(self) -> None:
        self._populate_steps()
        self._sync_controls()
        self._refresh_details()

    def _sync_controls(self) -> None:
        pattern_id = self.pattern_combo.currentData()
        state = None
        if pattern_id:
            try:
                state = self.application.visual_pattern_audition.state(pattern_id)
            except KeyError:
                state = None
        for button, value in (
            (self.enable_button, state.enabled if state else True),
            (self.hold_button, state.hold if state else False),
            (self.freeze_button, state.frozen if state else False),
        ):
            button.blockSignals(True)
            button.setChecked(value)
            button.blockSignals(False)

    def _refresh_details(self) -> None:
        composition = self.application.composition
        motif_id = self.motif_combo.currentData()
        object_id = self.object_combo.currentData()
        pattern_id = self.pattern_combo.currentData()
        visual_object = composition.get_visual_object(object_id) if object_id else None
        layer = composition.get_layer(visual_object.layer_id) if visual_object else None
        motif = composition.get_visual_motif(motif_id) if motif_id else None
        pattern = composition.get_visual_pattern(pattern_id) if pattern_id else None

        data = {
            "motif": motif.to_dict() if motif else None,
            "realization": (
                {
                    "layer": layer.to_dict(),
                    "visual_object": visual_object.to_dict(),
                    "motif_definition_resolved": (
                        composition.get_visual_motif(
                            visual_object.lineage.motif_id
                        ) is not None
                        if visual_object.lineage.motif_id else False
                    ),
                }
                if layer is not None and visual_object is not None else None
            ),
            "pattern": pattern.to_dict() if pattern else None,
            "gestures": (
                {
                    gesture_id: composition.motion_gestures[gesture_id].to_dict()
                    for gesture_id in sorted(
                        {
                            step.gesture_id
                            for step in pattern.steps
                        }
                    )
                    if gesture_id in composition.motion_gestures
                }
                if pattern else {}
            ),
            "performer_controls": (
                {
                    "enabled": self.application.visual_pattern_audition.state(
                        pattern_id
                    ).enabled,
                    "hold": self.application.visual_pattern_audition.state(
                        pattern_id
                    ).hold,
                    "frozen": self.application.visual_pattern_audition.state(
                        pattern_id
                    ).frozen,
                }
                if pattern else None
            ),
        }
        self.details.setPlainText(
            json.dumps(data, indent=2, ensure_ascii=False, default=str)
        )

    def _selected(self) -> tuple[str | None, str | None, str | None, str | None]:
        return (
            self.motif_combo.currentData(),
            self.object_combo.currentData(),
            self.pattern_combo.currentData(),
            self.step_combo.currentData(),
        )

    def _set_control(self, name: str, value: bool) -> None:
        pattern_id = self.pattern_combo.currentData()
        if not pattern_id:
            return
        try:
            self.application.visual_pattern_audition.set_controls(
                pattern_id,
                **{name: value},
            )
            self.status.setText(f"{name.upper()} · {'ON' if value else 'OFF'}")
        except Exception as exc:
            self.status.setText(f"Control change failed: {exc}")
        self._refresh_details()

    def _audition(self) -> None:
        _, object_id, pattern_id, step_id = self._selected()
        if not object_id or not pattern_id:
            self.status.setText("Choose a realization and pattern first.")
            return
        try:
            layer = self.application.visual_pattern_audition.audition_step(
                pattern_id,
                object_id,
                step_id,
            )
            self.status.setText(f"Auditioned on {layer.name}. Cancel to restore.")
        except Exception as exc:
            self.status.setText(f"Audition rejected: {exc}")
        self._refresh_details()

    def _cancel(self) -> None:
        _, _, pattern_id, _ = self._selected()
        if not pattern_id:
            return
        try:
            restored = self.application.visual_pattern_audition.cancel(pattern_id)
            self.status.setText(
                "Audition restored."
                if restored
                else "No audition state to restore."
            )
        except Exception as exc:
            self.status.setText(f"Restore blocked: {exc}")
        self._refresh_details()

    def _selected_source_layer(self):
        _, object_id, _, _ = self._selected()
        visual_object = (
            self.application.composition.get_visual_object(object_id)
            if object_id
            else None
        )
        if visual_object is None:
            raise ValueError("Choose a live VisualObject realization first.")
        layer = self.application.composition.get_layer(visual_object.layer_id)
        if layer is None:
            raise ValueError("The selected VisualObject no longer has a Layer.")
        return visual_object, layer

    def _duplicate(self) -> None:
        try:
            _, layer = self._selected_source_layer()
            result = self.application.visual_operations.duplicate(layer.id)
            self.status.setText(f"Created duplicate · {result.created_layers[0].name}")
            self.refresh()
            self._restore_combo(self.object_combo, result.created_object_ids[0])
            self._refresh_details()
        except Exception as exc:
            self.status.setText(f"Duplicate rejected: {exc}")

    def _fracture(self) -> None:
        try:
            _, layer = self._selected_source_layer()
            result = self.application.visual_operations.fracture(
                layer.id,
                4,
                spread=0.12,
                seed=0,
            )
            self.status.setText(f"Created {len(result.created_layers)} ordered fragments.")
            self.refresh()
        except Exception as exc:
            self.status.setText(f"Fracture rejected: {exc}")

    def _return_motif(self) -> None:
        motif_id, _, _, _ = self._selected()
        if not motif_id:
            self.status.setText("Choose a registered motif first.")
            return
        try:
            visual_object, layer = self._selected_source_layer()
            result = self.application.visual_operations.motif_return(
                motif_id,
                visual_object.object_id,
                layer,
                name=f"{layer.name} · motif return",
            )
            self.status.setText(
                f"Returned {motif_id} · {result.created_layers[0].name}"
            )
            self.refresh()
            self._restore_combo(self.object_combo, result.created_object_ids[0])
            self._refresh_details()
        except Exception as exc:
            self.status.setText(f"Motif return rejected: {exc}")
