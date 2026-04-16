import csv
import json
import os
import re

import unreal

MAP_PATH = "/Game/MRX_RACER/MAP/SPEED_LINE"
OUTPUT_DIR = os.path.join(unreal.Paths.project_saved_dir(), "TrajectoryExport")

# These labels appear in the SPEED_LINE map and look like ordered path markers.
MARKER_PREFIXES = ("Cube93_", "Cube2_")


def ensure_output_dir():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    return OUTPUT_DIR


def load_map():
    world = unreal.EditorLevelLibrary.get_editor_world()
    if world is None or world.get_path_name() != MAP_PATH:
        unreal.log(f"Loading map: {MAP_PATH}")
        unreal.EditorLoadingAndSavingUtils.load_map(MAP_PATH)
    return unreal.EditorLevelLibrary.get_editor_world()


def actor_label(actor):
    try:
        return actor.get_actor_label()
    except Exception:
        return actor.get_name()


def numeric_suffix(text):
    match = re.search(r"(\d+)$", text)
    return int(match.group(1)) if match else -1


def collect_spline_points(actors):
    rows = []
    for actor in actors:
        label = actor_label(actor)
        try:
            spline_components = actor.get_components_by_class(unreal.SplineComponent)
        except Exception:
            spline_components = []

        for component in spline_components:
            try:
                point_count = component.get_number_of_spline_points()
            except Exception:
                point_count = 0

            for point_index in range(point_count):
                location = component.get_location_at_spline_point(
                    point_index, unreal.SplineCoordinateSpace.WORLD
                )
                rotation = component.get_rotation_at_spline_point(
                    point_index, unreal.SplineCoordinateSpace.WORLD
                )
                rows.append(
                    {
                        "source": "spline",
                        "actor_label": label,
                        "component_name": component.get_name(),
                        "point_index": point_index,
                        "x": location.x,
                        "y": location.y,
                        "z": location.z,
                        "pitch": rotation.pitch,
                        "yaw": rotation.yaw,
                        "roll": rotation.roll,
                    }
                )
    return rows


def collect_marker_points(actors):
    marker_actors = []
    for actor in actors:
        label = actor_label(actor)
        if label.startswith(MARKER_PREFIXES):
            marker_actors.append((label, actor))

    marker_actors.sort(key=lambda item: (item[0].split("_")[0], numeric_suffix(item[0]), item[0]))

    rows = []
    for point_index, (label, actor) in enumerate(marker_actors):
        transform = actor.get_actor_transform()
        location = transform.translation
        rotation = transform.rotation.rotator()
        rows.append(
            {
                "source": "marker",
                "actor_label": label,
                "component_name": "",
                "point_index": point_index,
                "x": location.x,
                "y": location.y,
                "z": location.z,
                "pitch": rotation.pitch,
                "yaw": rotation.yaw,
                "roll": rotation.roll,
            }
        )
    return rows


def write_csv(rows, output_path):
    with open(output_path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "source",
                "actor_label",
                "component_name",
                "point_index",
                "x",
                "y",
                "z",
                "pitch",
                "yaw",
                "roll",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def write_json(rows, output_path):
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(rows, handle, ensure_ascii=False, indent=2)


def export_speed_line_trajectory():
    ensure_output_dir()
    load_map()
    actors = unreal.EditorLevelLibrary.get_all_level_actors()

    spline_rows = collect_spline_points(actors)
    if spline_rows:
        rows = spline_rows
        mode = "spline"
    else:
        rows = collect_marker_points(actors)
        mode = "marker"

    if not rows:
        unreal.log_error(
            "No spline points or marker actors were found. "
            "Open the level and inspect actor labels/components first."
        )
        return

    csv_path = os.path.join(OUTPUT_DIR, "speed_line_trajectory.csv")
    json_path = os.path.join(OUTPUT_DIR, "speed_line_trajectory.json")
    meta_path = os.path.join(OUTPUT_DIR, "speed_line_trajectory_meta.json")

    write_csv(rows, csv_path)
    write_json(rows, json_path)

    meta = {
        "map_path": MAP_PATH,
        "export_mode": mode,
        "point_count": len(rows),
        "marker_prefixes": list(MARKER_PREFIXES),
        "csv_path": csv_path,
        "json_path": json_path,
    }
    write_json(meta, meta_path)

    unreal.log(f"Trajectory export mode: {mode}")
    unreal.log(f"Point count: {len(rows)}")
    unreal.log(f"CSV written to: {csv_path}")
    unreal.log(f"JSON written to: {json_path}")
    unreal.log(f"Meta written to: {meta_path}")


export_speed_line_trajectory()
