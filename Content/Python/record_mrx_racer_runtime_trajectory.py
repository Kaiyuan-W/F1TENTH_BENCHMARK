import csv
import json
import math
import os
import shutil
import subprocess
import sys
import time

import unreal

DISPLAY_NAME = "F1TENTH Racer"
OUTPUT_PREFIX = "f1tenth_racer_runtime_trajectory"
MAP_PATH = "/Game/MRX_RACER/MAP/SPEED_LINE"
RACER_BP_ASSET_PATH = "/Game/MRX_RACER/BLUEPRINTS/BP_MRX_RACER"
OUTPUT_DIR = os.path.join(unreal.Paths.project_saved_dir(), "TrajectoryExport")

# Recording settings.
SAMPLE_INTERVAL_SECONDS = 1.0 / 30.0
AUTO_LOAD_MAP = True
AUTO_START_PIE = False
AUTO_STOP_AFTER_SECONDS = None
AUTO_PLOT_AFTER_RECORDING = True

# Auto-stop when the racer has moved and then stayed nearly still.
START_MOTION_SPEED_THRESHOLD_CM_S = 30.0
STOP_SPEED_THRESHOLD_CM_S = 8.0
STOP_HOLD_SECONDS = 1.5


def ensure_output_dir():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    return OUTPUT_DIR


def get_editor_subsystem():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)


def get_current_editor_world():
    return get_editor_subsystem().get_editor_world()


def get_game_world():
    try:
        world = get_editor_subsystem().get_game_world()
        if world:
            return world
    except Exception:
        pass

    try:
        worlds = unreal.EditorLevelLibrary.get_pie_worlds(False)
        if worlds:
            return worlds[0]
    except Exception:
        pass

    try:
        return unreal.EditorLevelLibrary.get_game_world()
    except Exception:
        return None


def get_pie_worlds():
    try:
        worlds = unreal.EditorLevelLibrary.get_pie_worlds(False)
        if worlds:
            return list(worlds)
    except Exception:
        pass
    return []


def is_pie_active():
    if get_pie_worlds():
        return True
    return get_game_world() is not None


def get_actor_label(actor):
    try:
        return actor.get_actor_label()
    except Exception:
        return actor.get_name()


def distance(a, b):
    dx = a.x - b.x
    dy = a.y - b.y
    dz = a.z - b.z
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def load_map_if_needed():
    world = get_current_editor_world()
    if world and world.get_path_name() == MAP_PATH:
        return

    if not AUTO_LOAD_MAP:
        unreal.log_warning(f"Current map is not {MAP_PATH}.")
        return

    unreal.log(f"Loading map: {MAP_PATH}")
    unreal.EditorLoadingAndSavingUtils.load_map(MAP_PATH)


def load_racer_blueprint_class():
    candidate_paths = [
        RACER_BP_ASSET_PATH,
        f"{RACER_BP_ASSET_PATH}_C",
        f"{RACER_BP_ASSET_PATH}.BP_MRX_RACER_C",
    ]

    for candidate in candidate_paths:
        try:
            loaded_class = unreal.EditorAssetLibrary.load_blueprint_class(candidate)
            if loaded_class:
                unreal.log(f"Loaded racer blueprint class from: {candidate}")
                return loaded_class
        except Exception:
            pass

    try:
        blueprint_asset = unreal.EditorAssetLibrary.load_asset(RACER_BP_ASSET_PATH)
    except Exception:
        blueprint_asset = None

    if blueprint_asset:
        try:
            generated_class = blueprint_asset.generated_class()
            if generated_class:
                unreal.log("Loaded racer generated class from blueprint asset.")
                return generated_class
        except Exception:
            pass

        try:
            generated_class = blueprint_asset.get_editor_property("generated_class")
            if generated_class:
                unreal.log("Loaded racer generated_class property from blueprint asset.")
                return generated_class
        except Exception:
            pass

    unreal.log_warning(
        "Failed to load BP_MRX_RACER class from asset registry. "
        "Recorder will fall back to runtime actor name matching."
    )
    return None


def get_plot_script_path():
    return os.path.join(os.path.dirname(__file__), "plot_mrx_racer_runtime_trajectory.py")


def try_generate_plot():
    if not AUTO_PLOT_AFTER_RECORDING:
        return

    plot_script = get_plot_script_path()
    if not os.path.exists(plot_script):
        unreal.log_warning(f"Plot script not found: {plot_script}")
        return

    commands = []

    if sys.executable:
        commands.append([sys.executable, plot_script])

    python_cmd = shutil.which("python")
    if python_cmd:
        commands.append([python_cmd, plot_script])

    py_cmd = shutil.which("py")
    if py_cmd:
        commands.append([py_cmd, plot_script])
    last_error = None
    for command in commands:
        try:
            completed = subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                timeout=120,
            )
            output = (completed.stdout or "").strip()
            if output:
                unreal.log(f"Trajectory plot written to: {output}")
            else:
                unreal.log("Trajectory plot generated.")
            return
        except Exception as exc:
            last_error = exc

    unreal.log_warning(f"Failed to generate trajectory plot automatically: {last_error}")


class RuntimeTrajectoryRecorder:
    def __init__(self):
        self.output_dir = ensure_output_dir()
        self.bp_class = load_racer_blueprint_class()

        self.tick_handle = None
        self.started_at_wall_time = time.time()
        self.recording_started_at = None
        self.last_sample_at = None
        self.last_location = None
        self.last_elapsed = None
        self.last_actor_path = None
        self.ever_entered_pie = False
        self.has_seen_motion = False
        self.still_since = None
        self.rows = []
        self.stop_reason = None

    def start(self):
        load_map_if_needed()
        self.tick_handle = unreal.register_slate_post_tick_callback(self.on_tick)
        unreal.log(f"{DISPLAY_NAME} runtime trajectory recorder is armed.")
        unreal.log(f"Target map: {MAP_PATH}")
        unreal.log(f"Target blueprint asset: {RACER_BP_ASSET_PATH}")
        unreal.log(f"Blueprint class loaded: {bool(self.bp_class)}")
        unreal.log(f"Sample interval: {SAMPLE_INTERVAL_SECONDS:.4f}s")

        if AUTO_START_PIE and not is_pie_active():
            unreal.log("Starting PIE automatically.")
            world = get_current_editor_world()
            unreal.EditorLevelLibrary.play_in_editor(world)
        else:
            unreal.log("Start PIE manually, then drive or let the racer move.")

    def shutdown(self, reason):
        if self.tick_handle is not None:
            unreal.unregister_slate_post_tick_callback(self.tick_handle)
            self.tick_handle = None

        self.stop_reason = reason
        self.write_outputs()
        try_generate_plot()
        unreal.log(f"{DISPLAY_NAME} runtime trajectory recorder stopped: {reason}")

    def find_racer_actor(self, world):
        if self.bp_class:
            try:
                actors = unreal.GameplayStatics.get_all_actors_of_class(world, self.bp_class)
            except Exception:
                actors = []

            if actors:
                return actors[0]

        # Fallback: scan all actors and match by generated class name.
        try:
            actors = unreal.GameplayStatics.get_all_actors_of_class(world, unreal.Actor)
        except Exception:
            actors = []

        for actor in actors:
            class_name = actor.get_class().get_name()
            label = get_actor_label(actor)
            if "BP_MRX_RACER" in class_name or "BP_MRX_RACER" in label:
                return actor
        return None

    def sample_actor(self, actor, now_seconds):
        transform = actor.get_actor_transform()
        location = transform.translation
        rotation = transform.rotation.rotator()
        elapsed = now_seconds - self.recording_started_at

        speed_cm_s = 0.0
        if self.last_location is not None and self.last_elapsed is not None:
            delta_time = max(elapsed - self.last_elapsed, 1e-6)
            speed_cm_s = distance(location, self.last_location) / delta_time

        row = {
            "sample_index": len(self.rows),
            "elapsed_seconds": round(elapsed, 6),
            "world_seconds": round(now_seconds, 6),
            "actor_name": actor.get_name(),
            "actor_label": get_actor_label(actor),
            "actor_path": actor.get_path_name(),
            "x": location.x,
            "y": location.y,
            "z": location.z,
            "pitch": rotation.pitch,
            "yaw": rotation.yaw,
            "roll": rotation.roll,
            "speed_cm_s": speed_cm_s,
        }
        self.rows.append(row)
        self.last_location = unreal.Vector(location.x, location.y, location.z)
        self.last_elapsed = elapsed
        self.last_actor_path = actor.get_path_name()
        return row

    def on_tick(self, delta_seconds):
        try:
            is_in_pie = is_pie_active()
            if is_in_pie:
                self.ever_entered_pie = True
            elif self.ever_entered_pie:
                self.shutdown("pie_ended")
                return

            if not is_in_pie:
                return

            world = get_game_world()
            if not world:
                pie_worlds = get_pie_worlds()
                world = pie_worlds[0] if pie_worlds else None
            if not world:
                return

            racer = self.find_racer_actor(world)
            if not racer:
                return

            now_seconds = time.time()
            if self.recording_started_at is None:
                self.recording_started_at = now_seconds
                self.last_sample_at = now_seconds - SAMPLE_INTERVAL_SECONDS
                unreal.log(
                    f"Found racer actor: {racer.get_name()} | label={get_actor_label(racer)}"
                )

            if now_seconds - self.last_sample_at < SAMPLE_INTERVAL_SECONDS:
                return

            row = self.sample_actor(racer, now_seconds)
            self.last_sample_at = now_seconds

            speed_cm_s = row["speed_cm_s"]
            if speed_cm_s >= START_MOTION_SPEED_THRESHOLD_CM_S:
                self.has_seen_motion = True

            if self.has_seen_motion:
                if speed_cm_s <= STOP_SPEED_THRESHOLD_CM_S:
                    if self.still_since is None:
                        self.still_since = now_seconds
                    elif now_seconds - self.still_since >= STOP_HOLD_SECONDS:
                        try:
                            unreal.EditorLevelLibrary.editor_end_play()
                        except Exception:
                            self.shutdown("vehicle_stopped")
                        return
                else:
                    self.still_since = None

            if AUTO_STOP_AFTER_SECONDS is not None:
                if now_seconds - self.recording_started_at >= AUTO_STOP_AFTER_SECONDS:
                    try:
                        unreal.EditorLevelLibrary.editor_end_play()
                    except Exception:
                        self.shutdown("auto_stop_limit_reached")
        except Exception as exc:
            unreal.log_error(f"Runtime trajectory recorder tick failed: {exc}")
            self.shutdown("tick_exception")

    def write_outputs(self):
        csv_path = os.path.join(self.output_dir, f"{OUTPUT_PREFIX}.csv")
        json_path = os.path.join(self.output_dir, f"{OUTPUT_PREFIX}.json")
        meta_path = os.path.join(self.output_dir, f"{OUTPUT_PREFIX}_meta.json")

        with open(csv_path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "sample_index",
                    "elapsed_seconds",
                    "world_seconds",
                    "actor_name",
                    "actor_label",
                    "actor_path",
                    "x",
                    "y",
                    "z",
                    "pitch",
                    "yaw",
                    "roll",
                    "speed_cm_s",
                ],
            )
            writer.writeheader()
            writer.writerows(self.rows)

        with open(json_path, "w", encoding="utf-8") as handle:
            json.dump(self.rows, handle, ensure_ascii=False, indent=2)

        meta = {
            "display_name": DISPLAY_NAME,
            "map_path": MAP_PATH,
            "blueprint_asset_path": RACER_BP_ASSET_PATH,
            "blueprint_class_loaded": bool(self.bp_class),
            "sample_interval_seconds": SAMPLE_INTERVAL_SECONDS,
            "auto_load_map": AUTO_LOAD_MAP,
            "auto_start_pie": AUTO_START_PIE,
            "auto_stop_after_seconds": AUTO_STOP_AFTER_SECONDS,
            "auto_plot_after_recording": AUTO_PLOT_AFTER_RECORDING,
            "start_motion_speed_threshold_cm_s": START_MOTION_SPEED_THRESHOLD_CM_S,
            "stop_speed_threshold_cm_s": STOP_SPEED_THRESHOLD_CM_S,
            "stop_hold_seconds": STOP_HOLD_SECONDS,
            "row_count": len(self.rows),
            "last_actor_path": self.last_actor_path,
            "stop_reason": self.stop_reason,
            "csv_path": csv_path,
            "json_path": json_path,
            "started_at_wall_time": self.started_at_wall_time,
        }
        with open(meta_path, "w", encoding="utf-8") as handle:
            json.dump(meta, handle, ensure_ascii=False, indent=2)

        unreal.log(f"Runtime CSV written to: {csv_path}")
        unreal.log(f"Runtime JSON written to: {json_path}")
        unreal.log(f"Runtime meta written to: {meta_path}")
        unreal.log(f"Recorded samples: {len(self.rows)}")


def stop_previous_recorder():
    previous = getattr(unreal, "_mrx_racer_runtime_trajectory_recorder", None)
    if previous:
        try:
            previous.shutdown("replaced_by_new_recorder")
        except Exception:
            pass
        setattr(unreal, "_mrx_racer_runtime_trajectory_recorder", None)


stop_previous_recorder()
recorder = RuntimeTrajectoryRecorder()
setattr(unreal, "_mrx_racer_runtime_trajectory_recorder", recorder)
recorder.start()
