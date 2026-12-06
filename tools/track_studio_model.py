"""Editable city road documents with quick previews and separately checked exports."""

import copy
import json
import math
import os
from pathlib import Path
import tempfile

from build_city_centerline import ROOT, build, read_bound_inputs, sha256
from city_centerline import authored_controls, evaluate_path, finite_number, fit_fillets, normalize_widths, width_at


DEFAULT_ROUTE = ROOT / "examples/synthetic/route.json"
DEFAULT_DESIGN = ROOT / "examples/synthetic/design.json"


def resolve_path(value):
    path = Path(value).expanduser()
    return (path if path.is_absolute() else ROOT / path).resolve()


def source_name(path):
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


class TrackDocument:
    def __init__(self, route_path=DEFAULT_ROUTE, design_path=DEFAULT_DESIGN):
        self.route_path = resolve_path(route_path)
        self.design_path = resolve_path(design_path)
        self.route, self.base_design, _ = read_bound_inputs(self.route_path, self.design_path)
        self.source_hashes = {"route": sha256(self.route_path), "design": sha256(self.design_path)}
        widths = self.base_design["widths"]
        if not widths:
            raise ValueError("Track Studio needs a road width profile")
        self.state = {"minimum_radius_metres": self.base_design["minimum_radius_metres"],
                      "road_width_metres": widths[0]["width_metres"],
                      "waterfront_width_metres": widths[1]["width_metres"] if len(widths) > 1 else widths[0]["width_metres"],
                      "control_adjustments": copy.deepcopy(self.base_design.get("control_adjustments", []))}
        self._validate_state(self.state)
        derived_widths = self.design()["widths"]
        if (len(widths) != len(derived_widths)
                or any(set(original) != set(derived)
                       or any(not finite_number(original[key]) or abs(original[key] - derived[key]) > 1e-6
                              for key in derived) for original, derived in zip(widths, derived_widths))):
            raise ValueError("Track Studio supports a uniform road or 40 m width ramps on the first straight")
        self._initial_state = copy.deepcopy(self.state)
        self._undo = []
        self._redo = []
        self.revision = 0
        self.preview = None
        self.error = ""
        self._refresh()

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    def _draft(self, state=None):
        state = self.state if state is None else state
        design = copy.deepcopy(self.base_design)
        design["minimum_radius_metres"] = state["minimum_radius_metres"]
        if state["control_adjustments"]:
            design["control_adjustments"] = copy.deepcopy(state["control_adjustments"])
        else:
            design.pop("control_adjustments", None)
        return design

    def _validate_state(self, state):
        if not isinstance(state, dict) or set(state) != {"minimum_radius_metres", "road_width_metres",
                                                        "waterfront_width_metres", "control_adjustments"}:
            raise ValueError("Invalid Track Studio settings")
        for key, lower, upper in (("minimum_radius_metres", 18, 1000), ("road_width_metres", 12, 16),
                                  ("waterfront_width_metres", 12, 16)):
            if not finite_number(state[key]) or not lower <= state[key] <= upper:
                raise ValueError(f"Invalid Track Studio setting: {key}")
        authored_controls(self.route, self._draft(state))

    def controls(self):
        controls = authored_controls(self.route, self._draft())
        labels = {anchor["node"]: anchor["label"] for anchor in self.route["anchors"]}
        return [{"source_index": index, "position": position,
                 "original": list(self.route["route_xz_metres"][index]),
                 "protected": index in controls["anchor_indices"],
                 "label": labels.get(self.route["route_node_ids"][index], f"Corner {index}")}
                for index, position in zip(controls["retained_source_indices"], controls["points"][:-1])]

    def _geometry(self):
        design = self._draft()
        controls = authored_controls(self.route, design)
        primitives = fit_fillets(controls["points"], design["minimum_radius_metres"])
        total = math.fsum(primitive["length_metres"] for primitive in primitives)
        base, waterfront = self.state["road_width_metres"], self.state["waterfront_width_metres"]
        if base == waterfront:
            widths = [{"distance_metres": 0, "width_metres": base}]
        else:
            straight_length = primitives[0]["length_metres"]
            if primitives[0]["type"] != "line" or straight_length <= 80:
                raise ValueError("Waterfront widening needs a first straight longer than 80 m for two 40 m transitions")
            widths = [{"distance_metres": 0, "width_metres": base},
                      {"distance_metres": 40, "width_metres": waterfront},
                      {"distance_metres": straight_length - 40, "width_metres": waterfront},
                      {"distance_metres": straight_length, "width_metres": base},
                      {"distance_metres": total, "width_metres": base}]
        normalize_widths(primitives, widths)
        design["widths"] = widths
        return design, primitives, total

    def design(self):
        return self._geometry()[0]

    def _refresh(self):
        self.preview, self.error = None, ""
        try:
            design, primitives, total = self._geometry()
            sample_count = math.ceil(total / 3)
            samples = []
            for index in range(sample_count + 1):
                sample = evaluate_path(primitives, total * index / sample_count)
                sample["width_metres"] = width_at(design["widths"], sample["distance_metres"])
                samples.append(sample)
            self.preview = {"primitives": primitives, "widths": normalize_widths(primitives, design["widths"]),
                            "length_metres": total, "samples": samples}
        except ValueError as error:
            self.error = str(error)

    def update(self, **settings):
        state = copy.deepcopy(self.state)
        state.update(copy.deepcopy(settings))
        self._validate_state(state)
        if state == self.state:
            return False
        self._undo.append(copy.deepcopy(self.state))
        self._undo = self._undo[-100:]
        self._redo.clear()
        self.state = state
        self.revision += 1
        self._refresh()
        return True

    def move_control(self, source_index, position):
        if isinstance(source_index, bool) or not isinstance(source_index, int):
            raise ValueError("Unknown control")
        control = next((control for control in self.controls() if control["source_index"] == source_index), None)
        if control is None:
            raise ValueError("Unknown control")
        if control["protected"]:
            raise ValueError("This landmark anchor is protected")
        if (not isinstance(position, (list, tuple)) or len(position) != 2
                or not all(finite_number(value) for value in position)):
            raise ValueError("Control position must have two finite coordinates")
        offset = [position[axis] - control["original"][axis] for axis in (0, 1)]
        adjustments = [copy.deepcopy(item) for item in self.state["control_adjustments"]
                       if item["source_index"] != source_index]
        if math.hypot(*offset) > 1e-9:
            adjustments.append({"source_index": source_index, "offset_metres": offset,
                                "reason": "Track Studio authored corner adjustment"})
        return self.update(control_adjustments=sorted(adjustments, key=lambda item: item["source_index"]))

    def undo(self):
        if not self._undo:
            return False
        self._redo.append(copy.deepcopy(self.state))
        self.state = self._undo.pop()
        self.revision += 1
        self._refresh()
        return True

    def redo(self):
        if not self._redo:
            return False
        self._undo.append(copy.deepcopy(self.state))
        self.state = self._redo.pop()
        self.revision += 1
        self._refresh()
        return True

    def reset(self):
        return self.update(**self._initial_state)

    def project(self):
        return {"format": "daytona-track-studio-v1", "route_path": source_name(self.route_path),
                "design_path": source_name(self.design_path), "source_sha256": dict(self.source_hashes),
                "state": copy.deepcopy(self.state)}

    @classmethod
    def from_project(cls, project):
        if (not isinstance(project, dict) or set(project) != {"format", "route_path", "design_path", "source_sha256", "state"}
                or project["format"] != "daytona-track-studio-v1"
                or not all(isinstance(project[key], str) and project[key] for key in ("route_path", "design_path"))):
            raise ValueError("Invalid Track Studio project")
        document = cls(project["route_path"], project["design_path"])
        if document.source_hashes != project["source_sha256"]:
            raise ValueError("Project source binding changed or is stale")
        document._validate_state(project["state"])
        document.state = copy.deepcopy(project["state"])
        document._refresh()
        return document

    def save_project(self, path):
        path = Path(path)
        snapshot = self.project()
        self.from_project(snapshot)
        content = json_text(snapshot)
        if path.exists() or path.is_symlink():
            raise ValueError("Project path already exists; choose a new version")
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".track-project-", dir=path.parent) as temporary:
            staging = Path(temporary) / "project.json"
            staging.write_text(content)
            try:
                os.link(staging, path)
            except FileExistsError as error:
                raise ValueError("Project path already exists; choose a new version") from error

    def export(self, output):
        output = Path(output)
        if output.exists() or output.is_symlink():
            raise ValueError("Output already exists; choose a new version")
        snapshot = self.project()
        frozen = self.from_project(snapshot)
        design = frozen.design()
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".track-export-", dir=output.parent) as temporary:
            staging = Path(temporary)
            design_path = staging / "design.json"
            design_path.write_text(json_text(design))
            result_path = staging / "checked"
            artifact = build(frozen.route_path, design_path, result_path)
            (result_path / "design.json").write_text(json_text(design))
            (result_path / "project.json").write_text(json_text(snapshot))
            if output.exists() or output.is_symlink():
                raise ValueError("Output already exists; choose a new version")
            result_path.rename(output)
        return artifact


def load_project(path):
    return TrackDocument.from_project(json.loads(Path(path).read_text()))
