# HPC Cluster — Architecture, Proper Usage, and Bare-Metal Target

Authoritative reference for the **beefcake** compute cluster: how it is built today (Proxmox
VMs), how to use it **correctly** for DFT / MLIP / many-body workloads, and how the planned
**bare-metal** rebuild **should** be configured. Written after a long debugging session that
surfaced several latent mis-configurations (single-node-only MPI, GPU-gres traps, SLURM bypass,
node-local scratch for multi-node jobs) — each is called out below with the fix.

**Related docs:** [`hpc-storage-policy.md`](hpc-storage-policy.md) (storage roles + stage/copy-back),
[`vasp-integration.md`](vasp-integration.md) (GPU-VASP tier), `CLAUDE.md` (MLIP-on-SLURM runner, VASP tier).
**Agent memories:** `beefcake-cluster-usage`, `yambo-nl-performance`, `yambo-full-build`,
`nbocl2-gw-bse-shg-status`.

---

## 1. Current architecture (Proxmox-virtualized)

### Compute nodes
3 SLURM compute nodes — **vasp-01, vasp-02, vasp-03**, each:
- **2× 18-core Xeon = 36 physical cores** (1 thread/core), **250 GB RAM**
- **1× NVIDIA V100S (32 GB)** — SLURM `Gres=gpu:v100s:1`
- All are **Proxmox VMs** (not bare metal).

Reach the cluster via the login node `ssh brian@10.0.0.5`; it can `ssh` to each `vasp-0x`.

### Networks
- **Management / Ethernet:** `10.0.0.x` (login 10.0.0.5; Mongo 10.0.0.100).
- **InfiniBand:** Mellanox **ConnectX-6 (MT4123), `mlx5_0`, 100 Gb/s HDR100, Active/LinkUp**;
  IPoIB `ib0` on `10.100.0.x`. The NVHPC HPC-X **UCX exposes native RDMA** (`rc_verbs`, `dc_mlx5`
  on `mlx5_0:1`); `libibverbs`/`librdmacm`/`libmlx5` present. **This is the path multi-node MPI
  must use** (§2.2).

### Scheduler
- **SLURM**; partitions `normal*` / `dev` / `priority` / `critical` / `gpu_ai` (all 3 nodes in each).
- **`Gres=gpu:v100s:1`** per node; `CfgTRES=cpu=36,mem=250000M,gres/gpu=1`.
- `pmix_v4` available (so `srun --mpi=pmix` works; `mpirun` also works under an allocation).
- **Currently jobs are often launched with `nohup` directly on nodes, bypassing SLURM** — see §2.1 (anti-pattern).

### Storage
| Path | Type | Use |
|------|------|-----|
| `/scratch` | **node-local**, ~400 GB/node, **NOT shared** | solver working dirs, wavefunctions, restart DBs |
| `/cluster/shared` | **NFS**, ~223 GB, mounted on all nodes | inputs, scripts, final results, **multi-node MPI SAVE/job-dirs** |
| `/cluster/reference` | read-only | pseudopotentials, datasets |

See [`hpc-storage-policy.md`](hpc-storage-policy.md) for the single-node stage→scratch→copy-back
pattern. **Exception (§2.4):** *multi-node* MPI jobs must keep SAVE + `-J`/`-C` on `/cluster/shared`.

### Software stack
- **No module system** (no Lmod/environment-modules) — environments are **sourced from scripts**
  (e.g. `source /opt/vasp-env.sh`). This is fragile (§5, §6.5).
- **NVHPC 24.11**: OpenMPI 4.1.5 (HPC-X UCX), CUDA 12.6, at
  `/opt/nvidia/hpc_sdk/Linux_x86_64/24.11/...`.
- **yambo 5.3.0** (GPU build, `/cluster/shared/matclaw/yambo-5.3.0-full/bin`), **QE 7.3.1**
  (`/opt/qe-7.3.1/build_nvhpc`), **VASP 6.5.1** (OpenACC GPU, `source /opt/vasp-env.sh`), a
  **`mace-gpu` conda env**. POTCAR/pseudo mirrors on `/cluster/shared`.
- **MLIP/VASP via jobflow-remote** + a long-lived runner (CLAUDE.md "MLIP-on-SLURM"); Mongo jobstore.

---

## 2. Proper compute usage (the 5 rules)

### 2.1 Use SLURM — never raw `nohup`
Submit via `sbatch`/`srun`. Jobs run with `nohup` directly on a node are **invisible to SLURM**:
the node reports `idle` while fully loaded (we observed loadavg ~40 on 36 cores while SLURM
showed `idle`), so SLURM may **double-schedule** onto it → contention. Bypassing the scheduler
also forfeits accounting, fair-share, and cleanup.

```bash
sbatch --nodes=N --ntasks-per-node=M --cpus-per-task=T \
       --gres=gpu:v100s:1 --exclusive --partition=normal --time=HH:MM:SS job.sbatch
```

### 2.2 Multi-node MPI must run over InfiniBand (not shared memory)
**Trap (cost us multiple sessions):** an MPI env of `OMPI_MCA_btl=self,vader` + `UCX_TLS=sm,self`
is **shared-memory-only** (`sm`/`self`/`vader` are intra-node transports) and **physically cannot
cross nodes** — a "multi-node" job with it silently stays single-node or hangs.

**Correct multi-node env (native IB RDMA):**
```bash
export OMPI_MCA_pml=ucx
export OMPI_MCA_btl='^openib,uct'      # openib BTL is deprecated; UCX owns IB
export UCX_NET_DEVICES=mlx5_0:1
export UCX_TLS=rc,sm,self              # rc_verbs (IB) inter-node + shmem intra-node + loopback
mpirun --map-by ppr:M:node --bind-to core <exe> ...   # under SLURM mpirun auto-uses the nodelist
# fallback launcher: srun --mpi=pmix --cpu-bind=cores <exe> ...
```
**Verify IB is actually used:** forcing `UCX_TLS=rc` and having the job run is proof of native IB
(a silent TCP/IPoIB fallback is impossible once `tcp` is excluded). Or `UCX_LOG_LEVEL=info` and
grep stderr for `rc_mlx5/mlx5_0:1`.

### 2.3 GPU-built binaries need `--gres=gpu` even when the work is CPU-bound
GPU builds (**yambo_nl, vasp_std**) **abort at init** with `[GPU] cannot get DeviceCount` if no GPU
is visible; under SLURM the GPU is cgroup-hidden unless requested. So **always `--gres=gpu:v100s:1`**
for these binaries, *even if the hot loop is CPU-only*.

**Corollary — beware CPU-bound "GPU jobs":** some GPU-compiled codes have **no GPU kernel for the
hot path** (e.g. yambo_nl real-time `nloptics` propagation — see `yambo-nl-performance`): the
binary holds a V100S at **0 % util for ~10 h** while the RT runs on CPU. The GPU is reserved but
wasted. Don't assume an allocated GPU is doing work.

### 2.4 Multi-node I/O must be on the shared filesystem
`/scratch` is **node-local** → ranks on different nodes can't see each other's disk. A multi-node
MPI job's **input SAVE/DBs and `-J`/`-C` job dirs must be on `/cluster/shared`** so every rank
reads/writes the same files. Stage large inputs there once. **Caveat:** N nodes reading a multi-GB
file from NFS concurrently is bandwidth-limited (no parallel FS) — fine at 3 nodes, a scaling
concern beyond (§6.3). *(This is the multi-node exception to the single-node node-local-scratch rule
in [`hpc-storage-policy.md`](hpc-storage-policy.md).)*

### 2.5 Parallelize the right axis — one MPI job, not manual splits
For embarrassingly-parallel sweeps (independent frequencies / k-points / structures), run **one
coordinated MPI job spanning nodes** — the communication-free axis scales across nodes
near-linearly — **not** N hand-split single-node jobs with a manual merge (clunky, imbalanced,
error-prone). Keep the **comm-bound axis (k-points) within a node**; spread the **comm-free axis
(frequencies/structures) across nodes**. Match `--ntasks` to the code's parallel-layout product
(yambo: `product(NL_CPU)` must equal ntasks or it silently reverts to default parallelism).

### Discovery / verification commands
`sinfo -N -l` · `squeue` · `scontrol show node vasp-01 | grep -iE "Gres|CfgTRES"` · `ibstat` ·
`ucx_info -d | grep -iE "Transport|Device"` · `nvidia-smi` · `df -h /scratch /cluster/shared`.

---

## 3. Workload playbooks (pointers)
- **yambo many-body (GW/BSE/SHG):** `yambo-nl-performance` (CPU-only RT, frequency-first
  parallelism, multi-node IB recipe, Floquet no-go), `yambo-full-build`, `yambo-nonuniform-grid-fix`,
  `nbocl2-gw-bse-shg-status`. Validated 3-node IB recipe: `NL_CPU="24 4"`, 96 ranks, `pml=ucx`/`rc`.
- **VASP (GPU, OpenACC):** `vasp-integration.md` + CLAUDE.md "VASP/DFT tier" (NCORE=1/KPAR=1 GPU
  INCAR, PBE_64 POTCAR, the emmet-core/pymatgen `md5_header_hash` shim).
- **MLIP (MACE/CHGNet/MatterSim) + atomate2:** jobflow-remote runner (CLAUDE.md "MLIP-on-SLURM").
- **QE 7.3.1:** k-point pools (`-npool`) for nscf; GPU build at `/opt/qe-7.3.1/build_nvhpc`.

---

## 4. Session lessons (why this doc exists)
The 2026-06 SHG debugging session found that for a long time: (a) MPI was configured single-node-only
(§2.2) so "use more nodes" defaulted to clunky manual frequency-splits; (b) GPU-built binaries were
reserving idle GPUs for CPU-bound work (§2.3); (c) compute was run via `nohup`, invisible to SLURM
(§2.1); (d) multi-node jobs needed hand-staging to NFS because `/scratch` is node-local (§2.4). All
are now fixed in usage and captured here + in the agent memories. The deeper science findings
(k-convergence of χ², the CPU-only RT, the Floquet branch evaluation) are in `nbocl2-gw-bse-shg-status`
and `yambo-nl-performance`.

---

## 5. Known fragilities of the current setup
- **No module system** → per-code env scripts; the MPI-transport mistake would have been prevented
  by a correct cluster-wide MPI module. (§6.5)
- **Node-local `/scratch` + NFS shared** → no parallel FS; manual staging for multi-node; NFS
  bandwidth ceiling. (§6.3)
- **SLURM not enforced** → `nohup` bypass possible. (§6.4)
- **Proxmox virtualization** → GPU passthrough overhead, the uid/passwd-in-container quirks
  (CLAUDE.md "Known latent issue — ssh CLI"), NUMA/vCPU pinning uncertainty. (§6.6)

---

## 6. Bare-metal target architecture (SHOULD-be)

Decision-grade specification for the bare-metal rebuild: how the cluster **should** be configured
to run our DFT / MLIP / many-body workload optimally and to **structurally prevent every pain
point** in §2/§5. Each recommendation names the pain point it kills (PP#1–7, mapped from the
session findings) and cites a source. The governing principle throughout: **make the correct
thing the default and the wrong thing impossible to ship silently** — most pain points were not
"hard problems", they were defaults that no enforcement layer caught.

**Pain-point index** (referenced as PP#n below):
PP#1 MPI mis-set single-node-only (`sm,self`/`vader`) · PP#2 GPU-built binaries abort at init
with no GPU visible · PP#3 CPU-only code (yambo_nl RT) squats a V100S at 0 % for ~10 h ·
PP#4 `ssh`+`nohup` bypasses SLURM (node looks idle at loadavg 40) · PP#5 node-local `/scratch`
forced manual NFS staging of the 15 GB SAVE; NFS read bandwidth for 3× concurrent readers ·
PP#6 embarrassingly-parallel work done as manual per-node splits + manual merge · PP#7 mixed
CPU-bound / GPU-bound / MPI-heavy / long-RT workloads share one undifferentiated "GPU job" notion.

> **Build order (biggest payoff first):** (1) stand up the parallel filesystem (§6.3) — kills the
> staging pain that bled the most time; (2) cgroup + `pam_slurm_adopt` enforcement (§6.4) — makes
> every other guarantee trustworthy; (3) the Lmod/Spack MPI default (§6.2, §6.5) — retires the
> single-node trap; (4) GPU/QOS policy (§6.1, §6.4); (5) provisioning/containers (§6.5).

---

### 6.1 Compute & GPU

**Hardware target (unchanged from current):** 3 bare-metal nodes (grow to 8), each 2× 18-core
Xeon (36 cores) / 250 GB RAM / 1× V100S (32 GB). The redesign is in *enforcement and scheduling*,
not silicon.

1. **Enable cgroup/v2 device+core+RAM containment as the foundation.** In `cgroup.conf` set
   `CgroupPlugin=cgroup/v2`, `ConstrainDevices=yes`, `ConstrainCores=yes`, `ConstrainRAMSpace=yes`;
   in `slurm.conf` set `ProctrackType=proctrack/cgroup`, `TaskPlugin=task/cgroup,task/affinity`,
   `SelectType=select/cons_tres`. With `ConstrainDevices`, a `--gres=gpu:1` job sees exactly one
   `/dev/nvidiaN` (`nvidia-smi -L` lists one; `CUDA_VISIBLE_DEVICES` is renumbered to 0), and a
   job physically cannot touch GPUs/cores it wasn't allocated. This is the layer every other
   guarantee below relies on — without it, GRES is advisory only and `pam_slurm_adopt` has nothing
   to contain into. cgroup/v1 is deprecated; go straight to v2.
   *Prevents PP#2/PP#3 (jobs see only their GPU → basis for GPU-bound vs GPU-init policy); underpins PP#4.*
   [Slurm cgroup.conf / GRES](https://slurm.schedmd.com/cgroup.conf.html)

2. **Model GPUs as GRES and require `--gres=gpu:v100s:1` for any binary that calls the CUDA runtime
   at init.** `yambo_nl` and `vasp_std` (OpenACC) abort with `[GPU] cannot get DeviceCount` when no
   device is visible, which under cgroup containment means "no `--gres`". So the gres is mandatory
   for these — *even when the hot loop is CPU-only* (§2.3).
   *Prevents PP#2.* [Slurm GRES Scheduling](https://slurm.schedmd.com/gres.html)

3. **Decouple "needs a GPU at init" from "is GPU-bound" — this is the central GPU policy.** For
   binaries that are GPU-*compiled* but CPU-*bound* (yambo_nl real-time SHG/`nloptics`; CPU-only
   VASP steps), run with `CUDA_VISIBLE_DEVICES=""` so the OpenACC/CUDA runtime **skips device init
   and does not abort** — then submit them to the **CPU partition with NO `--gres=gpu`**, freeing
   the V100S for genuinely GPU-bound work (VASP-OpenACC, MACE). The scheduling rule is binary:
   *GPU-bound → `gpu` partition with `--gres`; GPU-compiled-but-CPU-bound → `cpu` partition with
   `CUDA_VISIBLE_DEVICES=""`*. Verify the null-device escape per code before relying on it.
   *Prevents PP#3 (no more idle V100S held 10 h) and is the clean fix for PP#2's corollary.*
   [VASP OpenACC GPU port (CUDA_VISIBLE_DEVICES behavior)](https://www.vasp.at/wiki/index.php/OpenACC_GPU_port_of_VASP)

4. **Ship and prefer a true CPU-only build of the GPU-compiled CPU-bound codes.** The
   `CUDA_VISIBLE_DEVICES=""` escape works, but `-D_OPENACC` disables some OpenMP threading paths, so
   for heavy CPU work (the ~10 h yambo_nl RT) a genuine **CPU-only yambo_nl** (built without GPU) is
   the steadiest long-term path. Maintain both: GPU build for GW/BSE, CPU build for RT-SHG.
   *Prevents PP#3 at the source (a CPU build never needs a GPU lease).*
   [VASP OpenACC GPU port](https://www.vasp.at/wiki/index.php/OpenACC_GPU_port_of_VASP)

5. **Enable CUDA MPS for GPU sharing of light/under-utilizing jobs** (`gres.conf`: `Name=mps
   Count=100`, launch the MPS control daemon in prolog). MPS lets multiple jobs share one V100S so
   kernels/memcopies from different processes overlap → higher utilization. **MPS is the right
   primitive *here*** for two reasons specific to this cluster: (a) the well-known "MPS only shares
   the first GPU" limitation is a **non-issue** since each node has exactly one V100S; (b) MPS
   fractional allocation is cgroup-fenced via `task/cgroup`, whereas `gres/shard` "does not fence
   the processes... SLURM will not monitor the actual GPU use." Reserve sharing for jobs known not
   to oversubscribe the 32 GB VRAM.
   *Prevents PP#3/PP#7 (reclaim wasted GPU cycles instead of one job holding the whole card idle).*
   [Slurm GRES / NVIDIA MPS](https://slurm.schedmd.com/gres.html)

---

### 6.2 Interconnect & MPI

The root cause of PP#1 was a **hand-written transport override** that pinned UCX/OpenMPI to
shared-memory-only transports. The fix is to stop hand-setting transports and let UCX auto-select,
delivered as one vetted cluster default.

1. **Do NOT hand-set `UCX_TLS`. Build OpenMPI against UCX and rely on UCX's auto-selection.** UCX's
   documented default (`UCX_TLS=all`) auto-selects the best transports — native IB `rc_x`/`dc_x`
   inter-node, shared memory intra-node. The legacy `OMPI_MCA_btl=self,vader` + `UCX_TLS=sm,self`
   override is the exact anti-pattern: it restricts UCX to intra-node transports that **physically
   cannot cross nodes**. The UCX docs warn that "restricting the transports can lead to unexpected
   and undefined behavior" — precisely why the misconfig was silent. On a healthy fabric the
   correct config is essentially **no transport env var at all**. (If you must set it for scale,
   use `UCX_TLS=rc,dc,sm,self` — never `sm,self`.)
   *Prevents PP#1.* [OpenUCX FAQ (UCX_TLS default `all`)](https://openucx.readthedocs.io/en/master/faq.html)

2. **Pin only the HCA, not the transport:** export a single site-wide `UCX_NET_DEVICES=mlx5_0:1`
   (the ConnectX-6 port) and leave `UCX_TLS` unset. Force the PML explicitly only if auto-detect is
   ever in doubt: `mpirun --mca pml ucx --mca btl ^uct`. OpenMPI's IB doc: "UCX is enabled and
   selected by default for InfiniBand and RoCE... typically, no additional parameters are required."
   Pinning the HCA (not the transport) gives determinism without re-introducing the single-node trap.
   *Prevents PP#1 (device-selection half).*
   [Open MPI — IB/RoCE (UCX PML default)](https://docs.open-mpi.org/en/main/tuning-apps/networking/ib-and-roce.html)

3. **Deliver the MPI environment through ONE vetted module (Lmod), never an ad-hoc `source
   /opt/*.sh` per node.** The module exports at most `UCX_NET_DEVICES=mlx5_0:1` plus the toolchain
   PATH/LD_LIBRARY_PATH and **must carry no transport overrides**. `module show openmpi` makes the
   transport config inspectable; a reviewed, versioned module is the only thing users ever load, so
   the `sm,self` regression cannot be copy-pasted back in. This is the structural fix that turns
   PP#1 from a multi-week archaeology project into a one-line diffable change.
   *Prevents PP#1 and PP#6 (no site MPI default → manual splits).*
   [Lmod Core/compiler/mpi hierarchy](https://www.admin-magazine.com/HPC/Articles/Environment-Modules-Using-Lmod)

4. **Run a redundant subnet manager.** `opensm` as master on one node + STANDBY on a second,
   elected via `PRIORITY`, with a cached SA-DB for fast failover (or the switch-embedded SM if the
   managed switch has one). Bare metal removes Proxmox's virtual fabric, so the IB subnet must be
   actively managed: with no SM, no LIDs are assigned and `ibstat` never reaches Active — a hard
   prerequisite for both MPI and the storage fabric (§6.3).
   *Prerequisite for PP#1 fix; bare-metal IB bring-up.*
   [Subnet Manager High Availability — NVIDIA](https://docs.nvidia.com/networking/display/MLNXOSv3111010/Subnet+Manager+High+Availability)

5. **Integrate PMIx end-to-end** so single multi-node MPI jobs "just work" and retire the manual
   splits. Build SLURM `--with-pmix=PATH` and OpenMPI `--with-pmix=PATH` against the **same** PMIx
   (matching libevent/hwloc); set `MpiDefault=pmix` in `slurm.conf`; verify `srun --mpi=list` shows
   `pmix_v4` (already available here). Then `srun --mpi=pmix ./app` (direct launch) or `mpirun`
   both work and wire-up info + the vetted UCX env reach every rank.
   *Prevents PP#6 (single multi-node job replaces per-node splits) and PP#1 (env reaches all ranks).*
   [Slurm MPI Users Guide](https://slurm.schedmd.com/mpi_guide.html)

6. **Add an automated RDMA acceptance gate** at boot and before accepting jobs, so PP#1 can never
   silently recur: assert `ibstat` shows `State: Active`/`Physical state: LinkUp` on `mlx5_0`; run
   `ib_write_bw`/`ib_read_bw` (perftest) between every node pair to confirm ~HDR100 line rate; and
   run an MPI smoke test with `UCX_LOG_LEVEL=info` asserting the selected transport is `rc_x`/`dc_x`,
   **not** `tcp`/IPoIB (`ucx_info -d` enumerates usable devices). Wire it into the SLURM
   `HealthCheckProgram` so a regression DRAINs the node in 30 s instead of going undetected for weeks.
   *Prevents PP#1 (makes the failure loud).*
   [Verify InfiniBand RDMA — Red Hat](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/7/html/networking_guide/sec-testing_early_infiniband_rdma_operation)

7. **Default to DC at scale.** UCX auto-uses RC for small jobs (fine at 3 nodes) and DC
   (ConnectX-6 supports it) for large ones; if you ever set `UCX_TLS` explicitly, include `dc`. RC
   is disabled after 256 established connections, so bake `dc` into the growth path now to avoid a
   second hand-tuning saga as the cluster grows to 8 nodes.
   *Prevents PP#1/PP#7 at scale (avoid RC connection-cap surprises).*
   [NVIDIA HPC-X UCX (RC 256-cap, DC fallback)](https://networking-docs.nvidia.com/hpcxum/2210/unified-communication-x-framework-library)

---

### 6.3 Storage — **decision: BeeGFS parallel filesystem** (three-tier model)

**Current (the problem):** two-tier, no parallel FS. `/scratch` is node-local (400 GB/node, NOT
shared) so multi-node ranks can't see each other's disk; the 15 GB SAVE + `-J`/`-C` dirs were
**hand-staged** to a single NFS export (~223 GB, ~89 % full), which 3 nodes then read concurrently
over one mount (a single NFS mount plateaus near ~2 GB/s read regardless of link speed).

**Decision — adopt a three-tier model with BeeGFS as the shared parallel filesystem.** BeeGFS is
chosen over Lustre/GPFS for a 3–8 node cluster because it (a) runs services **co-located on the
existing compute nodes — no new hardware** for a starter deployment, (b) rides the **same
ConnectX-6 IB RDMA fabric** via the OFED `ibverbs` path (so one correct fabric default serves both
MPI and storage, reinforcing the §6.2 fix), and (c) is materially simpler to operate at this scale
than Lustre. Plain NFS is rejected for hot compute I/O because a single NFS server "is always
limited to a single node, while a parallel file system will continue to scale."

1. **Tier 1 — persistent shared parallel FS = BeeGFS** holding the yambo SAVE databases, VASP/QE
   work dirs, and the `-J`/`-C` job dirs that multi-node MPI must share. BeeGFS clients "directly
   contact the storage servers... and communicate with multiple servers simultaneously, giving your
   applications truly parallel access," with metadata "distributed across the metadata nodes on a
   per directory basis." So 3 nodes read a 15 GB SAVE **striped across targets in parallel** instead
   of serializing on one NFS head, in **one shared namespace** — no hand-staging. Grow bandwidth
   AND capacity by adding storage targets/servers (relieves the 89 % crunch).
   *Prevents PP#5 (manual staging + NFS read ceiling) and PP#6 (no shared namespace forced manual splits).*
   [BeeGFS Architecture Overview](https://doc.beegfs.io/latest/architecture/overview.html)

2. **Configure BeeGFS RDMA over `mlx5_0`** using the OFED `ibverbs` path; every RDMA NIC used by
   clients must have IPoIB connectivity to every BeeGFS service. Running the FS over native IB RDMA
   (not IPoIB-as-TCP) mirrors the §6.2 MPI fix — one correct fabric default for storage and MPI.
   *Reinforces PP#1 (storage rides the same native IB RDMA as MPI).*
   [BeeGFS RDMA Support](https://doc.beegfs.io/latest/advanced_topics/rdma_support.html)

3. **Tier 2 — fast ephemeral scratch = node-local NVMe**, sized generously per node, for
   single-node I/O-burst work (working sets that exceed RAM but want max single-node throughput;
   local NVMe random I/O is ~5–10× shared network storage). For multi-node jobs wanting exclusive
   node-local speed, use **BeeOND (BeeGFS On Demand)**: it aggregates the in-node SSDs of *exactly
   the nodes in a job* into a temporary shared parallel FS "on a per-job basis... for the runtime of
   the job," wired via SLURM prolog/epilog (`beeond start`/`stop`) with `beegfs copy` for parallel
   stage-in/stage-out. This is the **principled automated replacement** for the manual per-node
   splits + manual merge (PP#6) and manual SAVE staging (PP#5).
   *Prevents PP#5 and PP#6; serves PP#7 (right I/O tier per workload).*
   [BeeGFS BeeOND](https://doc.beegfs.io/latest/advanced_topics/beeond.html) ·
   [Node-local scratch (5–10× faster random I/O)](https://hpc.imtm.cz/running-jobs/scratch-space/)

4. **Tier 3 — read-only reference store = keep `/cluster/reference` read-only and isolated**
   (pseudopotentials/POTCAR/datasets). This matches the standard home/scratch/reference tiering
   (NERSC et al.): backed-up `$HOME` for small permanent data, NOT-backed-up + **purged** scratch
   for large temporary data, separate read-only reference — so volatile scratch never shares the
   tight backed-up orchestration volume, and reference reads don't contend with scratch I/O.
   *Prevents disk-tightness regressions; the one tier already correct today.*
   [NERSC Storage Systems](https://docs.nersc.gov/beginner-guide/storagefig/)

5. **Stopgap only, if BeeGFS is deferred:** mount the NFS SAVE export with **`nconnect=16`** (kernel
   ≥5.3) to open up to 16 TCP connections per mount (published tests: ~10 → ~70 Gbps). Treat as a
   band-aid — a single NFS server still doesn't scale across nodes the way a striped parallel FS
   does. The SLURM-native interim alternative is `sbcast` + prolog/epilog staging to node-local
   `/scratch` (broadcast the 15 GB SAVE once, run from local disk, copy results back).
   *Interim relief for PP#5 before the parallel FS lands.*
   [nconnect for NFS](https://medium.com/@emilypotyraj/use-nconnect-to-effortlessly-increase-nfs-performance-4ceb46c64089)

---

### 6.4 Scheduler & access policy (SLURM hardening)

1. **Deploy `pam_slurm_adopt.so` as the LAST entry in the PAM account stack on every compute node**,
   with `PrologFlags=contain`, `proctrack/cgroup` + `task/cgroup` enabled (§6.1), `pam_systemd`
   **disabled** in everything sshd includes, and in production `action_adopt_failure=deny` +
   `action_generic_failure=deny`. A user who `ssh`'s to a node where they own a job has their shell
   adopted into that job's extern cgroup (and accounted); a user with no job there is **denied**. So
   an `ssh`+`nohup` run either can't start or is cgroup-bound and counted — no more invisible
   loadavg-40-but-idle nodes, no double-scheduling. **Gotchas (from the doc):** must be last in the
   account stack; `pam_systemd` conflicts with it; defaults are permissive (to avoid lockout) so set
   both actions to `deny` in production.
   *Prevents PP#4 (ssh+nohup bypass).* [pam_slurm_adopt — SchedMD](https://slurm.schedmd.com/pam_slurm_adopt.html)

2. **Add a Node Health Check (NHC) `HealthCheckProgram` + interval** that DRAINs any node whose
   loadavg/GPU-util is high while SLURM shows it idle, or that has user processes outside a SLURM
   job cgroup — the detection layer behind `pam_slurm_adopt` (catches the exact PP#4 symptom).
   Optionally run **Arbiter2** on the login/orchestration host (`10.0.0.x`) to cgroup-limit
   interactive misuse and email violators toward `sbatch`.
   *Prevents PP#4 (detection/defense-in-depth).* [LBNL NHC](https://github.com/mej/nhc)

3. **Design three logical partitions/QOS for the mixed workload (PP#7):**
   - **`cpu`** — no GRES, `MaxTRES` bounded to leave headroom; for yambo_nl RT and CPU-only DFT
     steps (run `CUDA_VISIBLE_DEVICES=""`, §6.1.3). Lets CPU work land on otherwise-idle GPU-node
     cores instead of squatting a `gpu:v100s` slot.
   - **`gpu`** — `Gres=gpu:v100s:1`; for genuinely GPU-bound VASP-OpenACC / MACE / MLIP.
   - **`dev`/`priority`** — short interactive turns (keeps the MatClaw interactive agent steerable).

   Attach QOS to partitions (the partition inherits the QOS limits), set `EnforcePartLimits=ALL`, and
   enable **fair-share** via `slurmdbd` so one user's 10 h RT propagation can't starve everyone's
   VASP. Separating GPU-bound from GPU-init/CPU-bound traffic is what operationalizes §6.1.3.
   *Prevents PP#7 and reinforces PP#3.* [Slurm QOS](https://slurm.schedmd.com/qos.html)

4. **Enable accounting TRES for GPUs** (`AccountingStorageTRES=gres/gpu`) so GPU usage is tracked in
   the fair-share tree — a prerequisite for the QOS limits above to be meaningful.
   *Supports PP#7.* [Slurm GRES Scheduling](https://slurm.schedmd.com/gres.html)

---

### 6.5 Software & environment

1. **Deploy Lmod as the cluster-wide module system; retire the hand-sourced `/opt/*.sh` scripts.**
   Make every toolchain a versioned module (`openmpi/4.1.5-ucx`, `vasp/6.5.1-openacc`,
   `yambo/5.3.0-gpu`, `yambo/5.3.0-cpu`, `qe/7.3.1-nvhpc`) and pin exact versions in job scripts;
   never `module load` in `.bashrc`. The MPI-transport misconfig (PP#1) lived undetected because the
   env was an opaque shell script — Lmod makes each toolchain inspectable/versioned/swappable, so a
   bad transport var is a visible, diffable artifact.
   *Prevents PP#1 (and the general fragility of "no module system").*
   [Lmod modules & reproducibility](https://coding-for-reproducible-research.github.io/CfRR_Courses/individual_modules/introduction_to_hpc/modules.html)

2. **Build the scientific stack from source with Spack environments; commit `spack.yaml` +
   concretized `spack.lock` to git, and have Spack auto-generate the Lmod module files.** Spack's
   lockfile is "guaranteed to initially have the same concrete specs as the original" on a
   compatible machine, so the whole stack — including the UCX/OpenMPI build options that govern
   transport availability — becomes reproducible and reviewable in git rather than reconstructed
   from tribal knowledge after a multi-day debug. Encode the IB-correct UCX config as a build/runtime
   variant of the MPI package. Build **both** yambo variants here (GPU for GW/BSE, CPU-only for RT,
   §6.1.4).
   *Prevents PP#1 (one-line diffable MPI fix) and general env fragility.*
   [Spack Environments (spack.yaml + spack.lock)](https://spack.readthedocs.io/en/latest/environments.html)

3. **Provision the bare-metal nodes statelessly with Warewulf** (PXE/network-boot one image; per-node
   overlays via `wwclient`), following the **OpenHPC Warewulf+SLURM+Lmod reference recipe** (Rocky 9).
   Warewulf nodes boot "directly into the runtime operating system without ever doing an
   installation," administered "as a single unit... every reboot makes it exactly the same as its
   neighbors" — eliminating the per-node drift that the current hand-sourced model invites and
   guaranteeing a corrected MPI/UCX setting is identical on vasp-01/02/03 at once. OpenHPC ships this
   exact combo as a supported recipe, so it's a trodden path, not a bespoke build.
   *Prevents drift (supports PP#1: one corrected env image authoritative everywhere).*
   [Warewulf + OpenHPC recipe](https://warewulf.org/docs/main/getting-started/provisioning.html)

4. **Keep OS-level virtualization via Apptainer (rootless, MPI-aware, IB+GPU-capable) for the
   agent/MLIP and reproducible app stacks** — not Proxmox VMs. Apptainer "is designed to securely
   execute applications with bare-metal performance... no substantial performance penalty," supports
   "high-performance interconnects, such as InfiniBand" and "any PCIe-attached device... such as
   graphic accelerators," and "works with MPI natively." Because Apptainer runs as the invoking user
   (no separate container UID namespace by default), it **sidesteps the uid/passwd-in-container quirk**
   (CLAUDE.md "Known latent issue — ssh CLI inside agent containers": uid 1002 has no `/etc/passwd`
   entry, breaking ssh/scp).
   *Keeps reproducibility without the hypervisor tax; fixes the container-uid quirk.*
   [Apptainer (bare-metal perf, native MPI/IB/GPU)](https://ciq.com/products/apptainer)

---

### 6.6 What bare-metal fixes vs Proxmox

1. **Recover the IB virtualization tax on multi-node MPI.** Measured HPC numbers: SR-IOV InfiniBand
   carries a "virtual tax of 8.4 % on GROMACS, 9.4 % on NAMD, 7.9 % on LAMMPS" vs bare metal, and
   software-virtualized networking has "50× greater latency than SR-IOV'ed InfiniBand" for small
   messages. For our latency-sensitive 3-node MPI (QE, multi-node yambo) bare metal recovers that
   tax directly.
   *Fixes the per-message MPI overhead behind PP#1/PP#6/PP#7 at scale.*
   [SR-IOV & InfiniBand virtualization tax — G. Lockwood](https://blog.glennklockwood.com/2013/12/high-performance-virtualization-sr-iov_14.html)

2. **GPU passthrough was already near-native — so the V100S loses almost nothing either way.** PCIe
   passthrough achieves "98–100 % of the base system's performance," so the GPU is not the reason to
   leave Proxmox; the IB tax (above) and the VM-layer artifacts (below) are.
   [GPU passthrough near-native — same source]

3. **Eliminate VM-layer artifacts that cost this session:** the **uid/passwd-in-container quirk**
   (uid 1002 with no `/etc/passwd` entry breaks ssh/scp inside agent containers — CLAUDE.md), and
   **NUMA/vCPU-pinning fragility** (correct core/NUMA affinity is hard to guarantee through a
   hypervisor; bare metal + `task/affinity` + cgroup binding makes it deterministic). These vanish
   on bare metal.
   *Fixes the container-uid quirk and makes core binding (§6.1, §6.2) trustworthy.*

4. **Fallback only if a node must stay virtualized:** use SR-IOV for the ConnectX-6 and PCIe
   passthrough for the V100S — but the decision for the compute tier is **bare metal**; keep VMs only
   for low-stakes control-plane/management services where isolation is wanted.
   [SR-IOV/passthrough fallback — same source]

---

### 6.7 Pain-point → fix traceability

| PP | Pain point | Primary fix(es) |
|----|------------|-----------------|
| #1 | MPI single-node-only (`sm,self`) | §6.2.1–3 (no hand-set `UCX_TLS`, pin HCA, one Lmod module), §6.2.6 (RDMA gate), §6.5.1–2 (Lmod/Spack) |
| #2 | GPU-built binary aborts at init | §6.1.1 (cgroup device view), §6.1.2 (`--gres` mandatory), §6.1.3–4 (`CUDA_VISIBLE_DEVICES=""` / CPU build) |
| #3 | CPU-only code squats idle V100S | §6.1.3 (CPU partition, null device), §6.1.4 (CPU build), §6.1.5 (MPS), §6.4.3 (`cpu` QOS) |
| #4 | `ssh`+`nohup` bypasses SLURM | §6.4.1 (`pam_slurm_adopt`), §6.4.2 (NHC/Arbiter2), §6.1.1 (cgroup containment) |
| #5 | node-local scratch → manual NFS staging, NFS read ceiling | §6.3.1–2 (BeeGFS striped+RDMA), §6.3.3 (BeeOND), §6.3.5 (nconnect/sbcast stopgap) |
| #6 | manual per-node splits + merge | §6.3.3 (BeeOND), §6.2.5 (PMIx single multi-node job), §6.2.3 (MPI default) |
| #7 | mixed CPU/GPU/MPI/long-RT workloads | §6.4.3 (partition/QOS split), §6.1.3 (GPU-bound vs GPU-init), §6.1.5 (MPS), §6.3.3 (I/O tiers) |
