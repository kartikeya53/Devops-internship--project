import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

root = Path(__file__).resolve().parents[1] / "docs/evidence"
fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
for label, name in (("before", "2 worker threads"), ("after", "64 worker threads")):
    rows = list(csv.DictReader(open(root / f"load-{label}/queue.csv")))
    t = [int(r["t"]) for r in rows]
    axes[0].plot(t, [float(r["queue_length"] or 0) for r in rows], label=name)
    axes[1].plot(t, [float(r["succeeded"] or 0) for r in rows], label=name)
for ax, title in zip(axes, ("Queue length", "Jobs completed (cumulative)"), strict=True):
    ax.set_title(title)
    ax.set_xlabel("seconds")
    ax.legend()
    ax.grid(alpha=.3)
fig.tight_layout()
fig.savefig(root / "load-before-after.png", dpi=130)
