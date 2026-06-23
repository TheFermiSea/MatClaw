"""Single-sourced physical constants and the validated golden values.

These were duplicated across docs/nbocl2/analyze.py, 02_shg.sbatch and the docs;
the engine owns ONE copy so the generator and the analysis can never desync
(the very bug v4-prep-analysis.md sec 4.6 is built to kill).
"""

# cm/statvolt -> pm/V conversion divisor (yambo o-nl chi(2) units).
# |chi|_pmV = hypot(Re, Im) / CHI_CM_STV_TO_PMV.
CHI_CM_STV_TO_PMV = 2.38721e-9

# GW+SOC QP gaps and the KS->QP alignment shift (eV).
# CANONICAL values (RESUME.md / shg-campaign-synthesis.md). NOTE: the legacy
# docs/nbocl2/analyze.py hardcodes EG_D=1.93 — that is a rounding bug (should be
# 1.921); the engine is the single source of truth.
EG_I = 1.851  # QP indirect gap
EG_D = 1.921  # QP direct gap
SHIFT = 1.025  # QP_direct - KS_direct, aligns BSE (KS axis) onto the QP/SHG axis

# Validated golden control results (6x6x6 C2-closed, field y, IPA+scissor).
# Recomputed from control_c2closed/result_order_2.dat; pin the convention + the
# chi_xyy artifact collapse in test_chi.py.
GOLDEN_CHI_YYY_PEAK_PMV = 101.56
GOLDEN_CHI_YYY_PEAK_EV = 2.75
GOLDEN_CHI_XYY_MAX_PMV = 0.066  # the "forbidden" component, collapsed (~0)
GOLDEN_CHI_ZYY_MAX_PMV = 0.44
GOLDEN_N_FREQ_ROWS = 24

# Cluster topology (current Proxmox cluster; the bare-metal rebuild will revise).
CLUSTER_NODES = ("vasp-01", "vasp-02", "vasp-03")
SLOW_NODE = "vasp-02"  # ~1.6x slower Proxmox artifact -> exclude for multi-node SHG
