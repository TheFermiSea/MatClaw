# NbOCl₂ SHG campaign — RESUME POINT (paused 2026-06-20)

Work paused so the cluster is free for other use. The SLURM queue is empty; nothing of ours is running. This file is the single place to pick up from.

## Where we are (state of truth)
- **Goal:** literature-grade many-body SHG of bulk NbOCl₂ (GW → BSE → SHG χ⁽²⁾), comparable to/below SOTA (Ye 2023 χ_yyy ~160 pm/V).
- **Solid / validated:**
  - GW+SOC QP gaps: **indirect 1.851 eV, direct 1.921 eV** (rigid scissor `GfnQP_E=1.035`, non-rigid correction under-corrects off-edge).
  - BSE-SEX: lowest bright y-exciton **1.51 eV** (QP-aligned), E_b ≈ 0.34–0.65 eV.
  - SHG χ_yyy ~**100–106 pm/V**, peak assigned to the **two-photon p→d resonance** (2ℏω in the QP-JDOS manifold). Anisotropy χ_yyy ≫ χ_xyy,χ_zyy.
  - **Conventions locked:** o-nl columns are `(Im,Re)` per component → build `Re+i·Im`; energy axis = **fundamental ℏω**; order_2 cols = cartesian χ_xyy,χ_yyy,χ_zyy; order_1 = along-E scalar. Units: cm/stV ÷ 2.38721e-9 = pm/V.
- **✅ RESOLVED (the main open question): the "forbidden but large" χ_xyy was a k-grid-not-C₂-closed ARTIFACT** — not physics/SOC/quantum-geometry. Control (job 3278, 6×6×6 C₂-closed): max|χ_xyy| **0.07 pm/V** (×260 collapse from 18.5/36.3), χ_yyy preserved. Codex-reviewed. Full analysis: [`shg-campaign-synthesis.md`](shg-campaign-synthesis.md); control: [`control_c2closed/`](control_c2closed/); figures: [`fig/`](fig/).

## The hard rule going forward
**All SHG (and ideally GW/BSE) k-grids MUST be C₂-closed: N₁=N₂ on the two in-plane reciprocal axes** (the C₂ op swaps axes 1↔2). The old 6×3×6 / 9×4×9 grids were NOT closed (that caused the χ_xyy artifact). The c-axis (N₃, stacking) is unconstrained and can be sparser (vdW → weak interlayer dispersion). Either use N₁=N₂ explicit-nosym grids, or run symmetry-ON (untried for this SOC cell — had grid-closure issues; prefer N₁=N₂).

## ⚙️ The campaign engine (v4) — replaces the manual lockstep-edit ritual
The hand-assembled `cp+edit two sbatch` ritual is now a config-driven generator:
**`python/matclaw_campaign/`** (`campaign` CLI, host-testable, codegen-ONLY — never runs a solver). Every gotcha below is baked into the templates and enforced at construction time (C₂-closure N₁=N₂; `set +u/-u`; `r*setup`; `--gres`; IB-vs-shmem by node count; the exclude→nodes→NL_CPU coupling; computed k-count; unified prefix; (Im,Re)→Re+iIm; em1s-on-shared). Design + analysis: [`v4-prep-analysis.md`](v4-prep-analysis.md). Tests: `cd python && python -m pytest` (49 pass), `ruff check`.

```bash
cd <repo>/python
campaign stage chi_yyy_ladder --grid 9 9 9 -o run_999   # emit ALL artifacts
campaign dry-run run_999                                 # bash -n + closure re-verify + validators (no compute)
# then rsync run_999/ -> /cluster/shared/matclaw/shg_g9_9_9/ and `sbatch 01_dft.sbatch` -> gate -> `sbatch 02_shg.sbatch`
```

### Next runs — STAGED, dry-run-validated, UNSUBMITTED (`docs/nbocl2/staged/`)
Each dir has `inputs/`, both sbatch, `campaign_config.json`, and a `STAGE.md` with its exact rsync+sbatch launch lines.

| Staged dir | Preset / grid | What it gives | Launch (after rsync to its `shared_dir`) |
|---|---|---|---|
| `staged/ladder_9x9x9` ← START | `chi_yyy_ladder` 9×9×9 (729 k) | χ_yyy k-convergence rung | `sbatch 01_dft.sbatch` → gate → `sbatch 02_shg.sbatch` |
| `staged/ladder_9x9x6` | `chi_yyy_ladder` 9×9×6 (486 k) | cheaper N₃-sparse probe first | ″ |
| `staged/ladder_12x12x9` | `chi_yyy_ladder` 12×12×9 (1296 k) | next rung if still climbing | ″ |
| `staged/tensor_x_9x9x9` | `tensor_x` (field x, GfnQPdb) | χ_yxx (=d21) + forbidden-collapse check; reuses 9×9×9 SAVE | ″ |
| `staged/tensor_z_9x9x9` | `tensor_z` (field z, GfnQPdb) | χ_yzz (=d23) | ″ |
| `staged/tdsex_6x6x6` | `tdsex` SEX/CRANKNIC/GfnQPdb | excitonic spectrum (vs Ding 2024) | **first promote `ndb.em1s` to `/cluster/shared`** (see step 3) |

> The staged QP source: ladders keep the **rigid scissor 1.035** (apples-to-apples convergence trend); tensor/TD-SEX default to **GfnQPdb** (off-edge accuracy). Pass `--gfnqpdb` to the ladder for the final converged-grid production value.

## Next steps (in order)
### 1. χ_yyy k-convergence on C₂-closed grids  ← START HERE
The 6×6×6 χ_yyy (101.6 pm/V) is NOT converged (it only fixed symmetry). Climb a C₂-closed ladder until the peak plateaus (target ≤10% successive change), to get the literature-grade absolute magnitude vs Ye ~160. **Staged: `staged/ladder_9x9x9` (START), then `ladder_12x12x9`.** Probe `staged/ladder_9x9x6` first to gauge the N₃-sparse cost saving.
```bash
cd <repo>/python && campaign dry-run ../docs/nbocl2/staged/ladder_9x9x9   # confirm; then rsync + sbatch per its STAGE.md
```
**Cost/perf:** 9×9×9 = 729 k ≈ **×3.38 vs the 216-k control** (Berry phase ∝ total k; the old "2.3×" conflated baselines). The engine bakes in 2-node IB + `--exclude=vasp-02` (~1.6× slower; gated a job for hours — [[beefcake-cluster-usage]]) → NL_CPU `"16 4"`. N₃=6 (9×9×6) cuts c-axis cost while keeping in-plane closed.

### 2. Full C₂ tensor (field along x and z) — `staged/tensor_x_9x9x9`, `staged/tensor_z_9x9x9`
Only the y-field was ever run → we have just χ_yyy. Run yambo_nl with `Field1_Dir 1|0|0` (→ **χ_yxx = d21**) and `0|0|1` (→ **χ_yzz = d23**), on a C₂-closed grid, reusing the converged SAVE/overlaps (only Field1_Dir changes → fast re-solve). For each single-axis field, χ_x·· and χ_z·· must collapse to ~0 (a C₂-selection check like χ_xyy was). **Correction (physics):** a *pure* single-axis field does **NOT** yield the bulk-only **d14/d25/d36** (χ_xyz/χ_yxz/χ_zxy, which monolayer C₂v forbids) — those are **mixed-field** and need a separate diagonal/combined-field (e.g. x+z) run. (RESUME's earlier "field x → the bulk-only d-elements" overstated this.)

### 3. Excitonic TD-SEX (the exciton-resolved spectrum) — `staged/tdsex_6x6x6`
IPA misses the bright exciton at ~1.5 eV; Ding JPCL 15, 7191 (2024) (excitonic real-time NbOCl₂) is the benchmark. Procedure: `yambo_rt -e -v h+sex` collisions (COLLBands=NLBands) then nloptics with `NLCorrelation="SEX"` + `NLintegrator="CRANKNIC"` + `GfnQPdb` (the engine emits all of this). The excitonic kernel smooths the response → a **coarser** C₂-closed grid converges than the IPA ladder. **Needs `ndb.em1s`** (static screening) — currently at node-local/volatile `vasp-02:/scratch/bse_par/ndb.em1s`; **promote it (and ndb.QP/ndb.BS) to `/cluster/shared` FIRST** (the engine's config *refuses* a `/scratch` em1s path). Regenerate via a BSE/em1s run if `/scratch` was cleaned. ~24–33 h. See [[yambo-nl-performance]] (OSCLL=SEX path). **Method anchor:** Attaccalite & Grüning PRB 88, 235113 (2013) introduces the screened-exchange operator (the earlier "PRB 94, 035149 (2016)" cite was wrong — that is *Dielectrics in a TD field*).

### 4. (optional) SOC-off control + state-dependent QP
SOC-off run (Ye is apparently SOC-free) to quantify SOC's effect; `GfnQPdb` instead of rigid scissor to fix the off-edge under-correction.

## Key gotchas (don't re-learn the hard way)
- **`set -u` + `source /opt/vasp-env.sh` = instant job death** (env script has unset vars; `|| true` can't save it). Wrap: `set +u; source ...; set -u`. (Use `set -o pipefail` + explicit `rc=$?` checks for abort-on-failure.)
- **yambo setup report is `r_setup`** (underscore) — glob `r*setup`, not `r-*setup`.
- **vasp-02 is ~1.6× slower** (Proxmox artifact) → `--exclude=vasp-02` for multi-node single-wave jobs. **Coupled:** excluding it leaves 2 usable nodes → must drop to `--nodes=2` + NL_CPU `"16 4"` (not 3-node `"24 4"`); the engine couples these atomically.
- **Multi-node MPI env = InfiniBand** (`OMPI_MCA_pml=ucx; UCX_NET_DEVICES=mlx5_0:1; UCX_TLS=rc,sm,self`), NOT `self,vader`. GPU-build binary needs `--gres=gpu:v100s:1` even though yambo_nl RT is CPU-only.
- **Hardened, Codex-reviewed templates** (golden reference): `control_c2closed/01_dft.sbatch` + `02_shg.sbatch` (abort-on-failure + multi-condition gate + multi-criterion verdict) — now generated by the engine.

## Where things live
- **Engine (durable, v4):** `python/matclaw_campaign/` — the `campaign` CLI + package (config/grid/mpi/chi/templates/presets/emit/validate/verdict/analyze); `python/tests/` (49 tests); `python/pyproject.toml`. Staged next-runs in `docs/nbocl2/staged/`. Design+analysis: `docs/nbocl2/v4-prep-analysis.md`.
- **Repo (durable):** `docs/nbocl2/` — synthesis, `analyze.py`, figs, `control_c2closed/` (inputs, hardened sbatch, README, CODEX_REVIEW, make_grid.py — now superseded by the engine but kept as the golden reference, result_order_2.dat), this RESUME.
- **⚠️ UNTRACKED:** `docs/nbocl2/` and `python/` are NOT in git (they were wiped once by a stray `git clean` during a verify step and rebuilt from context + the host cache). **Commit them** to avoid re-loss; a backup also lives at `~/v4prep-backup/`.
- **Host data cache:** `~/NbOCl2_analysis/data/` (order_* for 6×3×6/9×4×9/6×6×6 [`gc66`], BSE eps, GW report) + `analyze.py` (re-plot anytime). `gc66/order_2` is the 6×6×6 control = `control_c2closed/result_order_2.dat`.
- **Cluster (login `ssh brian@10.0.0.5`):** GW `vasp-01:/scratch/gw_rung_200b_8Ry_c8` (ndb.QP); BSE `vasp-02:/scratch/bse_par` (em1s, ndb.BS); SCF density `vasp-02:/scratch/qe_bulkM`; control inputs/scripts `/cluster/shared/matclaw/shg_c2closed/` (SAVE+run removed in cleanup; result kept). yambo bins `/cluster/shared/matclaw/yambo-5.3.0-full/bin`; QE `/opt/qe-7.3.1/build_nvhpc/bin/pw.x` (+ `source /opt/vasp-env.sh`).
- **Memories:** [[nbocl2-gw-bse-shg-status]] (campaign+confirmed control+go-forward), [[nbocl2-literature-benchmarks]], [[yambo-nl-performance]], [[beefcake-cluster-usage]], [[nbocl2-campaign-engine]].
