# Codex review brief — NbOCl₂ SHG: C₂-closed-grid control + the χ_xyy diagnosis

You are reviewing a computational-materials setup + its scientific reasoning. Be skeptical and rigorous; verify against primary literature (use web search). Read the local files listed below.

## What to review (two things)
1. **The C₂-closed-grid control** (`README.md`, `01_dft.sbatch`, `02_shg.sbatch`, `nscf_666.in`, `scf.in`, `nl.in`, `ppnl.in`, `setup.in` in this directory). Will it *decisively* test the hypothesis that the symmetry-forbidden χ_xyy is a k-grid-not-closed-under-C₂ artifact? Is every QE/yambo detail correct?
2. **The diagnosis & analysis** behind it (`../shg-campaign-synthesis.md`, `../analyze.py`). Is the mechanism correct? Are the conclusions sound vs the literature?

## The claim chain to scrutinize
- Bulk NbOCl₂ is space group **C2 (#5)**, C₂ axis ∥ cartesian y (spglib, symprec 1e-7…1e-2). Under exact electric-dipole C₂, **χ_xyy is forbidden** (odd # of x/z indices). **SOC does not relax this** (nonmagnetic, T-symmetric → crystallographic point group governs the T-even polar χ⁽²⁾ via Neumann). ← verify this symmetry argument.
- yambo_nl (Attaccalite–Grüning real-time dynamical Berry phase) was run with **NOSYM** on Γ-centered grids 6×3×6 and 9×4×9. χ_xyy = 18.5→36.3 pm/V (grows with k), ratio ~0.3 to χ_yyy; χ_zyy ≈ 0.
- **Proposed mechanism:** C₂ in reduced coords is the swap (k₁,k₂,k₃)→(k₂,k₁,−k₃), exchanging the first two reciprocal axes; with N₁≠N₂ the mesh is not closed under C₂ (50%/97% unpaired), so the C₂-odd part doesn't cancel and leaks into χ_xyy, *growing* because the finer grid is more unbalanced; χ_zyy stays 0 because z→−z is always grid-closed. ← is this the right explanation? Are there alternative/confounding explanations (gauge convergence, length-vs-velocity gauge, scissor, frame mapping)?
- **Control:** rebuild SHG on **6×6×6 (N₁=N₂=6, C₂-closed, nosym, explicit Γ-centered)**, everything else identical → predict χ_xyy collapses to ~0, χ_yyy preserved.

## Specific questions for you
1. Is **6×6×6 the right control grid**, or does changing axis-2 (3→6) confound the test by also moving χ_yyy convergence? Would a symmetry-ON run, or a third grid, or a frame-rotation check be more decisive? Is the "χ_xyy<5 pm/V ⇒ confirmed" threshold reasonable?
2. Is **nbnd=100** adequate (SHG window tops at band 80)? Is the **SCF density-grid (6×3×6) + nscf optical-grid (6×6×6)** split correct? Any QE `ibrav=-13` / nosym / restart pitfalls?
3. Is the **yambo_nl input** (NLBands 55|80 degeneracy pairs, NLstep 0.01 fs, NLtime −1 = auto, INVINT, NLDamping 0.2, rigid scissor GfnQP_E 1.035, SOFTSIN field 0|1|0, IPA) correct and converged-enough for a clean χ_xyy verdict? Should NLtime/NLstep/NLDamping be checked?
4. Does the **column convention** (file order (Im,Re); order_2 cols = cartesian χ_xyy,χ_yyy,χ_zyy; order_1 = along-E scalar) match yambo source/docs? (We claim source-verified.)
5. Is the **physics interpretation** sound — χ_yyy 106 pm/V @2.25 eV vs Ye 160 @2.4 eV (both exciton-free; Ye also SOC-free); two-photon p→d assignment; QP gaps 1.85/1.92 eV; the go-forward (denser C₂-closed grids, full tensor, TD-SEX, SOC-off)?
6. Anything wrong, missing, or that would waste cluster time?

## Verified literature (cross-check against primary sources via web search)
- **Attaccalite & Grüning, PRB 88, 235113 (2013)** (arXiv:1309.4012) — yambo real-time dynamical-Berry-phase SHG; gauge/k-derivative subtleties.
- **Grüning, Sangalli, Attaccalite, PRB 94, 035149 (2016)** — TD-HSEX extension.
- **Ye et al., Nat. Commun. 14, 5911 (2023)** (arXiv:2302.12984) — NbOCl₂ SHG; χ_yyy ~160 pm/V @ ℏω=2.4 eV (fundamental axis); HSE06 scissor, NOPSS sum-over-states, **exciton-free and SOC-free**; monolayer C₂v (5 components).
- **Abdelwahab et al., Nat. Photonics 16, 644 (2022)** — NbOI₂ (≠NbOCl₂), C2, 8 nonzero d-elements: d14,d16,d21,d22,d23,d25,d34,d36 (χ_xyy=d12 NOT among them). χ=2d. χ_eff ~190 (1130 strained) pm/V.
- **Ding et al., JPCL 15, 7191 (2024)** (doi:10.1021/acs.jpclett.4c01677) — excitonic real-time NbOCl₂ SHG (the TD-SEX benchmark; χ value paywalled).
- **Jiang et al., PRB 106, 195126 (2022)** — SOC "significantly changes" polar-crystal SHG (BiB₃O₆) — same group as Ye; precedent that SOC matters.
- yambo wiki: "Real time approach to non-linear response (SHG)", "Second harmonic generation of 2D-hBN". yambo source: `ypp/real_time/NL_ypp_driver.F`, `RT_X_effective.F`, `src/hamiltonian/Berry_polarization_NEQ.F`.
- C₂ χ⁽²⁾ tensor tables: Boyd "Nonlinear Optics" Table 1.5.2; Birss class 2.

Raw SHG/GW/BSE data (if you want to recompute): `~/NbOCl2_analysis/data/{g636,g949}/order_*`, `bse/eps_*`, `gw/r_gw`. The cluster run dirs are referenced in the synthesis doc.

Please produce a structured review: (A) control setup — correct? decisive? fixes needed; (B) diagnosis/physics — sound? literature check; (C) ranked recommendations before submitting.
