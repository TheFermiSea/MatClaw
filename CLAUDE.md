# MatClaw

## Git Branch & Push Strategy

- **Local `matclaw-release`** → stable, pushes to `main` on all remotes
- **Local `dev`** → experimental, pushes to `dev` on github (DingyangLyu/MatClaw)
- New features and large changes go on `dev` first, merge to `matclaw-release` after testing
- Push commands:
  - Stable: `git push github matclaw-release:main` (+ gitee, zgca, bjzgcai)
  - Dev: `git push github dev`
- **NEVER add Co-Authored-By to commits**

## About

Materials science AI assistant powered by Claude Agent SDK, with integrated computational materials science tools (Quantum ESPRESSO, LAMMPS, RASPA3, MACE, pymatgen, ASE, etc.).

## MatClaw v2 (in progress on `beefcake/agent-steerability`)

This branch carries the v2 redesign — keeping the chat shell, consuming
materials-science tooling via MCP. See `docs/v2-roadmap.md` for the
canonical design.

Active MCP namespaces (visible to the agent via `allowedTools`):
- `mcp__matclaw__*` — chat + scheduling primitives (existing)
- `mcp__gmail__*` — email integration (existing)
- `mcp__mp__*` — Materials Project (Phase 1; community MCP, MIT, digest-pinned)
- `mcp__graphiti__*` — bi-temporal entity-graph memory (Phase 1)
- `mcp__arxiv__*` — arXiv search + semantic indexing (Phase 1)
- `mcp__pymatgen_inputset__*` — VASP input-set generation (Phase 2)
- `mcp__pymatgen_validation__*` — VASP validator → ConvergenceVerdict (Phase 2)
- `mcp__atomate2__*` — atomate2 Flow makers (Phase 2)
- `mcp__jobflow_remote__*` — remote job submit + poll (Phase 2)
- `mcp__mlip__*` — unified MACE/CHGNet/MatterSim/MatterGen (Phase 2)
- `mcp__phonon_gw__*` — phonopy + yambopy (Phase 2)

Active matclaw v2 skills (under `container/skills/materials/`):
- `materials/research-plan` — pre-execution planner
- `materials/dry-run-validate` — pre-SLURM-submit gates
- `materials/parameter-recall` — Graphiti-backed param memory
- `materials/mlip-screen-vasp-final` — Pareto-tier screening
- `materials/imaginary-phonon-response` — graduated remedy strategy

## Quick Context

Single Node.js process with skill-based channel system. Channels (WhatsApp, Telegram, Slack, Discord, Gmail) are skills that self-register at startup. Messages route to Claude Agent SDK running in containers (Linux VMs). Each group has isolated filesystem and memory. Containers include a full materials computation environment with DFT, MD, MC tools and Miniconda for flexible package management.

## Key Files

| File | Purpose |
|------|---------|
| `src/index.ts` | Orchestrator: state, message loop, agent invocation |
| `src/channels/registry.ts` | Channel registry (self-registration at startup) |
| `src/ipc.ts` | IPC watcher and task processing |
| `src/router.ts` | Message formatting and outbound routing |
| `src/config.ts` | Trigger pattern, paths, intervals |
| `src/container-runner.ts` | Spawns agent containers with mounts |
| `src/task-scheduler.ts` | Runs scheduled tasks |
| `src/db.ts` | SQLite operations |
| `groups/{name}/CLAUDE.md` | Per-group memory (isolated) |
| `container/skills/agent-browser/` | Browser automation tool (available to all agents via Bash) |
| `container/skills/materials-compute/` | Materials computation guide (QE, LAMMPS, RASPA3, MACE, pymatgen, ASE) |

## Skills

| Skill | When to Use |
|-------|-------------|
| `/setup` | First-time installation, authentication, service configuration |
| `/customize` | Adding channels, integrations, changing behavior |
| `/debug` | Container issues, logs, troubleshooting |
| `/update-matclaw` | Bring upstream MatClaw updates into a customized install |
| `/qodo-pr-resolver` | Fetch and fix Qodo PR review issues interactively or in batch |
| `/get-qodo-rules` | Load org- and repo-level coding rules from Qodo before code tasks |

## Development

Run commands directly—don't tell the user to run them.

```bash
npm run dev          # Run with hot reload
npm run build        # Compile TypeScript
./container/build.sh # Rebuild agent container
```

Service management:
```bash
# macOS (launchd)
launchctl load ~/Library/LaunchAgents/com.matclaw.plist
launchctl unload ~/Library/LaunchAgents/com.matclaw.plist
launchctl kickstart -k gui/$(id -u)/com.matclaw  # restart

# Linux (systemd)
systemctl --user start matclaw
systemctl --user stop matclaw
systemctl --user restart matclaw
```

## Troubleshooting

**WhatsApp not connecting after upgrade:** WhatsApp is now a separate skill, not bundled in core. Run `/add-whatsapp` (or `npx tsx scripts/apply-skill.ts .claude/skills/add-whatsapp && npm run build`) to install it. Existing auth credentials and groups are preserved.

**Agent does not acknowledge new prompts:** Check for an active container blocked in a long Bash tool call. Interactive MatClaw turns must stay steerable; do not monitor HPC jobs with `sleep 300`, `sleep 7200`, or similar foreground commands. Use `mcp__matclaw__schedule_task` for periodic job checks, or run short direct status checks (`squeue`, `sacct`, `tail`) and then return control to the chat. New user messages are delivered through `/workspace/ipc/input`; stale `_close` sentinels should not remain when a follow-up message is queued.

**HPC monitoring policy:** Long-running calculations belong in SLURM. Long-running monitors belong in MatClaw scheduled tasks or external polling, not inside the interactive agent's Bash command. The interactive agent should acknowledge user steering promptly and should never block the foreground turn waiting hours for a job to finish.

## Container Build Cache

The container buildkit caches the build context aggressively. `--no-cache` alone does NOT invalidate COPY steps — the builder's volume retains stale files. To force a truly clean rebuild, prune the builder then re-run `./container/build.sh`.

**No-rebuild patching (disk is tight — ~89% used, a full rebuild ENOSPC-risks).**
Two things are overlaid onto the live `matclaw-agent:latest` image via read-only
bind-mounts in `container-runner.ts` instead of rebuilding:
- `~/code/beefcake-swarm/python/matclaw_wrappers` → `/opt/matclaw-v2-python/matclaw_wrappers`
  (the patched MCP wrappers, e.g. `jobflow_remote_mcp.fetch_results`).
- `container/agent-runner/dist/engines/claude.js` → `/app/dist/engines/claude.js`
  (the agent-runner engine carrying the `TOOL_USE_POLICY` rule-6 EXECUTION LOCALITY
  + the `findHeavyCompute` Bash guard that blocks in-container `vasp_std/pw.x/lmp/raspa3`).
  Rebuild this host artifact with the image's OWN toolchain (no deps drift) when
  `claude.ts` changes:
  `docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v $PWD/container/agent-runner/src:/app/src:ro -v $PWD/container/agent-runner/dist:/app/dist --entrypoint sh matclaw-agent:latest -lc 'cd /app && node_modules/.bin/tsc'`
  then `npm run build && systemctl --user restart matclaw` and `docker rm -f` any
  running `matclaw-<group>` agent container so it respawns with the overlay.
Both are STOPGAPs: a clean `./container/build.sh` (when disk allows) supersedes them —
remove `container/agent-runner/dist/` afterward. The mounts are gated on file existence.

**Known latent issue — `ssh` CLI inside agent containers:** containers run as
`--user 1002:1002` but the image only has a passwd entry for uid 1000 (`node`), so
the OpenSSH client aborts with "No user exists for uid 1002" (getpwuid before connect).
The production HPC path is UNAFFECTED — jobflow-remote uses paramiko (authenticates
fine as `brian@10.0.0.5`) — but any agent code that shells out to `ssh`/`scp`
(e.g. a direct `ssh ... squeue`) fails. Fix when next rebuilding the image: add a
passwd entry for the runtime uid (matclaw user = uid 1002, or an entrypoint that
self-registers via a writable `/etc/passwd` or `nss_wrapper`).

## Cluster compute usage (READ before running any HPC job)

Full reference: `docs/hpc-cluster-architecture.md` (current Proxmox cluster + proper usage +
bare-metal target). Cluster = 3 nodes **vasp-01/02/03** (36c/250GB/1×V100S each), **InfiniBand
ConnectX-6 100 Gb/s** (`mlx5_0`), SLURM (`Gres=gpu:v100s:1`), `/scratch` node-local + `/cluster/shared`
NFS, **no module system**. Five rules (learned the hard way — see the doc/§4):

1. **Use SLURM (`sbatch`/`srun`), never raw `nohup`** — nohup jobs are invisible to SLURM (node shows
   `idle` while loaded → double-scheduling).
2. **Multi-node MPI over InfiniBand, not shared memory.** `OMPI_MCA_btl=self,vader` / `UCX_TLS=sm,self`
   are shmem-only and CANNOT cross nodes. Use `OMPI_MCA_pml=ucx; OMPI_MCA_btl='^openib,uct';
   UCX_NET_DEVICES=mlx5_0:1; UCX_TLS=rc,sm,self` (native IB RDMA). Verify: forcing `UCX_TLS=rc` and
   running = proof of IB.
3. **GPU-built binaries (yambo_nl, vasp_std) need `--gres=gpu:v100s:1` even when CPU-bound** — they
   abort with `cannot get DeviceCount` if no GPU is visible. Beware: some "GPU jobs" are CPU-bound
   (yambo_nl RT holds a V100S at 0% for hours).
4. **Multi-node I/O must be on `/cluster/shared`** (NFS), not node-local `/scratch` (ranks on other
   nodes can't see it). Single-node jobs still follow `docs/hpc-storage-policy.md` (node-local scratch).
5. **One MPI job, not manual per-node splits** — spread the comm-free axis (frequencies/structures)
   across nodes, keep the comm-bound axis (k-points) within a node; `product(parallel-layout)`=ntasks.

## MLIP-on-SLURM (jobflow-remote runner)

MLIP/DFT compute runs on the SLURM cluster via jobflow-remote. A long-lived
runner daemon dispatches queued jobs over SSH and polls the Mongo jobstore.

- **systemd --user unit:** `matclaw-jf-runner.service` (`~/.config/systemd/user/`).
  Foreground `docker run` (no `-d`) supervised by systemd (`Restart=always`);
  no docker-level restart policy. `--user 1002:1002`, `HOME=/home/node`.
- **Container:** `matclaw-jf-runner` from `matclaw-agent:latest`. PID 1 is
  `runner-entrypoint.sh`, which runs `jf runner start --single` then blocks,
  polling `jf runner status` and exiting non-zero (→ systemd restart) if the
  daemon dies. `jf` + jobflow-remote 1.0.0 ship in the image.
- **Project config:** `~/.config/matclaw-jfremote/matclaw.yaml` mounted
  read-only at `/home/node/.jfremote` (same mount the agent containers use).
  Worker `cluster_gpu` → SLURM `brian@10.0.0.5` (key authorizes `brian`, not
  `root` — poll/submit as `brian`). `pre_run` activates the `mace-gpu` env.
  Do NOT set `qverbatim --uid/--gid`: `sbatch --uid` is root-only and is
  rejected ("--uid only permitted by root user") when jobs submit as `brian`.
  The job already runs as `brian` (uid 2500, gid 2000/hpc) and the setgid
  work_dir (`/cluster/shared/matclaw/jf-jobs`, `drwxrws--- brian:hpc`) keeps new
  files group-`hpc`, so the NFS root-squash workaround is unnecessary.
- **`additional_stores.data` is required** under `jobstore` (a GridFSStore on the
  same Mongo, `collection_name: outputs_blobs`). atomate2 ForceField task docs
  route large fields (e.g. `ionic_steps` trajectory) to a `data` store via `@data`;
  without it `submit_flow` raises `ConfigError: Additional stores ['data'] are not
  configured`. `get_job_output(..., load=True)` rehydrates these blobs from it.
- **Writable daemon state:** the project's `base_dir` is set to
  `/home/node/jfremote-state/matclaw` (named volume `matclaw-jf-runner-state`)
  so supervisord/log/daemon dirs are writable while the config stays read-only.
- **Mongo:** `10.0.0.100:27017`, db `jobflow_matclaw`, user `matclaw`. One-time
  init was done with `jf admin reset -y` (empty DB → version stamp + runner doc).
- **Patched wrapper:** `~/code/beefcake-swarm/python/matclaw_wrappers` is
  bind-mounted read-only over `/opt/matclaw-v2-python/matclaw_wrappers` (no image
  rebuild) so `jobflow_remote_mcp.fetch_results` reads outputs via
  `JobController.get_job_output` (Mongo jobstore), not the NFS run_dir.
- **Verify:** `docker exec matclaw-jf-runner jf runner status` → `running`;
  `systemctl --user is-active matclaw-jf-runner` → `active`.

### VASP / DFT tier (validated 2026-06-03)

Real VASP DFT runs through the **same** runner/Mongo/jobflow-remote chain as MLIP.
A `StaticMaker` Si static was submitted (`db_id 3`), ran + converged on **vasp-02's
V100S** (SLURM job 2872, OpenACC GPU build, 33 s), and its `TaskDoc` energy
(**−5.548 eV**) was fetched **from the Mongo jobstore**. The MACE tier still passes
in the same env (regression-guarded). Extension specifics beyond the MLIP section:

- **GPU-VASP launch:** there is **no `module` system** and **no `/opt/ompi-nvhpc`
  on the login node** — the cluster's canonical env is **node-local** `source
  /opt/vasp-env.sh` (puts `/opt/vasp/bin` + `/opt/ompi-nvhpc/bin` + NVHPC/CUDA/UCX/
  PMIx on `PATH`/`LD_LIBRARY_PATH`). VASP 6.5.1 OpenACC build, 1 MPI rank per V100S.
  The worker `pre_run` exports (order matters — **conda activate first, then `source
  /opt/vasp-env.sh`**, else conda's python is shadowed):
  `ATOMATE2_VASP_CMD='mpirun --map-by ppr:1:node --bind-to none -x OMP_NUM_THREADS
  -x UCX_TLS -x UCX_NET_DEVICES -x UCX_IB_GPU_DIRECT_RDMA -x CUDA_VISIBLE_DEVICES
  vasp_std'` (single-quoted so `-x $vars` expand at job time), `ATOMATE2_VASP_GAMMA_CMD`
  (→ `vasp_gam`), `OMP_NUM_THREADS=32`, `PMG_VASP_PSP_DIR`, `PMG_DEFAULT_FUNCTIONAL=PBE_64`.
  The `gpu_ai`/`ai_opportunistic`/`gres gpu:1`/1-node resources block is unchanged.
- **POTCAR:** brian-writable mirror at `/cluster/shared/matclaw/pseudo` (copied from
  the read-only `/cluster/reference/.../POT_PAW_PBE_64/POTCAR.<El>`, 343 elements).
  pymatgen 2026.5.4 resolves layout `POT_PAW_PBE_64/<El>/POTCAR` (subdir) **or** flat
  `POT_PAW_PBE_64/POTCAR.<El>` — **not** `potpaw_PBE_64/`. `PMG_VASP_PSP_DIR` points at
  the mirror's parent; functional dir is selected by name `PBE_64`.
- **atomate2 POTCAR-functional gotcha:** `StaticSetGenerator`/`RelaxSetGenerator`
  default `user_potcar_functional='PBE_54'`, which is **absent** here →
  `FileNotFoundError`. The generator **must** set `user_potcar_functional='PBE_64'`
  explicitly; `PMG_DEFAULT_FUNCTIONAL` alone does not override atomate2's config_dict.
- **GPU INCAR mandatory:** `NCORE=1` (NCORE>1 crashes/CPU-falls-back on the GPU build),
  `KPAR=1` for 1-node jobs (KPAR ≤ #MPI ranks = 1). The `/opt/vasp/docs` sbatch
  template (a `vasp` partition, `--nodes=3`, `KPAR=3`) does **not** match this cluster —
  the jobflow worker block is the integration point, not that doc.
- **emmet-core ↔ pymatgen TaskDoc fix (critical):** emmet-core 0.86.4 (latest on PyPI)
  calls `PotcarSingle.md5_header_hash`, **removed** in pymatgen 2026.5.4 →
  `AttributeError` during `TaskDoc.from_directory`, so the converged energy never
  reaches the jobstore (the job shows SLURM `COMPLETED` but `jf` state `FAILED`). MACE
  is unaffected (ForceField docs don't parse POTCAR). Fix = a durable, zero-pip-change
  shim `/cluster/shared/envs/mace-gpu/lib/python3.12/site-packages/sitecustomize.py`
  that re-adds `md5_header_hash` as a property (via a one-shot `meta_path` finder on
  `pymatgen.io.vasp.inputs`, self-removing, no-op if pymatgen ever restores it). The
  `hash` field is descriptive metadata only — POTCAR identity uses `summary_stats`, so
  energy/structure correctness is unaffected. Removing the file reverts cleanly.
