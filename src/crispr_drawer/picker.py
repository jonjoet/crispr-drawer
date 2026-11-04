"""Picker state and presentation projections; domain contracts remain in the library."""

from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable, Iterable, MutableMapping
from dataclasses import replace
from typing import Any

from crispr_drawer.errors import InputValidationError
from crispr_drawer.gff import Annotation
from crispr_drawer.guide_results import CompletedGuide, CompletedGuideResult, CompletedTarget
from crispr_drawer.restriction import restriction_hits, validate_enzymes
from crispr_drawer.selections import GuideSelection, SelectionStore


class PickerController:
    """One tab owner; stale workers may finish disk I/O but cannot change its successor."""

    def __init__(
        self,
        tab: MutableMapping[str, Any],
        store: SelectionStore,
        io_bound: Callable[..., Awaitable[Any]],
    ) -> None:
        self.tab, self.store, self.io_bound = tab, store, io_bound
        self.token = uuid.uuid4().hex
        tab["picker_owner"] = self.token  # Renew before the first restoration await.
        self.result: CompletedGuideResult | None = None
        self.selection: GuideSelection | None = None
        self.active_target = ""
        self.checksum: str | None = None
        self.dirty = False
        self.busy = False
        self.generation = 0
        self.restriction_enzymes = validate_enzymes(tab.get("picker_restriction_enzymes", ()))

    def owns_tab(self) -> bool:
        return self.tab.get("picker_owner") == self.token

    def _persist(self) -> None:
        if self.owns_tab() and self.selection is not None:
            self.tab["picker_draft"] = {
                "version": 1,
                "selection": self.selection.to_json(),
                "active_target": self.active_target,
                "saved_checksum": self.checksum,
                "dirty": self.dirty,
            }

    def _accepts(self, generation: int) -> bool:
        return self.owns_tab() and self.generation == generation

    def context(self) -> dict[str, Any]:
        return {
            "result_id": self.result.result_id if self.result else "",
            "metadata_sha256": self.result.run_metadata_sha256 if self.result else "",
            "target_id": self.active_target,
            "generation": self.generation,
            "owner": self.token,
        }

    async def restore(self) -> bool:
        raw = self.tab.get("picker_draft")
        if raw is None:
            return False
        if not isinstance(raw, dict) or raw.get("version") != 1:
            raise InputValidationError("unsupported picker draft; discard it to start again")
        selection = GuideSelection.from_json(raw.get("selection"))
        generation = self.generation
        result = await self.io_bound(self.store.result, selection.result_id)
        if not self._accepts(generation):
            return False
        selection.validate(result)
        if not isinstance(raw.get("dirty"), bool) or (
            raw.get("saved_checksum") is not None and not isinstance(raw.get("saved_checksum"), str)
        ):
            raise InputValidationError("invalid picker draft state")
        self.result, self.selection = result, selection
        self.active_target = raw.get("active_target", "")
        if self.active_target not in {t.target_id for t in result.targets}:
            self.active_target = result.targets[0].target_id
        self.checksum, self.dirty = raw.get("saved_checksum"), raw["dirty"]
        self._persist()
        return True

    async def open_result(self, result_id: str, name: str, cap: int) -> bool:
        if not self.owns_tab():
            return False
        self.generation += 1
        generation = self.generation
        result = await self.io_bound(self.store.result, result_id)
        if not self._accepts(generation):
            return False
        selection = GuideSelection.create(result, name, cap)
        self.result, self.selection = result, selection
        self.active_target = result.targets[0].target_id
        self.checksum, self.dirty = None, True
        self._persist()
        return True

    async def reopen(self, selection_id: str) -> bool:
        if not self.owns_tab():
            return False
        self.generation += 1
        generation = self.generation
        loaded = await self.io_bound(self.store.load, selection_id)
        if not self._accepts(generation):
            return False
        self.selection, self.result = loaded.selection, loaded.result
        self.active_target = loaded.result.targets[0].target_id
        self.checksum, self.dirty = loaded.record_sha256, False
        self._persist()
        return True

    def choose_target(self, target_id: str) -> bool:
        if not self.owns_tab() or self.busy or self.result is None:
            return False
        if target_id not in {t.target_id for t in self.result.targets}:
            raise InputValidationError("unknown target")
        self.active_target = target_id
        self.generation += 1
        self._persist()
        return True

    def set_selected(self, context: dict[str, Any], guide_id: str, selected: bool) -> bool:
        if not self.owns_tab() or context != self.context() or self.busy:
            return False
        if self.result is None or self.selection is None:
            raise InputValidationError("open a valid result first")
        if type(selected) is not bool or (
            selected and not guide_id.startswith(self.active_target + "/")
        ):
            raise InputValidationError("invalid individual guide event")
        operation = self.selection.add if selected else self.selection.remove
        candidate = operation(self.result, guide_id)
        if candidate != self.selection:
            self.selection, self.dirty = candidate, True
            self._persist()
        return True

    def setup(self, name: str, cap: int) -> None:
        if not self.owns_tab() or self.busy or self.result is None or self.selection is None:
            return
        candidate = replace(self.selection.with_cap(self.result, cap), name=name)
        candidate.validate(self.result)
        if candidate != self.selection:
            self.selection, self.dirty = candidate, True
            self._persist()

    def remove_target(self, target_id: str) -> None:
        if not self.owns_tab() or self.busy or self.result is None or self.selection is None:
            return
        candidate = self.selection
        for guide_id in candidate.guide_ids:
            if guide_id.startswith(target_id + "/"):
                candidate = candidate.remove(self.result, guide_id)
        self.selection, self.dirty = candidate, True
        self._persist()

    def screen_with(self, context: dict[str, Any], enzymes: Iterable[str]) -> bool:
        if not self.owns_tab() or self.busy or context != self.context():
            return False
        chosen = validate_enzymes(enzymes)
        if chosen == self.restriction_enzymes:
            return False
        self.restriction_enzymes = chosen
        self.tab["picker_restriction_enzymes"] = list(self.restriction_enzymes)
        self.generation += 1
        return True

    def remove_matching(self, context: dict[str, Any], guide_ids: tuple[str, ...]) -> bool:
        if not self.owns_tab() or self.busy or context != self.context():
            return False
        if self.result is None or self.selection is None:
            raise InputValidationError("open a valid result first")
        matches = set(guide_ids)
        candidate = replace(self.selection, guide_ids=tuple(
            g for g in self.selection.guide_ids if g not in matches
        ))
        candidate.validate(self.result)
        if candidate != self.selection:
            self.selection, self.dirty = candidate, True
            self._persist()
        return True

    async def save(self, *, as_new: bool = False) -> bool:
        if not self.owns_tab() or self.busy or self.result is None or self.selection is None:
            return False
        snapshot = self.selection
        if as_new:
            snapshot = GuideSelection.create(
                self.result, snapshot.name, snapshot.max_guides_per_target, snapshot.guide_ids
            )
        generation = self.generation
        self.busy = True
        try:
            loaded = await self.io_bound(
                self.store.save, snapshot, expected_sha256=None if as_new else self.checksum
            )
            if not self._accepts(generation):
                return False
            self.selection, self.result = loaded.selection, loaded.result
            self.checksum, self.dirty = loaded.record_sha256, False
            self._persist()
            return True
        finally:
            self.busy = False

    def discard(self) -> None:
        if self.owns_tab() and not self.busy:
            self.generation += 1
            self.tab.pop("picker_draft", None)
            self.result, self.selection, self.checksum = None, None, None
            self.active_target, self.dirty = "", False


def pack_lanes(intervals: Iterable[tuple[str, int, int]]) -> dict[str, int]:
    """Stable first-fit packing; touching half-open intervals share a lane."""
    ends: list[int] = []
    lanes = {}
    for key, start, end in sorted(intervals, key=lambda x: (x[1], x[2], x[0])):
        lane = next((i for i, previous in enumerate(ends) if previous <= start), len(ends))
        if lane == len(ends):
            ends.append(end)
        else:
            ends[lane] = end
        lanes[key] = lane
    return lanes


def guide_tracks(guides: tuple[CompletedGuide, ...]) -> tuple[list[dict[str, Any]], list[str]]:
    data = []
    labels = ["Reference"]
    for strand in ("+", "-"):
        group = tuple(g for g in guides if g.row.strand == strand)
        lanes = pack_lanes((g.guide_id, g.row.start, g.row.end) for g in group)
        offset = len(labels)
        labels.extend(f"{strand} {i + 1}" for i in range(max(lanes.values(), default=-1) + 1))
        for guide in group:
            r, geometry = guide.row, guide.geometry
            data.append(
                {
                    "id": guide.guide_id,
                    "guide_id": guide.guide_id,
                    "value": [
                        r.start,
                        r.end,
                        lanes[guide.guide_id] + offset,
                        *geometry.pam_interval,
                        strand,
                        r.rank,
                    ],
                    "label": f"Rank {r.rank} · {guide.guide_id} [{r.start}, {r.end}) {strand}",
                }
            )
    return data, labels


def track_options(
    result: CompletedGuideResult, target: CompletedTarget, annotations: tuple[Annotation, ...] = ()
) -> dict[str, Any]:
    guides = tuple(g for g in result.guides if g.row.target_id == target.target_id)
    data, labels = guide_tracks(guides)
    annotation_data = []
    features = tuple(a for a in annotations if a.target_id == target.target_id)
    length = len(target.sequence)
    # Reserve a full lane for a wrapped feature so neither fragment overlaps a neighbour.
    lanes = pack_lanes(
        (str(i), 0 if a.end > length else a.start, min(a.end, length))
        for i, a in enumerate(features)
    )
    offset = len(labels)
    labels.extend(f"Annotation {i + 1}" for i in range(max(lanes.values(), default=-1) + 1))
    for i, feature in enumerate(features):
        intervals = [(feature.start, min(feature.end, length))]
        if feature.end > length:
            intervals.append((0, feature.end - length))
        for start, end in intervals:
            annotation_data.append(
                {
                    "value": [start, end, lanes[str(i)] + offset],
                    "label": f"{feature.label} ({feature.feature_type}, "
                    f"{feature.strand}) [{feature.start}, {feature.end})"
                    + (" (crosses origin)" if feature.end > length else ""),
                }
            )
    return {
        "animation": False,
        "grid": {"left": 90, "right": 30, "top": 25, "bottom": 85},
        "xAxis": {
            "type": "value",
            "min": 0,
            "max": len(target.sequence),
            "name": "Target position (0-based)",
            "nameLocation": "middle",
            "nameGap": 32,
        },
        "yAxis": {"type": "category", "data": labels, "inverse": True},
        "tooltip": {"renderMode": "richText", ":formatter": "p => p.data.label || ''"},
        "dataZoom": [
            {"type": "slider", "xAxisIndex": 0, "filterMode": "none", "bottom": 8},
            {"type": "inside", "xAxisIndex": 0, "filterMode": "none"},
        ],
        "series": [
            {
                "id": "guides",
                "type": "custom",
                ":renderItem": "window.crisprTrack.guide",
                "encode": {"x": [0, 1], "y": 2},
                "data": data,
            },
            {
                "id": "letters",
                "type": "custom",
                "silent": True,
                "data": [[0, 0]],
                ":renderItem": "(p,a) => window.crisprTrack.letters(p,a,"
                + json.dumps(target.sequence)
                + ")",
            },
            {
                "id": "selection",
                "type": "custom",
                "silent": True,
                ":renderItem": "window.crisprTrack.outline",
                "data": [],
            },
            {
                "id": "annotations",
                "type": "custom",
                ":renderItem": "window.crisprTrack.annotation",
                "data": annotation_data,
            },
        ],
    }


def selection_overlay(options: dict[str, Any], selected: tuple[str, ...]) -> dict[str, Any]:
    ids = set(selected)
    return {
        "series": [
            {
                "id": "selection",
                "data": [item for item in options["series"][0]["data"] if item["guide_id"] in ids],
            }
        ]
    }


def guide_rows(
    result: CompletedGuideResult, target_id: str, selected: tuple[str, ...],
    restriction_enzymes: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    ids = set(selected)
    return [
        {
            "guide_id": g.guide_id,
            "selected": g.guide_id in ids,
            "rank": g.row.rank,
            "start": g.row.start,
            "end": g.row.end,
            "strand": g.row.strand,
            "spacer_sequence": g.geometry.spacer_sequence,
            "pam_sequence": g.geometry.pam_sequence,
            "restriction_sites": "; ".join(
                f"{h.enzyme} [{h.start},{h.end}) {h.strand} {h.certainty}"
                for h in restriction_hits(g.geometry.spacer_sequence, restriction_enzymes)
            ),
            "score_label": result.parameters.score_label,
            "score_value": g.row.score,
            "score_text": g.fields[result.parameters.score_label],
            "gc": g.row.gc_percent,
            **{f"off_targets_mm{i}": g.fields[f"off_targets_mm{i}"] for i in range(4)},
        }
        for g in result.guides
        if g.row.target_id == target_id
    ]


def matching_guide_ids(
    result: CompletedGuideResult, enzymes: tuple[str, ...], selected: tuple[str, ...]
) -> tuple[str, ...]:
    ids = set(selected)
    return tuple(g.guide_id for g in result.guides if g.guide_id in ids
                 and restriction_hits(g.geometry.spacer_sequence, enzymes))
