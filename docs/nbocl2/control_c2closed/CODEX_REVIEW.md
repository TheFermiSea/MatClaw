# Codex deep review (gpt-5.5, high reasoning, web search) — 2026-06-19

Verbatim final verdict from `codex --search exec` over the control setup + the χ_xyy diagnosis. Hard-blocker fixes have been applied to `01_dft.sbatch`/`02_shg.sbatch` (see README "Reviewed by Codex").

## Bottom line
The C2-closed-grid control is scientifically worth running, but the original sbatch wrappers were not safe to submit (continued after failures). The 6×6×6 grid is a strong test for the forbidden `chi_xyy` artifact, but **not** a final convergence study for `chi_yyy`. Fix the job gating first, then run 6×6×6; add symmetry-ON/SOC-off only as follow-ups or if the result is ambiguous.

## A. Control setup
- **6×6×6 is the right first control** — recomputed closure: 6×3×6 → 54/108 unpaired, 9×4×9 → 315/324 unpaired, 6×6×6 exactly closed under (k1,k2,k3)→(k2,k1,−k3).
- Not fully decisive for **chi_yyy** convergence (axis-2 3→6 may legitimately move it). Does not invalidate the chi_xyy verdict; just don't call the 6×6×6 chi_yyy converged.
- **Hard blocker (FIXED):** `set -uo pipefail` without abort — scripts logged RCs but continued, could stage a stale/partial SAVE (01) or run ypp_nl after a failed yambo_nl and print an empty/old verdict (02). Fix = abort on any non-zero RC; require SCF/NSCF/p2y/setup/NL/PPNL all RC=0 and order_2 nonempty.
- **Gate too weak (FIXED):** also gate on no `[ERROR]`, exactly 216 k-points, `SAVE/ndb.kindx` present, no `G1-G2`/qindx pathology — not just `uniform: yes`.
- **nbnd=100 adequate** for this control (NLBands tops at 80); not a production convergence proof.
- **SCF/NSCF split acceptable** (sym-on 6×3×6 density → nosym/noinv explicit 6×6×6 optical grid); ibrav=-13/restart risk is operational (fresh prefix/outdir; verify NSCF log reports the full grid).
- **yambo params reasonable** for a clean symmetry verdict. Confirmed against the yambo wiki: field `0|1|0` → X²·yy; columns 2/3,4/5,6/7 = Im/Re of x,y,z response; NLDamping = finite dephasing; ypp_nl should not add extra damping.
- **Verdict threshold too absolute (FIXED):** require `max|chi_xyy| < 5 pm/V` **and** `< 0.05·max|chi_yyy|`, chi_zyy noise-scale, chi_yyy not collapsed/pathological, and the RMS over 1.5–3 eV also collapses.

## B. Diagnosis and physics
- **Symmetry diagnosis sound.** C2 about y = Cartesian diag(−1,+1,−1); a 3rd-rank ED tensor element survives iff the index sign-product is +1 → chi_xyy and chi_zyy forbidden. Allowed contracted C2 set: d14,d16,d21,d22,d23,d25,d34,d36; d12 = chi_xyy/2 not allowed. **SOC does not relax crystallographic Neumann selection rules** for a nonmagnetic, T-symmetric crystal (it changes amplitudes, not the allowed set).
- **k-grid mechanism sound.** C2 swaps reduced axes 1↔2 and flips 3; N1≠N2 breaks the discrete cancellation for x-odd components; chi_zyy stays ~0 because the z-flip is closed on Γ-centered grids. Data backs it: chi_xyy/chi_yyy median ≈ 0.33 (6×3×6) / 0.30 (9×4×9), chi_zyy a few pm/V.
- **Column convention correct** (`analyze.py` builds Re+iIm from (Im,Re) pairs; matches headers + yambo docs). Order-1 caveat plausible but not re-verified against local yambo source (source tree not on this host — note: it WAS verified against the GitHub source by the upstream analysis workflow).
- **Ye comparison mostly sound;** word carefully: Ye monolayer chi_yyy ~160 pm/V @ ℏω=2.4 eV, HSE06 + NOPSS sum-over-states, excitons excluded; **no explicit SOC statement found** in the accessible text → say "apparently SOC-free unless SI says otherwise," not "source-verified."
- **Attaccalite–Grüning match real** (real-time dynamical Berry-phase NLO; gauge/covariant-derivative discussion; scissor + TD-screened-exchange as the path beyond IPA).
- **Could not web-verify** the Abdelwahab NbOI₂ tensor/numbers — don't use 190/1130 pm/V as primary support until the paper/SI is in hand (the C2 tensor conclusion doesn't depend on it).

## C. Ranked recommendations
1. **Fix sbatch failure gates before submitting** — the only hard "don't spend cluster time yet" issue. *(Done.)*
2. **Run the 6×6×6 NOSYM control** after the fix; decisive for the chi_xyy artifact if the absolute + relative + RMS collapse criteria pass.
3. **If chi_xyy does NOT collapse, do not jump to SOC physics** — first do a symmetry-ON / symmetrized-extraction check on a grid yambo accepts, then re-check axis/frame convention.
4. **Do not run SOC-off before the C2-closed control** (SOC-off is for Ye comparison / allowed-component amplitudes, not for deciding whether forbidden chi_xyy is physical).
5. **After the control passes,** move to C2-closed convergence grids (9×9×9, then maybe 12×12×12) and full-tensor fields; only then spend TD-SEX time.
