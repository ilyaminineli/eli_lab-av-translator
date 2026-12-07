from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.application import Application
from core.performance_timeline import (
    TMLN_EVT_LABELS,
    TMLN_EVT_TYPES,
    PerformanceTimelineEvent,
)
from ui.i18n import set_ui_text, ui_text
from ui.panel_layout import configure_inspector_form

_PAYLOAD_TEMPLATES = {
    "scene_marker": "{}",
    "phrase_marker": "{}",
    "scene_recall": '{"scene_id": "scene-id", "morph_seconds": 0.0}',
    "clip_trigger": '{"deck_id": "deck_a", "action": "play"}',
    "effect_change": '{"preset_name": "Digital Damage", "settings": {"feedback_enabled": true}}',
    "text_regenerate": '{"layer_id": "optional-text-layer-id", "seed": 20261113}',
    "palette_change": '{"palette": "Fuji · 藤"}',
    "modulation": '{"macro_id": "chaos", "value": 0.8, "duration_bars": 4}',
    "transition_cue": '{"scene_id": "scene-id", "morph_seconds": 4.0}',
    "music_event": (
        '{"event_id": "sonata-motif-entry-01", "source_id": "sonic_pi", '
        '"source_class": "authored_fact", "event_kind": "motif_enter", '
        '"payload": {"motif_id": "motif-id"}, "clock_domain": "bar_beat", '
        '"musical_time": {"bar": 1, "beat": 1}, "confidence": 1.0, '
        '"provenance": {"patch": "SONATA"}, "duplicate_policy": "reject", '
        '"replay_policy": "per_pass"}'
    ),
}

_PAYLOAD_TOOLTIPS = {
    "scene_marker": (
        "A named section marker. It records INTRO / PEAK / BREAKDOWN "
        "and does not recall a scene by itself."
    ),
    "phrase_marker": (
        "A descriptive musical phrase marker. Use the same bar/beat "
        "grid as the transport."
    ),
    "scene_recall": (
        "Recall a saved VJ Scene Bank scene. Use morph_seconds 0 "
        "for an immediate cut."
    ),
    "clip_trigger": (
        "Trigger a loaded deck, or include asset_id to load a media-library "
        "asset. Actions: load, play, pause, hold, release, restart, stop, seek."
    ),
    "effect_change": (
        "Apply a master look preset and/or override selected EffectSettings "
        "fields. Preset names come from the FX dock."
    ),
    "text_regenerate": (
        "Regenerate a Text Art layer using its saved language/theme/dictionary "
        "settings. Omit layer_id to use the first unlocked Text Art layer."
    ),
    "palette_change": (
        "Apply a named palette to unlocked generator layers. Choose a palette "
        "from the current palette library."
    ),
    "modulation": (
        "Set a normalized Performance Macro (0–1). The manual value takes "
        "priority for duration_bars, then its assigned live source resumes."
    ),
    "transition_cue": (
        "Recall a saved VJ Scene with a numeric morph. Discrete media/text "
        "changes retain the scene bank's cut policy."
    ),
    "music_event": (
        "A structured semantic music event. The embedded musical_time must match "
        "this timeline row's bar and beat; audio measurements are not motif or phrase facts."
    ),
}


class PerformanceTimelinePanel(QWidget):
    """Musical show timeline editor and transport-following playback surface."""

    def __init__(self, application: Application, parent=None) -> None:
        super().__init__(parent)
        self.application = application
        self._loading = False
        self._definition_revision = -1

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setMinimumWidth(0)
        root = QVBoxLayout(body)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("SHOW TIMELINE")
        title.setObjectName("sectionHeading")
        header.addWidget(title)
        header.addStretch(1)
        self.arm_button = QPushButton("ARM")
        self.arm_button.setToolTip("Arm or disarm timeline playback")
        self.arm_button.clicked.connect(self._toggle_arm)
        header.addWidget(self.arm_button)
        self.rewind_button = QPushButton("REWIND")
        self.rewind_button.setToolTip("Return the timeline cursor to the beginning")
        self.rewind_button.clicked.connect(self._rewind)
        header.addWidget(self.rewind_button)
        root.addLayout(header)

        self.state_label = QLabel("IDLE")
        self.state_label.setWordWrap(True)
        self.state_label.setObjectName("mutedLabel")
        root.addWidget(self.state_label)

        self.event_list = QListWidget()
        self.event_list.setMinimumHeight(150)
        self.event_list.setMaximumHeight(260)
        self.event_list.currentItemChanged.connect(self._event_selected)
        self.event_list.itemChanged.connect(self._event_enabled_changed)
        root.addWidget(self.event_list)

        self.editor_group = QGroupBox("TIMELINE EVENT")
        form = QFormLayout(self.editor_group)
        configure_inspector_form(form)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.bar_spin = QSpinBox()
        self.bar_spin.setRange(1, 1_000_000)
        self.bar_spin.setValue(1)
        self.beat_spin = QSpinBox()
        self.beat_spin.setRange(1, 16)
        self.beat_spin.setValue(1)
        position_row = QHBoxLayout()
        position_row.addWidget(QLabel("BAR"))
        position_row.addWidget(self.bar_spin, 1)
        position_row.addWidget(QLabel("BEAT"))
        position_row.addWidget(self.beat_spin, 1)
        form.addRow("POSITION", position_row)

        self.type_combo = QComboBox()
        for event_type in TMLN_EVT_TYPES:
            self.type_combo.addItem(
                TMLN_EVT_LABELS[event_type],
                event_type,
            )
        form.addRow("EVENT TYPE", self.type_combo)

        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText("INTRO / TEXT APPEARS / FIRST PEAK …")
        form.addRow("LABEL", self.label_edit)

        self.payload_edit = QPlainTextEdit()
        self.payload_edit.setMaximumHeight(100)
        self.payload_edit.setPlaceholderText("{}")
        self.payload_edit.setToolTip(ui_text(_PAYLOAD_TOOLTIPS["phrase_marker"]))
        form.addRow("PAYLOAD · JSON", self.payload_edit)

        self.event_enabled = QCheckBox("Event enabled")
        self.event_enabled.setChecked(True)
        form.addRow(self.event_enabled)
        root.addWidget(self.editor_group)

        buttons = QGridLayout()
        buttons.setHorizontalSpacing(6)
        buttons.setVerticalSpacing(6)
        self.add_button = QPushButton("ADD")
        self.update_button = QPushButton("UPDATE")
        self.remove_button = QPushButton("REMOVE")
        self.add_button.setToolTip("Add a new timeline event")
        self.update_button.setToolTip("Update the selected timeline event")
        self.remove_button.setToolTip("Remove the selected timeline event")
        buttons.addWidget(self.add_button, 0, 0)
        buttons.addWidget(self.update_button, 0, 1)
        buttons.addWidget(self.remove_button, 1, 0, 1, 2)
        buttons.setColumnStretch(0, 1)
        buttons.setColumnStretch(1, 1)
        root.addLayout(buttons)

        structure_row = QHBoxLayout()
        self.structure_button = QPushButton("INSERT EXAMPLE")
        self.clear_button = QPushButton("CLEAR")
        self.structure_button.setToolTip(
            "Add eight example section and phrase markers. They do not trigger actions."
        )
        self.clear_button.setToolTip("Remove all timeline events")
        structure_row.addWidget(self.structure_button, 1)
        structure_row.addWidget(self.clear_button)
        root.addLayout(structure_row)
        root.addStretch(1)
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)

        self.type_combo.currentIndexChanged.connect(self._type_changed)
        self.add_button.clicked.connect(self._add_event)
        self.update_button.clicked.connect(self._update_event)
        self.remove_button.clicked.connect(self._remove_event)
        self.structure_button.clicked.connect(self._insert_example_structure)
        self.clear_button.clicked.connect(self._clear_events)

        self._type_changed()
        self.refresh(force=True)

    def refresh(self, force: bool = False) -> None:
        timeline = self.application.performance_timeline
        snapshot = timeline.snapshot()
        if force or snapshot["definition_revision"] != self._definition_revision:
            selected = self.event_list.currentItem()
            selected_id = selected.data(Qt.ItemDataRole.UserRole) if selected else None
            self._populate_events(selected_id)
            self._definition_revision = int(snapshot["definition_revision"])

        control = self.application.performance_control
        internal_running = (
            self.application.transport.running and not self.application.transport.paused
        )
        external_running = (
            control.source_id == "sonic_pi"
            and control.transport_running
            and not control.transport_paused
        )
        if snapshot["armed"]:
            if internal_running or external_running:
                transport = "SONIC PI" if external_running else "INTERNAL"
                position = (
                    f"BAR {int(snapshot['current_bar']):03d} · "
                    f"BEAT {int(snapshot['current_beat']):02d}"
                )
                status = f"ARMED · {transport} · {position}"
            else:
                status = "ARMED · WAITING FOR TRANSPORT"
        else:
            status = (
                f"DISARMED · BAR {int(snapshot['current_bar']):03d} · "
                f"BEAT {int(snapshot['current_beat']):02d}"
            )
        if snapshot["current_marker"]:
            status += f" · {snapshot['current_marker']}"
        if snapshot["last_event_result"]:
            status += f"\n{snapshot['last_event_result']}"
        if snapshot["last_error"]:
            status += f"\nLAST ERROR · {snapshot['last_error']}"
        set_ui_text(self.state_label, status)
        set_ui_text(
            self.arm_button,
            "DISARM TIMELINE" if snapshot["armed"] else "ARM TIMELINE",
        )
        self.update_button.setEnabled(self.event_list.currentItem() is not None)
        self.remove_button.setEnabled(self.event_list.currentItem() is not None)

    def _populate_events(self, selected_id: str | None = None) -> None:
        self._loading = True
        self.event_list.blockSignals(True)
        self.event_list.clear()
        for event in self.application.performance_timeline.list_events():
            marker = (
                "●" if event.event_type in {"scene_marker", "phrase_marker"} else "◆"
            )
            label = event.label or TMLN_EVT_LABELS[event.event_type]
            item = QListWidgetItem(
                f"{marker}  BAR {event.bar:03d} · BEAT {event.beat:02d}   "
                f"{TMLN_EVT_LABELS[event.event_type].upper()}   {label}"
            )
            item.setData(Qt.ItemDataRole.UserRole, event.event_id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if event.enabled else Qt.CheckState.Unchecked
            )
            self.event_list.addItem(item)
            if event.event_id == selected_id:
                self.event_list.setCurrentItem(item)
        self.event_list.blockSignals(False)
        self._loading = False
        if self.event_list.currentItem() is None:
            self._clear_editor()
        self.update_button.setEnabled(self.event_list.currentItem() is not None)
        self.remove_button.setEnabled(self.event_list.currentItem() is not None)

    def _selected_event(self) -> PerformanceTimelineEvent | None:
        item = self.event_list.currentItem()
        if item is None:
            return None
        event_id = str(item.data(Qt.ItemDataRole.UserRole))
        return next(
            (
                event
                for event in self.application.performance_timeline.list_events()
                if event.event_id == event_id
            ),
            None,
        )

    def _event_selected(self, current: QListWidgetItem | None, _previous) -> None:
        event = self._selected_event()
        if event is None:
            self.update_button.setEnabled(False)
            self.remove_button.setEnabled(False)
            return
        self._loading = True
        self.bar_spin.setValue(event.bar)
        self.beat_spin.setValue(event.beat)
        self.type_combo.setCurrentIndex(
            max(0, self.type_combo.findData(event.event_type))
        )
        self.label_edit.setText(event.label)
        self.payload_edit.setPlainText(
            json.dumps(event.payload, ensure_ascii=False, indent=2)
        )
        self.event_enabled.setChecked(event.enabled)
        self._type_changed()
        self._loading = False
        self.update_button.setEnabled(True)
        self.remove_button.setEnabled(True)

    def _clear_editor(self) -> None:
        self._loading = True
        self.bar_spin.setValue(1)
        self.beat_spin.setValue(1)
        self.label_edit.clear()
        self.event_enabled.setChecked(True)
        self.payload_edit.setPlainText(
            _PAYLOAD_TEMPLATES.get(
                str(self.type_combo.currentData()),
                "{}",
            )
        )
        self._loading = False
        self._type_changed()

    def _type_changed(self, *_args) -> None:
        event_type = str(self.type_combo.currentData() or "phrase_marker")
        self.payload_edit.setToolTip(
            ui_text(_PAYLOAD_TOOLTIPS.get(event_type, "JSON event payload."))
        )
        if not self._loading and not self.payload_edit.toPlainText().strip():
            self.payload_edit.setPlainText(_PAYLOAD_TEMPLATES.get(event_type, "{}"))

    def _read_editor(self) -> dict[str, object]:
        raw_payload = self.payload_edit.toPlainText().strip() or "{}"
        payload = json.loads(raw_payload)
        if not isinstance(payload, dict):
            raise ValueError("Event payload must be a JSON object.")
        event_type = str(self.type_combo.currentData())
        return {
            "bar": self.bar_spin.value(),
            "beat": self.beat_spin.value(),
            "event_type": event_type,
            "label": self.label_edit.text().strip(),
            "payload": payload,
            "enabled": self.event_enabled.isChecked(),
        }

    def _add_event(self) -> None:
        try:
            event = PerformanceTimelineEvent(**self._read_editor())
            event_id = self.application.add_performance_timeline_event(event)
        except (json.JSONDecodeError, TypeError, ValueError, KeyError) as exc:
            set_ui_text(self.state_label, f"EVENT NOT ADDED · {exc}")
            return
        self._populate_events(event_id)
        self.refresh(force=True)
        set_ui_text(self.state_label, f"ADDED · BAR {event.bar:03d} · {event.label}")

    def _update_event(self) -> None:
        event = self._selected_event()
        if event is None:
            return
        try:
            values = self._read_editor()
            self.application.update_performance_timeline_event(event.event_id, values)
        except (json.JSONDecodeError, TypeError, ValueError, KeyError) as exc:
            set_ui_text(self.state_label, f"EVENT NOT UPDATED · {exc}")
            return
        self.refresh(force=True)
        set_ui_text(self.state_label, f"UPDATED · BAR {self.bar_spin.value():03d}")

    def _remove_event(self) -> None:
        event = self._selected_event()
        if event is None:
            return
        self.application.remove_performance_timeline_event(event.event_id)
        self.refresh(force=True)

    def _event_enabled_changed(self, item: QListWidgetItem) -> None:
        if self._loading:
            return
        event_id = str(item.data(Qt.ItemDataRole.UserRole))
        try:
            self.application.update_performance_timeline_event(
                event_id,
                {"enabled": item.checkState() == Qt.CheckState.Checked},
            )
        except (KeyError, TypeError, ValueError) as exc:
            set_ui_text(self.state_label, f"COULD NOT UPDATE EVENT · {exc}")
        self.refresh()

    def _toggle_arm(self) -> None:
        if self.application.performance_timeline.armed:
            self.application.disarm_performance_timeline()
        else:
            self.application.arm_performance_timeline()
        self.refresh(force=True)

    def _rewind(self) -> None:
        self.application.reset_performance_timeline_playback()
        self.refresh(force=True)

    def _insert_example_structure(self) -> None:
        structure = (
            (1, "scene_marker", "INTRO"),
            (17, "phrase_marker", "TEXT APPEARS"),
            (33, "phrase_marker", "VIDEO CUT"),
            (49, "phrase_marker", "FEEDBACK ACTIVATED"),
            (65, "scene_marker", "FIRST PEAK"),
            (81, "phrase_marker", "BREAKDOWN"),
            (97, "phrase_marker", "PARTICLE TRANSFORMATION"),
            (113, "scene_marker", "FINAL RECAPITULATION"),
        )
        try:
            for bar, event_type, label in structure:
                self.application.add_performance_timeline_event(
                    {
                        "bar": bar,
                        "beat": 1,
                        "event_type": event_type,
                        "label": label,
                        "payload": {},
                        "enabled": True,
                    }
                )
        except (TypeError, ValueError, KeyError) as exc:
            set_ui_text(self.state_label, f"STRUCTURE NOT INSERTED · {exc}")
            return
        self.refresh(force=True)
        set_ui_text(
            self.state_label,
            "Added 8 example markers. They are labels only; "
            "add separate events to trigger actions.",
        )

    def _clear_events(self) -> None:
        if not self.application.performance_timeline.list_events():
            return
        answer = QMessageBox.question(
            self,
            ui_text("Clear performance timeline"),
            ui_text("Remove every event from this timeline?"),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.application.performance_timeline.clear_events()
        self.refresh(force=True)
