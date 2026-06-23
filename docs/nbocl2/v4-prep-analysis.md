# NbOCl₂ v4-prep: Consolidation Analysis & Materials Campaign Engine Design

**Status:** ✅ **IMPLEMENTED** (2026-06-20). This was the decision-grade synthesis of four
structured audits (pipeline, codebase substrate, compute-needs, literature/SOTA); the engine
it specifies now exists at **`python/matclaw_campaign/`** (49 passing tests, ruff-clean), and
the six next-run input sets are staged + dry-run-validated under `docs/nbocl2/staged/`. The
defects an adversarial review found in the *design below* are corrected inline and captured in
§9 (Implementation notes & corrections). Every file:line was re-verified against the working tree.

> **Provenance note.** All durable assets are in `docs/nbocl2/` + `python/`. This document was
> produced under a hard read-only-cluster constraint: no ssh, no `sbatch`/`srun`/`pw.x`/`yambo`/
> `vasp`/`lmp`. The chi values quoted were recomputed locally from the checked-in
> `control_c2closed/result_order_2.dat`.

---

## 1. Executive summary

The NbOCl₂ many-body SHG campaign is **scientifically resolved on its central question**
and **paused with the cluster free**. The "forbidden but large" χ_xyy was proven to be a
k-grid-not-C₂-closed artifact: the checked-in 6×6×6 C₂-closed control
(`control_c2closed/result_order_2.dat`) shows **peak |χ_yyy| = 101.56 pm/V @ 2.75 eV** and
**max |χ_xyy| ≈ 0.066 pm/V** — a ×260 collapse from the 18.5 pm/V seen on the unbalanced
6×3×6 grid (recomputed here from the .dat; matches RESUME.md). The physics, conventions,
and symmetry argument are Codex-reviewed and literature-sound.

What remains is **production work, not discovery**: a C₂-closed χ_yyy k-convergence ladder
(9×9×9 → 12×12×9), the full χ⁽²⁾ tensor (x- and z-field), and the excitonic TD-SEX
spectrum. Each remaining step *was* a hand-assembled, error-prone set of ~6 coupled manual
edits across two `sbatch` files, with the same physics post-processing reimplemented three
times and the same env/MPI/path blocks duplicated and *divergent by stage*.

**What consolidation unlocked.** A single config-driven **Materials Campaign Engine** that
emits *all* artifacts (scf.in, nscf.in, setup.in, nl.in, ppnl.in, both sbatch) from one
`{grid, preset, params}` input — with the hard-won gotchas baked into the template rather than
re-typed per run — converts a multi-day, mistake-prone manual ritual into one launch command
per staged run. It removes the single largest fragility (lockstep hand-edits), single-sources
the χ→pm/V convention, hard-enforces the C₂-closure invariant at construction time, and makes
the whole pipeline **testable in-repo with zero cluster access** (the constraint that blocked
all iteration). It also positions the campaign logic as a first-class MatClaw deliverable
(CLI now → MCP server + SKILL.md later) on the same packaging path as the existing v2
wrappers and schemas.

---

## 2. Current-state map: ad-hoc scripts and their problems

Every artifact lives under `docs/nbocl2/`. Traced to file:line where verified.

| Artifact | What it does | Problem class | Evidence (file:line) |
|---|---|---|---|
| `control_c2closed/01_dft.sbatch` | Stage 1: SCF→nscf→p2y→yambo setup + gate; stage SAVE→NFS | hardcoded paths, hand-edited per grid, single-node shmem MPI | paths `01:10,20-22,30,41-45`; gate k-count `01:38` (literal `216`); shmem env `01:29,44` |
| `control_c2closed/02_shg.sbatch` | Stage 2: yambo_nl→ypp_nl + χ table + verdict; 3-node IB | duplication (env/χ-math), magic baselines, missing `--exclude=vasp-02`, no dep chain | env `02:26-32`; χ awk ×2 `02:56-57,60-71`; baseline+thresholds `02:59-71`; no `--exclude`/no `--dependency` `02:1-9,24` |
| `control_c2closed/make_grid.py` | **Only** generator; emits nscf .in, asserts N1==N2 | partial — emits nothing else; divergent prefix `NbOCl2_g{N1}{N2}{N3}` vs SCF/setup `NbOCl2_c2` | generator scope `make_grid.py:54-57`; closure assert `:52-53`; divergent prefix `:20` vs `scf.in:5` |
| `control_c2closed/scf.in` | SCF density (sym-on automatic 6 3 6) | structure block duplicated 3× | `&SYSTEM` `scf.in:8-32`; automatic grid `:33-34` |
| `control_c2closed/nscf_666.in` | **Static** 216-k C₂-closed list (bypasses make_grid) | duplication + closure invariant bypassed (static list invites hand-edit) | static list; structure dup of `scf.in:8-32` |
| `control_c2closed/nl.in` | yambo_nl nloptics params | physics params hardcoded; NL_CPU coupling implicit | NLBands `nl.in:2-4`; field `:23-25`; scissor `:26-28`; `NL_CPU="24 4"` `:29-30` |
| `control_c2closed/ppnl.in` | ypp_nl nonlinear extraction | reusable as-is, but inlined | `Xorder=4` `ppnl.in:2`; `DampMode NONE` `:10` |
| `analyze.py` | Complex-tensor plotter (7 figs) | reads host-only cache **not in repo**; χ-math reimplemented; gap consts duplicated | cache `analyze.py:12` (`~/NbOCl2_analysis/data`); load2/loadN `:17-22`; `EG_I/EG_D` `:15`, `SHIFT` `:95` |
| `RESUME.md` | Resume runbook | encoded the ~6 manual lockstep edits as prose | step-1 edits `RESUME.md:20-28` |

**Three structural fragilities (the core reasons the engine was built):**

1. **Lockstep hand-edits.** A new grid required editing IN-nscf name, `W=/scratch/...`,
   `prefix`, `OUTSHARE`, `SH`, *and* a hand-typed k-count, across two files.
   `make_grid.py` automated only the nscf .in.
2. **χ→pm/V convention reimplemented 3×** with no shared source: `02_shg.sbatch:56-57`
   (table awk), `02_shg.sbatch:60-71` (verdict awk), `analyze.py:17-22` (numpy). The constant
   `2.38721e-9` and the `(Im,Re)` column pairing were copied independently — change one, the
   others desync silently.
3. **Env/MPI block duplicated and divergent by stage.** The NVHPC/OMPI prefix is byte-for-byte
   duplicated (`01:41-44` ≡ `02:26-32`) but the transport **must** differ: single-node shmem
   (`ob1/self,vader/sm,self`) vs multi-node native IB (`ucx/^openib,uct/mlx5_0:1/rc,sm,self`).
   `self,vader` **cannot cross nodes** — a naive dedupe corrupts one stage.

> **Audit reconciliation (one correction).** The compute-audit asserted "NL_CPU is NOT set in
> the control nl.in." **That is wrong** — `nl.in:29-30` *does* set `NL_CPU="24 4"`
> `NL_ROLEs="w k"`. The engine still *derives* NL_CPU from `{nodes, ntasks-per-node, n_freqs}`
> (product == ntasks), but the control deck is not missing it.

---

## 3. Hard-won gotchas — preserved VERBATIM in the engine (checklist)

These are non-negotiable invariants, each baked into a template or enforced at construction.

- [x] **`set -u` + `source /opt/vasp-env.sh` = instant job death.** Emit exactly:
      `set +u; source /opt/vasp-env.sh 2>/dev/null || true; set -u`.
- [x] **conda-activate BEFORE `source /opt/vasp-env.sh`** (env-shadowing order; worker pre_run).
- [x] **yambo setup report glob is `r*setup`** (underscore `r_setup`), NOT `r-*setup`.
- [x] **C₂-closure: N1==N2** — enforced as a constructor invariant; k-list **always** generated
      programmatically, never a static list. N3 (c-axis) is free.
- [x] **GPU-built binaries need `--gres=gpu:v100s:1` + `CUDA_VISIBLE_DEVICES=0` even when
      CPU-bound** (yambo_nl RT is CPU-only but the GPU build aborts without a visible GPU).
- [x] **MPI transport keyed on node count.** nodes==1 → shmem; nodes>1 → native IB. Never
      `self,vader` multi-node.
- [x] **Filesystem keyed on node count.** nodes==1 → node-local `/scratch`; nodes>1 →
      `/cluster/shared` NFS (ranks on other nodes can't see `/scratch`).
- [x] **`NL_CPU` product == sbatch ntasks, frequency-first.** 3×32=96 → `"24 4"`; 2×32=64
      (vasp-02 excluded) → `"16 4"`. Asserted before emitting.
- [x] **mpirun launch flags differ per stage/runlevel** (critique #4): QE/p2y/ypp_nl →
      `mpirun -np 1` (pw.x adds `nice -n 10`); yambo_nl multi-node →
      `mpirun --map-by ppr:{ntpn}:node --bind-to core`. Emitted by `mpi.launcher()`.
- [x] **`--exclude=vasp-02`** for multi-node SHG — coupled atomically to nodes≤2 and NL_CPU.
- [x] **Abort-on-any-nonzero-RC** + multi-condition stage-1 gate: `uniform: yes` AND no
      `[ERROR]` AND no `G1-G2`/`RL indx` AND k-count == **N1·N2·N3 (computed, not literal 216,
      in both the gate test AND the echo)** AND `SAVE/ndb.kindx` present.
- [x] **χ convention (typed contract).** Columns `[E, Im_x,Re_x, Im_y,Re_y, Im_z,Re_z]`; build
      `χ = Re + i·Im`; `/2.38721e-9` → pm/V; **E-axis = fundamental ℏω**; order_1 is a single
      along-E scalar. Component labels derived from `Field1_Dir`. `chi.py` is the ONLY impl.
- [x] **NLEnSteps = verbatim ROW count** (24 rows 0.5→3.375), not interval endpoints.
- [x] **nbnd ≥ NLBands_top** (validated; warns below +10). Control used 100 for top 80.
- [x] **SCF density grid stays sym-ON automatic `6 3 6`; only nscf sets `nosym/noinv`.** A
      **separate** `scf_density_grid` field — NOT derived from the SHG grid (critique #7).
- [x] **TD-SEX `ndb.em1s` must be on `/cluster/shared`**, not volatile `/scratch` — refused at config.

---

## 4. v4 Materials Campaign Engine — design (as built)

### 4.1 Home directory

**`python/matclaw_campaign/` — a NEW top-level Python package in THIS repo.** `docs/` is
content/scratch (not importable/tested/staged); `container/skills/materials/` is markdown-only
(`SKILL.md` prompt guides). The engine is real Python that must (a) be import-testable on the
host with **zero cluster access**, (b) pack into the agent image, (c) become an MCP server +
SKILL.md later. It follows the in-repo schema precedent (`container/agent-runner/src/schemas/
matclaw_v2.py`), slots into `container/build.sh stage_matclaw_v2_python` with one extra
`cp -a`, and lands at `/opt/matclaw-v2-python/matclaw_campaign` (already on PYTHONPATH) — no
cross-repo `BEEFCAKE_SWARM_DIR` dependency.

### 4.2 Module layout (as built)

```
python/
├── pyproject.toml                 # requires-python ">=3.11"; ruff + pytest + coverage;
│                                  # [project.scripts] campaign = "matclaw_campaign.cli:main"
├── conftest.py                    # puts python/ on sys.path for tests
├── matclaw_campaign/
│   ├── __init__.py
│   ├── constants.py               # single-sourced CHI const, EG_I/EG_D/SHIFT, golden values
│   ├── structure.py               # the NbOCl2 cell + 8-atom coords, ONCE
│   ├── grid.py                    # C2-closed k-list + integer closure verifier; NEVER static
│   ├── mpi.py                     # transport / filesystem / NL_CPU / launcher by node count
│   ├── chi.py                     # THE canonical chi reader: cols->complex->pm/V; field->labels
│   ├── config.py                  # CampaignConfig (dataclass) — the single source of truth + validators
│   ├── templates.py               # deck renderers (.in via f-string; sbatch via @NAME@ subst)
│   ├── presets.py                 # control | chi_yyy_ladder | tensor_x | tensor_z | tdsex | refine_peak
│   ├── emit.py                    # one-shot: CampaignConfig -> staged input dir (all artifacts)
│   ├── validate.py                # dry-run: bash -n + closure re-verify + NL_CPU/exclude/gres/em1s
│   ├── verdict.py                 # host-side C2-selection / k-convergence verdict
│   ├── analyze.py                 # run-dir analyzer (chi tables + figures; numpy/matplotlib lazy)
│   └── cli.py                     # `campaign` console script
└── tests/                         # test_grid, test_chi, test_config, test_mpi, test_emit, test_sbatch_syntax
```

### 4.3 `CampaignConfig` parameter set (as built)

One **pydantic v2 model** is the single source of truth; everything (paths, prefixes, k-count,
job names) derives from it so nothing can desync. (pydantic for parity with the v2 schemas — see §9.)

```
CampaignConfig:
  # --- identity / grid ---
  grid: (N1, N2, N3)                # VALIDATOR: N1 == N2 (C2-closure); N3 free
  tag: str|None                     # cosmetic; default N1_N2_N3
  prefix_override / run_name_override   # control preset pins NbOCl2_c2 / shg_c2closed
  scf_density_grid: (6, 3, 6)       # FIXED sym-ON automatic density grid, NOT derived from the SHG grid
  nbnd: int = 200                   # VALIDATOR: nbnd >= NLBands top (warns below +10)
  # --- runlevel / campaign mode ---
  mode: artifact-control | k-convergence ; prev_run_dir: path|None
  # --- physics (nl.in) ---
  nl_bands: (55, 80) ; field_dir: y|x|z
  scissor: 1.035 | None  XOR  gfnqpdb: bool   # exactly one QP source
  freq_range: (0.5, 3.5) ; freq_steps: 24     # NLEnSteps = ROW count (verbatim)
  nlstep 0.01 ; nltime -1 ; nldamping 0.2 ; correlation: IPA | SEX (=> CRANKNIC + em1s + collisions)
  # --- ypp ---  xorder 4 ; etstpsrt 300 ; enrngert (0,8) ; dampmode NONE
  # --- gap constants (single-sourced) ---
  EG_I: 1.851 ; EG_D: 1.921 ; SHIFT: 1.025   # canonical; analyze.py's 1.93 was a rounding bug
  # --- cluster / parallelism ---
  nodes: 2 ; ntasks_per_node: 32    # derives NL_CPU (product==ntasks, freq-first)
  exclude: ("vasp-02",)             # VALIDATOR: nodes <= usable-after-exclude (the coupling trap)
  overlap_reuse_from / em1s_path / walltime
  # --- paths (centralized; the bare-metal rebuild moves these in one place) ---
  qe_pwx, yambo_bin_dir, nvhpc_root, ompi_subpath, petsc_slepc_libs, pseudo_dir,
  scratch_root, shared_root, env_script
  # derived: prefix "NbOCl2_g{N1}_{N2}_{N3}" (separator-joined; NOT bare concat g12129 — ambiguous);
  #          run_name, n_kpoints, nl_cpu, integrator, shared_dir, component_labels
```

### 4.4 CLI

`campaign` console script, host-runnable, cluster-free, dry-run-first:

```
campaign plan     <preset> --grid 9 9 9            # resolve -> CampaignConfig (print/validate)
campaign stage    <preset> --grid 9 9 9 -o <dir>   # emit ALL artifacts into <dir>
campaign dry-run  <dir>                            # bash -n sbatch + closure re-verify + validators
campaign analyze  --run-dir <dir> [--figures DIR]  # chi tables + figures from a run dir (not ~)
campaign verdict  --order2 <file> --field y [--prev <file>]   # C2-selection / k-convergence
campaign status   --calc-id <id>                   # single-shot SchedulerJobState guidance (no block loop)
```

### 4.5 Artifacts emitted (one shot from one input)

`inputs/{scf.in (sym-ON automatic density), nscf.in (nosym/noinv programmatic C₂-closed
k-list), setup.in, nl.in, ppnl.in}` · `01_dft.sbatch` (env wrapper, shmem, gres, multi-cond
gate, computed k-count) · `02_shg.sbatch` (IB, gres, `--exclude`, derived NL_CPU, single
canonical χ table + mode-selected verdict) · `campaign_config.json` · `STAGE.md` (the exact
rsync+sbatch launch lines). All of job-name/outdir/prefix/`W`/`SH` derive from the grid → they
cannot desync.

### 4.6 How the gotchas are baked in (mechanism)

- **C₂-closure** → `config.py` validator + `grid.py` integer verifier; static lists impossible.
- **`set +u/-u` wrapper, `r*setup` glob** → fixed text in the sbatch templates (path is config).
- **`--gres` always** → fixed in both sbatch templates.
- **MPI transport + filesystem + NL_CPU + launcher** → `mpi.py` selectors keyed on `nodes`.
- **k-count computed** → templates interpolate `N1*N2*N3` in the gate AND the echo.
- **χ convention** → `chi.py` is the *only* implementation; analysis + the generated verdict use it.
- **exclude→nodes→NL_CPU** → coupled atomically in `config.__post_init__`.

### 4.7 Test strategy (as built — 49 tests, ruff-clean)

- **Golden-file against the validated control deck.** `control` preset reproduces
  `control_c2closed/{scf,setup,nl,ppnl}.in` (semantic equality) + a 216-k C₂-closed nscf
  k-list identical to `nscf_666.in`. `test_emit.py`, `test_grid.py`.
- **χ golden value.** `test_chi.py` parses `result_order_2.dat` → **peak |χ_yyy| = 101.56 pm/V
  @ 2.75 eV, max |χ_xyy| ≈ 0.066 pm/V**, 24 rows — locks the convention + the artifact collapse.
- **`bash -n`** on every emitted sbatch across all presets (`test_sbatch_syntax.py`).
- **Validators** (`test_config.py`): N1≠N2 rejected, exclude→nodes coupling, scissor XOR gfnqpdb,
  nbnd, em1s-on-shared, distinct prefixes for 12×12×9 vs 12×12×12, scf_density_grid independence.
- **Dry-run is first-class** — every stage produces an independently validatable input set with
  ZERO compute.

### 4.8 Execution-locality compliance (hard constraint)

The engine is **codegen/orchestration only**. It NEVER subprocesses a solver — the regex of
blocked binaries lives in `container/agent-runner/src/engines/claude.ts` `findHeavyCompute`
(function `:281-295`, regex literal `:290-292`) and the `TOOL_USE_POLICY` rule-6 EXECUTION
LOCALITY (`:204`). Submission is the agent's job via `mcp__jobflow_remote__submit_flow`. The
only subprocess in the whole package is `bash -n` (syntax check, no execution) in `validate.py`;
`chi.py`/`analyze.py` read files only. Polling is single-shot (no foreground `sleep>120s`;
`findLongSleep` `:298`).

### 4.9 Packaging

`container/build.sh` `stage_matclaw_v2_python` gains an existence-gated
`cp -a python/matclaw_campaign` → COPYed to `/opt/matclaw-v2-python` (already on PYTHONPATH) →
imports as `matclaw_campaign` in-container, no PYTHONPATH edit. Takes effect on the next image
build. The agent-facing `container/skills/materials/campaign/SKILL.md` mandates `campaign
dry-run` before submit and reiterates EXECUTION LOCALITY.

---

## 5. Staged next-run specs

All C₂-closed (N1==N2). RT cost ∝ total k (dynamical Berry phase per step; k-parallel does not
offset). Baselines: 6×6×6 = 216 k (control, ~3–4 h on 3-node IB); the k-converged but
*non*-closed 9×4×9 = 324 k took **14h49m** on 3-node IB. All six are staged + dry-run-validated
under `docs/nbocl2/staged/`.

| Run | grid | k-count | RT × vs 216-k | Est. wall (2-node IB) | Notes |
|---|---|---|---|---|---|
| **9×9×6 probe** | 9×9×6 | 486 | ×2.25 | ~probe | c-axis-sparsity probe FIRST (vdW) |
| **9×9×9** | 9×9×9 | 729 | ×3.38 | (≈2.25× the 9×4×9) | START HERE |
| **12×12×9** | 12×12×9 | 1296 | ×6.0 | multi-day | only if 9×9×9 still climbing |

> RESUME.md's older "9×9×9 ≈ 2.3× the 6×6×6 RT" conflated baselines; **vs the 216-k control it
> is ×3.38** (×6.75 vs the 108-k 6×3×6). Use the k-proportional figure.

**One launch command each** (engine form; gate each grid on ≤10% successive peak plateau):

```bash
campaign stage chi_yyy_ladder --grid 9 9 6 -o staged/ladder_9x9x6 && campaign dry-run staged/ladder_9x9x6
campaign stage chi_yyy_ladder --grid 9 9 9 -o staged/ladder_9x9x9
campaign stage chi_yyy_ladder --grid 12 12 9 -o staged/ladder_12x12x9
campaign stage tensor_x --grid 9 9 9 --overlap-reuse <conv9x9x9_shared> -o staged/tensor_x_9x9x9
campaign stage tensor_z --grid 9 9 9 --overlap-reuse <conv9x9x9_shared> -o staged/tensor_z_9x9x9
campaign stage tdsex --grid 6 6 6 --em1s /cluster/shared/.../ndb.em1s -o staged/tdsex_6x6x6
```

**On-paper optimization defaults baked into presets:** `nbnd=200`; `--exclude=vasp-02` +
2-node IB + `NL_CPU` derived; N3-sparse `9×9×6` cost lever; overlap/db reuse when only
`Field1_Dir`/`NLEnRange`/`correlation` change; **`refine_peak`** densifies AROUND THE MEASURED
PEAK (~2.75 eV, read from `prev_run_dir`; never a hardcoded 1.8–2.8 eV window which would clip
it); **GfnQPdb** (full QP) for production tensor + TD-SEX; **SVD/LSF extraction** + **coarser
TD-SEX grid** as fold-ins (§6).

**Tensor-component caveat (real physics):** a *pure* single-axis field yields only the
`(·,field²)` triple; the lone C₂-allowed one is the **y**-cartesian component (x-field → χ_yxx
= d21; z-field → χ_yzz = d23), and χ_x··/χ_z·· must collapse to ~0 (a closure check). The
genuinely bulk-only **d14/d25/d36** (χ_xyz/χ_yxz/χ_zxy, which monolayer C₂v forbids) are
**mixed-field** — a pure-axis scan does NOT produce them; they need a diagonal/combined-field
(e.g. x+z) run (a future `tensor_diag` preset). RESUME's earlier "field x → the bulk-only
d-elements" overstated this.

**TD-SEX prerequisite (biggest staging risk):** needs `ndb.em1s` (static screening), currently
on node-local/volatile `vasp-02:/scratch/bse_par/ndb.em1s`. **Promote em1s (and ndb.QP/ndb.BS)
to `/cluster/shared` on resume** before the ~24–33 h run — the engine's config *refuses* a
`/scratch` em1s path (precheck).

---

## 6. Literature / SOTA verdict

**The core methodology is sound and current.** RT dynamical Berry-phase (Attaccalite & Grüning,
**PRB 88, 235113 (2013)** / arXiv:1309.4012) correctly applied; the Ye et al. benchmark (Nat.
Commun. 14, 5911, 2023; NOPSS + HSE06 scissor, exciton-free, χ_yyy ~160 pm/V @ 2.4 eV) is
accurately characterized. C₂-closed convergence **sound**; one-SAVE-per-field-direction reuse
**sound**; IPA→excitonic gap **real and important** (Ding, JPCL 15, 7191 (2024): NbOCl₂ SHG is
exciton-*dominated* → TD-SEX will *shift* peaks, not just rescale).

**Two cautions + one correction:**
- **Caution (convergence):** the 6×6×6 χ_yyy (101.6 pm/V) is NOT converged; the 9×9×9 →
  12×12×9 ladder is the right fix. Ye needed a dense in-plane mesh → plan ≥12 in-plane before
  quoting an absolute magnitude.
- **Revise to GfnQPdb (production tensor + TD-SEX):** the rigid scissor under-corrects off-edge
  (the campaign's own ndb.QP: mean valence −0.53 / conduction +0.82 eV), exactly where the
  two-photon p→d peak at 2.75 eV lives. `GfnQPdb='E < SAVE/ndb.QP'` is native + nearly free.
- **Citation correction:** "Grüning-Sangalli-Attaccalite PRB 94, 035149 (2016)" is *Dielectrics
  in a TD field*, NOT the TD-SEX-SHG paper. Correct anchor: Attaccalite & Grüning PRB 88,
  235113 (2013) (introduces the screened-exchange operator) + the application arXiv:1310.7459.

**Newer/cheaper methods — fold in (same yambo lineage, no chain change):**
1. **SVD/LSF signal-processing extraction** (Pionteck/Grüning/Sanna/Attaccalite, SciPost Phys.
   19, 129 (2025), arXiv:2503.07095): ~**×26** less RT time vs discrete-FT. Highest-value.
2. **Coarser k-mesh for TD-SEX than IPA** (same paper): the excitonic kernel smooths the
   response → SEX converges on a coarser C₂-closed grid. Decouple from the IPA ladder.
3. **GfnQPdb full-QP import** — see above.

**Do NOT fold in now:** LSEX fast-screen (unreliable for localized Nb-d excitons); Floquet NLO
(test on the cheap control first); Wannier-interpolated quadratic photoresponse (needs
re-wannierizing SOC bands + weaker kernel); diagrammatic exciton-coupling (interpretation only).

---

## 7. Prioritized consolidation plan — DONE (P0–P2) / deferred (P3)

- [x] **P0** Scaffold `python/` + `matclaw_campaign/`; `CampaignConfig` + validators; `grid.py`
  (port make_grid + closure verifier, never static); `chi.py` canonical reader + golden test;
  `templates.py` + `emit.py` (all gotchas baked in); `mpi.py` selectors + test.
- [x] **P1** Golden-file `control` ≈ checked-in deck + `bash -n` on every sbatch; `verdict.py`
  (artifact-control / k-convergence); `presets.py` + the `campaign` CLI; field-direction labels
  + tensor caveat; corrected the RESUME/synthesis docs (d14/d25/d36 mixed-field + PRB cite).
- [x] **P2** `analyze.py` takes a run-dir; gap consts single-sourced; wired into `container/
  build.sh`; fold-in defaults (GfnQPdb production, overlap-reuse, coarser-TD-SEX/SVD noted).
- [x] **P3 (partial)** `container/skills/materials/campaign/SKILL.md` (markdown; mandates
  dry-run-validate before submit; reiterates EXECUTION LOCALITY).
- [ ] **P3 (deferred)** `campaign_mcp.py` FastMCP server + one `integrations.ts` row; the
  `tensor_diag` mixed-field preset; the SVD/LSF emission path (validate the ×26 on the cluster).

> Branch hygiene: land on `dev` per CLAUDE.md; **never** add `Co-Authored-By`.

---

## 8. "Needs cluster" deferral list

Everything below is blocked until the cluster frees. The engine work is fully done **without** any of these.

- **Promote node-local dbs to `/cluster/shared`** (first concrete cluster action on resume):
  `ndb.em1s` (vasp-02:/scratch/bse_par), `ndb.QP` (vasp-01:/scratch/gw_rung_200b_8Ry_c8),
  `ndb.BS`. De-risks TD-SEX before the long run.
- **Run the χ_yyy ladder** (9×9×6 probe → 9×9×9 → 12×12×9), gating each on the ≤10% plateau.
- **Full χ⁽²⁾ tensor** (x/z-field re-solves reusing the converged SAVE; + a diagonal-field
  `tensor_diag` for d14/d25/d36).
- **Excitonic TD-SEX** (collisions `yambo_rt -e -v h+sex` → nloptics SEX/CRANKNIC/GfnQPdb),
  ideally on a coarser C₂-closed grid than the IPA ladder.
- **Regenerate `ndb.em1s`** via a BSE/em1s run on the matching C₂-closed grid if `/scratch` was cleaned.
- **SVD/LSF + GfnQPdb validation runs** — the engine *wiring* is host-side; confirming the ×26
  speedup and the QP-vs-scissor shift requires the cluster.

---

## 9. Implementation notes & corrections (what was built + how the review defects were resolved)

The engine is `python/matclaw_campaign/`. **`CampaignConfig` is a pydantic v2 model** (parity
with the v2 schemas in `matclaw_v2.py` + the wrappers; pydantic ships in the in-image
mace-gpu/agent env). Everything else is stdlib: f-string/placeholder templates (no jinja2),
a pure-Python χ reader; numpy/matplotlib are used only by `analyze.py` (figures) and imported
lazily. `pydantic.ValidationError` subclasses `ValueError`, so callers catch `ValueError`
uniformly. 49 tests pass on both host interpreters; ruff clean.

**Adversarial-review defects, resolved in code (each has a regression test):**

| # | Defect (in the design above) | Resolution |
|---|---|---|
| 1 | `NbOCl2_g{tag}` bare concat → `g12129` ambiguous | `config.prefix` = `NbOCl2_g{N1}_{N2}_{N3}`; `tag` cosmetic. `test_config.test_prefix_unambiguous_for_two_digit_axes` |
| 2 | `NLEnSteps` interval vs row count | passed through verbatim; `chi.read_order` parses exactly 24 rows. `test_chi.test_reads_exactly_24_frequency_rows` |
| 3 | `refine_peak` window clips the 2.75 eV peak | `presets.refine_peak` centers on the measured peak from `prev_run_dir` (fallback 2.75) |
| 4 | mpirun flags differ per stage/runlevel | `mpi.launcher(...)`. `test_mpi.test_launcher_per_runlevel` |
| 5 | EG_D 1.92 vs 1.93 vs 1.921 | single-sourced to 1.851 / 1.921 / 1.025 in `constants.py`. `test_config.test_gap_constants_single_sourced` |
| 6 | exclude→nodes→NL_CPU not coupled | `config.__post_init__` rejects `nodes>usable`; `nl_cpu` derived. `test_config.test_exclude_nodes_nlcpu_coupling` |
| 7 | no separate SCF density grid | `scf_density_grid=(6,3,6)`, independent. `test_config.test_scf_density_grid_independent_of_shg_grid` |
| 8 | literal `216` in gate AND echo | both interpolate `N1*N2*N3`. `test_emit.test_kcount_is_computed_not_literal` |
| 9 | GfnQPdb default ambiguity | ladder=scissor (comparable), tensor_*/tdsex=GfnQPdb. `presets.py` + `test_emit` |
| 10 | em1s on volatile `/scratch` | config rejects non-`/cluster/shared` em1s. `test_config.test_sex_requires_em1s_on_shared` |
| 11 | could the engine run a solver? | codegen-only; `validate.py` `bash -n` is the sole subprocess. `test_sbatch_syntax` |

**Recovery note (2026-06-20):** during the adversarial-verify step a write-capable workflow
agent ran a stray `git clean`-class command that deleted the (untracked) `docs/nbocl2/` tree and
`python/matclaw_campaign/*.py`. Everything was reconstructed from the session context + the
intact host cache `~/NbOCl2_analysis/` (figures, `gc66/order_2`=`result_order_2.dat`), re-verified
green, and backed up to `~/v4prep-backup/`. **These trees are still untracked — commit them.**
