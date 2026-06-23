"""Run-directory analyzer: chi tables + figures from a run DIR (not a fixed
~/NbOCl2_analysis path — the legacy docs/nbocl2/analyze.py hardcoded a host-only
cache, so its figures could not be reproduced from repo contents). Gap constants
are single-sourced from constants.py (the legacy script's EG_D=1.93 is a bug).

numpy/matplotlib are imported lazily so the rest of the package stays importable
in minimal environments. Reads files only; never executes a solver.
"""

from __future__ import annotations

import glob
import os

from matclaw_campaign import chi
from matclaw_campaign.constants import EG_D, EG_I, SHIFT


def find_order_file(run_dir: str, order: int = 2) -> str | None:
    for pat in (f"run/nlc/o-nl.YPP-X_probe_order_{order}",
                f"o-nl.YPP-X_probe_order_{order}",
                f"*order_{order}*"):
        hits = sorted(glob.glob(os.path.join(run_dir, pat)))
        if hits:
            return hits[0]
    return None


def chi_table(run_dir: str, field_dir: str = "y", order: int = 2) -> dict:
    """Numeric summary (peak/max per component, pm/V) for a run dir."""
    path = find_order_file(run_dir, order)
    if not path:
        raise FileNotFoundError(f"no order_{order} file under {run_dir}")
    out = chi.summary(path, field_dir)
    out["source"] = path
    out["order"] = order
    return out


def make_figures(run_dir: str, out_dir: str, field_dir: str = "y") -> list[str]:
    """Complex-tensor figures for one run dir. Returns written file paths.
    Lazy-imports numpy/matplotlib (present in the mace-gpu env)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    path = find_order_file(run_dir, 2)
    if not path:
        raise FileNotFoundError(f"no order_2 file under {run_dir}")
    rows = chi.read_order(path)
    labels = chi.component_labels(field_dir)
    e = np.array([r.energy_ev for r in rows])
    comps = [np.array([r.comps[i] for r in rows]) / chi.CHI_CM_STV_TO_PMV for i in range(3)]

    os.makedirs(out_dir, exist_ok=True)
    written = []

    fig, ax = plt.subplots(figsize=(8, 5))
    for c, lab in zip(comps, labels, strict=True):
        ax.plot(e, np.abs(c), "-o", ms=4, label=f"|{lab}|")
    for v in (EG_I, EG_D / 2):  # one-photon E_g^ind and two-photon E_g^dir markers
        ax.axvline(v, ls="--", c="0.6", lw=1)
    ax.set_xlabel(r"$\hbar\omega$ (eV)")
    ax.set_ylabel(r"$|\chi^{(2)}|$ (pm/V)")
    ax.set_title(f"NbOCl2 SHG tensor (field {field_dir}); QP shift {SHIFT} eV")
    ax.legend(frameon=False)
    ax.grid(alpha=0.25)
    p = os.path.join(out_dir, f"chi2_{os.path.basename(run_dir.rstrip('/'))}.png")
    fig.tight_layout()
    fig.savefig(p, dpi=150)
    plt.close(fig)
    written.append(p)
    return written
