from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.application import Application
from core.offline_music_analysis import FeatureNoveltyHypothesisProvider
from core.wav_feature_extraction import WavFeatureFrameExtractor


class MusicIntelligencePanel(QWidget):
    """Inspect semantic music inputs, mapping outcomes and review offline hypotheses."""

    def __init__(self, application: Application, parent=None) -> None:
        super().__init__(parent)
        self.application = application
        self._selected_hypothesis_id = ""
        self._loading = False
        self._editor_dirty = False
        self.setMinimumWidth(0)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(7)

        self.summary_label = QLabel("MUSIC CONTEXT · READY")
        self.summary_label.setObjectName("sectionHeading")
        self.summary_label.setWordWrap(True)
        root.addWidget(self.summary_label)

        self.clock_label = QLabel("CLOCK · waiting for structured input")
        self.clock_label.setWordWrap(True)
        root.addWidget(self.clock_label)

        self.active_motif_label = QLabel("ACTIVE VISUAL MOTIF · none")
        self.active_motif_label.setWordWrap(True)
        self.active_motif_label.setToolTip(
            "Current authored visual motif and the composition objects bound to it."
        )
        root.addWidget(self.active_motif_label)

        self.offline_analysis_button = QPushButton("ANALYZE FEATURE JSON")
        self.offline_analysis_button.setToolTip(
            "Prepare low-confidence phrase-boundary hypotheses from normalized "
            "offline feature frames; candidates remain unaccepted."
        )
        self.offline_analysis_button.clicked.connect(self._analyze_feature_file)
        root.addWidget(self.offline_analysis_button)

        self.offline_wav_button = QPushButton("ANALYZE PCM WAV")
        self.offline_wav_button.setToolTip(
            "Extract normalized RMS, peak, band-energy and onset features locally "
            "from PCM WAV audio, then review low-confidence phrase candidates."
        )
        self.offline_wav_button.clicked.connect(self._analyze_wav_file)
        root.addWidget(self.offline_wav_button)

        self.rejection_label = QLabel("LAST REJECTION · none")
        self.rejection_label.setWordWrap(True)
        root.addWidget(self.rejection_label)

        split = QSplitter(Qt.Orientation.Vertical, self)
        self.event_list = QListWidget(split)
        self.event_list.setAlternatingRowColors(True)
        self.event_list.setToolTip("Recent authored, imported and performer music events")

        self.hypothesis_list = QListWidget(split)
        self.hypothesis_list.setAlternatingRowColors(True)
        self.hypothesis_list.setToolTip("Offline structural hypotheses awaiting review")
        split.addWidget(self.event_list)
        split.addWidget(self.hypothesis_list)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        root.addWidget(split, 2)

        self.detail_label = QLabel("HYPOTHESIS DETAIL · select an item to inspect or edit")
        self.detail_label.setObjectName("sectionHeading")
        root.addWidget(self.detail_label)

        self.hypothesis_editor = QPlainTextEdit(self)
        self.hypothesis_editor.setPlaceholderText(
            "Select a hypothesis to inspect its evidence, confidence, timing and payload. "
            "Edit the JSON and save before accepting or rejecting it."
        )
        self.hypothesis_editor.setMinimumHeight(120)
        self.hypothesis_editor.setTabChangesFocus(True)
        self.hypothesis_editor.textChanged.connect(self._mark_editor_dirty)
        root.addWidget(self.hypothesis_editor, 2)

        actions = QHBoxLayout()
        self.save_button = QPushButton("SAVE EDIT")
        self.accept_button = QPushButton("ACCEPT")
        self.reject_button = QPushButton("REJECT")
        self.save_button.clicked.connect(self._save_hypothesis)
        self.accept_button.clicked.connect(lambda: self._set_hypothesis_status("accepted"))
        self.reject_button.clicked.connect(lambda: self._set_hypothesis_status("rejected"))
        actions.addWidget(self.save_button)
        actions.addWidget(self.accept_button)
        actions.addWidget(self.reject_button)
        root.addLayout(actions)

        self.mapping_label = QLabel("MAPPING OUTCOMES · none")
        self.mapping_label.setWordWrap(True)
        root.addWidget(self.mapping_label)

        self.override_input = QLineEdit(self)
        self.override_input.setPlaceholderText(
            "Manual override target ID · e.g. motif-alpha or master.brightness"
        )
        self.override_input.setClearButtonEnabled(True)
        root.addWidget(self.override_input)

        override_actions = QHBoxLayout()
        self.override_button = QPushButton("HOLD MANUAL")
        self.release_override_button = QPushButton("RELEASE")
        self.override_button.clicked.connect(
            lambda: self._set_manual_override(True)
        )
        self.release_override_button.clicked.connect(
            lambda: self._set_manual_override(False)
        )
        override_actions.addWidget(self.override_button)
        override_actions.addWidget(self.release_override_button)
        root.addLayout(override_actions)

        self.override_state_label = QLabel("MANUAL OVERRIDES · none")
        self.override_state_label.setWordWrap(True)
        root.addWidget(self.override_state_label)

        self.audio_label = QLabel("LIVE AUDIO · unavailable")
        self.audio_label.setWordWrap(True)
        root.addWidget(self.audio_label)

        self.hypothesis_list.currentItemChanged.connect(self._select_hypothesis)
        self.refresh(force=True)

    def _mark_editor_dirty(self) -> None:
        if not self._loading:
            self._editor_dirty = True

    def _select_hypothesis(
        self,
        current: QListWidgetItem | None,
        previous: QListWidgetItem | None = None,
    ) -> None:
        identity = (
            str(current.data(Qt.ItemDataRole.UserRole) or "")
            if current is not None
            else ""
        )
        if self._editor_dirty and identity != self._selected_hypothesis_id:
            answer = QMessageBox.question(
                self,
                "Discard hypothesis edits?",
                "The selected hypothesis has unsaved edits. Discard them and switch?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.hypothesis_list.blockSignals(True)
                self.hypothesis_list.setCurrentItem(previous)
                self.hypothesis_list.blockSignals(False)
                return
        if current is None:
            self._selected_hypothesis_id = ""
            self._loading = True
            self.hypothesis_editor.clear()
            self._loading = False
            self._editor_dirty = False
            return
        self._selected_hypothesis_id = identity
        snapshot = self.application.music_intelligence_snapshot()
        item = next(
            (
                value
                for value in snapshot.get("hypotheses", [])
                if value.get("hypothesis_id") == identity
            ),
            None,
        )
        if item is None:
            self._loading = True
            self.hypothesis_editor.clear()
            self._loading = False
            self._editor_dirty = False
            return
        self._loading = True
        self.hypothesis_editor.setPlainText(
            json.dumps(item, ensure_ascii=False, indent=2)
        )
        self._loading = False
        self._editor_dirty = False

    def _analyze_feature_file(self) -> None:
        file_name, _ = QFileDialog.getOpenFileName(
            self,
            "Open normalized offline audio feature frames",
            "",
            "Feature frame JSON (*.json);;All files (*.*)",
        )
        if not file_name:
            return

        try:
            path = Path(file_name)
            initial_stat = path.stat()
            maximum_bytes = 8 * 1024 * 1024
            if initial_stat.st_size > maximum_bytes:
                raise ValueError("Offline feature JSON is limited to 8 MiB.")
            with path.open("rb") as stream:
                raw_bytes = stream.read(maximum_bytes + 1)
            if len(raw_bytes) > maximum_bytes:
                raise ValueError("Offline feature JSON is limited to 8 MiB.")
            final_stat = path.stat()
            if (
                final_stat.st_size != initial_stat.st_size
                or final_stat.st_mtime_ns != initial_stat.st_mtime_ns
            ):
                raise ValueError("Offline feature JSON changed while it was being read.")
            raw_text = raw_bytes.decode("utf-8")
            payload = json.loads(raw_text)
            if isinstance(payload, dict):
                frames = payload.get("frames")
                beats_per_bar = payload.get("beats_per_bar", 4)
            else:
                frames = payload
                beats_per_bar = 4
            if not isinstance(frames, list):
                raise ValueError(
                    "Feature JSON must be a frame array or an object with a frames array."
                )
            analysis_id = hashlib.sha256(raw_bytes).hexdigest()[:16]
            identities = self.application.analyze_offline_music(
                FeatureNoveltyHypothesisProvider(beats_per_bar=beats_per_bar),
                frames,
                provenance={
                    "analysis_id": analysis_id,
                    "file_name": path.name,
                    "input_format": "normalized_feature_frames_json",
                },
            )
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            QMessageBox.warning(self, "Offline analysis failed", str(exc))
            return

        self.refresh(force=True)
        if identities:
            QMessageBox.information(
                self,
                "Offline analysis complete",
                f"Added {len(identities)} pending phrase-boundary hypothesis(es). "
                "Inspect the evidence and confidence before accepting any candidate.",
            )
        else:
            QMessageBox.information(
                self,
                "Offline analysis complete",
                "No candidate feature transitions exceeded the configured threshold.",
            )

    def _analyze_wav_file(self) -> None:
        file_name, _ = QFileDialog.getOpenFileName(
            self,
            "Open local PCM WAV audio",
            "",
            "PCM WAV audio (*.wav);;All files (*.*)",
        )
        if not file_name:
            return
        try:
            frames, metadata = WavFeatureFrameExtractor().extract_file(file_name)
            identities = self.application.analyze_offline_music(
                FeatureNoveltyHypothesisProvider(),
                frames,
                provenance=metadata,
            )
        except (OSError, EOFError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, "WAV analysis failed", str(exc))
            return

        self.refresh(force=True)
        duration = float(metadata["duration_seconds"])
        count = len(identities)
        QMessageBox.information(
            self,
            "WAV analysis complete",
            f"Analyzed {duration:.1f}s of local PCM WAV into "
            f"{metadata['feature_frame_count']} normalized feature frames. "
            f"Added {count} pending phrase-boundary candidate(s). "
            "Inspect their evidence and confidence before accepting any candidate.",
        )

    def _set_manual_override(self, active: bool) -> None:
        target_id = self.override_input.text().strip()
        if not target_id:
            QMessageBox.information(
                self,
                "Manual override",
                "Enter a visual target ID first.",
            )
            return
        try:
            self.application.set_music_manual_override(target_id, active)
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, "Manual override failed", str(exc))
            return
        self.refresh(force=True)

    def _save_hypothesis(self) -> None:
        if not self._selected_hypothesis_id:
            return
        try:
            value = json.loads(self.hypothesis_editor.toPlainText())
            if not isinstance(value, dict):
                raise ValueError("Hypothesis editor must contain a JSON object.")
            self.application.edit_music_hypothesis(
                self._selected_hypothesis_id,
                value,
            )
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, "Invalid hypothesis", str(exc))
            return
        self._editor_dirty = False
        self.refresh(force=True)

    def _set_hypothesis_status(self, status: str) -> None:
        if not self._selected_hypothesis_id:
            return
        if self._editor_dirty:
            QMessageBox.information(
                self,
                "Unsaved hypothesis edits",
                "Save or discard the current edits before accepting or rejecting this hypothesis.",
            )
            return
        try:
            self.application.set_music_hypothesis_status(
                self._selected_hypothesis_id,
                status,
            )
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "Hypothesis update failed", str(exc))
            return
        self.refresh(force=True)

    def refresh(self, force: bool = False) -> None:
        del force
        snapshot = self.application.music_intelligence_snapshot()
        self.summary_label.setText(
            "MUSIC CONTEXT · "
            f"{snapshot.get('event_count', 0)} EVENTS · "
            f"{snapshot.get('pending_hypothesis_count', 0)} PENDING · "
            f"{snapshot.get('mapping_rule_count', 0)} RULES"
        )
        last_error = str(snapshot.get("last_error", "") or "")
        self.rejection_label.setText(
            "LAST REJECTION · " + (last_error if last_error else "none")
        )
        event = snapshot.get("latest_event")
        if isinstance(event, dict):
            position = event.get("musical_time") or event.get("performance_time_seconds")
            self.clock_label.setText(
                f"{event.get('source_class', 'unknown').upper()} · "
                f"{event.get('source_id', 'unknown')} · "
                f"{event.get('event_kind', 'event')} · "
                f"{event.get('clock_domain', 'unknown')} · "
                f"T={position} · C={float(event.get('confidence', 0.0)):.2f}"
            )
        else:
            self.clock_label.setText("CLOCK · waiting for structured input")

        active_motif_id = str(snapshot.get("active_motif_id", "") or "")
        if active_motif_id:
            composition = getattr(self.application, "composition", None)
            motif = (
                composition.get_visual_motif(active_motif_id)
                if composition is not None
                else None
            )
            realizations = (
                composition.get_visual_objects_for_motif(active_motif_id)
                if composition is not None
                else []
            )
            motif_name = motif.name if motif is not None else active_motif_id
            realization_text = (
                f"{len(realizations)} OBJECT REALIZATION(S)"
                if realizations
                else "NO BOUND OBJECTS"
            )
            self.active_motif_label.setText(
                f"ACTIVE VISUAL MOTIF · {motif_name} · "
                f"{active_motif_id} · {realization_text}"
            )
        else:
            self.active_motif_label.setText("ACTIVE VISUAL MOTIF · none")

        selected = self._selected_hypothesis_id
        self.event_list.clear()
        for value in reversed(snapshot.get("recent_events", [])):
            position = value.get("musical_time")
            if position is None:
                position = value.get("performance_time_seconds", "immediate")
            receipt = value.get("monotonic_timestamp_seconds")
            receipt_label = (
                f"received {float(receipt):.3f}"
                if isinstance(receipt, (int, float))
                else "receipt time unavailable"
            )
            provenance = value.get("provenance", {})
            provenance_summary = (
                json.dumps(provenance, ensure_ascii=False, sort_keys=True)
                if isinstance(provenance, dict)
                else str(provenance)
            )
            if len(provenance_summary) > 72:
                provenance_summary = provenance_summary[:69] + "..."
            description = (
                f"{value.get('event_kind', 'event')} · "
                f"{value.get('source_class', 'unknown')} · "
                f"{value.get('source_id', 'unknown')} · "
                f"ID {str(value.get('event_id', ''))[:12]} · "
                f"C {float(value.get('confidence', 0.0)):.2f} · "
                f"{value.get('clock_domain', 'unknown')} {position} · "
                f"{receipt_label} · VIA {provenance_summary}"
            )
            item = QListWidgetItem(description)
            item.setToolTip(json.dumps(value, ensure_ascii=False, indent=2))
            self.event_list.addItem(item)

        self.hypothesis_list.blockSignals(True)
        self.hypothesis_list.clear()
        selected_item = None
        for value in snapshot.get("hypotheses", []):
            identity = str(value.get("hypothesis_id", ""))
            item = QListWidgetItem(
                f"{value.get('status', 'pending').upper()} · "
                f"{value.get('event_kind', 'hypothesis')} · "
                f"C {float(value.get('confidence', 0.0)):.2f} · "
                f"{identity[:12]}"
            )
            item.setData(Qt.ItemDataRole.UserRole, identity)
            self.hypothesis_list.addItem(item)
            if identity == selected:
                selected_item = item
        if selected_item is not None:
            self.hypothesis_list.setCurrentItem(selected_item)
        elif self.hypothesis_list.count():
            self.hypothesis_list.setCurrentRow(0)
        else:
            self._selected_hypothesis_id = ""
            self._loading = True
            self.hypothesis_editor.clear()
            self._loading = False
            self._editor_dirty = False
        self.hypothesis_list.blockSignals(False)
        if (
            selected_item is not None
            and not self.hypothesis_editor.hasFocus()
            and not self._editor_dirty
        ):
            self._select_hypothesis(selected_item)

        overrides = snapshot.get("manual_overrides", [])
        self.override_state_label.setText(
            "MANUAL OVERRIDES · "
            + (", ".join(overrides) if overrides else "none")
        )
        mappings = snapshot.get("mapping_results", [])
        if mappings:
            latest = mappings[-1]
            self.mapping_label.setText(
                "MAPPING · "
                f"{latest.get('status', 'unknown').upper()} · "
                f"{latest.get('target_kind', 'target')}:{latest.get('target_id', '')} · "
                f"{latest.get('rule_id', '')} · "
                f"VALUE {latest.get('value', '')} · "
                f"C {float(latest.get('confidence', 0.0)):.2f} · "
                f"EVENT {latest.get('source_event_id', '')[:12]} · "
                f"LATENCY BUDGET {float(latest.get('latency_ms', 0.0)):.0f}ms · "
                f"{latest.get('message', '')}"
            )
        else:
            self.mapping_label.setText("MAPPING OUTCOMES · none")

        audio = snapshot.get("audio_observation")
        if isinstance(audio, dict):
            features = audio.get("features", {})
            self.audio_label.setText(
                "LIVE AUDIO · "
                f"{'FRESH' if audio.get('fresh') else 'STALE'} · "
                f"age {float(audio.get('age_seconds', 0.0)):.2f}s · "
                f"RMS {float(features.get('audio.rms', 0.0)):.2f} · "
                f"ONSET {float(features.get('audio.onset', 0.0)):.2f} · "
                "audio features are observations, not section/motif facts"
            )
        else:
            self.audio_label.setText("LIVE AUDIO · unavailable")
