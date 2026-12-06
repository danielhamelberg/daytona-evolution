"""Metre-based racing-path authoring, separate from native course compilation."""

import heapq
import math

from plan_city_course import validate_closed_polyline


def finite_number(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def distance_to_segment(point, start, finish):
    direction = [finish[axis] - start[axis] for axis in (0, 1)]
    squared_length = sum(value * value for value in direction)
    if squared_length == 0:
        return math.dist(point, start)
    progress = max(0.0, min(1.0, sum((point[axis] - start[axis]) * direction[axis]
                                   for axis in (0, 1)) / squared_length))
    return math.dist(point, [start[axis] + progress * direction[axis] for axis in (0, 1)])


def simplify_sections(points, protected_indices, tolerance):
    validate_closed_polyline(points)
    count = len(points) - 1
    if not finite_number(tolerance) or tolerance < 0:
        raise ValueError("Simplification tolerance must be finite and nonnegative")
    if (not isinstance(protected_indices, list) or len(protected_indices) < 3
            or any(isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < count
                   for index in protected_indices)
            or protected_indices[0] != 0 or sorted(set(protected_indices)) != protected_indices):
        raise ValueError("Protected anchor indices must be distinct, increasing, include zero and exclude closure")
    retained = set(protected_indices)
    boundaries = protected_indices + [count]
    for start, finish in zip(boundaries, boundaries[1:]):
        pending = [(start, finish)]
        while pending:
            first, last = pending.pop()
            if last - first < 2:
                continue
            furthest = max(range(first + 1, last),
                           key=lambda index: distance_to_segment(points[index], points[first], points[last]))
            if distance_to_segment(points[furthest], points[first], points[last]) > tolerance:
                retained.add(furthest)
                pending.extend(((first, furthest), (furthest, last)))
    indices = sorted(retained)
    simplified = [list(points[index]) for index in indices] + [list(points[0])]
    validate_closed_polyline(simplified)
    return {"points": simplified, "retained_source_indices": indices,
            "removed_source_indices": [index for index in range(count) if index not in retained]}


def fit_fillets(points, minimum_radius):
    validate_closed_polyline(points)
    if not finite_number(minimum_radius) or minimum_radius <= 0:
        raise ValueError("Corner radius must be positive and finite")
    vertices = points[:-1]
    count = len(vertices)
    directions, lengths = [], []
    for start, finish in zip(points, points[1:]):
        length = math.dist(start, finish)
        lengths.append(length)
        directions.append([(finish[axis] - start[axis]) / length for axis in (0, 1)])
    corners = []
    for index, position in enumerate(vertices):
        incoming, outgoing = directions[index - 1], directions[index]
        cross = incoming[0] * outgoing[1] - incoming[1] * outgoing[0]
        product = sum(first * second for first, second in zip(incoming, outgoing))
        angle = math.atan2(cross, product)
        if math.pi - abs(angle) < 1e-8:
            raise ValueError(f"Corner {index} reverses direction")
        trim = minimum_radius * math.tan(abs(angle) / 2) if abs(angle) > 1e-10 else 0.0
        entry = [position[axis] - trim * incoming[axis] for axis in (0, 1)]
        exit_point = [position[axis] + trim * outgoing[axis] for axis in (0, 1)]
        corners.append({"entry": entry, "exit": exit_point, "trim": trim, "angle": angle,
                        "incoming": incoming})
    for index, length in enumerate(lengths):
        following = (index + 1) % count
        required = corners[index]["trim"] + corners[following]["trim"]
        if required >= length - 0.000001:
            raise ValueError(f"Corner trims collide on edge {index}: need {required:.6f} m, have {length:.6f} m")
    primitives = []
    for index, corner in enumerate(corners):
        following = (index + 1) % count
        next_corner = corners[following]
        start, finish = corner["exit"], next_corner["entry"]
        primitives.append({"type": "line", "start": start, "finish": finish,
                           "length_metres": math.dist(start, finish), "source_edge_index": index})
        if next_corner["trim"]:
            sign = 1 if next_corner["angle"] > 0 else -1
            incoming = next_corner["incoming"]
            center = [finish[0] - sign * incoming[1] * minimum_radius,
                      finish[1] + sign * incoming[0] * minimum_radius]
            primitives.append({"type": "arc", "start": finish, "finish": next_corner["exit"],
                               "center": center, "radius_metres": minimum_radius,
                               "start_angle_radians": math.atan2(finish[1] - center[1], finish[0] - center[0]),
                               "sweep_radians": next_corner["angle"],
                               "length_metres": minimum_radius * abs(next_corner["angle"]),
                               "source_corner_index": following})
    return primitives


def evaluate_path(primitives, distance):
    if not primitives or not finite_number(distance):
        raise ValueError("Path evaluation needs primitives and a finite distance")
    lengths = [primitive["length_metres"] for primitive in primitives]
    if any(not finite_number(length) or length <= 0 for length in lengths):
        raise ValueError("Path primitive lengths must be positive and finite")
    total = math.fsum(lengths)
    wrapped = distance % total
    remaining = wrapped
    for index, primitive in enumerate(primitives):
        length = lengths[index]
        if remaining < length or index == len(primitives) - 1:
            progress = max(0.0, min(1.0, remaining / length))
            if primitive["type"] == "line":
                tangent = [(primitive["finish"][axis] - primitive["start"][axis]) / length for axis in (0, 1)]
                position = [primitive["start"][axis] + progress * length * tangent[axis] for axis in (0, 1)]
                curvature = 0.0
            elif primitive["type"] == "arc":
                angle = primitive["start_angle_radians"] + progress * primitive["sweep_radians"]
                radius = primitive["radius_metres"]
                sign = 1 if primitive["sweep_radians"] > 0 else -1
                position = [primitive["center"][0] + radius * math.cos(angle),
                            primitive["center"][1] + radius * math.sin(angle)]
                tangent = [-sign * math.sin(angle), sign * math.cos(angle)]
                curvature = sign / radius
            else:
                raise ValueError("Unsupported path primitive")
            return {"position": position, "tangent": tangent, "curvature_per_metre": curvature,
                    "distance_metres": wrapped, "primitive_index": index}
        remaining -= length
    raise ValueError("Path distance cannot be evaluated")


def primitive_sample(primitive, progress):
    if primitive["type"] == "line":
        length = primitive["length_metres"]
        tangent = [(primitive["finish"][axis] - primitive["start"][axis]) / length for axis in (0, 1)]
        return ([primitive["start"][axis] + progress * length * tangent[axis] for axis in (0, 1)], tangent)
    angle = primitive["start_angle_radians"] + progress * primitive["sweep_radians"]
    radius = primitive["radius_metres"]
    sign = 1 if primitive["sweep_radians"] > 0 else -1
    return ([primitive["center"][0] + radius * math.cos(angle),
             primitive["center"][1] + radius * math.sin(angle)], [-sign * math.sin(angle), sign * math.cos(angle)])


def distance_to_primitive(point, primitive):
    if primitive["type"] == "line":
        return distance_to_segment(point, primitive["start"], primitive["finish"])
    center = primitive["center"]
    angle = math.atan2(point[1] - center[1], point[0] - center[0])
    delta = (angle - primitive["start_angle_radians"]) % math.tau
    if primitive["sweep_radians"] < 0:
        delta = (primitive["start_angle_radians"] - angle) % math.tau
    if delta <= abs(primitive["sweep_radians"]):
        return abs(math.dist(point, center) - primitive["radius_metres"])
    return min(math.dist(point, primitive["start"]), math.dist(point, primitive["finish"]))


def directed_distance_bound(pieces, target_distance, tolerance=0.005):
    queue, lower = [], 0.0
    counter = 0
    for sample, length in pieces:
        first, last = target_distance(sample(0)), target_distance(sample(1))
        lower = max(lower, first, last)
        upper = max(first, last, (first + last + length) / 2) + 1e-9
        heapq.heappush(queue, (-upper, counter, sample, length, 0.0, 1.0, first, last))
        counter += 1
    while queue and -queue[0][0] - lower > tolerance:
        if counter > 200000:
            raise ValueError("Geographic deviation bound did not converge")
        _, _, sample, length, start, finish, first, last = heapq.heappop(queue)
        middle = (start + finish) / 2
        measured = target_distance(sample(middle))
        lower = max(lower, measured)
        for initial, final, initial_distance, final_distance in ((start, middle, first, measured),
                                                                (middle, finish, measured, last)):
            upper = max(initial_distance, final_distance,
                        (initial_distance + final_distance + length * (final - initial)) / 2) + 1e-9
            heapq.heappush(queue, (-upper, counter, sample, length, initial, final,
                                  initial_distance, final_distance))
            counter += 1
    return lower, max(lower, -queue[0][0])


def normalize_widths(primitives, widths):
    total = math.fsum(primitive["length_metres"] for primitive in primitives)
    if not isinstance(widths, list) or not widths:
        raise ValueError("Corridor needs authored widths")
    knots = []
    for width in widths:
        if (not isinstance(width, dict) or set(width) != {"distance_metres", "width_metres"}
                or not finite_number(width["distance_metres"]) or not finite_number(width["width_metres"])
                or width["width_metres"] <= 0 or not 0 <= width["distance_metres"] <= total + 1e-8):
            raise ValueError("Invalid corridor width or station")
        knots.append(dict(width, distance_metres=min(width["distance_metres"], total)))
    if (knots[0]["distance_metres"] != 0
            or any(second["distance_metres"] <= first["distance_metres"] for first, second in zip(knots, knots[1:]))
            or knots[-1]["width_metres"] != knots[0]["width_metres"]):
        raise ValueError("Widths must be ordered from zero and agree at the closure")
    if knots[-1]["distance_metres"] < total:
        knots.append(dict(knots[-1], distance_metres=total))
    for first, second in zip(knots, knots[1:]):
        if first["width_metres"] == second["width_metres"]:
            continue
        if second["distance_metres"] - first["distance_metres"] < 40 - 1e-8:
            raise ValueError("Width transitions require at least 40 metres")
        station = 0.0
        for primitive in primitives:
            finish = station + primitive["length_metres"]
            if (primitive["type"] != "line" and first["distance_metres"] < finish - 1e-8
                    and second["distance_metres"] > station + 1e-8):
                raise ValueError("Width transitions must lie on straight sections")
            station = finish
    return knots


def width_at(knots, distance):
    for first, second in zip(knots, knots[1:]):
        if distance <= second["distance_metres"]:
            span = second["distance_metres"] - first["distance_metres"]
            progress = max(0.0, min(1.0, (distance - first["distance_metres"]) / span))
            blend = progress ** 3 * (10 + progress * (-15 + 6 * progress))
            return first["width_metres"] + blend * (second["width_metres"] - first["width_metres"])
    return knots[-1]["width_metres"]


def corridor_segments(primitives, knots, tolerance=0.0025):
    segments, station = [], 0.0
    for index, primitive in enumerate(primitives):
        length = primitive["length_metres"]
        splits = [0.0] + [knot["distance_metres"] - station for knot in knots
                          if station + 1e-8 < knot["distance_metres"] < station + length - 1e-8] + [length]
        for side in (-1, 1):
            def sample(local):
                position, tangent = primitive_sample(primitive, local / length)
                half = width_at(knots, station + local) / 2
                return [position[0] - side * tangent[1] * half, position[1] + side * tangent[0] * half]
            pending = list(zip(splits, splits[1:]))
            while pending:
                start, finish = pending.pop()
                span = finish - start
                if primitive["type"] == "arc":
                    radius = primitive["radius_metres"] + width_at(knots, station + start) / 2
                    error = radius * (span / primitive["radius_metres"]) ** 2 / 8
                else:
                    second_derivative = 0.0
                    for first, second in zip(knots, knots[1:]):
                        if station + start < second["distance_metres"] and station + finish > first["distance_metres"]:
                            transition_span = second["distance_metres"] - first["distance_metres"]
                            second_derivative = max(second_derivative, 3 * abs(second["width_metres"] - first["width_metres"])
                                                    / transition_span ** 2)
                    error = second_derivative * span ** 2 / 8
                if error > tolerance:
                    middle = (start + finish) / 2
                    pending.extend(((middle, finish), (start, middle)))
                    continue
                segments.append({"start": sample(start), "finish": sample(finish), "side": side,
                                 "primitive_index": index, "error": error + 1e-8})
        station += length
    return segments


def segment_distance(first_start, first_finish, second_start, second_finish):
    def cross(start, finish, point):
        return ((finish[0] - start[0]) * (point[1] - start[1])
                - (finish[1] - start[1]) * (point[0] - start[0]))
    if (cross(first_start, first_finish, second_start) * cross(first_start, first_finish, second_finish) < 0
            and cross(second_start, second_finish, first_start) * cross(second_start, second_finish, first_finish) < 0):
        return 0.0
    return min(distance_to_segment(first_start, second_start, second_finish),
               distance_to_segment(first_finish, second_start, second_finish),
               distance_to_segment(second_start, first_start, first_finish),
               distance_to_segment(second_finish, first_start, first_finish))


def validate_corridor(primitives, widths, source, maximum_deviation):
    validate_closed_polyline(source)
    if not primitives or not finite_number(maximum_deviation) or maximum_deviation < 0:
        raise ValueError("Invalid corridor or maximum deviation")
    knots = normalize_widths(primitives, widths)
    radii = [primitive["radius_metres"] for primitive in primitives if primitive["type"] == "arc"]
    maximum_width = max(knot["width_metres"] for knot in knots)
    if not radii or min(radii) <= maximum_width / 2:
        raise ValueError("Corridor half-width must remain below every corner radius")
    seam_positions, seam_tangents = [], []
    for index, primitive in enumerate(primitives):
        finish, tangent = primitive_sample(primitive, 1)
        next_start, next_tangent = primitive_sample(primitives[(index + 1) % len(primitives)], 0)
        seam_positions.append(math.dist(finish, next_start))
        seam_tangents.append(math.dist(tangent, next_tangent))
    if max(seam_positions) > 1e-6 or max(seam_tangents) > 1e-8:
        raise ValueError("Corridor primitives do not share position and tangent at a seam")
    segments = corridor_segments(primitives, knots)
    clearance, checked = math.inf, 0
    for index, first in enumerate(segments):
        for second in segments[index + 1:]:
            separation = abs(first["primitive_index"] - second["primitive_index"])
            if separation == 0 or (first["side"] == second["side"] and separation in (1, len(primitives) - 1)):
                continue
            gaps = [max(0.0, min(first["start"][axis], first["finish"][axis])
                        - max(second["start"][axis], second["finish"][axis]),
                        min(second["start"][axis], second["finish"][axis])
                        - max(first["start"][axis], first["finish"][axis])) for axis in (0, 1)]
            distance = max(gaps)
            uncertainty = first["error"] + second["error"]
            if distance <= uncertainty:
                distance = segment_distance(first["start"], first["finish"], second["start"], second["finish"])
            lower = distance - uncertainty
            if lower <= 1e-6:
                raise ValueError(f"Corridor boundary clearance unresolved or overlapping at primitives "
                                 f"{first['primitive_index']} and {second['primitive_index']}")
            clearance = min(clearance, lower)
            checked += 1
    source_edges = list(zip(source, source[1:]))
    source_pieces = [(lambda progress, start=start, finish=finish:
                      [start[axis] + progress * (finish[axis] - start[axis]) for axis in (0, 1)],
                      math.dist(start, finish)) for start, finish in source_edges]
    target_pieces = [(lambda progress, primitive=primitive: primitive_sample(primitive, progress)[0],
                      primitive["length_metres"]) for primitive in primitives]
    source_bound = directed_distance_bound(source_pieces, lambda point:
                                           min(distance_to_primitive(point, primitive) for primitive in primitives))
    target_bound = directed_distance_bound(target_pieces, lambda point:
                                           min(distance_to_segment(point, start, finish) for start, finish in source_edges))
    lower, upper = max(source_bound[0], target_bound[0]), max(source_bound[1], target_bound[1])
    if upper > maximum_deviation:
        raise ValueError(f"Geographic deviation exceeds limit: bound [{lower:.6f}, {upper:.6f}] m, "
                         f"limit {maximum_deviation:.6f} m")
    return {"passed": True, "length_metres": math.fsum(primitive["length_metres"] for primitive in primitives),
            "minimum_radius_metres": min(radii), "maximum_width_metres": maximum_width,
            "deviation_lower_metres": lower, "deviation_upper_metres": upper,
            "maximum_seam_position_error_metres": max(seam_positions),
            "maximum_seam_tangent_error": max(seam_tangents),
            "boundary_clearance_lower_metres": clearance, "boundary_pairs_checked": checked,
            "boundary_chord_error_bound_metres": 0.0025,
            "method": "Analytic line/arc geometry, bounded quintic offsets and Lipschitz Hausdorff bounds",
            "scope": "Offline planar corridor only; native physics and real street obstacles are not validated"}


def project_station(primitives, point):
    best, station = None, 0.0
    for primitive in primitives:
        length = primitive["length_metres"]
        if primitive["type"] == "line":
            direction = [primitive["finish"][axis] - primitive["start"][axis] for axis in (0, 1)]
            progress = max(0.0, min(1.0, sum((point[axis] - primitive["start"][axis]) * direction[axis]
                                           for axis in (0, 1)) / length ** 2))
        else:
            center = primitive["center"]
            angle = math.atan2(point[1] - center[1], point[0] - center[0])
            delta = ((angle - primitive["start_angle_radians"]) if primitive["sweep_radians"] > 0
                     else (primitive["start_angle_radians"] - angle)) % math.tau
            if delta <= abs(primitive["sweep_radians"]):
                progress = delta / abs(primitive["sweep_radians"])
            else:
                progress = 0.0 if math.dist(point, primitive["start"]) <= math.dist(point, primitive["finish"]) else 1.0
        position, _ = primitive_sample(primitive, progress)
        candidate = (math.dist(point, position), station + progress * length)
        if best is None or candidate < best:
            best = candidate
        station += length
    return best[1] % math.fsum(primitive["length_metres"] for primitive in primitives), best[0]


def authored_controls(route, design):
    fields = {"format", "route_sha256", "source_paths", "simplification_metres", "minimum_radius_metres",
              "maximum_deviation_metres", "widths", "omit_source_controls"}
    if (not isinstance(design, dict) or not fields <= set(design)
            or set(design) - fields - {"control_adjustments"}
            or design["format"] != "city-centerline-design-v1"):
        raise ValueError("Invalid city centerline design fields or format")
    for key, lower, upper in (("simplification_metres", 0, 30), ("minimum_radius_metres", 18, 1000),
                              ("maximum_deviation_metres", 0, 30)):
        if not finite_number(design[key]) or not lower <= design[key] <= upper:
            raise ValueError(f"Invalid authored centerline setting: {key}")
    projection = route.get("projection", {})
    if projection.get("type") != "local-equirectangular-metres" or projection.get("axes") != ["east", "south"]:
        raise ValueError("Unsupported source projection or coordinate axes")
    points = route["route_xz_metres"]
    nodes = route["route_node_ids"]
    if len(points) != len(nodes) or nodes[0] != nodes[-1] or len(set(nodes[:-1])) != len(nodes) - 1:
        raise ValueError("Source node IDs do not form a simple closed route")
    anchors = [nodes.index(anchor["node"]) for anchor in route["anchors"]]
    simplified = simplify_sections(points, anchors, design["simplification_metres"])
    omissions = design["omit_source_controls"]
    if not isinstance(omissions, list):
        raise ValueError("Control omissions must be an authored list")
    omitted = set()
    for omission in omissions:
        if (not isinstance(omission, dict) or set(omission) != {"source_index", "reason"}
                or isinstance(omission["source_index"], bool) or not isinstance(omission["source_index"], int)
                or omission["source_index"] not in simplified["retained_source_indices"]
                or omission["source_index"] in anchors or omission["source_index"] in omitted
                or not isinstance(omission["reason"], str) or not omission["reason"].strip()):
            raise ValueError("Control omission must identify a retained non-anchor control and its reason")
        omitted.add(omission["source_index"])
    retained = [index for index in simplified["retained_source_indices"] if index not in omitted]
    adjustments = design.get("control_adjustments", [])
    if not isinstance(adjustments, list):
        raise ValueError("Control adjustments must be an authored list")
    offsets = {}
    for adjustment in adjustments:
        if not isinstance(adjustment, dict) or set(adjustment) != {"source_index", "offset_metres", "reason"}:
            raise ValueError("Control adjustment needs a source index, offset and reason")
        index, offset = adjustment["source_index"], adjustment["offset_metres"]
        if (isinstance(index, bool) or not isinstance(index, int) or index not in retained
                or index in anchors or index in offsets or not isinstance(offset, list) or len(offset) != 2
                or not all(finite_number(value) for value in offset) or math.hypot(*offset) > 30
                or not isinstance(adjustment["reason"], str) or not adjustment["reason"].strip()):
            raise ValueError("Control adjustment must identify a distinct non-anchor control with a finite offset <=30 m and reason")
        offsets[index] = offset
    controls = [[points[index][axis] + offsets.get(index, [0, 0])[axis] for axis in (0, 1)] for index in retained]
    controls.append(list(controls[0]))
    return {"points": controls, "retained_source_indices": retained,
            "removed_source_indices": simplified["removed_source_indices"], "anchor_indices": anchors}


def build_centerline(route, design):
    controls = authored_controls(route, design)
    points = route["route_xz_metres"]
    anchors = controls["anchor_indices"]
    projection = route["projection"]
    primitives = fit_fillets(controls["points"], design["minimum_radius_metres"])
    if (not isinstance(design["widths"], list)
            or any(not isinstance(width, dict) or not finite_number(width.get("width_metres"))
                   or not 12 <= width["width_metres"] <= 16 for width in design["widths"])):
        raise ValueError("Authored road widths must be between 12 and 16 metres")
    validation = validate_corridor(primitives, design["widths"], points, design["maximum_deviation_metres"])
    projected = []
    first_station = project_station(primitives, points[anchors[0]])[0]
    total = validation["length_metres"]
    for anchor, index in zip(route["anchors"], anchors):
        station, deviation = project_station(primitives, points[index])
        projected.append({"label": anchor["label"], "source_node": anchor["node"], "source_index": index,
                          "distance_metres": station, "distance_from_first_anchor_metres": (station - first_station) % total,
                          "deviation_metres": deviation})
    relative = [anchor["distance_from_first_anchor_metres"] for anchor in projected]
    if relative != sorted(relative) or len(set(relative)) != len(relative):
        raise ValueError("Landmark anchor order changed during centerline authoring")
    return {"format": "city-racing-centerline-v1", "name": route["name"],
            "status": "Offline authored planar corridor; not compiled into Daytona", "native_binding": None,
            "projection": projection, "attribution": route["attribution"],
            "primitives": primitives, "widths": normalize_widths(primitives, design["widths"]),
            "anchors": projected, "validation": validation,
            "source_binding": {"route_sha256": design["route_sha256"], "osm_sha256": route["source_sha256"],
                               "plan_sha256": route["plan_sha256"]},
            "adaptations": {"simplification_metres": design["simplification_metres"],
                            "simplified_source_indices": controls["removed_source_indices"],
                            "omitted_controls": design["omit_source_controls"],
                            "retained_source_indices": controls["retained_source_indices"],
                            **({"control_adjustments": design["control_adjustments"]} if design.get("control_adjustments") else {}),
                            "corner_radius_metres": design["minimum_radius_metres"],
                            "maximum_geographic_deviation_metres": design["maximum_deviation_metres"]}}
