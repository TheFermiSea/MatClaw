# Bulk NbOCl₂ Many-Body Campaign — Synthesis & Analysis of Existing Results

**Date:** 2026-06-19 · **Scope:** full re-analysis of the GW → BSE → SHG data already on disk (no new compute). **Code:** yambo 5.3.0 (full SOC), QE 7.3.1. **Analysis script:** [`analyze.py`](analyze.py); data staged at `~/NbOCl2_analysis/data/`.

This document characterizes what we have, corrects two analysis errors found by adversarial review, resolves the central "forbidden χ_xyy" question, and defines a scientifically-grounded go-forward. Every number is traced to a source file or database.

---

## 1. System & methodology (conventions locked)

- **Structure:** QE `ibrav=-13` base-centered monoclinic, unique axis b; `celldm(1)=25.5773 bohr`, `(2)=0.28938`, `(3)=0.49811`, `(5)=cos β=-0.26003` (β=105.07°). 8 atoms (2 Nb, 4 Cl, 2 O), `noncolin+lspinorb` (full SOC). **spglib (symprec 1e-7…1e-2): space group C2 (#5), point group 2, C₂ axis EXACTLY ∥ cartesian +y** (the polar axis). Not P1/Cm; mirror m_y and inversion are absent → genuinely polar class 2. The two Nb (and each Cl/O pair) are exact C₂ swap-partners under crystal-coord (x,y,z)→(y,x,−z) ≡ cartesian (X,Y,Z)→(−X,Y,−Z).
- **SHG method:** `yambo_nl` real-time dynamical-Berry-phase (Attaccalite–Grüning, PRB 88, 235113), runlevel `nloptics`, **IPA** (no excitonic kernel), rigid scissor `GfnQP_E=1.035 eV`, SOFTSIN field along y (`Field1_Dir 0|1|0`), `NLBands 55|80` (SOC degeneracy pairs), 24 fundamental frequencies over 0.5–3.5 eV, `NLstep 0.01 fs`, 4782 steps (`NLtime≈47.8 fs`), `NLDamping 0.2 eV`, `INVINT`. **NOSYM** explicit Γ-centered grids (6×3×6 and 9×4×9).
- **Energy axis (source-verified, `ypp/real_time/NL_ypp_driver.F`):** the `E [eV]` column is the **fundamental ℏω** (`VALUEs(1)=Probe_Frequency*HA2EV`, never ×order). Compare directly to Ye et al. (also fundamental ℏω).
- **Column convention (source-verified):** for `o-nl.YPP-X_probe_order_n`, the three (Im,Re) pairs are the **cartesian x,y,z components** of the n-th-harmonic Berry polarization (`NL_ypp_driver.F:197-224`, polarization transformed to cartesian in `Berry_polarization_NEQ.F`). **Column order is (Im, Re)** per pair. With field ∥ y, order_2 columns = **χ_xyy, χ_yyy, χ_zyy**.
  - *order_1 caveat:* the linear file is a hardcoded special case — yambo writes a single scalar `4π·(ê·X)` (linear response projected **along the field**) into slot 1 and force-zeros slots 2,3. So order_1's "(x)" column is the **y-projected linear response**, not cartesian-x; do not read it as a cartesian tensor.
- **Units:** cm/statvolt → pm/V via `/2.38721e-9` (bulk; no slab rescaling).

---

## 2. GW & BSE (from the real databases)

**GW (`ndb.QP`, 6×3×6, 200 bands, PPA+SOC):**
- KS: direct gap **0.896 eV** @k10, indirect **0.816 eV**.
- **QP: indirect gap 1.851 eV** (VBM k64 → CBM k16), **direct gap 1.921 eV @k10**.
- The rigid scissor 1.035 eV ≈ the *band-edge* opening (k10: 0.896→1.921 = 1.025 eV), **but the QP correction is not rigid** — mean valence shift −0.53 eV, mean conduction +0.82 eV (avg opening ~1.35 eV), Z≈0.80. A single rigid scissor therefore **under-corrects off-edge transitions** that matter for the higher-energy SHG.
- QP-JDOS (occ 64–66 → vir 67–69): band-edge ~2.0 eV, a peak at 2.67 eV, **global max at 3.99 eV** (manifold 3.7–4.2 eV) — the deep O-p/Nb-d → Nb-d transitions.

**BSE-SEX (6×3×6, bare KS + SEX kernel, SLEPc; KS-referenced axis):**
- Lowest **bright** exciton is **y-polarized at 0.485 eV (KS)**; x at 0.909, z at 0.848; absolute onset ~0.244–0.30 eV.
- **QP-aligned (shift +1.025 eV):** lowest bright y-exciton **≈1.51 eV**, absolute onset ≈1.27 eV → **E_b ≈ 0.34–0.65 eV** (vs the 1.85–1.92 eV gap). Corroborates the prior ~0.65 eV and Ding (2024).

---

## 3. SHG χ⁽²⁾ — the full complex tensor (corrected)

> **Two analysis errors found by adversarial review and fixed here:** (1) the complex parts were built with **Re/Im swapped** (the file is (Im,Re) per pair). Magnitudes/peak positions are unaffected, but the Re/Im character and an apparent Kramers–Kronig failure were artifacts of the swap. (2) The earlier label "convergence noise" for χ_xyy was wrong — see §4.

![chi_yyy complex](fig/fig1_chi_yyy_complex.png)

**χ_yyy (the C₂-allowed, dominant, polar component):**

| grid | peak \|χ_yyy\| | at ℏω | character at peak |
|---|---|---|---|
| 6×3×6 (108 k) | 61.0 pm/V | 2.75 eV | Re=−59, Im=−16 → **dispersive** |
| 9×4×9 (324 k) | 105.8 pm/V | 2.25 eV | Re=−38, Im=+99 → **absorptive** |

As k densifies the peak **sharpens, red-shifts 2.75→2.25 eV, and turns absorptive (Im-dominated)** — the expected signature of the spectrum properly assembling onto the **two-photon p→d resonance** (2ℏω=4.5 eV lands in the QP-JDOS manifold at 3.7–4.2 eV; cf. Ye's "peak B" at 2ℏω=4.8 eV, red-shifted here by the G0W0-vs-HSE gap). **Kramers–Kronig** (corrected convention) residual ≈0.13–0.3 — causally consistent, window-limited (not a problem). See [fig4](fig/fig4_kk_check.png).

![SHG vs absorption](fig/fig5_shg_vs_absorption.png)

**Anisotropy & THG:** χ_yyy ≫ χ_xyy ≫ χ_zyy≈0; the dominant polar-y response matches the BSE oscillator-strength anisotropy. Third-harmonic χ⁽³⁾ (order_3) is available ([fig6](fig/fig6_thg.png)) for completeness.

---

## 4. The "forbidden" χ_xyy — diagnosed (the key result)

![components overview](fig/fig2_components_overview.png)
![chi_xyy investigation](fig/fig3_chi_xyy_investigation.png)

Observation: χ_xyy is **nominally C₂-forbidden** (odd number of x/z indices), yet reaches 18.5 pm/V (6×3×6) → **36.3 pm/V** (9×4×9) — i.e. it **grows with k** and holds a peak ratio ~0.3 to χ_yyy, while χ_zyy (equally forbidden) stays ≈0. This is neither random noise nor a vanishing convergence tail.

**Verdict (high confidence, multi-agent + spglib): a deterministic k-grid symmetry artifact, not physics.**
- Under exact C₂‖y electric-dipole symmetry, χ_xyy = χ_zyy = 0 (Neumann; Boyd Table; Birss class 2). **SOC does not change this** — a nonmagnetic, time-reversal-symmetric crystal obeys Neumann's principle with its crystallographic point group regardless of SOC; χ⁽²⁾ is a T-even polar (i-)tensor. Quantum-geometric/shift-current terms share the same selection rules, so they cannot create a forbidden component either.
- **Mechanism:** the C₂ operation in reduced coords is the swap (k₁,k₂,k₃)→(k₂,k₁,−k₃), which **exchanges the first two reciprocal axes**. Our Γ-centered grids have **different divisions on those axes (6≠3, 9≠4)**, so the mesh is **not closed under C₂**: 50% of points (6×3×6) and **97%** (9×4×9) have no C₂ partner. With NOSYM (no response symmetrization) the discrete BZ sum cannot cancel the C₂-odd contribution → it leaks into χ_xyy, and **grows** because 9×4×9 is *more* unbalanced. χ_zyy stays ≈0 because the orthogonal z→−z part of C₂ *is* always grid-closed on a Γ-centered mesh. The complex ratio χ_xyy/χ_yyy is frequency-dependent (not a constant rotation), consistent with a partial-BZ-sum leak rather than a frame rotation.
- **Decisive confirmation (go-forward):** re-run on a **C₂-closed grid** (N₁=N₂ on the swapped axes, or symmetry ON so yambo symmetrizes the response) → χ_xyy must collapse toward 0 while χ_yyy is preserved. A **SOC-off control** is a useful secondary discriminator.

> **✅ CONFIRMED (2026-06-20, job 3278, control `control_c2closed/`).** Rebuilt the SHG on a **C₂-closed 6×6×6 (N₁=N₂=6)** grid, everything else identical. Result: **max\|χ_xyy\| = 0.07 pm/V** (vs 18.5 on 6×3×6, 36.3 on 9×4×9 — a **×260 collapse**; ratio χ_xyy/χ_yyy 0.30 → **0.001**), while **χ_yyy is preserved (101.6 pm/V)** and χ_zyy stays ≈0. All four pre-registered criteria passed (abs<5, rel<0.05, RMS<0.05, χ_yyy sane). **The "forbidden-but-large" χ_xyy was entirely a k-grid-not-C₂-closed numerical artifact** — not physics, not SOC, not quantum geometry. The physical bulk-NbOCl₂ y-field SHG response is χ_yyy alone (χ_xyy=χ_zyy=0), fully consistent with C₂. See `fig/fig7_c2closed_control.png`. *(Codex-reviewed, hardened scripts; the 6×6×6 χ_yyy is NOT a converged value — axis-2 went 3→6 — so do not quote it as converged.)*

**Consequence:** χ_xyy is a *convergence/grid diagnostic*, not a physical SHG channel — but the diagnosis carries a real lesson: **all future SHG grids must be C₂-closed (N₁=N₂ on the two in-plane swapped axes)**, which our 6×3×6 and 9×4×9 were not. This likely also slowed χ_yyy convergence.

---

## 5. Literature placement (corrected, apples-to-apples)

- **Ye et al., Nat. Commun. 14, 5911 (2023)** — χ_yyy ~160 pm/V @ ℏω=2.4 eV (peak B, two-photon p→d); χ_yxx ~120 @2.2; χ_yzz ~110 @4.8. **Sum-over-states (NOPSS) + HSE06 scissor, EXCITON-FREE; apparently SOC-FREE** (Methods make no mention of SOC/noncollinear/relativistic; SI not checked — state as "apparently SOC-free", not verified). Monolayer C₂v (5 components). Fundamental-ℏω axis.
- **Our IPA χ_yyy = 106 pm/V @ ℏω=2.25 eV** — same axis, same resonance mechanism, 66% of Ye, peak within 0.15 eV (≈ the 1.85 vs 1.98 eV gap difference). Both exciton-free, so the deficit is **k-convergence + band window + method (RT vs SOS) + SOC**, *not* missing excitons.
- **Bulk C₂ (ours) vs Ye's monolayer C₂v:** bulk C₂ additionally allows χ_xyz, χ_yxz, χ_zxy (d14/d25/d36) — a genuine bulk signature to look for (distinct from the truly-forbidden χ_xyy).
- **SOC:** Ye appears SOC-free (no SOC in their Methods; SI unchecked); the same group showed SOC "significantly" changes polar-crystal SHG (BiB₃O₆, PRB 106, 195126). Our full-SOC calc may therefore probe physics Ye does not capture — to be quantified by a SOC-on/off comparison (and don't lean on the Abdelwahab NbOI₂ pm/V numbers as primary support until their SI is in hand).
- **Scale check:** NbOI₂ (Abdelwahab, Nat. Photonics 2022) χ_eff ~190 pm/V (1130 strained); Guo (Nature 2023) NbOCl₂ ~100 pm/V; h-BN ~20, LiNbO₃ ~50. Our 61–106 pm/V is the right family scale.
- **Excitonic benchmark:** **Ding et al., JPCL 15, 7191 (2024)** — real-time many-body (GW-BSE) NbOCl₂ SHG, exciton-dominated; the correct comparison for our planned TD-SEX step (peak χ value paywalled).

---

## 6. Status & scientifically-grounded go-forward

**What is solid:** the GW gaps (QP indirect 1.85 / direct 1.92 eV), the BSE excitons (E_b ~0.34–0.65 eV, y-dominant), the χ_yyy spectrum shape/position/anisotropy, the two-photon p→d assignment, the conventions, and the χ_xyy artifact diagnosis.

**What is not converged / open:** (i) χ_yyy magnitude is still climbing (61→106; ~66% of Ye) on **C₂-broken** grids; (ii) excitonic effects absent (IPA); (iii) only the y-field component measured (1 of the C₂-allowed set); (iv) rigid scissor under-corrects off-edge; (v) propagation/frequency-grid sensitivity unquantified.

**Recommended sequence (each reuses the validated chain; multi-node IB per the cluster docs):**
1. **C₂-closed-grid control (cheap, decisive first):** rerun yambo_nl on a grid with **N₁=N₂** on the swapped axes (e.g. 6×6×6, and symmetry-ON variant). Confirms χ_xyy→0 and gives the *correct* χ_yyy on a symmetric mesh — this is the gate before any expensive convergence push. **✅ DONE (see §4).**
2. **k-convergence of χ_yyy** on C₂-closed grids (e.g. 9×9×9 → 12×12×12) until successive increments ≤10% + plateau; refine the frequency step near the 2.0–2.5 eV peak. **Now staged via the engine: `docs/nbocl2/staged/ladder_*`.**
3. **Full tensor:** field along x and z → χ_yxx, χ_yzz (+ the bulk-only d14/d25/d36, which are MIXED-field, not pure-axis). **Staged: `staged/tensor_x_9x9x9`, `staged/tensor_z_9x9x9`.**
4. **Excitonic TD-SEX** (em1s already built) → the exciton-resolved spectrum; benchmark vs Ding 2024. **Staged: `staged/tdsex_6x6x6` (promote em1s to /cluster/shared first).**
5. **SOC-off control** + **state-dependent QP** (GfnQPdb instead of rigid scissor) to quantify SOC and the off-edge correction.

> **Consolidated:** the ad-hoc per-run sbatch ritual is now the config-driven `matclaw_campaign` engine — see [`v4-prep-analysis.md`](v4-prep-analysis.md) and `python/matclaw_campaign/`.

---

*Figures and the analysis script are in this directory. Raw data staged at `~/NbOCl2_analysis/data/`; run dirs on the cluster (`/cluster/shared/matclaw/shg_3node`, `vasp-01:/scratch/gw_rung_200b_8Ry_c8`, `vasp-02:/scratch/{bse_par,shg_prod}`).*
