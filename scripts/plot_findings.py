import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

root = Path(__file__).resolve().parents[1] / "docs/evidence"
b = json.loads((root / "security-baseline.json").read_text())
a = json.loads((root / "security-hardened.json").read_text())


def cell(key, d):
    v = d[key]
    if isinstance(v, dict):
        return ", ".join(f"{n} x {c}" for c, n in v["codes"].items())
    return str(v)


safe = {"T1": lambda v: v == 404, "T2": lambda v: v is False, "T3": lambda v: v == 401, "T4": lambda v: v == 401,
        "T5": lambda v: v == 403, "T6": lambda v: v == 404, "T7": lambda v: v == 404,
        "T8": lambda v: "429" in v["codes"], "T9": lambda v: v == 403, "T1 ": None,
        "T10": lambda v: "429" in v["codes"]}
keys = list(b)
text = [[k, cell(k, b), cell(k, a)] for k in keys]
colors = [["white"] + ["#d9f2dc" if safe[k.split()[0]](d[k]) else "#f8d3d3" for d in (b, a)] for k in keys]
fig, ax = plt.subplots(figsize=(12, 4.6))
ax.axis("off")
ax.set_title("Security test results: baseline vs hardened (green = safe)", pad=12)
table = ax.table(cellText=text, cellColours=colors, colLabels=["Test", "Baseline", "Hardened"],
                 colWidths=[.42, .29, .29], loc="center", cellLoc="left")
table.auto_set_font_size(False)
table.set_fontsize(10)
table.scale(1, 1.6)
fig.savefig(root / "security-before-after.png", dpi=130, bbox_inches="tight")
