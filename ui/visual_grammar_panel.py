from __future__ import annotations

import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.visual_audition import build_visual_pattern_audition
from core.visual_model import VISUAL_ROLES
from core.visual_operations import VisualOperationEngine
from core.visual_variation import VisualVariationRule


class VisualGrammarPanel(QWidget):
    """Artist-facing inspector and bounded operation/audition surface for M7-C1."""

    composition_changed = Signal()

    def __init__(self, application, parent=None) -> None:
        super().__init__(parent)
        self.application = application
        self.setMinimumWidth(250)
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(7)

        header = QHBoxLayout()
        header.addWidget(QLabel("VISUAL GRAMMAR"))
        header.addStretch(1)
        refresh_button = QPushButton("REFRESH")
        refresh_button.clicked.connect(self.refresh)
        header.addWidget(refresh_button)
        layout.addLayout(header)

        self.tabs = QTabWidget(self)
        self.object_list = QListWidget(self)
        self.object_list.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection
        )
        self.motif_list = QListWidget(self)
        self.gesture_list = QListWidget(self)
        self.pattern_list = QListWidget(self)
        self.tabs.addTab(self.object_list, "OBJECTS")
        self.tabs.addTab(self.motif_list, "MOTIFS")
        self.tabs.addTab(self.gesture_list, "GESTURES")
        self.tabs.addTab(self.pattern_list, "PATTERNS")
        self.tabs.currentChanged.connect(lambda _index: self._selection_changed())
        layout.addWidget(self.tabs, 3)

        self.detail = QPlainTextEdit(self)
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText(
            "Select an object, motif, gesture or pattern to inspect its authored data."
        )
        self.detail.setMaximumBlockCount(300)
        self.detail.setMinimumHeight(110)
        layout.addWidget(self.detail, 2)

        role_row = QHBoxLayout()
        self.role_selector = QComboBox(self)
        self.role_selector.addItems(sorted(VISUAL_ROLES))
        self.role_button = QPushButton("SET ROLE")
        self.role_button.clicked.connect(self._set_role)
        role_row.addWidget(self.role_selector, 1)
        role_row.addWidget(self.role_button)
        layout.addLayout(role_row)

        operation_row = QHBoxLayout()
        self.duplicate_button = QPushButton("DUPLICATE")
        self.fracture_button = QPushButton("FRACTURE")
        self.assemble_button = QPushButton("ASSEMBLE")
        self.duplicate_button.clicked.connect(self._duplicate)
        self.fracture_button.clicked.connect(self._fracture)
        self.assemble_button.clicked.connect(self._assemble)
        operation_row.addWidget(self.duplicate_button)
        operation_row.addWidget(self.fracture_button)
        operation_row.addWidget(self.assemble_button)
        layout.addLayout(operation_row)

        motif_row = QHBoxLayout()
        self.bind_button = QPushButton("BIND")
        self.unbind_button = QPushButton("UNBIND")
        self.bind_button.clicked.connect(self._bind)
        self.unbind_button.clicked.connect(self._unbind)
        motif_row.addWidget(self.bind_button)
        motif_row.addWidget(self.unbind_button)
        layout.addLayout(motif_row)

        return_row = QHBoxLayout()
        self.return_button = QPushButton("RETURN TO MOTIF")
        self.seed_return_button = QPushButton("SEEDED RETURN")
        self.return_button.clicked.connect(self._motif_return)
        self.seed_return_button.clicked.connect(self._seeded_motif_return)
        return_row.addWidget(self.return_button)
        return_row.addWidget(self.seed_return_button)
        layout.addLayout(return_row)

        timing_form = QFormLayout()
        timing_form.setContentsMargins(0, 0, 0, 0)
        timing_form.setHorizontalSpacing(8)
        timing_form.setVerticalSpacing(4)
        self.start_bar = QSpinBox(self)
        self.start_bar.setRange(1, 1_000_000)
        self.start_bar.setValue(1)
        self.start_beat = QSpinBox(self)
        self.start_beat.setRange(1, 16)
        self.start_beat.setValue(1)
        timing_form.addRow("Audition start bar", self.start_bar)
        timing_form.addRow("Audition start beat", self.start_beat)
        layout.addLayout(timing_form)

        audition_row = QHBoxLayout()
        self.audition_button = QPushButton("AUDITION PATTERN")
        self.audition_button.clicked.connect(self._audition)
        self.audition_selector = QComboBox(self)
        self.audition_selector.setMinimumContentsLength(10)
        self.audition_selector.setToolTip(
            "Select a scheduled or partially played audition to cancel and restore safely."
        )
        self.cancel_button = QPushButton("CANCEL")
        self.cancel_button.clicked.connect(self._cancel_audition)
        audition_row.addWidget(self.audition_button)
        audition_row.addWidget(self.audition_selector, 1)
        audition_row.addWidget(self.cancel_button)
        layout.addLayout(audition_row)

        self.status = QLabel("Ready")
        self.status.setWordWrap(True)
        self.status.setObjectName("mutedLabel")
        layout.addWidget(self.status)

        for widget in (
            self.object_list,
            self.motif_list,
            self.gesture_list,
            self.pattern_list,
        ):
            widget.currentItemChanged.connect(self._selection_changed)
        self.object_list.itemSelectionChanged.connect(self._selection_changed)

    def refresh(self) -> None:
        composition = self.application.composition
        selected_objects = set(self._selected_object_ids())
        selected_motif = self._current_id(self.motif_list)
        selected_gesture = self._current_id(self.gesture_list)
        selected_pattern = self._current_id(self.pattern_list)

        self.object_list.clear()
        for layer in composition.layers:
            visual_object = composition.visual_object_for_layer(layer.id)
            if visual_object is None:
                continue
            motif = composition.get_visual_motif(visual_object.lineage.motif_id or "")
            motif_label = (
                motif.name
                if motif is not None
                else (
                    f"unresolved · {visual_object.lineage.motif_id}"
                    if visual_object.lineage.motif_id
                    else "unbound"
                )
            )
            item = QListWidgetItem(
                f"{layer.name}  ·  {visual_object.role}  ·  {motif_label}"
            )
            item.setData(Qt.ItemDataRole.UserRole, visual_object.object_id)
            item.setToolTip(
                f"Layer: {layer.id}\nObject: {visual_object.object_id}\n"
                f"Lineage: {visual_object.lineage.origin}"
            )
            self.object_list.addItem(item)
            if visual_object.object_id in selected_objects:
                item.setSelected(True)

        self.motif_list.clear()
        for motif_id in sorted(composition.visual_motifs):
            motif = composition.visual_motifs[motif_id]
            count = len(composition.get_visual_objects_for_motif(motif_id))
            item = QListWidgetItem(
                f"{motif.name}  ·  {motif.family}  ·  {count} realization(s)"
            )
            item.setData(Qt.ItemDataRole.UserRole, motif_id)
            self.motif_list.addItem(item)
            if motif_id == selected_motif:
                self.motif_list.setCurrentItem(item)

        self.gesture_list.clear()
        for gesture_id in sorted(composition.motion_gestures):
            gesture = composition.motion_gestures[gesture_id]
            item = QListWidgetItem(
                f"{gesture.name}  ·  {gesture.kind}  ·  {gesture.easing}"
            )
            item.setData(Qt.ItemDataRole.UserRole, gesture_id)
            self.gesture_list.addItem(item)
            if gesture_id == selected_gesture:
                self.gesture_list.setCurrentItem(item)

        self.pattern_list.clear()
        for pattern_id in sorted(composition.visual_patterns):
            pattern = composition.visual_patterns[pattern_id]
            item = QListWidgetItem(
                f"{pattern.name}  ·  {pattern.family}  ·  "
                f"{pattern.cycle_length:g} {pattern.cycle_unit}  ·  "
                f"{len(pattern.steps)} step(s)"
            )
            item.setData(Qt.ItemDataRole.UserRole, pattern_id)
            item.setToolTip(
                f"Timing basis: {pattern.timing_basis}\n"
                f"Phase: {pattern.phase:.3f}\nSeed: {pattern.seed}"
            )
            self.pattern_list.addItem(item)
            if pattern_id == selected_pattern:
                self.pattern_list.setCurrentItem(item)

        selected_ids = self._selected_object_ids()
        selected_object = (
            composition.get_visual_object(selected_ids[0])
            if len(selected_ids) == 1
            else None
        )
        self.role_selector.blockSignals(True)
        if selected_object is not None:
            self.role_selector.setCurrentText(selected_object.role)
        self.role_selector.setEnabled(selected_object is not None)
        self.role_button.setEnabled(selected_object is not None)
        self.role_selector.blockSignals(False)

        self._refresh_audition_selector()
        self._selection_changed()

    def _refresh_audition_selector(self) -> None:
        selected = self.audition_selector.currentData()
        audition_ids: set[str] = set()
        for event in self.application.performance_timeline.list_events():
            if event.event_type != "visual_event":
                continue
            raw = event.payload.get("event", {})
            payload = raw.get("payload", {}) if isinstance(raw, dict) else {}
            if isinstance(payload, dict) and payload.get("audition_id"):
                audition_ids.add(str(payload["audition_id"]))
        records = self.application.composition.metadata.get("visual_auditions", {})
        if isinstance(records, dict):
            audition_ids.update(str(value) for value in records)
        self.audition_selector.blockSignals(True)
        self.audition_selector.clear()
        for audition_id in sorted(audition_ids):
            self.audition_selector.addItem(audition_id[:18], audition_id)
        if selected:
            index = self.audition_selector.findData(selected)
            if index >= 0:
                self.audition_selector.setCurrentIndex(index)
        self.audition_selector.blockSignals(False)

    def _selection_changed(self, *_args) -> None:
        tab = self.tabs.currentIndex()
        if tab == 0:
            object_ids = self._selected_object_ids()
            selected_object = (
                self.application.composition.get_visual_object(object_ids[0])
                if len(object_ids) == 1
                else None
            )
            self.role_selector.blockSignals(True)
            if selected_object is not None:
                self.role_selector.setCurrentText(selected_object.role)
            self.role_selector.setEnabled(selected_object is not None)
            self.role_button.setEnabled(selected_object is not None)
            self.role_selector.blockSignals(False)
            if not object_ids:
                self.detail.clear()
                return
            records = []
            for object_id in object_ids:
                visual_object = self.application.composition.get_visual_object(object_id)
                if visual_object is not None:
                    records.append(visual_object.to_dict())
            self._show_json({"selected_visual_objects": records})
        elif tab == 1:
            motif_id = self._current_id(self.motif_list)
            motif = self.application.composition.get_visual_motif(motif_id or "")
            self._show_json(motif.to_dict() if motif is not None else {})
        elif tab == 2:
            gesture_id = self._current_id(self.gesture_list)
            gesture = self.application.composition.get_motion_gesture(gesture_id or "")
            self._show_json(gesture.to_dict() if gesture is not None else {})
        else:
            pattern_id = self._current_id(self.pattern_list)
            pattern = self.application.composition.get_visual_pattern(pattern_id or "")
            self._show_json(pattern.to_dict() if pattern is not None else {})

    def _show_json(self, payload: dict[str, object]) -> None:
        self.detail.setPlainText(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
            if payload
            else ""
        )

    @staticmethod
    def _current_id(widget: QListWidget) -> str | None:
        item = widget.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole)) if item is not None else None

    def _selected_object_ids(self) -> list[str]:
        selected = self.object_list.selectedItems()
        selected.sort(key=self.object_list.row)
        return [
            str(item.data(Qt.ItemDataRole.UserRole))
            for item in selected
            if item.data(Qt.ItemDataRole.UserRole)
        ]

    def _require_objects(self, count: int = 1) -> list[str]:
        object_ids = self._selected_object_ids()
        if len(object_ids) < count:
            raise ValueError(f"Select at least {count} visual object(s) in OBJECTS.")
        return object_ids

    def _run_operation(self, operation) -> None:
        try:
            receipt = operation()
            self.application.on_visual_operation_committed(receipt)
        except (
            AttributeError,
            KeyError,
            PermissionError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            self.status.setText(f"Not applied · {exc}")
            return
        self.composition_changed.emit()
        self.refresh()
        self.status.setText(
            f"{receipt.operation.upper()} · created {len(receipt.created_object_ids)} "
            f"realization(s) · {receipt.operation_id[:12]}"
        )

    def _duplicate(self) -> None:
        self._run_operation(
            lambda: VisualOperationEngine(
                self.application.composition
            ).duplicate_visual_object(self._require_objects(1)[0])
        )

    def _fracture(self) -> None:
        self._run_operation(
            lambda: VisualOperationEngine(
                self.application.composition
            ).fracture_visual_object(self._require_objects(1)[0])
        )

    def _assemble(self) -> None:
        self._run_operation(
            lambda: VisualOperationEngine(
                self.application.composition
            ).assemble_visual_objects(self._require_objects(2))
        )

    def _set_role(self) -> None:
        try:
            object_ids = self._require_objects(1)
            if len(object_ids) != 1:
                raise ValueError("Select exactly one visual object to author its role.")
            role = self.role_selector.currentText()
            self.application.composition.set_visual_object_role(
                object_ids[0],
                role,
            )
        except (KeyError, PermissionError, TypeError, ValueError) as exc:
            self.status.setText(f"Role not applied · {exc}")
            return
        self.composition_changed.emit()
        self.refresh()
        self.status.setText(f"Visual role authored · {role}")

    def _bind(self) -> None:
        try:
            object_id = self._require_objects(1)[0]
            motif_id = self._current_id(self.motif_list)
            if not motif_id:
                raise ValueError("Select a registered motif in MOTIFS.")
            self.application.composition.bind_visual_object_to_motif(
                object_id,
                motif_id,
            )
        except (KeyError, PermissionError, TypeError, ValueError) as exc:
            self.status.setText(f"Not bound · {exc}")
            return
        self.composition_changed.emit()
        self.refresh()
        self.status.setText("Motif binding committed.")

    def _unbind(self) -> None:
        try:
            object_id = self._require_objects(1)[0]
            self.application.composition.unbind_visual_object_from_motif(object_id)
        except (KeyError, PermissionError, TypeError, ValueError) as exc:
            self.status.setText(f"Not unbound · {exc}")
            return
        self.composition_changed.emit()
        self.refresh()
        self.status.setText("Motif reference cleared.")

    def _motif_return(self) -> None:
        self._run_operation(
            lambda: VisualOperationEngine(
                self.application.composition
            ).motif_return(
                self._require_objects(1),
                self._current_id(self.motif_list) or "",
            )
        )

    def _seeded_motif_return(self) -> None:
        try:
            object_ids = self._require_objects(1)
            motif_id = self._current_id(self.motif_list)
            if not motif_id:
                raise ValueError("Select a registered motif in MOTIFS.")
            motif = self.application.composition.get_visual_motif(motif_id)
            if motif is None:
                raise ValueError("The selected motif is no longer registered.")

            numeric_paths = []
            for path in motif.allowed_variations:
                if not path.startswith("parameters."):
                    continue
                name = path.removeprefix("parameters.")
                value = motif.parameters.get(name)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    numeric_paths.append((path, value))
            if not numeric_paths:
                raise ValueError(
                    "The selected motif has no allowed numeric parameter variations."
                )

            options = [f"{path} · authored {value}" for path, value in numeric_paths]
            selected, accepted = QInputDialog.getItem(
                self,
                "Seeded motif return",
                "Allowed numeric variation",
                options,
                0,
                False,
            )
            if not accepted:
                return
            selected_index = options.index(selected)
            path, authored_value = numeric_paths[selected_index]
            is_integer = isinstance(authored_value, int) and not isinstance(
                authored_value, bool
            )
            if is_integer:
                minimum, accepted = QInputDialog.getInt(
                    self,
                    "Seeded motif return",
                    "Minimum integer value",
                    max(-1_000_000_000, int(authored_value) - 1),
                    -1_000_000_000,
                    1_000_000_000,
                )
                if not accepted:
                    return
                maximum, accepted = QInputDialog.getInt(
                    self,
                    "Seeded motif return",
                    "Maximum integer value",
                    min(1_000_000_000, int(authored_value) + 1),
                    -1_000_000_000,
                    1_000_000_000,
                )
                value_type = "integer"
            else:
                centre = float(authored_value)
                delta = max(abs(centre) * 0.2, 0.1)
                minimum, accepted = QInputDialog.getDouble(
                    self,
                    "Seeded motif return",
                    "Minimum numeric value",
                    max(-1_000_000_000.0, centre - delta),
                    -1_000_000_000.0,
                    1_000_000_000.0,
                    4,
                )
                if not accepted:
                    return
                maximum, accepted = QInputDialog.getDouble(
                    self,
                    "Seeded motif return",
                    "Maximum numeric value",
                    min(1_000_000_000.0, centre + delta),
                    -1_000_000_000.0,
                    1_000_000_000.0,
                    4,
                )
                value_type = "number"
            if not accepted:
                return
            if minimum >= maximum:
                raise ValueError("Variation minimum must be less than maximum.")

            seed_salt, accepted = QInputDialog.getInt(
                self,
                "Seeded motif return",
                "Seed salt (same salt replays the same result)",
                0,
                0,
                2_147_483_647,
            )
            if not accepted:
                return

            pattern_id = self._current_id(self.pattern_list)
            pattern = (
                self.application.composition.get_visual_pattern(pattern_id)
                if pattern_id
                else None
            )
            if motif.seed is None and (pattern is None or pattern.seed is None):
                raise ValueError(
                    "Seeded return requires an authored motif seed or a selected pattern seed."
                )
            rule = VisualVariationRule(
                path=path,
                mode="uniform",
                minimum=minimum,
                maximum=maximum,
                value_type=value_type,
            )
            receipt = VisualOperationEngine(
                self.application.composition
            ).motif_return(
                object_ids,
                motif_id,
                rules=[rule],
                pattern_id=pattern_id,
                seed_salt=seed_salt,
            )
            self.application.on_visual_operation_committed(receipt)
        except (
            AttributeError,
            KeyError,
            PermissionError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            self.status.setText(f"Seeded return not applied · {exc}")
            return

        self.composition_changed.emit()
        self.refresh()
        self.status.setText(
            f"SEEDED RETURN · variation {receipt.variation_ids[0][:18]} · "
            f"seed salt {seed_salt}"
        )

    def _audition(self) -> None:
        try:
            object_ids = self._require_objects(1)
            pattern_id = self._current_id(self.pattern_list)
            if not pattern_id:
                raise ValueError("Select a registered pattern in PATTERNS.")
            control = self.application.performance_control
            plan = build_visual_pattern_audition(
                self.application.composition,
                pattern_id,
                object_ids[0],
                start_bar=self.start_bar.value(),
                start_beat=self.start_beat.value(),
                beats_per_bar=max(1, min(16, int(control.beats_per_bar))),
            )
            self.application.add_performance_timeline_events(list(plan.events))
        except (KeyError, PermissionError, RuntimeError, TypeError, ValueError) as exc:
            self.status.setText(f"Audition not scheduled · {exc}")
            return
        self._refresh_audition_selector()
        index = self.audition_selector.findData(plan.audition_id)
        if index >= 0:
            self.audition_selector.setCurrentIndex(index)
        self.status.setText(
            f"Audition scheduled · {len(plan.events)} cue(s) · "
            f"{plan.executable_steps} executable · {plan.marker_steps} hold marker(s). "
            "Duration/easing are retained as score metadata; cues are one-shot."
        )

    def _cancel_audition(self) -> None:
        audition_id = self.audition_selector.currentData()
        if not audition_id:
            self.status.setText("Select an audition to cancel.")
            return
        try:
            result = self.application.cancel_visual_pattern_audition(str(audition_id))
        except (KeyError, PermissionError, TypeError, ValueError) as exc:
            self.status.setText(f"Cancellation failed · {exc}")
            return
        self._refresh_audition_selector()
        self.status.setText(
            f"Cancelled · {result['removed_events']} cue(s) removed · "
            f"{result['restored_layers']} layer(s) restored · "
            f"{result['skipped_layers']} protected/changed layer(s) left untouched."
        )
