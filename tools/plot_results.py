"""Usage : python tools/plot_results.py results/stats.csv"""
import csv
import sys

import matplotlib.pyplot as plt

path = sys.argv[1] if len(sys.argv) > 1 else "results/stats.csv"
with open(path) as f:
    rows = list(csv.DictReader(f))

curves = [("perte_pct", "Perte (%)"), ("jitter_ms", "Jitter (ms)"),
          ("delai_ms", "Délai (ms)"), ("debit_kbps", "Débit (kbit/s)")]
fig, axes = plt.subplots(len(curves), 1, sharex=True, figsize=(9, 10))
for ax, (column, label) in zip(axes, curves):
    points = [(float(r["temps_s"]), float(r[column])) for r in rows if r[column]]
    if points:
        ax.plot(*zip(*points))
    ax.set_ylabel(label)
    ax.grid(True)
axes[-1].set_xlabel("Temps (s)")
fig.tight_layout()
fig.savefig(path.replace(".csv", ".png"), dpi=150)
