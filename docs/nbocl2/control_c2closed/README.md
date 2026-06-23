# C₂-closed-grid control — does the "forbidden" χ_xyy collapse?

**Status: SET UP, NOT SUBMITTED.** Inputs + sbatch staged; nothing has been run.

## Why
The 9×4×9 SHG run shows a large, k-*growing* χ_xyy (18.5→36.3 pm/V; ~1/3 of χ_yyy) that is **symmetry-forbidden** under C₂‖y electric-dipole. Diagnosis (see `../shg-campaign-synthesis.md` §4): the C₂ operation in reduced coords is the swap (k₁,k₂,k₃)→(k₂,k₁,−k₃), which **exchanges the first two reciprocal axes**. Our grids have **N₁≠N₂** (6≠3, 9≠4), so the Γ-centered mesh is **not closed under C₂** (50%/97% of k-points unpaired); with NOSYM the symmetry-odd part doesn't cancel and leaks into χ_xyy, growing as the finer grid is *more* unbalanced. χ_zyy stays ≈0 because the orthogonal z→−z part is always grid-closed.

**This control tests that diagnosis decisively.** It rebuilds the SHG on a **C₂-closed grid: 6×6×6 (N₁=N₂=6, explicit Γ-centered nosym, 216 k)** — verified closed under the swap by integer arithmetic. Everything else (NLBands 55|80, 24 freq 0.5–3.5 eV, scissor 1.035, field y, IPA, INVINT, NLDamping 0.2) is identical to the validated 6×3×6 run, so the **only** change is balancing the second in-plane axis (3→6).

## Reviewed by Codex (gpt-5.5, web search) — 2026-06-19
Verdict: science sound, scripts hardened before submission. Codex independently reconfirmed the closure arithmetic (6×3×6→54/108 unpaired, 9×4×9→315/324, 6×6×6 exactly closed), the C₂/Neumann+SOC symmetry argument, the (Im,Re) column convention, and the Attaccalite–Grüning method match. Hard blocker it caught (now fixed): the sbatch used `set -uo pipefail` **without aborting on step failure** → could stage a stale SAVE or print an empty verdict. Both scripts now `die` on any non-zero RC, the stage-1 gate is multi-condition (uniform=yes **and** no `[ERROR]`/`G1-G2` **and** 216 k-points **and** `ndb.kindx` present), and the stage-2 verdict is multi-criterion (below). **Caveat (Codex):** this control is decisive for χ_xyy **only** — the 6×6×6 χ_yyy is *not* a converged value (axis-2 changed 3→6), so do not quote it as converged.

## Predicted outcome
- **χ_xyy collapses toward ~0** (from 18.5 pm/V on 6×3×6) → artifact diagnosis confirmed; χ_xyy is a grid-symmetry artifact, not physics.
- **χ_yyy preserved** (same order, ~60–110 pm/V; the extra axis-2 density may shift it a bit toward convergence) and **χ_zyy stays ≈0**.
- If instead χ_xyy stays ~1/3 of χ_yyy on the C₂-closed grid → the diagnosis is **wrong**, the signal is real (SOC/quantum-geometric or a deeper issue) → escalate (SOC-off control, field-along-x tensor map).

## Files
| file | role |
|---|---|
| `scf.in` | SCF for the density (symmetry on, automatic 6×3×6, nbnd=100) |
| `nscf_666.in` | nscf on the **C₂-closed 6×6×6** explicit-crystal Γ-centered **nosym** grid (216 k, nbnd=100) |
| `setup.in` | `setup` + `NoDiagSC` |
| `nl.in` | yambo_nl `nloptics` — exact validated SHG params |
| `ppnl.in` | ypp_nl `nonlinear` extraction |
| `01_dft.sbatch` | 1 node: SCF→nscf→p2y→setup; **gate: assert "X grid is uniform: yes"**; stage SAVE→shared |
| `02_shg.sbatch` | 3 nodes/InfiniBand: yambo_nl→ypp_nl→χ table + auto-verdict vs the 6×3×6 baseline |

## How to run (after review)
```bash
# stage to the cluster (done at setup):
#   /cluster/shared/matclaw/shg_c2closed/inputs/{scf.in,nscf_666.in,setup.in,nl.in,ppnl.in}
ssh brian@10.0.0.5
sbatch /cluster/shared/matclaw/shg_c2closed/01_dft.sbatch       # ~1 h; CHECK gate: "STAGE1_DONE_OK"
# only if the gate passed (grid uniform):
sbatch /cluster/shared/matclaw/shg_c2closed/02_shg.sbatch       # ~3–4 h; reads chi_c2closed.dat + prints verdict
```
Result: `/cluster/shared/matclaw/shg_c2closed/chi_c2closed.dat` and the auto-verdict line in `02_shg.*.out`.

## Design notes / assumptions (for review)
- **Non-destructive:** own outdir `/scratch/shg_c2closed`, prefix `NbOCl2_c2`; does not touch the existing 6×3×6/9×4×9 SAVEs.
- **nbnd=100** (vs the SHG window top 80) so band 80 is well-converged (the validated 9×4×9 SAVE had nbnd=200).
- **Explicit-crystal nosym** k-list (not `automatic`) to match the proven "uniform: yes" recipe and be transparent.
- **6×6×6 vs 6×3×6:** the cleanest closure test holding axis-1 density fixed at 6; χ_yyy will also shift somewhat from the added axis-2 density (3→6) — the *decisive* observable is χ_xyy→0, which holds on **any** C₂-closed grid.
- Alternative not used: symmetry-ON run (yambo symmetrizes the response) — avoided because the symmetry-ON path had grid-closure failures for this SOC cell (see `yambo-nonuniform-grid-fix`).

> **Superseded by the engine:** this hand-built control is now reproduced by
> `matclaw_campaign`'s `control` preset (`campaign stage control`); it is kept as
> the golden reference the engine's `test_emit.py` golden test pins against.
