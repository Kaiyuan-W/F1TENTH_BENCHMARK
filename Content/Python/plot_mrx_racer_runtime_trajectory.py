import csv
import json
import os

import matplotlib.pyplot as plt


DISPLAY_NAME = "F1TENTH Racer"
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TRAJECTORY_DIR = os.path.join(PROJECT_ROOT, "Saved", "TrajectoryExport")
CSV_PATH = os.path.join(TRAJECTORY_DIR, "f1tenth_racer_runtime_trajectory.csv")
JSON_PATH = os.path.join(TRAJECTORY_DIR, "f1tenth_racer_runtime_trajectory.json")
PNG_PATH = os.path.join(TRAJECTORY_DIR, "f1tenth_racer_runtime_trajectory_plot.png")
LEGACY_CSV_PATH = os.path.join(TRAJECTORY_DIR, "mrx_racer_runtime_trajectory.csv")
LEGACY_JSON_PATH = os.path.join(TRAJECTORY_DIR, "mrx_racer_runtime_trajectory.json")


def load_rows():
    if os.path.exists(CSV_PATH):
        with open(CSV_PATH, "r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            return [normalize_row(row) for row in reader]

    if os.path.exists(JSON_PATH):
        with open(JSON_PATH, "r", encoding="utf-8") as handle:
            rows = json.load(handle)
        return [normalize_row(row) for row in rows]

    if os.path.exists(LEGACY_CSV_PATH):
        with open(LEGACY_CSV_PATH, "r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            return [normalize_row(row) for row in reader]

    if os.path.exists(LEGACY_JSON_PATH):
        with open(LEGACY_JSON_PATH, "r", encoding="utf-8") as handle:
            rows = json.load(handle)
        return [normalize_row(row) for row in rows]

    raise FileNotFoundError("No runtime trajectory CSV or JSON file was found.")


def normalize_row(row):
    out = dict(row)
    for key in (
        "sample_index",
        "elapsed_seconds",
        "world_seconds",
        "x",
        "y",
        "z",
        "pitch",
        "yaw",
        "roll",
        "speed_cm_s",
    ):
        if key in out:
            out[key] = float(out[key])
    return out


def main():
    rows = load_rows()
    if not rows:
        raise RuntimeError("Trajectory file exists but contains no samples.")

    t = [row["elapsed_seconds"] for row in rows]
    x = [row["x"] for row in rows]
    y = [row["y"] for row in rows]
    z = [row["z"] for row in rows]
    speed = [row["speed_cm_s"] for row in rows]

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.suptitle(f"{DISPLAY_NAME} Runtime Trajectory", fontsize=16)

    scatter_xy = axes[0, 0].scatter(x, y, c=t, s=8, cmap="viridis")
    axes[0, 0].plot(x, y, linewidth=0.6, alpha=0.5, color="#4472c4")
    axes[0, 0].scatter([x[0]], [y[0]], color="#00b050", s=45, label="Start", zorder=3)
    axes[0, 0].scatter([x[-1]], [y[-1]], color="#c00000", s=45, label="End", zorder=3)
    axes[0, 0].set_title("Top View (X-Y)")
    axes[0, 0].set_xlabel("X")
    axes[0, 0].set_ylabel("Y")
    axes[0, 0].axis("equal")
    axes[0, 0].grid(True, alpha=0.3)
    axes[0, 0].legend(loc="best")
    fig.colorbar(scatter_xy, ax=axes[0, 0], label="Elapsed Seconds")

    scatter_xz = axes[0, 1].scatter(x, z, c=t, s=8, cmap="plasma")
    axes[0, 1].plot(x, z, linewidth=0.6, alpha=0.5, color="#ed7d31")
    axes[0, 1].scatter([x[0]], [z[0]], color="#00b050", s=45, label="Start", zorder=3)
    axes[0, 1].scatter([x[-1]], [z[-1]], color="#c00000", s=45, label="End", zorder=3)
    axes[0, 1].set_title("Side View (X-Z)")
    axes[0, 1].set_xlabel("X")
    axes[0, 1].set_ylabel("Z")
    axes[0, 1].grid(True, alpha=0.3)
    axes[0, 1].legend(loc="best")
    fig.colorbar(scatter_xz, ax=axes[0, 1], label="Elapsed Seconds")

    axes[1, 0].plot(t, z, color="#70ad47", linewidth=1.2)
    axes[1, 0].set_title("Height Over Time")
    axes[1, 0].set_xlabel("Elapsed Seconds")
    axes[1, 0].set_ylabel("Z")
    axes[1, 0].grid(True, alpha=0.3)

    axes[1, 1].plot(t, speed, color="#c00000", linewidth=1.2)
    axes[1, 1].set_title("Speed Over Time")
    axes[1, 1].set_xlabel("Elapsed Seconds")
    axes[1, 1].set_ylabel("Speed (cm/s)")
    axes[1, 1].grid(True, alpha=0.3)

    summary = (
        f"Samples: {len(rows)}\n"
        f"Duration: {max(t):.2f}s\n"
        f"Start: ({x[0]:.1f}, {y[0]:.1f}, {z[0]:.1f})\n"
        f"End: ({x[-1]:.1f}, {y[-1]:.1f}, {z[-1]:.1f})\n"
        f"Max speed: {max(speed):.1f} cm/s"
    )
    fig.text(0.78, 0.02, summary, ha="left", va="bottom", fontsize=10)

    plt.tight_layout(rect=(0, 0.03, 1, 0.96))
    plt.savefig(PNG_PATH, dpi=180)
    plt.close(fig)

    print(PNG_PATH)


if __name__ == "__main__":
    main()
