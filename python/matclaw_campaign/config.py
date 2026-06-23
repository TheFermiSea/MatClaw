"""CampaignConfig — the single source of truth. Everything (paths, prefixes,
k-count, NL_CPU, job names) derives from it, so nothing can desync.

A pydantic v2 model (parity with the v2 schemas in container/agent-runner/src/
schemas/matclaw_v2.py and the matclaw_wrappers). All the campaign's hard-won
invariants are enforced here at construction time:
  - C2-closure (N1==N2) — refuse to build a symmetry-broken grid;
  - exclude -> usable-nodes -> NL_CPU coupling (the subtlest trap, critique #6);
  - rigid scissor XOR full-QP (GfnQPdb) — mutually exclusive QP source;
  - nbnd >= NLBands top;
  - separate scf_density_grid (fixed 6x3x6 automatic), NOT derived from the SHG grid;
  - TD-SEX (correlation=SEX) requires ndb.em1s on /cluster/shared, not /scratch.

Validation errors raise pydantic.ValidationError (a subclass of ValueError), so
callers can catch ValueError uniformly.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, PrivateAttr, field_validator, model_validator

from matclaw_campaign import constants, grid, mpi


class CampaignConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # --- identity / grid ---
    grid: tuple[int, int, int]                       # (N1, N2, N3); VALIDATOR N1==N2
    tag: str | None = None                           # cosmetic; defaults to N1_N2_N3
    prefix_override: str | None = None               # control preset pins "NbOCl2_c2"
    run_name_override: str | None = None             # control preset pins "shg_c2closed"
    scf_density_grid: tuple[int, int, int] = (6, 3, 6)  # fixed sym-ON automatic density grid
    nbnd: int = 200                                  # ladder default (control=100)

    # --- runlevel / campaign mode ---
    mode: str = "k-convergence"                      # artifact-control | k-convergence
    prev_run_dir: str | None = None                  # k-convergence baseline source

    # --- physics (nl.in) ---
    nl_bands: tuple[int, int] = (55, 80)             # SOC degeneracy pairs (locked)
    field_dir: str = "y"                             # x|y|z -> Field1_Dir + labels
    scissor: float | None = 1.035                    # rigid GfnQP_E; XOR gfnqpdb
    gfnqpdb: bool = False                            # True -> GfnQPdb="E < SAVE/ndb.QP"
    freq_range: tuple[float, float] = (0.5, 3.5)     # eV (NLEnRange)
    freq_steps: int = 24                             # NLEnSteps = ROW COUNT (verbatim, not intervals)
    nlstep: float = 0.01                             # fs
    nltime: float = -1.0                             # fs (-1 = auto)
    nldamping: float = 0.2                           # eV
    correlation: str = "IPA"                         # IPA | SEX (SEX => CRANKNIC + em1s + collisions)

    # --- ypp (ppnl.in) ---
    xorder: int = 4
    etstpsrt: int = 300
    enrngert: tuple[float, float] = (0.0, 8.0)
    dampmode: str = "NONE"

    # --- gap constants (single-sourced) ---
    eg_i: float = constants.EG_I
    eg_d: float = constants.EG_D
    shift: float = constants.SHIFT

    # --- cluster / parallelism ---
    nodes: int = 2
    ntasks_per_node: int = 32
    exclude: tuple[str, ...] = (constants.SLOW_NODE,)
    overlap_reuse_from: str | None = None            # reuse prior SAVE+ndb.Overlap* (x/z re-solve)
    em1s_path: str | None = None                     # TD-SEX static screening (must be on shared)
    walltime: str = "12:00:00"

    # --- paths (centralized; the bare-metal rebuild moves these in one place) ---
    qe_pwx: str = "/opt/qe-7.3.1/build_nvhpc/bin/pw.x"
    yambo_bin_dir: str = "/cluster/shared/matclaw/yambo-5.3.0-full/bin"
    nvhpc_root: str = "/opt/nvidia/hpc_sdk/Linux_x86_64/24.11"
    ompi_subpath: str = "comm_libs/12.6/openmpi4/openmpi-4.1.5"
    petsc_slepc_libs: tuple[str, ...] = (
        "/cluster/shared/matclaw/petsc-slepc/petsc/lib",
        "/cluster/shared/matclaw/petsc-slepc/slepc/lib",
    )
    pseudo_dir: str = "/home/brian/pseudo_dojo_fr04/"
    scratch_root: str = "/scratch"
    shared_root: str = "/cluster/shared/matclaw"
    env_script: str = "/opt/vasp-env.sh"

    _warnings: list[str] = PrivateAttr(default_factory=list)

    # ------------------------------------------------------------------ #
    @field_validator("field_dir", mode="before")
    @classmethod
    def _lower_field(cls, v: str) -> str:
        return v.lower() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _validate(self) -> CampaignConfig:
        n1, n2, n3 = self.grid
        # C2-closure (the non-negotiable invariant).
        if n1 != n2:
            raise ValueError(
                f"grid {n1}x{n2}x{n3}: N1 must equal N2 for C2-closure (the C2||y "
                "op swaps in-plane axes 1<->2). N1!=N2 resurrects the chi_xyy artifact."
            )
        if not grid.is_c2_closed(n1, n2, n3):
            raise ValueError(f"grid {n1}x{n2}x{n3} fails the integer C2-closure check")

        if self.field_dir not in ("x", "y", "z"):
            raise ValueError(f"field_dir must be x|y|z, got {self.field_dir!r}")

        # nbnd vs NLBands top
        if self.nbnd < self.nl_bands[1]:
            raise ValueError(
                f"nbnd={self.nbnd} < NLBands top={self.nl_bands[1]} (bands not converged)"
            )
        if self.nbnd < self.nl_bands[1] + 10:
            self._warnings.append(
                f"nbnd={self.nbnd} is < NLBands_top+10; control used 100 for top 80, "
                "production SAVE used 200 — confirm band convergence."
            )

        # QP source: rigid scissor XOR full-QP db (exactly one).
        if self.gfnqpdb and self.scissor is not None:
            raise ValueError("scissor and gfnqpdb are mutually exclusive — set scissor=None for GfnQPdb")
        if not self.gfnqpdb and self.scissor is None:
            raise ValueError("must set either a rigid scissor (GfnQP_E) or gfnqpdb=True")

        # correlation / integrator
        if self.correlation not in ("IPA", "SEX"):
            raise ValueError("correlation must be IPA or SEX")
        if self.correlation == "SEX":
            if not self.gfnqpdb:
                raise ValueError("TD-SEX should use the full QP db (set gfnqpdb=True, scissor=None)")
            self._check_em1s()

        if self.mode not in ("artifact-control", "k-convergence"):
            raise ValueError("mode must be artifact-control or k-convergence")

        # exclude -> usable-nodes -> NL_CPU coupling (critique #6).
        excluded_cluster = [e for e in self.exclude if e in constants.CLUSTER_NODES]
        usable = len(constants.CLUSTER_NODES) - len(excluded_cluster)
        if self.nodes < 1:
            raise ValueError("nodes must be >= 1")
        if self.nodes > usable:
            raise ValueError(
                f"nodes={self.nodes} but only {usable} usable after excluding "
                f"{excluded_cluster}: a --nodes>{usable} job that excludes those nodes "
                "would never schedule / would over-subscribe NL_CPU. Drop nodes or the exclude."
            )
        _ = self.nl_cpu  # asserts product == total tasks

        if self.em1s_path and self.correlation != "SEX":
            self._check_em1s()
        return self

    def _check_em1s(self) -> None:
        if not self.em1s_path:
            raise ValueError("correlation=SEX requires em1s_path (static screening ndb.em1s)")
        if not self.em1s_path.startswith(self.shared_root):
            raise ValueError(
                f"ndb.em1s must live on shared NFS ({self.shared_root}), not volatile "
                f"node-local /scratch: got {self.em1s_path!r}. Promote it before the run."
            )

    # ----------------------------- derived ---------------------------- #
    @property
    def grid_str(self) -> str:
        return "_".join(str(n) for n in self.grid)

    @property
    def grid_label(self) -> str:
        return "x".join(str(n) for n in self.grid)

    @property
    def n_kpoints(self) -> int:
        return grid.n_kpoints(*self.grid)

    @property
    def prefix(self) -> str:
        """Unambiguous, separator-joined prefix (critique #1: bare concat
        'g12129' is ambiguous). control preset pins NbOCl2_c2."""
        return self.prefix_override or f"NbOCl2_g{self.grid_str}"

    @property
    def run_name(self) -> str:
        return self.run_name_override or f"shg_g{self.grid_str}"

    @property
    def total_tasks(self) -> int:
        return self.nodes * self.ntasks_per_node

    @property
    def nl_cpu(self) -> str:
        return mpi.derive_nl_cpu(self.total_tasks, self.freq_steps)

    @property
    def integrator(self) -> str:
        return "CRANKNIC" if self.correlation == "SEX" else "INVINT"

    @property
    def shared_dir(self) -> str:
        return f"{self.shared_root}/{self.run_name}"

    @property
    def scratch_dir(self) -> str:
        return f"{self.scratch_root}/{self.run_name}"

    def field_vector(self) -> tuple[float, float, float]:
        return {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}[self.field_dir]

    def component_labels(self) -> tuple[str, str, str]:
        from matclaw_campaign import chi
        return chi.component_labels(self.field_dir)

    @property
    def warnings(self) -> list[str]:
        return list(self._warnings)
