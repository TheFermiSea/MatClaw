"""Dry-run validation of a staged directory. The ONLY module that subprocesses
anything, and it runs exactly `bash -n` (syntax check — does NOT execute the
script, never launches a solver). Everything else is pure file inspection.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from matclaw_campaign import grid

# Solvers that must never appear as an *executed* command in our own code path.
# (They legitimately appear as text INSIDE the emitted sbatch; this guard is for
# the engine never running them — see test_sbatch_syntax / locality invariant.)
_SOLVER_RE = re.compile(r"(?:^|[\s;&|(/])(vasp_std|vasp_gam|vasp_ncl|vasp_gpu|pw\.x|ph\.x|lmp|raspa3)")


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


def bash_syntax_check(path: Path) -> Check:
    """`bash -n` — parse-only, no execution."""
    try:
        r = subprocess.run(
            ["bash", "-n", str(path)],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return Check(f"bash -n {path.name}", False, f"could not run bash -n: {e}")
    return Check(f"bash -n {path.name}", r.returncode == 0, (r.stderr or "ok").strip())


def dry_run(outdir: str | Path) -> list[Check]:
    """Validate a staged dir with ZERO compute. Returns ordered checks."""
    out = Path(outdir)
    checks: list[Check] = []

    cfg_path = out / "campaign_config.json"
    if not cfg_path.exists():
        return [Check("config present", False, "campaign_config.json missing — not a staged dir")]
    cfg = json.loads(cfg_path.read_text())
    n1, n2, n3 = cfg["grid"]

    # 1. C2-closure re-verified from the persisted grid (independent of emit).
    closed = (n1 == n2) and grid.is_c2_closed(n1, n2, n3)
    checks.append(Check("C2-closure (N1==N2)", closed, f"{n1}x{n2}x{n3} closed={closed}"))

    # 2. k-count in nscf matches N1*N2*N3.
    nscf = out / "inputs" / "nscf.in"
    if nscf.exists():
        m = re.search(r"K_POINTS crystal\s*\n\s*(\d+)", nscf.read_text())
        kc = int(m.group(1)) if m else -1
        checks.append(Check("nscf k-count == N1*N2*N3", kc == n1 * n2 * n3,
                            f"nscf={kc} expected={n1 * n2 * n3}"))

    # 3. NL_CPU product == total tasks (the exclude->nodes->NL_CPU coupling).
    nl = out / "inputs" / "nl.in"
    if nl.exists():
        m = re.search(r'NL_CPU=\s*"(\d+)\s+(\d+)"', nl.read_text())
        if m:
            prod = int(m.group(1)) * int(m.group(2))
            tt = cfg["_derived"]["total_tasks"]
            checks.append(Check("NL_CPU product == ntasks", prod == tt, f"{m.group(0)} prod={prod} tasks={tt}"))

    # 4. TD-SEX em1s must be on shared NFS, not volatile /scratch.
    if cfg.get("correlation") == "SEX":
        em = cfg.get("em1s_path") or ""
        on_shared = bool(em) and em.startswith(cfg["shared_root"])
        checks.append(Check("ndb.em1s on /cluster/shared", on_shared, f"em1s_path={em!r}"))

    # 5. bash -n both sbatch (syntax-only, no execution).
    for name in ("01_dft.sbatch", "02_shg.sbatch"):
        p = out / name
        if p.exists():
            checks.append(bash_syntax_check(p))

    # 6. multi-node SHG must carry --exclude and IB transport (cluster rules 2/4).
    shg = out / "02_shg.sbatch"
    if shg.exists():
        txt = shg.read_text()
        if cfg["nodes"] > 1:
            checks.append(Check("IB transport (multi-node)", "OMPI_MCA_pml=ucx" in txt and "self,vader" not in txt,
                                "ucx present, self,vader absent"))
            checks.append(Check("--exclude on multi-node", ("--exclude" in txt) == bool(cfg["exclude"]),
                                f"exclude={cfg['exclude']}"))
        checks.append(Check("--gres present", "--gres=gpu:v100s:1" in txt, "GPU-built binary needs gres even CPU-bound"))

    return checks


def all_ok(checks: list[Check]) -> bool:
    return all(c.ok for c in checks)
