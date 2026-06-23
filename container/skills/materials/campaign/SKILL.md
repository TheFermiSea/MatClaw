---
name: campaign
description: "Generate + stage the NbOCl2 many-body SHG pipeline (QE scf/nscf + yambo nloptics/ypp inputs + hardened two-stage SLURM scripts) from ONE config, with every hard-won gotcha (C2-closed N1=N2 grid, set+u around vasp-env.sh, r*setup glob, --gres for the GPU build, InfiniBand-vs-shmem by node count, exclude->nodes->NL_CPU coupling, (Im,Re)->Re+iIm chi convention) baked in. Use to prepare/launch a chi_yyy k-convergence rung, a full-tensor x/z re-solve, or the excitonic TD-SEX run. Codegen ONLY — never runs a solver. Always `campaign dry-run` before submitting."
---

# Materials Campaign Engine — NbOCl₂ GW→BSE→SHG input generation

## What this skill does

Wraps the `matclaw_campaign` Python package (`/opt/matclaw-v2-python/matclaw_campaign`, console
script `campaign`). It turns a one-line config (`preset` + `--grid`) into a complete, staged run
directory — `inputs/{scf,nscf,setup,nl,ppnl}.in` + `01_dft.sbatch` + `02_shg.sbatch` +
`campaign_config.json` + `STAGE.md` — so a new SHG run is **one command**, not the old
~6-coupled-hand-edits-across-two-sbatch ritual that silently desynced grids/paths/prefixes.

Every hard-won campaign gotcha is enforced at construction time or baked into the template:
C₂-closure (`N1==N2`, refuse otherwise — the χ_xyy artifact came from non-closed grids);
`set +u; source /opt/vasp-env.sh; set -u`; the `r*setup` (underscore) glob; `--gres=gpu:v100s:1`
even though yambo_nl RT is CPU-only; InfiniBand transport for multi-node (`ucx`/`mlx5_0:1`, never
`self,vader`); the **`--exclude=vasp-02` → 2-usable-nodes → `NL_CPU="16 4"` coupling**; computed
k-count (never a literal 216); the unified prefix; the `(Im,Re)→Re+i·Im`, `/2.38721e-9` pm/V,
fundamental-ℏω χ convention; and `ndb.em1s`-must-be-on-`/cluster/shared` for TD-SEX.

## When to use it

- Preparing/launching any NbOCl₂ SHG run: a χ_yyy k-convergence rung (`chi_yyy_ladder`), the full
  χ⁽²⁾ tensor (`tensor_x` / `tensor_z`), the excitonic spectrum (`tdsex`), or a peak refinement
  (`refine_peak`). Reproduce the validated artifact control with the `control` preset.
- Any time you would otherwise hand-edit `control_c2closed/*.sbatch` for a new grid/field — don't; use the engine.

## How to use it

```bash
campaign plan    chi_yyy_ladder --grid 9 9 9              # resolve + validate a config (prints JSON, no files)
campaign stage   chi_yyy_ladder --grid 9 9 9 -o run_999  # emit ALL artifacts into run_999/
campaign dry-run run_999                                 # MANDATORY pre-submit: bash -n + closure + validators
campaign analyze --run-dir run_999                       # chi tables (+ --figures DIR) from a completed run
campaign verdict --order2 <o-nl...order_2> --field y [--prev <prior order_2>]   # C2-selection / k-convergence
```
Presets: `control`, `chi_yyy_ladder`, `tensor_x`, `tensor_z`, `tdsex` (needs `--em1s <path on /cluster/shared>`),
`refine_peak` (needs `--prev-run-dir`). Pre-staged next-runs live in `docs/nbocl2/staged/` (each has its own `STAGE.md`).

## Hard rules (do not violate)

1. **EXECUTION LOCALITY.** This engine and this container only **generate + stage + analyze**.
   NEVER run `pw.x`/`vasp_*`/`yambo*`/`lmp`/`raspa3` here (the PreToolUse guard blocks them).
   Compute goes to SLURM via `mcp__jobflow_remote__submit_flow` or an `sbatch` on the cluster.
2. **Always `campaign dry-run <dir>` before any submit** (it is `bash -n` + closure re-verify +
   NL_CPU/exclude/gres/em1s checks — zero compute). Compose with the `dry-run-validate` skill for the VASP tier.
3. **Never edit the emitted decks by hand** to change a grid/field/node count — re-run `campaign stage`
   with new flags so the coupled invariants (closure, k-count, NL_CPU, prefix) stay consistent.
4. **Monitoring is single-shot** (`campaign status`, one `squeue`/`sacct`) — never a foreground `sleep` loop
   (see CLAUDE.md HPC monitoring policy).
