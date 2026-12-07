from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.music_intelligence import (
    AudioObservation,
    MAPPING_ACTIONS,
    MAPPING_CONFLICT_POLICIES,
    MAPPING_CURVES,
    MAPPING_MODES,
    MAPPING_SEED_POLICIES,
    MAPPING_SOURCE_TYPES,
    MAPPING_TARGET_TYPES,
    MISSING_DATA_BEHAVIORS,
    MappingRule,
    MotifRelationship,
    MusicEvent,
    ScoreSection,
    VisualScore,
)


class VisualScorePanel(QWidget):
    """Inspect mapping rules/cues and review offline music/audio hypotheses."""

    composition_changed = Signal()

    def __init__(self, application, parent=None) -> None:
        super().__init__(parent)
        self.application = application
        self._editing_mapping_id: str | None = None
        self._last_score_revision = -1
        self._last_input_status: tuple[int, int] | None = None
        self._build_ui()
        self.refresh()
        self._revision_refresh = QTimer(self)
        self._revision_refresh.setInterval(500)
        self._revision_refresh.timeout.connect(self._refresh_if_changed)
        self._revision_refresh.start()

    def _number(self, minimum: float, maximum: float, value: float) -> QDoubleSpinBox:
        control = QDoubleSpinBox(self)
        control.setRange(minimum, maximum)
        control.setDecimals(3)
        control.setValue(value)
        return control

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(7)

        intro = QLabel(
            "AUTHORED MUSIC FACTS ARE THE PRIMARY SCORE. OFFLINE ANALYSIS REMAINS "
            "A HYPOTHESIS UNTIL ACCEPTED; LIVE AUDIO IS A MEASURED OBSERVATION."
        )
        intro.setWordWrap(True)
        intro.setObjectName("mutedLabel")
        layout.addWidget(intro)

        lists_row = QHBoxLayout()
        self.mapping_list = QListWidget(self)
        self.cue_list = QListWidget(self)
        lists_row.addWidget(self.mapping_list, 1)
        lists_row.addWidget(self.cue_list, 1)
        layout.addLayout(lists_row, 2)

        hypothesis_row = QHBoxLayout()
        self.music_hypotheses = QListWidget(self)
        self.audio_hypotheses = QListWidget(self)
        hypothesis_row.addWidget(self.music_hypotheses, 1)
        hypothesis_row.addWidget(self.audio_hypotheses, 1)
        layout.addLayout(hypothesis_row, 2)

        import_row = QHBoxLayout()
        self.import_music_button = QPushButton("IMPORT STRUCTURED MUSIC JSON")
        self.import_audio_button = QPushButton("IMPORT OFFLINE AUDIO JSON")
        self.import_music_button.clicked.connect(self._import_music_events)
        self.import_audio_button.clicked.connect(self._import_audio_observations)
        import_row.addWidget(self.import_music_button)
        import_row.addWidget(self.import_audio_button)
        layout.addLayout(import_row)

        review_row = QHBoxLayout()
        self.accept_music_button = QPushButton("ACCEPT MUSIC HYPOTHESIS")
        self.reject_music_button = QPushButton("REJECT MUSIC HYPOTHESIS")
        self.accept_audio_button = QPushButton("ACCEPT AUDIO HYPOTHESIS")
        self.reject_audio_button = QPushButton("REJECT AUDIO HYPOTHESIS")
        self.accept_music_button.clicked.connect(self._accept_music)
        self.reject_music_button.clicked.connect(self._reject_music)
        self.accept_audio_button.clicked.connect(self._accept_audio)
        self.reject_audio_button.clicked.connect(self._reject_audio)
        for button in (
            self.accept_music_button,
            self.reject_music_button,
            self.accept_audio_button,
            self.reject_audio_button,
        ):
            review_row.addWidget(button)
        layout.addLayout(review_row)

        form = QFormLayout()
        self.source_type = QComboBox(self)
        self.source_type.addItems(sorted(MAPPING_SOURCE_TYPES))
        self.source_key = QLineEdit("motif_entry", self)
        self.source_value_key = QLineEdit(self)
        self.source_value_key.setPlaceholderText("Optional numeric/category payload key")
        self.source_entity_id = QLineEdit(self)
        self.source_entity_id.setPlaceholderText("Optional exact source entity ID")
        self.source_class = QLineEdit("authored", self)
        self.source_class.setPlaceholderText(
            "Optional comma-separated source classes; blank accepts any compatible class"
        )
        self.target_type = QComboBox(self)
        self.target_type.addItems(sorted(MAPPING_TARGET_TYPES))
        self.target_id = QLineEdit(self)
        self.target_id.setPlaceholderText("Visual object ID / motif ID / pattern ID")
        self.target_objects = QLineEdit(self)
        self.target_objects.setPlaceholderText("Optional comma-separated VisualObject IDs")
        self.action = QComboBox(self)
        self.action.addItems(sorted(MAPPING_ACTIONS))
        self.mode = QComboBox(self)
        self.mode.addItems(sorted(MAPPING_MODES))
        self.input_units = QLineEdit("event", self)
        self.output_units = QLineEdit("visual_action", self)
        self.input_min = self._number(-1_000_000_000, 1_000_000_000, 0.0)
        self.input_max = self._number(-1_000_000_000, 1_000_000_000, 1.0)
        self.output_min = self._number(-1_000_000_000, 1_000_000_000, 0.0)
        self.output_max = self._number(-1_000_000_000, 1_000_000_000, 1.0)
        self.minimum_confidence = self._number(0.0, 1.0, 0.0)
        self.latency = self._number(0.0, 5000.0, 100.0)
        self.stale_after = self._number(0.0, 3600.0, 2.0)
        self.curve = QComboBox(self)
        self.curve.addItems(sorted(MAPPING_CURVES))
        self.smoothing = self._number(0.0, 10_000.0, 0.0)
        self.threshold = QLineEdit(self)
        self.threshold.setPlaceholderText("Optional normalized threshold")
        self.hysteresis = self._number(0.0, 1.0, 0.0)
        self.update_rate = self._number(0.1, 240.0, 30.0)
        self.conflict_policy = QComboBox(self)
        self.conflict_policy.addItems(sorted(MAPPING_CONFLICT_POLICIES))
        self.seed_policy = QComboBox(self)
        self.seed_policy.addItems(sorted(MAPPING_SEED_POLICIES))
        self.seed = QLineEdit(self)
        self.seed.setPlaceholderText("Optional unsigned 64-bit seed")
        self.missing_behavior = QComboBox(self)
        self.missing_behavior.addItems(sorted(MISSING_DATA_BEHAVIORS))
        self.safety_clamp = QLineEdit(self)
        self.safety_clamp.setPlaceholderText("Optional JSON numeric range [min, max]")
        self.payload_json = QPlainTextEdit(self)
        self.payload_json.setPlaceholderText('Optional target payload JSON, e.g. {"opacity": 0.8}')
        self.payload_json.setMaximumHeight(70)
        self.priority = QSpinBox(self)
        self.priority.setRange(0, 100)
        self.priority.setValue(50)
        self.intent = QLineEdit(self)
        self.intent.setPlaceholderText("Why does this mapping exist?")

        form.addRow("Source type", self.source_type)
        form.addRow("Source key", self.source_key)
        form.addRow("Source value key", self.source_value_key)
        form.addRow("Source entity filter", self.source_entity_id)
        form.addRow("Source class", self.source_class)
        form.addRow("Target type", self.target_type)
        form.addRow("Target ID", self.target_id)
        form.addRow("Target objects", self.target_objects)
        form.addRow("Action", self.action)
        form.addRow("Mapping mode", self.mode)
        form.addRow("Input units", self.input_units)
        form.addRow("Output units", self.output_units)
        form.addRow("Input range min / max", self._pair_widget(self.input_min, self.input_max))
        form.addRow("Output range min / max", self._pair_widget(self.output_min, self.output_max))
        form.addRow("Minimum confidence", self.minimum_confidence)
        form.addRow("Maximum latency ms", self.latency)
        form.addRow("Stale after seconds", self.stale_after)
        form.addRow("Curve", self.curve)
        form.addRow("Smoothing ms", self.smoothing)
        form.addRow("Normalized threshold", self.threshold)
        form.addRow("Hysteresis", self.hysteresis)
        form.addRow("Update rate Hz", self.update_rate)
        form.addRow("Conflict policy", self.conflict_policy)
        form.addRow("Seed policy", self.seed_policy)
        form.addRow("Fixed seed", self.seed)
        form.addRow("Missing / stale behaviour", self.missing_behavior)
        form.addRow("Safety clamp", self.safety_clamp)
        form.addRow("Target payload JSON", self.payload_json)
        form.addRow("Priority", self.priority)
        form.addRow("Intent", self.intent)
        layout.addLayout(form)

        add_row = QHBoxLayout()
        self.add_mapping_button = QPushButton("ADD MAPPING RULE")
        self.add_mapping_button.clicked.connect(self._add_mapping)
        self.update_mapping_button = QPushButton("UPDATE SELECTED RULE")
        self.update_mapping_button.clicked.connect(self._update_mapping)
        self.remove_mapping_button = QPushButton("REMOVE SELECTED RULE")
        self.remove_mapping_button.clicked.connect(self._remove_mapping)
        add_row.addWidget(self.add_mapping_button)
        add_row.addWidget(self.update_mapping_button)
        add_row.addWidget(self.remove_mapping_button)
        self.detail = QPlainTextEdit(self)
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(120)
        layout.addLayout(add_row)
        layout.addWidget(self.detail, 1)
        self.status = QLabel("No mappings yet")
        self.status.setWordWrap(True)
        self.status.setObjectName("mutedLabel")
        layout.addWidget(self.status)

        for widget in (
            self.mapping_list,
            self.cue_list,
            self.music_hypotheses,
            self.audio_hypotheses,
        ):
            widget.currentItemChanged.connect(self._show_selected)

    @staticmethod
    def _pair_widget(first, second) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(first)
        layout.addWidget(second)
        return row

    def _refresh_if_changed(self) -> None:
        score = self.application.composition.visual_score
        ingress = self.application.visual_score_input_status()
        input_signature = (ingress["pending"], ingress["dropped_total"])
        changed = (
            score.revision != self._last_score_revision
            or input_signature != self._last_input_status
        )
        if changed and self._editing_mapping_id is None:
            self.composition_changed.emit()
            self.refresh()

    def refresh(self) -> None:
        self._editing_mapping_id = None
        score = self.application.composition.visual_score
        self.mapping_list.clear()
        for rule in score.mapping_rules:
            item = QListWidgetItem(
                f"{rule.source_type}:{rule.source_key} → "
                f"{rule.action} → {rule.target_type}:{rule.target_id} · P{rule.priority}"
            )
            item.setData(Qt.ItemDataRole.UserRole, ("mapping", rule.mapping_id))
            self.mapping_list.addItem(item)

        self.cue_list.clear()
        for cue in score.cues[-200:]:
            position = (
                f"{cue.musical_position['bar']}:{cue.musical_position['beat']}"
                if cue.musical_position
                else f"{cue.timestamp_monotonic or 0:.3f}s"
            )
            item = QListWidgetItem(
                f"{cue.action} · {cue.target_id} · {cue.source_class} · {position}"
            )
            item.setData(Qt.ItemDataRole.UserRole, ("cue", cue.cue_id))
            self.cue_list.addItem(item)

        self.music_hypotheses.clear()
        for event in score.music_hypotheses:
            pos = event.musical_position or {}
            item = QListWidgetItem(
                f"{event.event_type} · {pos.get('bar', '?')}:{pos.get('beat', '?')} "
                f"· {event.confidence:.2f} · {event.source_id}"
            )
            item.setData(Qt.ItemDataRole.UserRole, ("music_hypothesis", event.event_id))
            self.music_hypotheses.addItem(item)

        self.audio_hypotheses.clear()
        for observation in score.audio_hypotheses:
            item = QListWidgetItem(
                f"{observation.feature} · {observation.value:.3f} "
                f"· {observation.confidence:.2f} · {observation.source_id}"
            )
            item.setData(
                Qt.ItemDataRole.UserRole,
                ("audio_hypothesis", observation.observation_id),
            )
            self.audio_hypotheses.addItem(item)

        ingress = self.application.visual_score_input_status()
        self.status.setText(
            f"{len(score.mapping_rules)} mapping rule(s) · {len(score.cues)} cue(s) · "
            f"{len(score.music_hypotheses)} music hypothesis/hypotheses · "
            f"{len(score.audio_hypotheses)} audio hypothesis/hypotheses · "
            f"{len(score.sections)} section(s) · "
            f"{len(score.motif_relationships)} motif link(s) · "
            f"input {ingress['pending']}/{ingress['queue_limit']} · "
            f"dropped {ingress['dropped_total']}"
        )
        self._last_score_revision = score.revision
        self._last_input_status = (
            ingress["pending"],
            ingress["dropped_total"],
        )

    def _show_selected(self, *_args) -> None:
        widget = self.sender()
        item = widget.currentItem() if widget is not None else None
        if item is None:
            if widget is self.mapping_list:
                self._editing_mapping_id = None
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple) or len(data) != 2:
            return
        kind, record_id = data
        self._editing_mapping_id = (
            str(record_id) if kind == "mapping" else None
        )
        score = self.application.composition.visual_score
        records = {
            "mapping": score.mapping_rules,
            "cue": score.cues,
            "music_hypothesis": score.music_hypotheses,
            "audio_hypothesis": score.audio_hypotheses,
        }.get(kind, [])
        identifier = {
            "mapping": "mapping_id",
            "cue": "cue_id",
            "music_hypothesis": "event_id",
            "audio_hypothesis": "observation_id",
        }.get(kind)
        selected = next(
            (record for record in records if getattr(record, identifier, None) == record_id),
            None,
        )
        if selected is not None:
            payload = selected.to_dict()
            self.detail.setPlainText(
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
            )
            if kind == "mapping":
                self._editing_mapping_id = selected.mapping_id
                self._load_mapping_rule(selected)

    def _build_mapping_rule(self) -> MappingRule:
        target_objects = [
            value.strip()
            for value in self.target_objects.text().split(",")
            if value.strip()
        ]
        raw_payload = self.payload_json.toPlainText().strip()
        target_payload = json.loads(raw_payload) if raw_payload else {}
        if not isinstance(target_payload, dict):
            raise ValueError("Target payload must be a JSON object.")
        raw_threshold = self.threshold.text().strip()
        raw_seed = self.seed.text().strip()
        raw_safety_clamp = self.safety_clamp.text().strip()
        threshold = float(raw_threshold) if raw_threshold else None
        seed = int(raw_seed) if raw_seed else None
        safety_clamp_value = (
            json.loads(raw_safety_clamp)
            if raw_safety_clamp
            else None
        )
        if safety_clamp_value is not None and (
            not isinstance(safety_clamp_value, list)
            or len(safety_clamp_value) != 2
        ):
            raise ValueError("Safety clamp must be a JSON pair [min, max].")
        safety_clamp = (
            tuple(safety_clamp_value)
            if safety_clamp_value is not None
            else None
        )
        return MappingRule(
            source_type=self.source_type.currentText(),
            source_key=self.source_key.text(),
            source_classes=[
                value.strip()
                for value in self.source_class.text().split(",")
                if value.strip()
            ],
            source_entity_id=self.source_entity_id.text().strip(),
            source_value_key=self.source_value_key.text().strip(),
            target_type=self.target_type.currentText(),
            target_id=self.target_id.text(),
            target_object_ids=target_objects,
            action=self.action.currentText(),
            mode=self.mode.currentText(),
            input_units=self.input_units.text().strip() or "event",
            output_units=self.output_units.text().strip() or "visual_action",
            input_range=(self.input_min.value(), self.input_max.value()),
            output_range=(self.output_min.value(), self.output_max.value()),
            minimum_confidence=self.minimum_confidence.value(),
            maximum_latency_ms=self.latency.value(),
            stale_after_seconds=self.stale_after.value(),
            priority=self.priority.value(),
            intent=self.intent.text(),
            curve=self.curve.currentText(),
            smoothing_ms=self.smoothing.value(),
            threshold=threshold,
            hysteresis=self.hysteresis.value(),
            update_rate_hz=self.update_rate.value(),
            conflict_policy=self.conflict_policy.currentText(),
            seed_policy=self.seed_policy.currentText(),
            seed=seed,
            missing_data_behavior=self.missing_behavior.currentText(),
            safety_clamp=safety_clamp,
            target_payload=target_payload,
        )

    def _load_mapping_rule(self, rule: MappingRule) -> None:
        self.source_type.setCurrentText(rule.source_type)
        self.source_key.setText(rule.source_key)
        self.source_value_key.setText(rule.source_value_key)
        self.source_entity_id.setText(rule.source_entity_id)
        self.source_class.setText(", ".join(rule.source_classes))
        self.target_type.setCurrentText(rule.target_type)
        self.target_id.setText(rule.target_id)
        self.target_objects.setText(", ".join(rule.target_object_ids))
        self.action.setCurrentText(rule.action)
        self.mode.setCurrentText(rule.mode)
        self.input_units.setText(rule.input_units)
        self.output_units.setText(rule.output_units)
        self.input_min.setValue(rule.input_range[0])
        self.input_max.setValue(rule.input_range[1])
        self.output_min.setValue(rule.output_range[0])
        self.output_max.setValue(rule.output_range[1])
        self.minimum_confidence.setValue(rule.minimum_confidence)
        self.latency.setValue(rule.maximum_latency_ms)
        self.stale_after.setValue(rule.stale_after_seconds)
        self.curve.setCurrentText(rule.curve)
        self.smoothing.setValue(rule.smoothing_ms)
        self.threshold.setText("" if rule.threshold is None else str(rule.threshold))
        self.hysteresis.setValue(rule.hysteresis)
        self.update_rate.setValue(rule.update_rate_hz)
        self.conflict_policy.setCurrentText(rule.conflict_policy)
        self.seed_policy.setCurrentText(rule.seed_policy)
        self.seed.setText("" if rule.seed is None else str(rule.seed))
        self.missing_behavior.setCurrentText(rule.missing_data_behavior)
        self.safety_clamp.setText(
            "" if rule.safety_clamp is None else json.dumps(list(rule.safety_clamp))
        )
        self.payload_json.setPlainText(
            json.dumps(rule.target_payload, ensure_ascii=False, indent=2)
        )
        self.priority.setValue(rule.priority)
        self.intent.setText(rule.intent)

    def _add_mapping(self) -> None:
        try:
            rule = self._build_mapping_rule()
            self.application.add_music_mapping_rule(rule)
        except (TypeError, ValueError, KeyError, json.JSONDecodeError) as exc:
            self.status.setText(f"Mapping rule not added · {exc}")
            return
        self.composition_changed.emit()
        self.refresh()
        self.status.setText(f"Mapping rule added · {rule.mapping_id}")

    def _update_mapping(self) -> None:
        mapping_id = self._editing_mapping_id
        if not mapping_id:
            self.status.setText("Select a mapping rule before updating it.")
            return
        try:
            rule = self._build_mapping_rule()
            rule.mapping_id = mapping_id
            updated = self.application.update_music_mapping_rule(rule)
        except (TypeError, ValueError, KeyError, json.JSONDecodeError) as exc:
            self.status.setText(f"Mapping rule not updated · {exc}")
            return
        self.composition_changed.emit()
        self.refresh()
        self.status.setText(
            f"Mapping rule updated · {updated.mapping_id} · revision {updated.revision}"
        )

    def _remove_mapping(self) -> None:
        item = self.mapping_list.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not isinstance(data, tuple) or data[0] != "mapping":
            self.status.setText("Select a mapping rule to remove.")
            return
        mapping_id = str(data[1])
        if not self.application.remove_music_mapping_rule(mapping_id):
            self.status.setText("Mapping rule was not found.")
            return
        self._editing_mapping_id = None
        self.composition_changed.emit()
        self.refresh()
        self.status.setText(f"Mapping rule removed · {mapping_id}")

    @staticmethod
    def _load_json_records(path: str, collection_keys: tuple[str, ...]) -> list[dict[str, object]]:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            selected = None
            for key in collection_keys:
                if key in payload:
                    selected = payload[key]
                    break
            if selected is None:
                selected = [payload]
        else:
            selected = payload
        if not isinstance(selected, list) or len(selected) > 4096:
            raise ValueError("Import must contain a bounded JSON record array.")
        if not all(isinstance(item, dict) for item in selected):
            raise ValueError("Every imported record must be a JSON object.")
        return selected

    def _import_music_events(self) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Import structured music events",
            "",
            "JSON files (*.json)",
        )
        if not path:
            return
        try:
            records = self._load_json_records(
                path,
                ("events", "music_events", "records"),
            )
            accepted = 0
            hypotheses = 0
            for raw in records:
                event = MusicEvent.from_dict(raw)
                if event.source_class not in {
                    "imported_structured",
                    "offline_analysis_hypothesis",
                }:
                    raise ValueError(
                        "Imported music records must use imported_structured or "
                        "offline_analysis_hypothesis source class."
                    )
                if event.source_class == "offline_analysis_hypothesis":
                    event.accepted = False
                    hypotheses += 1
                self.application.submit_music_event(event)
                accepted += 1
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            self.status.setText(f"Music event import failed · {exc}")
            return
        self.composition_changed.emit()
        self.refresh()
        self.status.setText(
            f"Imported {accepted} structured music record(s) · "
            f"{hypotheses} pending review"
        )

    def _import_audio_observations(self) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Import offline audio analysis",
            "",
            "JSON files (*.json)",
        )
        if not path:
            return
        try:
            records = self._load_json_records(
                path,
                ("observations", "audio_observations", "records"),
            )
            imported = 0
            for raw in records:
                observation = AudioObservation.from_dict(raw)
                if observation.source_class != "offline_analysis_hypothesis":
                    raise ValueError(
                        "Offline audio imports must use "
                        "offline_analysis_hypothesis source class."
                    )
                observation.accepted = False
                self.application.submit_audio_observation(observation)
                imported += 1
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            self.status.setText(f"Audio analysis import failed · {exc}")
            return
        self.composition_changed.emit()
        self.refresh()
        self.status.setText(
            f"Imported {imported} offline audio observation(s) for review"
        )

    def _accept_music(self) -> None:
        item = self.music_hypotheses.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not isinstance(data, tuple) or data[0] != "music_hypothesis":
            self.status.setText("Select a music hypothesis to accept.")
            return
        try:
            cues = self.application.accept_music_hypothesis(str(data[1]))
        except (KeyError, TypeError, ValueError) as exc:
            self.status.setText(f"Hypothesis not accepted · {exc}")
            return
        self.composition_changed.emit()
        self.refresh()
        self.status.setText(f"Music hypothesis accepted · {len(cues)} visual cue(s) created.")

    def _reject_music(self) -> None:
        item = self.music_hypotheses.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not isinstance(data, tuple) or data[0] != "music_hypothesis":
            self.status.setText("Select a music hypothesis to reject.")
            return
        self.application.reject_music_hypothesis(str(data[1]))
        self.composition_changed.emit()
        self.refresh()
        self.status.setText("Music hypothesis rejected and recorded.")

    def _accept_audio(self) -> None:
        item = self.audio_hypotheses.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not isinstance(data, tuple) or data[0] != "audio_hypothesis":
            self.status.setText("Select an audio hypothesis to accept.")
            return
        try:
            cues = self.application.accept_audio_hypothesis(str(data[1]))
        except (KeyError, TypeError, ValueError) as exc:
            self.status.setText(f"Audio hypothesis not accepted · {exc}")
            return
        self.composition_changed.emit()
        self.refresh()
        self.status.setText(f"Audio hypothesis accepted · {len(cues)} visual cue(s) created.")

    def _reject_audio(self) -> None:
        item = self.audio_hypotheses.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not isinstance(data, tuple) or data[0] != "audio_hypothesis":
            self.status.setText("Select an audio hypothesis to reject.")
            return
        self.application.reject_audio_hypothesis(str(data[1]))
        self.composition_changed.emit()
        self.refresh()
        self.status.setText("Audio hypothesis rejected and recorded.")
