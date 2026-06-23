"""`campaign` console script — host-runnable, cluster-free, dry-run-first.

  campaign plan     <preset> --grid 9 9 9            # resolve + validate a config (print JSON)
  campaign stage    <preset> --grid 9 9 9 -o run_999 # emit ALL artifacts into a dir
  campaign dry-run  <dir>                            # bash -n + closure re-verify + validators
  campaign analyze  --run-dir <dir> [--figures DIR]  # chi tables (+ figures) from a run dir
  campaign verdict  --order2 <file> --field y [--prev <file>]   # C2-selection / k-convergence
  campaign status   --calc-id <id>                   # single-shot guidance (no block loop)

NEVER executes a solver; `dry-run` runs only `bash -n` (syntax check).
"""

from __future__ import annotations

import argparse
import json
import sys

from matclaw_campaign import emit, presets, validate, verdict


def _build_config(preset: str, a: argparse.Namespace):
    over: dict = {}
    if getattr(a, "tag", None):
        over["tag"] = a.tag
    if getattr(a, "nbnd", None):
        over["nbnd"] = a.nbnd
    if getattr(a, "nodes", None):
        over["nodes"] = a.nodes
    if preset == "control":
        return presets.control(**over)
    grid = tuple(a.grid)
    if preset == "chi_yyy_ladder":
        return presets.chi_yyy_ladder(grid, prev_run_dir=a.prev_run_dir, gfnqpdb=a.gfnqpdb, **over)
    if preset == "tensor_x":
        return presets.tensor_x(grid, overlap_reuse_from=a.overlap_reuse, **over)
    if preset == "tensor_z":
        return presets.tensor_z(grid, overlap_reuse_from=a.overlap_reuse, **over)
    if preset == "tdsex":
        if not a.em1s:
            sys.exit("tdsex requires --em1s <ndb.em1s path on /cluster/shared>")
        return presets.tdsex(grid, em1s_path=a.em1s, prev_run_dir=a.prev_run_dir, **over)
    if preset == "refine_peak":
        if not a.prev_run_dir:
            sys.exit("refine_peak requires --prev-run-dir (to center the dense window on the measured peak)")
        return presets.refine_peak(grid, prev_run_dir=a.prev_run_dir, **over)
    sys.exit(f"unknown preset {preset!r}; choose from {sorted(presets.PRESETS)}")


def _add_preset_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("preset", choices=sorted(presets.PRESETS))
    p.add_argument("--grid", nargs=3, type=int, metavar=("N1", "N2", "N3"),
                   help="C2-closed grid; N1 must equal N2 (omit for the fixed-6x6x6 control)")
    p.add_argument("--tag", help="cosmetic tag (default: N1_N2_N3)")
    p.add_argument("--nbnd", type=int)
    p.add_argument("--nodes", type=int)
    p.add_argument("--gfnqpdb", action="store_true", help="use full QP db instead of rigid scissor")
    p.add_argument("--prev-run-dir", dest="prev_run_dir", help="prior rung's run dir (k-convergence / refine_peak)")
    p.add_argument("--overlap-reuse", dest="overlap_reuse", help="prior converged run dir to reuse SAVE/overlaps")
    p.add_argument("--em1s", help="ndb.em1s path (TD-SEX; must be on /cluster/shared)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="campaign", description="NbOCl2 SHG Materials Campaign Engine")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pp = sub.add_parser("plan", help="resolve + validate a config")
    _add_preset_args(pp)

    ps = sub.add_parser("stage", help="emit all artifacts into a dir")
    _add_preset_args(ps)
    ps.add_argument("-o", "--out", required=True, help="output staging dir")

    pd = sub.add_parser("dry-run", help="validate a staged dir (no compute)")
    pd.add_argument("dir")

    pa = sub.add_parser("analyze", help="chi tables (+ figures) from a run dir")
    pa.add_argument("--run-dir", required=True)
    pa.add_argument("--field", default="y", choices=["x", "y", "z"])
    pa.add_argument("--figures", help="output dir for figures (omit to print numbers only)")

    pv = sub.add_parser("verdict", help="C2-selection / k-convergence verdict from an order_2 file")
    pv.add_argument("--order2", required=True)
    pv.add_argument("--field", default="y", choices=["x", "y", "z"])
    pv.add_argument("--prev", help="prior order_2 file -> k-convergence mode")

    pst = sub.add_parser("status", help="single-shot status guidance (no block loop)")
    pst.add_argument("--calc-id")

    a = ap.parse_args(argv)

    if a.cmd in ("plan", "stage"):
        if a.preset != "control" and not a.grid:
            ap.error(f"preset {a.preset} requires --grid N1 N2 N3")
        cfg = _build_config(a.preset, a)
        if a.cmd == "plan":
            print(json.dumps(emit.config_dict(cfg), indent=2))
            for w in cfg.warnings:
                print(f"WARNING: {w}", file=sys.stderr)
            return 0
        manifest = emit.stage(cfg, a.out)
        print(json.dumps(manifest, indent=2))
        print(f"\nStaged -> {a.out}. Next: `campaign dry-run {a.out}` (then rsync + sbatch when the cluster frees).",
              file=sys.stderr)
        return 0

    if a.cmd == "dry-run":
        checks = validate.dry_run(a.dir)
        for c in checks:
            print(f"[{'PASS' if c.ok else 'FAIL'}] {c.name}: {c.detail}")
        ok = validate.all_ok(checks)
        print(f"\n=> {'ALL CHECKS PASSED — ready to stage to the cluster.' if ok else 'FAILURES — do NOT submit.'}")
        return 0 if ok else 1

    if a.cmd == "analyze":
        from matclaw_campaign import analyze
        print(json.dumps(analyze.chi_table(a.run_dir, a.field), indent=2))
        if a.figures:
            for p in analyze.make_figures(a.run_dir, a.figures, a.field):
                print(f"wrote {p}", file=sys.stderr)
        return 0

    if a.cmd == "verdict":
        if a.prev:
            v = verdict.k_convergence(a.order2, a.prev, a.field)
        else:
            v = verdict.c2_selection(a.order2, a.field)
        print(json.dumps(v.__dict__, indent=2))
        return 0

    if a.cmd == "status":
        print(json.dumps({
            "note": "Single-shot only. Poll SLURM via mcp__jobflow_remote (or `sacct/squeue` once); "
                    "NEVER a foreground sleep loop. See CLAUDE.md HPC monitoring policy.",
            "calc_id": a.calc_id,
        }, indent=2))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
