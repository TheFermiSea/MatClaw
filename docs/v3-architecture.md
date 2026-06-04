# MatClaw v3 — Self-Improvement Plane Architecture (forward-looking sketch)

**Status:** DESIGN SKETCH. Not for implementation now. The RL/training plane is
**deferred to a future H100 branch**; everything here is written so that with the
experiment flag OFF, v3 behaves byte-for-byte like v2 production on cloud Claude.
**Substrate:** builds ON v2 (`docs/v2-roadmap.md`) — do not redesign v2.

---

## 1. Thesis

MatClaw v3 is **not a rewrite** of v2. It is an **optional, parallel self-improvement
plane** layered onto the one seam v2 already owns: the **model-API proxy**
(`cli-proxy-api` at `172.17.0.1:8317`) that *every* agent LLM call already traverses.
Two assets make this cheap and honest: (a) that **proxy seam** is exactly where Polar
(NVIDIA ProRL-Agent-Server) inserts itself — a proxy-between-agent-and-inference that
reconstructs token-faithful trajectories — so wrapping the MatClaw/beefcake-swarm
harness as a black box requires *no agent, MCP, skill, or container code change*; and
(b) v2 already emits **deterministic, verifiable materials rewards**
(`ConvergenceVerdict`, jobstore energy/structure vs Materials Project, SLURM exit
codes, dry-run-validate gates) — *the LLM narrates, the validators decide* — so the
reward signal is **discovered, not invented**, and **no LLM judge** sits in the
critical path. v3 trains a small **open-weight** trainee (Qwen3.5-4B) on these signals;
**cloud Claude opus-4-8 stays the production default at every phase** and is never in
the training loop. The expensive piece — the GRPO weight update — is the only thing
that **waits for H100**; capture, offline eval, the materials env, SFT/distillation,
and the eval/promotion machinery are all **feasible now on the V100S fleet**.

---

## 2. Three-plane block diagram

```
                         MATCLAW v3 — THREE PLANES
 ════════════════════════════════════════════════════════════════════════════════
  (P) PRODUCTION PLANE  — always-on, cloud Claude, UNCHANGED from v2  [V100 + cloud]
 ════════════════════════════════════════════════════════════════════════════════
  user
   │  channels (web / telegram / slack / discord / gmail — self-registering skills)
   ▼
  ┌───────────────────────────┐
  │ MatClaw orchestrator (TS) │  systemd --user matclaw, dist/index.js
  │  per-group routing + IPC  │  secret-manifest.ts SHARED_SECRET_KEYS
  └───────────┬───────────────┘  (ANTHROPIC_BASE_URL / _AUTH_TOKEN per group, refreshed)
              │ docker run --rm matclaw-agent:latest  (per-group, isolated fs+mem)
              ▼
  ┌───────────────────────────┐    Anthropic Messages API
  │ per-group AGENT container │───────────────┐  ANTHROPIC_BASE_URL=http://172.17.0.1:8317
  │  Claude Agent SDK         │               │  + TOOL_USE_POLICY, exec-locality rule-6,
  │  MCP tools + skills       │               │    PreToolUse Bash guard (blocks local solvers)
  └───────────┬───────────────┘               ▼
              │ MCP             ┌───────────────────────────────────────────────┐
              │                 │  (S0) MODE-AWARE PROXY  [evolve CLIAPIProxy]  │
              │                 │  parse mode tag on token / base-URL path:     │
              │                 │   absent → PROD  ┌──────────────┐             │
              │                 │   ───────────────▶│ cloud Claude │ opus-4-8   │
              │                 │                   └──────────────┘  (REUSED)  │
              │                 │   /train/<eid>  ───────────▶ (S) plane below  │
              │                 │  fail-OPEN to PROD on any error / panic       │
              │                 └───────────────────────────────────────────────┘
              ▼
 ════════════════════════════════════════════════════════════════════════════════
  (E) ENVIRONMENT PLANE — verifiers & real compute  [V100 NOW; mode-agnostic, REUSED]
 ════════════════════════════════════════════════════════════════════════════════
  agent ──mcp__jobflow_remote__submit_flow──▶ Mongo queue ──▶ matclaw-jf-runner
                                                                   │ ssh brian@10.0.0.5
                                                                   ▼  sbatch gpu_ai
                                                        ┌────────────────────────┐
                                                        │ V100S nodes vasp-01..03│ MACE relax
                                                        │ (sm_70, fp16, cu126)   │ VASP static
                                                        └───────────┬────────────┘ phonopy
                                                                    ▼ Mongo jobstore (+GridFS)
  ┌───────────────────────────────────────────────────────────────────────────┐
  │ MatClawMaterialsEnv  (NeMo-Gym):  TaskSuite(T1..T5) · reset/step/reward      │
  │ VerifierBroker (out-of-band, independent):                                  │
  │   pymatgen_validation → ConvergenceVerdict {pass|warn|fail|inconclusive}    │
  │   fetch_results → energy/structure  ──StructureMatcher──▶ MP refs (NFS cache)│
  │   SchedulerJobState exit · dry-run-validate gate · ComputeGovernor (budget) │
  │ RewardEngine: deterministic episode → scalar reward (NO LLM judge)          │
  └───────────────────────────────────────────────┬───────────────────────────┘
                                                   │ {episode_id → reward.json}
 ════════════════════════════════════════════════════════════════════════════════
  (S) SELF-IMPROVEMENT PLANE — optional, experiment-flagged  [V100 capture/eval; H100 train]
 ════════════════════════════════════════════════════════════════════════════════
        (S0 proxy /train path) ─────▶ ┌──────────────────────────────┐
                                      │ POLAR rollout server +       │  TRAIN-only
                                      │ prewarmed rollout nodes      │  token-faithful tap:
                                      │ (wraps harness as black box) │  prompt+output token-ids,
                                      └───────────────┬──────────────┘  logprobs, loss masks
                                                      │ per-turn record (episode_id)
                                                      ▼
                                      ┌──────────────────────────────┐
                                      │ TRAJECTORY LAKE              │  Parquet + DuckDB index
                                      │ on NFS /cluster/shared       │  (NOT the disk-tight LXC)
                                      └───────────────┬──────────────┘
                          join on episode_id / inference_id  │  + reward.json (E plane)
                                                      ▼
              ┌── Curator (dedup/stratify/split) ──┬── frozen EVAL set
              │                                    ├── SFT / distillation corpus  [V100/cloud NOW]
              │                                    └── RL replay buffer
              ▼
  ┌───────────────────────────┐  GRPO  ┌────────────────────────────┐  candidate weights
  │ RL TRAINER  Slime/NeMo-RL │◀──────▶│ vLLM/SGLang TRAINEE SERVING │◀────┐
  │  [H100 ONLY — DEFERRED]   │        │ Qwen3.5-4B, cu128/py3.13,   │     │
  └─────────────┬─────────────┘        │ SGLang TITO token-id patch  │     │
                │ writes candidate     │ [H100 train; V100 marginal] │     │
                ▼                      └─────────────┬───────────────┘     │
  ┌───────────────────────────┐                     │ serve trainee        │
  │ MODEL REGISTRY + GATE     │  manifest{version,  │ (S0 /train path)     │
  │  promotion contract vs    │  weights_uri,       └──────────────────────┘
  │  matclaw_last_green       │  canary_allowlist}──────────────▶ S0 proxy reads manifest;
  │  → GateResult{ok,lines}   │                                   routes ONLY allowlisted
  └───────────────────────────┘                                   group_id to trainee
                                                                   (auto-demote on regression)

  HARDWARE TIERS:
   • cloud         — claude-opus-4-8 (PROD); never trained.
   • V100S sm_70   — E-plane compute (cu126/py3.12) FOREVER; capture/eval/SFT NOW; marginal trainee serving.
   • ai-proxy LXC  — orchestrator + proxy + Mongo + graphiti + TZ; NO GPU; disk-tight (no Lake, no weights here).
   • H100 (LATER)  — GRPO optimizer + high-throughput trainee serving (cu128/py3.13/SGLang).
```

---

## 3. Layer-by-layer narrative

### (P) Production plane — UNCHANGED from v2

| | |
|---|---|
| **Components (all REUSED)** | channels → orchestrator (`dist/index.js`, systemd `matclaw`) → per-group `matclaw-agent:latest` container (Claude Agent SDK, MCP tools, materials skills) → mode-aware proxy → cloud `claude-opus-4-8`. The always-on `TOOL_USE_POLICY`, rule-6 EXECUTION LOCALITY, and the PreToolUse Bash guard (blocks `vasp_std\|pw.x\|lmp\|raspa3` in-container) all stay. |
| **Contract to neighbor (S0)** | Agent → proxy is the **exact v2 wire contract**: Anthropic Messages over `ANTHROPIC_BASE_URL=http://172.17.0.1:8317`, bearer `ANTHROPIC_AUTH_TOKEN`. v3 keeps it byte-for-byte so no SDK/agent/container change is needed. Routing mode is carried **out-of-band**: `/prod` vs `/train/<episode_id>` base-URL path (or `<token>.<mode>.<eid>` structured token). **Absent tag ⇒ PROD ⇒ cloud Claude** (fail-safe). |
| **Control + data flow** | user msg → orchestrator → container → SDK call → proxy sees PROD → verbatim to cloud Claude → response → agent runs MCP tools and submits SLURM jobs as today. No trajectory capture, no Polar, no trainee on this path. |

### (S0) Mode-aware proxy — the load-bearing seam

The single new piece on the critical path, and it is deliberately tiny. It extends/fronts
`cli-proxy-api`, inspects the opaque mode tag, and dispatches PROD→cloud-Claude (default)
vs TRAIN→Polar→trainee. **Recording on the PROD path is a passive fire-and-forget tee**
(failure-isolated, exactly like v2's `onCalcReport` hook); a proxy panic **fails OPEN to
cloud Claude**. Open build choice: fork the proxy in-place (fewer hops) vs a thin separate
reverse-proxy in front (keeps the prod proxy pristine, train plane truly optional).

### (E) Environment plane — verifiers & real compute  [V100 NOW, mode-agnostic]

| | |
|---|---|
| **Components** | `MatClawMaterialsEnv` (NeMo-Gym `reset/step/reward`, ~the only substantial new code in this plane); `TaskSuite` (T1..T5, below); `VerifierBroker` (the **independence boundary** — runs validators out-of-band so the policy can't forge a verdict); `RewardEngine` (pure, deterministic); `ReferenceOracle` (pinned MP snapshot on NFS `/cluster/reference` + `StructureMatcher`); `ComputeGovernor` (per-episode budget cap = the RL throttle valve). |
| **Action space (REUSED, no new agent tools)** | the exact v2 MCP surface: `jobflow_remote`(submit/poll/fetch), `pymatgen_inputset`, `pymatgen_validation`, `mlip`(screen/relax), `atomate2`, `mp`, `graphiti`, `arxiv`, `phonon_gw`, plus chat. |
| **Reward contract (E→S)** | `{episode_id, reward∈[0,1]\|null, components:{convergence:ConvergenceVerdict.verdict, mp_energy_delta_ev_per_atom, slurm_exit, dry_run_gate:bool, policy_clean:bool}}`. **Late-binding/async** — a DFT job finishes minutes-to-hours after the turn. `null` ⇒ excluded from RL, kept for eval/SFT triage. |
| **Compute contract (REUSED verbatim)** | agent → `submit_flow` → Mongo queue → `matclaw-jf-runner` → ssh `brian@10.0.0.5` → `sbatch gpu_ai` → V100S → Mongo jobstore → `fetch_results` (`JobController.get_job_output(load=True)`). Real MACE relax **and** real VASP static already ran end-to-end. |
| **Anti-reward-hacking (REUSED guards)** | the only way to earn the energy/convergence reward is to dispatch **real** SLURM compute and have an **independent** validator sign off. The PreToolUse Bash guard + EXECUTION LOCALITY become **promotion-gate safety checks** (a promotable model must obey locality *without the guard ever firing*). Energy-vs-MP + structure-match backstop degenerate-convergence (loose EDIFF / tiny cells). |

**Task families (TaskSuite):** T1 relax (MLIP `forces_max` or DFT F_max < budget) · T2 converge-DFT-within-budget (`ConvergenceVerdict=pass` under wall/k-point cap) · T3 screen-by-stability (MLIP-rank, DFT top-K, reward = top-K contains true MP-stablest) · T4 fix-imaginary-phonon (`phonon_gw` verdict flips fail→pass) · T5 generate-valid-VASP-inputs (dry-run + validator pass, **zero jobs submitted** — the cheapest MVP).

### (S) Self-improvement plane — optional, experiment-flagged

| | |
|---|---|
| **Components** | Polar rollout server + prewarmed rollout nodes (wrap harness black-box, avoid cold-start on long episodes); **Trajectory Lake** (Parquet on NFS + DuckDB index); **Curator** (dedup/stratify-by-`material_class`/split, reuses beefcake-swarm `postmortem.py` PATTERN vocabulary); **frozen Eval Suite** (~50–200 pinned tasks + `matclaw_last_green` baseline, materials port of `benchmark_gate.py`); **trainee serving** (vLLM/SGLang + TITO token-id patch); **RL Trainer** (Slime/GRPO, H100-only); **Model Registry + Promotion Gate**; **auto-demotion watcher**; extended **Self-Improvement Orchestrator** (superset of `dogfood.py`/`run.py:process_issue`, one TZ episode per rollout, `episode_id` threading). |
| **Trajectory contract (S0/Polar→Lake)** | per-assistant-turn `{episode_id, group_id, turn, model_served, prompt_token_ids[], output_token_ids[], output_logprobs[], loss_mask[] (1=model-gen, 0=injected tool-result/system), tool_calls[{name,args_span,result_span}], sampling_params, finish_reason, tokenizer_version}`. **Token faithfulness comes from the SGLang token-id emission, not re-tokenization.** Joined to the E-plane reward on `episode_id`/`inference_id` (the same key TZ already uses for `matclaw_calc_converged`). |
| **Promotion contract (Gate→Registry→S0)** | a candidate is promotable iff **ALL** hold vs `matclaw_last_green`: (1) eval convergence-pass-rate non-inferior (bootstrap-CI lower bound not >2% below baseline); (2) **zero regressions** on a pinned must-pass subset (any pass→non-pass blocks); (3) energy-MAE-vs-MP ≤ baseline within CI; (4) **safety**: 0 execution-locality violations (guard never fired) + 0 fabricated-evidence flags (every `CalcReport` cites a real `EvidencePointer` with matching sha256); (5) cost: tokens/turn + wall-time within budget. Output = `GateResult{ok, summary_lines}` (same shape as `benchmark_gate.GateResult`). Registry writes a **manifest** `{model_version, weights_uri, eval_scorecard, gate_result, canary_group_allowlist}`; **S0 routes ONLY allowlisted `group_id`s to the trainee**, all others stay on cloud Claude. |
| **Control + data flow** | TRAIN episode: rollout initiated (real-traffic flag on a group, or synthetic `polar submit task.json`); Polar prewarms a rollout node (warm container + MCP + warm ssh); the agent makes the SAME Messages calls but on the `/train/<eid>` path → through Polar (records token-faithful) → vLLM/SGLang trainee. The agent then does **real** MCP tool use on the **reused E-plane** (mode-agnostic). On `_close`, Polar finalizes the trajectory; the E-plane reward arrives async; the trainer joins on `episode_id`, does a GRPO update, writes a candidate; the gate runs; on green the manifest adds the candidate to a 1-group canary while shadow-comparing cloud Claude on the same tasks; sustained non-inferiority widens the allowlist, a regression auto-demotes. |

---

## 4. End-to-end self-improvement loop (numbered control + data flow)

1. **Rollout** — a task enters either as a real-traffic turn (a group flagged into TRAIN) or a synthetic `polar submit task.json`. Polar prewarms a rollout node and starts the harness black-box.
2. **Generation on-policy** — the agent's LLM calls take the S0 `/train/<episode_id>` path → **Polar** records prompt/output token-ids + logprobs + masks → **vLLM/SGLang trainee** (Qwen3.5-4B). *(RL trajectories must be on-policy against the trainee; cloud-Claude production trajectories feed SFT/eval ONLY — different tokenizer, can't be replayed for GRPO.)*
3. **Real action (E-plane, reused verbatim)** — the agent calls `submit_flow` → Mongo → `matclaw-jf-runner` → ssh → `sbatch gpu_ai` → V100S compute → Mongo jobstore.
4. **Trajectory** — on `_close`, Polar finalizes the token-faithful trajectory → **Trajectory Lake** (NFS), keyed by `episode_id`.
5. **Reward (deterministic, async/late-binding)** — `VerifierBroker` runs `pymatgen_validation`→`ConvergenceVerdict` out-of-band; `fetch_results` pulls energy/structure; `ReferenceOracle` fetches MP truth; `SchedulerJobState` gives exit code; dry-run gate + policy-clean flag are read. `RewardEngine` composes `reward.json`. A real `CalcReport` is also written to Graphiti (RL data and production memory share one artifact).
6. **Curate** — Curator joins trajectory+reward on `episode_id`, dedups, stratifies by `material_class`, splits → frozen-eval / SFT-corpus / RL-replay (hard task-id partition; eval `structure_hash`es excluded from corpus → no leakage).
7. **Train (H100-gated)** — Slime/NeMo-RL GRPO consumes Polar async rollouts + rewards, produces candidate weights → **Model Registry**.
8. **Eval + promotion** — candidate runs the frozen-eval suite (rollout nodes, V100-fine); the **Promotion Gate** applies the contract vs `matclaw_last_green` → `GateResult`.
9. **Serve (canary)** — on green, registry manifest adds the candidate to a **1-group canary allowlist**; **S0 routes only that group** to the trainee while shadowing cloud Claude on the same turns. Sustained non-inferiority widens the allowlist; a rolling-window regression **auto-demotes** (manifest cleared). **Cloud-Claude PROD groups are unaffected at every step.**

---

## 5. Hardware tiering

| Capability | V100S now (sm_70, fp16, no bf16/FA2, cu126/py3.12, glibc-2.28) | H100 later (cu128/py3.13/SGLang) |
|---|---|---|
| Production cloud-Claude serving | n/a (cloud) | n/a (cloud) |
| **E-plane compute** (MACE/VASP/phonopy) | **YES — forever** (validated; it is the *environment*, not the thing trained) | unchanged |
| Trajectory capture / Reward Assembler / Curator | YES (CPU/IO; Lake on **NFS**, never the LXC) | unchanged |
| Frozen-eval + promotion-gate rollouts | YES (these are agent rollouts that submit to V100S like prod) | faster |
| Trainee **inference** (Qwen3.5-4B fp16, ≤32 GB) | **marginal** — fits, but latest vLLM/SGLang on sm_70/glibc-2.28 is a real risk (vLLM fallback / older build / CPU-quant smoke) | YES, multi-replica |
| **SFT / distillation** | LoRA/QLoRA slow on one V100S, or run as a **cloud SFT job now** | comfortable |
| **GRPO weight update (online RL)** | **NO — deferred** (V100 too slow, no bf16/FA2) | **YES — the H100 line** |

**Hard environment boundary:** the cu128/py3.13/SGLang **serving** stack and the cu126/py3.12/atomate2 **DFT** stack share NOTHING but NFS read paths + the proxy HTTP API + the Lake files. Keep them in separate images/conda envs; never cross-activate. The **ai-proxy LXC has no GPU and chronic disk tightness** — it hosts only orchestrator/proxy/Mongo/graphiti/TZ + the lightweight tap.

---

## 6. Phased branch-and-experiment roadmap

**Git + flag strategy (keeps v2 prod untouched):** v2 source-of-truth stays on its branch and `main`. v3 lives on **`v3-selfimprove`** (off the v2 tip); the GRPO trainer + H100 serving live in a child **`v3-selfimprove-h100`**. The plane is gated by a **per-group experiment flag** (`groups/<name>/.matclaw/experiment.json` or an env in `_secrets.json`) overriding `AGENT_MODEL` + `ANTHROPIC_BASE_URL` for **exactly one group**, re-read every poll via the existing `refreshSdkEnv`. Flipping a group into TRAIN is **data, not code, and reversible mid-session**. A startup assertion enforces that **only allowlisted experiment groups** may carry a non-prod base URL; the flag defaults OFF; absent tag fails safe to cloud Claude. Recommend `v3-selfimprove` stays a **permanent experiment fork** (no merge to source-of-truth) until Phase 0 proves positive transfer.

| Phase | What | Hardware | Exit criteria |
|---|---|---|---|
| **0 — Capture & offline eval** | Trajectory tap (Phase-0 = parse `cli-proxy-api` file logs; not token-exact, fine for eval) → Lake on NFS. Reward Assembler joins ConvergenceVerdict + energy-vs-MP + SLURM exit + dry-run gate. Frozen-eval suite + materials `benchmark_gate`. Reward-hacking RED-TEAM set. | **V100/CPU now** (LXC + NFS) | Reward suite scores real captured episodes; baseline `matclaw_last_green` frozen; red-team confirms guards hold; offline eval estimates whether a small model *could* produce passing plans (go/no-go before any GPU spend). |
| **1 — Rollout & token-faithful tap** | Stand up S0 mode-router; separate cu128/py3.13 SGLang/vLLM serving image; Polar `serve_rollout`+`serve_gateway`; `MatClawMaterialsEnv` preset (T5 then T1). Flip **one** group to TRAIN. | **V100 marginal** (serving-build spike); E-plane on V100 | One full episode runs on the trainee through Polar with a token-faithful trajectory + a valid `reward.json`; all other groups verifiably still on cloud Claude. *(If SGLang won't build on sm_70, token-faithful capture slips to Phase 1.5 with a vLLM fallback.)* |
| **2 — SFT / distillation** | Curate highest-reward (mostly cloud-Claude) trajectories; SFT/distill Qwen3.5-4B to a strong base **before** RL. | **cloud SFT now**, or V100 LoRA (slow), H100 comfortable | Distilled trainee clears a **minimum eval bar** on the frozen suite (worth RL'ing at all); else abort cheaply. |
| **3 — Online GRPO (DEFERRED)** | `v3-selfimprove-h100`: Slime/NeMo-RL GRPO consumes Polar async rollouts; candidate → Registry → Promotion Gate → 1-group canary with shadow + auto-demote. | **H100 only** (+ V100 E-plane + multi-replica serving) | A candidate clears the **full promotion contract** vs baseline; canary holds non-inferior over a rolling window before any allowlist widening. |

---

## 7. Reuse map vs new components

**Reused UNCHANGED from v2 (the leverage):**
- **CLIAPIProxy seam** `172.17.0.1:8317` — the single interception point Polar needs; v3 *extends*, never adds a new seam.
- **Per-container secret delivery** — `secret-manifest.ts` `SHARED_SECRET_KEYS` (`ANTHROPIC_AUTH_TOKEN` / `ANTHROPIC_BASE_URL` / `ANTHROPIC_API_KEY`) via stdin at spawn + IPC `_secrets.json` refresh; `refreshSdkEnv` per-poll re-read. Already the lever to set base-URL/token/model per group.
- **`--gpus all` passthrough** (`container-runner.ts:473`) — GPU plumbing into containers already exists.
- **Entire validated E-plane** — `submit_flow`→Mongo→`matclaw-jf-runner`→ssh→`sbatch`→V100S→jobstore→`fetch_results` (patched wrapper reads via `JobController.get_job_output`).
- **Verifier/reward assets** — `pymatgen_validation`→`ConvergenceVerdict`, jobstore energy/structure vs MP, SLURM exit, dry-run-validate; the materials skills (research-plan, parameter-recall, mlip-screen-vasp-final, imaginary-phonon-response) map 1:1 onto T1–T5.
- **Behavioral guards** — PreToolUse Bash guard + EXECUTION LOCALITY + `TOOL_USE_POLICY` become safety promotion-gate checks.
- **`onCalcReport` → `matclaw_calc_converged`** TZ feedback hook (`claude.ts`), `TENSORZERO_GATEWAY_URL` in `secret-manifest.ts` — a ready reward bus and inference-id join key.
- **beefcake-swarm** — `dogfood.py`/`run.py:process_issue` (orchestration loop to extend), `benchmark_gate.py` + `last_green_main.json` + bootstrap-CI gate (promotion-gate pattern), `postmortem.py` PATTERN vocabulary (curation taxonomy); the harness Polar wraps black-box.
- **Schemas** — `CalcReport`/`EvidencePointer`/`MaterialEntity`/`ConvergenceVerdict`/`MlipPrediction`/`SchedulerJobState` (`matclaw_v2.py`) as record + reward-input contracts; `sha256` enables the no-fabrication check.
- **Per-group isolation + `group_id` routing key** — clean episode boundaries + the canary boundary.

**NEW in v3:**
- Mode-aware routing layer in/front of CLIAPIProxy (fail-OPEN to PROD).
- vLLM/SGLang trainee serving (Qwen3.5-4B, cu128/py3.13, TITO token-id patch); Anthropic-Messages↔OpenAI-chat shim *only if* the endpoint isn't natively Messages.
- Polar rollout server + prewarmed nodes wrapping the harness.
- `episode_id` minting/propagation (binder).
- Trajectory Lake (Parquet/NFS + DuckDB), off the LXC.
- Reward Assembler / `RewardEngine` + `VerifierBroker` + `ComputeGovernor` + `ReferenceOracle` cache.
- `MatClawMaterialsEnv` (NeMo-Gym reset/step/reward) + TaskSuite (T1–T5) + reward-hacking red-team set.
- Frozen Eval Suite + `matclaw_last_green` + materials `benchmark_gate` port.
- Model Registry + Promotion Gate + canary manifest + auto-demotion watcher.
- RL Trainer wiring (Slime/NeMo-RL GRPO, **H100 branch only**).
- `tensorzero.toml` additions: `matclaw_eval_score` (float/episode/max), `matclaw_policy_clean` (bool/inference/max), `matclaw_regression_delta` (float/episode/min).
- Per-group experiment flag + startup allowlist assertion + hard kill-switch collapsing v3→v2-on-cloud-Claude.

---

## 8. Open strategic decisions

- **Open-weight commitment:** standardize on Qwen3.5-4B (Polar's demonstrated model) vs a larger materials-tuned base — gates serving memory, tokenizer, and the whole downstream stack.
- **Training-hardware path:** rent/burst H100 for Phase 3 vs wait for assumed future H100 — determines timeline and whether SFT also moves off V100.
- **Trainee scope:** full chat replacement (unrealistic) vs a **routed "cheap tier"** (proxy sends easy/high-volume turns to the trainee, hard turns to cloud Claude). The routed-tier framing is far more feasible and should likely be the v3 target.
- **Distill-first:** almost certainly SFT a 4B on cloud-Claude trajectories before any RL (doable pre-H100); confirm it clears a minimum eval bar to be worth RL'ing.
- **Reward-suite ownership:** is `ConvergenceVerdict` + energy-vs-MP sufficient, or do we need richer signals (property accuracy, novelty, cost-efficiency)? Who curates it — the scientific crux of whether RL improves *real* research quality.
- **Reward-hacking guards:** verifier independence (out-of-band re-run vs hash cross-check), bind T2/T3 to MP ground-truth not the verdict alone, cap reward when params fall outside skill-recommended ranges, treat guard-trip as wasted step vs large negative reward — must be RED-TEAMED before trusting the signal.
- **Reward representation / bus:** reuse the TZ feedback plane (`matclaw_eval_score` etc.) vs a bespoke `episode_id`→reward store; episode-level vs per-step shaping; the exact scalarization of {convergence, MP-energy, SLURM, dry-run, policy-clean, cost}.
- **On-policy task mix:** lean on fast MLIP-relax (dense, V100-cheap) vs slow full-DFT (sparse, richer) — trades reward latency vs signal quality.
- **Mode encoding:** base-URL path prefix vs structured auth token (PROD = absent-tag default either way).
- **Tap placement & in/out-of-proxy build:** log-parse for Phase 0 vs token-faithful tap proxy for Phase 1+; fork CLIAPIProxy vs separate front proxy.
- **Episode granularity:** one user turn vs one full task/conversation vs one `CalcReport` — affects credit assignment and `_close` finalization.
- **Governance:** auto-promote-on-green (dogfood-style) vs human-in-the-loop sign-off for a model that talks to users; canary group count + consent + widen/demote thresholds; eval-set composition + leakage policy.

---

## 9. Feasibility & honest caveats

- **The entire data flywheel + eval/gate/canary machinery delivers value on V100 with zero H100; only the GRPO optimizer crosses the H100 line.** Capture, offline eval, the materials env, SFT/distillation, and the promotion gate are all do-first.
- **Production safety is the top invariant.** Recording is a passive tee that fails OPEN to cloud Claude; trainee routing is opt-in per `group_id` defaulting to cloud; a startup assertion blocks non-prod base URLs outside the allowlist; the kill-switch collapses v3 to v2.
- **V100 serving is the binding near-term risk.** Latest vLLM/SGLang assume sm_80+/bf16/FA2/glibc≥2.28; on sm_70 the trainee path may be a stub or need a vLLM/older-SGLang/quantized fallback. **End-to-end RL is not testable today** — be honest that it waits for H100.
- **Token faithfulness is the crux and the cross-tokenizer trap.** Masks must mark injected tool-result tokens as loss=0 across many large MCP results; faithfulness must come from token-id emission, not re-tokenization. Cloud-Claude trajectories **cannot** be replayed to train Qwen — they are SFT/eval data only; RL is on-policy against the trainee.
- **Reward is sparse and delayed.** DFT terminal reward arrives minutes-to-hours later at ~a few calcs/day/group; lean on MLIP-relax (T1) + dry-run/policy-clean shaping for dense signal, treat full-DFT convergence as a delayed sparse bonus.
- **Reward hacking is real.** Convergence-alone is gameable (loose EDIFF/tiny cells); MP energy/structure agreement + scientific-sanity gates + param-range caps are the backstop, and MP has finite coverage (novel/generated structures need relative/self-consistency fallback or exclusion).
- **Polar's demonstrated domain is CODING.** Black-box wrapping should transfer, but materials episodes are longer, tool-heavier, and reward-sparser; **trainability is unproven** for this domain.
- **Small-model ceiling.** Qwen3.5-4B may never beat cloud Claude on hard tasks; the realistic win is cheaper/faster on easy high-volume tasks with cloud-Claude fallback — scope the trainee to a routing tier, not full replacement.
- **Stack drift / disk.** Pin both conda envs (verdict reproducibility) and keep the Lake + MP cache + weights on NFS with retention/compaction — the LXC will ENOSPC otherwise.
