"""Host-side campaign verdicts (the Python twin of the generated sbatch awk),
for post-hoc analysis and tests. Pure file reads via chi.py — no compute.
"""

from __future__ import annotations

from dataclasses import dataclass

from matclaw_campaign import chi


@dataclass
class C2SelectionVerdict:
    field_dir: str
    allowed_label: str
    allowed_peak_pmV: float
    allowed_peak_eV: float
    forbidden_max_pmV: float
    ratio: float
    passed: bool
    note: str


def c2_selection(order2_path: str, field_dir: str) -> C2SelectionVerdict:
    """Under C2||y, for a single-axis field the y-cartesian column (index 1) is
    the ONLY allowed component; x,z (0,2) must collapse to ~0. Same logic that
    confirmed the chi_xyy artifact — generalizes to x/z field tensor runs."""
    rows = chi.read_order(order2_path)
    labels = chi.component_labels(field_dir)
    allowed_e, allowed_p = chi.peak(rows, 1)
    forbidden = max(chi.max_pmv(rows, 0), chi.max_pmv(rows, 2))
    ratio = forbidden / allowed_p if allowed_p else float("inf")
    passed = forbidden < 5.0 and forbidden < 0.05 * allowed_p and 20.0 < allowed_p < 400.0
    note = (
        "forbidden components collapsed -> C2 selection respected"
        if passed else
        "forbidden component did NOT collapse -> check grid closure / extraction"
    )
    return C2SelectionVerdict(field_dir, labels[1], round(allowed_p, 2), round(allowed_e, 3),
                              round(forbidden, 3), round(ratio, 4), passed, note)


@dataclass
class KConvergenceVerdict:
    this_peak_pmV: float
    this_peak_eV: float
    prev_peak_pmV: float | None
    pct_change: float | None
    plateau: bool
    note: str


def k_convergence(this_order2: str, prev_order2: str | None, field_dir: str = "y") -> KConvergenceVerdict:
    """Compare this grid's peak |chi (allowed)| to the prior rung; plateau when
    |successive change| <= 10%."""
    rows = chi.read_order(this_order2)
    e, p = chi.peak(rows, 1)
    if not prev_order2:
        return KConvergenceVerdict(round(p, 2), round(e, 3), None, None, False,
                                   "first rung — record as baseline")
    pe, pp = chi.peak(chi.read_order(prev_order2), 1)
    pct = (p - pp) / pp * 100 if pp else float("inf")
    plateau = abs(pct) <= 10.0
    return KConvergenceVerdict(round(p, 2), round(e, 3), round(pp, 2), round(pct, 1), plateau,
                               "PLATEAU: k-converged" if plateau else "NOT converged: climb next C2-closed grid")
