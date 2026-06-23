"""Named preset factories -> CampaignConfig.

Each preset bakes in the on-paper optimization defaults (nbnd=200, exclude=vasp-02
with the coupled 2-node/NL_CPU="16 4", overlap reuse, GfnQPdb for production
accuracy where appropriate). Picking a preset + a grid is all the agent needs.

QP-source policy (v4-prep-analysis.md sec 6 + critique #10):
  - control       -> rigid scissor (faithful repro of the validated deck);
  - chi_yyy_ladder-> rigid scissor (keeps the convergence trend apples-to-apples
                     with the existing scissor-based 6x3x6/9x4x9/6x6x6 rungs;
                     pass gfnqpdb=True for the final converged-grid production value);
  - tensor_x/z    -> GfnQPdb (full QP; the off-edge under-correction matters here);
  - tdsex         -> GfnQPdb (excitonic production).
"""

from __future__ import annotations

from matclaw_campaign import chi
from matclaw_campaign.config import CampaignConfig

Grid = tuple[int, int, int]


def control(**over) -> CampaignConfig:
    """Faithful reproduction of the validated 6x6x6 C2-closed artifact control
    (control_c2closed/): 3 nodes WITH vasp-02, NL_CPU "24 4"=96, rigid scissor,
    field y, IPA, prefix NbOCl2_c2, nbnd=100."""
    base = dict(
        grid=(6, 6, 6), tag="c2closed", nbnd=100,
        prefix_override="NbOCl2_c2", run_name_override="shg_c2closed",
        mode="artifact-control", field_dir="y",
        scissor=1.035, gfnqpdb=False, correlation="IPA",
        nodes=3, ntasks_per_node=32, exclude=(),  # control did NOT exclude vasp-02
    )
    base.update(over)
    return CampaignConfig(**base)


def chi_yyy_ladder(grid: Grid, *, prev_run_dir: str | None = None, gfnqpdb: bool = False, **over) -> CampaignConfig:
    """C2-closed chi_yyy k-convergence rung. 2 nodes (vasp-02 excluded) ->
    NL_CPU "16 4"=64; nbnd=200; rigid scissor by default (comparable trend)."""
    base = dict(
        grid=grid, mode="k-convergence", field_dir="y", correlation="IPA",
        nbnd=200, nodes=2, ntasks_per_node=32, exclude=("vasp-02",),
        prev_run_dir=prev_run_dir,
    )
    if gfnqpdb:
        base.update(scissor=None, gfnqpdb=True)
    else:
        base.update(scissor=1.035, gfnqpdb=False)
    base.update(over)
    return CampaignConfig(**base)


def tensor_x(grid: Grid, *, overlap_reuse_from: str | None = None, **over) -> CampaignConfig:
    """Full-tensor x-field re-solve -> chi_yxx (=d21) + the C2-forbidden
    chi_xxx/chi_zxx collapse check. GfnQPdb production QP; reuse the converged SAVE."""
    return _tensor(grid, "x", overlap_reuse_from, over)


def tensor_z(grid: Grid, *, overlap_reuse_from: str | None = None, **over) -> CampaignConfig:
    """Full-tensor z-field re-solve -> chi_yzz (=d23) + forbidden collapse check."""
    return _tensor(grid, "z", overlap_reuse_from, over)


def _tensor(grid: Grid, field: str, reuse: str | None, over: dict) -> CampaignConfig:
    base = dict(
        grid=grid, mode="artifact-control",  # C2-selection verdict: only chi_y** survives
        field_dir=field, correlation="IPA",
        scissor=None, gfnqpdb=True,           # full QP for production accuracy
        nbnd=200, nodes=2, ntasks_per_node=32, exclude=("vasp-02",),
        overlap_reuse_from=reuse,
    )
    base.update(over)
    return CampaignConfig(**base)


def tdsex(grid: Grid, *, em1s_path: str, prev_run_dir: str | None = None, **over) -> CampaignConfig:
    """Excitonic TD-SEX (h+sex collisions -> nloptics SEX/CRANKNIC/GfnQPdb).
    Requires ndb.em1s on /cluster/shared (validated). The excitonic kernel
    smooths the response -> a coarser C2-closed grid converges (fold-in sec 6.2);
    longer walltime."""
    base = dict(
        grid=grid, mode="k-convergence", field_dir="y", correlation="SEX",
        scissor=None, gfnqpdb=True, em1s_path=em1s_path,
        nbnd=200, nodes=2, ntasks_per_node=32, exclude=("vasp-02",),
        walltime="36:00:00", prev_run_dir=prev_run_dir,
    )
    base.update(over)
    return CampaignConfig(**base)


def refine_peak(grid: Grid, *, prev_run_dir: str, **over) -> CampaignConfig:
    """Densify the frequency grid AROUND THE MEASURED PEAK from a prior run
    (critique #3: the peak is at ~2.75 eV, NOT 2.0-2.5; never hardcode 1.8-2.8).
    Falls back to the golden 2.75 eV center if the prior chi table is unreadable."""
    center = _measured_peak_ev(prev_run_dir, default=2.75)
    lo, hi = max(0.1, center - 0.5), center + 0.5
    base = dict(
        grid=grid, mode="k-convergence", field_dir="y", correlation="IPA",
        scissor=1.035, gfnqpdb=False, nbnd=200,
        nodes=2, ntasks_per_node=32, exclude=("vasp-02",),
        freq_range=(round(lo, 3), round(hi, 3)), freq_steps=20,  # ~0.05 eV across the peak
        prev_run_dir=prev_run_dir,
    )
    base.update(over)
    return CampaignConfig(**base)


def _measured_peak_ev(run_dir: str, default: float) -> float:
    """Best-effort: read the peak |chi_yyy| energy from a prior run's raw
    order_2 file. Pure file read; never executes anything."""
    import glob
    import os
    for pat in ("run/nlc/o-nl.YPP-X_probe_order_2", "o-nl.YPP-X_probe_order_2", "*order_2*"):
        for path in glob.glob(os.path.join(run_dir, pat)):
            try:
                rows = chi.read_order(path)
                if rows:
                    return chi.peak(rows, 1)[0]  # index 1 = the y (allowed) component
            except (OSError, ValueError):
                continue
    return default


PRESETS = {
    "control": control,
    "chi_yyy_ladder": chi_yyy_ladder,
    "tensor_x": tensor_x,
    "tensor_z": tensor_z,
    "tdsex": tdsex,
    "refine_peak": refine_peak,
}
