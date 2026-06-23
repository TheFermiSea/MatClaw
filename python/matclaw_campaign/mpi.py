"""MPI transport / filesystem / NL_CPU / launcher selectors keyed on node count.

The single subtlest correctness trap (v4-prep-analysis.md critique #6): node
count, the InfiniBand-vs-shmem transport, the work filesystem, the NL_CPU
product, AND the mpirun launch flags are all COUPLED. The checked-in control
runs 3 nodes WITH vasp-02 (NL_CPU="24 4"=96); the production path EXCLUDES
vasp-02 -> only 2 usable nodes -> must drop to 2 nodes / NL_CPU="16 4"=64.
Adding --exclude=vasp-02 to a --nodes=3/96-task job FAILS at runtime. This
module derives all of them together so they cannot diverge.

Cluster rule 2: self,vader is shmem-only and CANNOT cross nodes -> native IB
(ucx / mlx5_0:1 / rc,sm,self) for nodes>1. Cluster rule 4: multi-node I/O must
be on /cluster/shared NFS, never node-local /scratch. Cluster rule 5: spread
the comm-free frequency axis across nodes, keep k within a node (freq-first).
"""

from __future__ import annotations


def transport_env(nodes: int) -> dict[str, str]:
    """OpenMPI/UCX transport vars. nodes==1 -> shmem; nodes>1 -> native IB."""
    if nodes <= 1:
        # single-node shared memory (cannot and need not cross nodes)
        return {
            "OMPI_MCA_pml": "ob1",
            "OMPI_MCA_btl": "self,vader",
            "UCX_TLS": "sm,self",
        }
    # multi-node native InfiniBand RDMA (mlx5_0:1). NOT self,vader.
    return {
        "OMPI_MCA_pml": "ucx",
        "OMPI_MCA_btl": "^openib,uct",
        "UCX_NET_DEVICES": "mlx5_0:1",
        "UCX_TLS": "rc,sm,self",
    }


def filesystem_root(nodes: int, scratch_root: str, shared_root: str) -> str:
    """Work dir root: node-local /scratch for single-node, shared NFS for multi."""
    return scratch_root if nodes <= 1 else shared_root


def derive_nl_cpu(total_tasks: int, n_freqs: int) -> str:
    """NL_CPU "w k" string, frequency-first (NL_ROLEs="w k").

    w = largest divisor of total_tasks that is <= n_freqs; k = total_tasks // w.
    Reproduces the validated mappings: 96 freqs=24 -> "24 4"; 64 freqs=24 ->
    "16 4". product(w,k) == total_tasks by construction.
    """
    if total_tasks < 1 or n_freqs < 1:
        raise ValueError("total_tasks and n_freqs must be >= 1")
    w = 1
    for d in range(1, total_tasks + 1):
        if total_tasks % d == 0 and d <= n_freqs:
            w = d
    k = total_tasks // w
    assert w * k == total_tasks, "NL_CPU product must equal total_tasks"
    return f"{w} {k}"


def launcher(runlevel: str, nodes: int, ntasks_per_node: int, *, nice: bool = False) -> str:
    """The full mpirun launch prefix for a runlevel (critique #4: the launch
    flags differ per stage/runlevel, not just the transport env).

    - QE (pw.x), p2y, yambo setup, ypp_nl: single rank -> 'mpirun -np 1'
      (pw.x additionally gets 'nice -n 10').
    - yambo_nl multi-node: 'mpirun --map-by ppr:{ntasks_per_node}:node --bind-to core'.
    """
    if runlevel == "yambo_nl" and nodes > 1:
        return f"mpirun --map-by ppr:{ntasks_per_node}:node --bind-to core"
    base = "mpirun -np 1"
    return f"nice -n 10 {base}" if nice else base
