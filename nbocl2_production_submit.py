#!/usr/bin/env python3
"""
NbOCl2 (mp-1025567) PRODUCTION overnight chained VASP flow — V1 validated design.

ONE submit -> jobflow-remote auto-advances the DAG overnight:
  job1  MACE-MP-0 ion+cell pre-relax (fix_symmetry=True to hold polar C2)
  job2  PBE + D3-BJ VASP relax  (ISIF=3, ENCUT 520, EDIFF 1e-6, EDIFFG -0.015, vasp_std)
  job3  static + SOC noncollinear (vasp_ncl via run_vasp_kwargs, dense k-mesh, LWAVE/LCHARG=T)

Run inside the runner container:
  docker exec -e MP_API_KEY=... matclaw-jf-runner python3 /home/node/jfremote-state/nbocl2/nbocl2_production_submit.py
"""
import os
from pymatgen.core import Structure
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
from jobflow import Flow

# ---------- structure: MPRester canonical, validated CIF fallback ----------
s = None
src = None
try:
    from mp_api.client import MPRester
    with MPRester(os.environ["MP_API_KEY"]) as m:
        s = m.get_structure_by_material_id("mp-1025567")
    src = "MPRester mp-1025567"
except Exception as e:
    print("MPRester fetch failed, falling back to validated CIF:", repr(e), flush=True)
    s = Structure.from_file("/home/node/jfremote-state/nbocl2/mp-1025567.cif")
    src = "CIF /home/node/jfremote-state/nbocl2/mp-1025567.cif"

nsites = len(s)
sga = SpacegroupAnalyzer(s, symprec=0.01)
sg_num = sga.get_space_group_number()
la = s.lattice
print(f"STRUCTURE source={src}", flush=True)
print(f"  formula={s.composition.formula}  nsites={nsites}  SG=#{sg_num}", flush=True)
print(f"  a/b/c={la.a:.4f}/{la.b:.4f}/{la.c:.4f}  ang={la.alpha:.3f}/{la.beta:.3f}/{la.gamma:.3f}", flush=True)

# Pre-submit STRUCTURE GATE
elems = {str(el): int(round(c)) for el, c in s.composition.get_el_amt_dict().items()}
assert nsites == 8, f"expected 8 atoms, got {nsites}"
assert sg_num == 5, f"expected SG #5 (C2 polar), got #{sg_num}"
assert elems.get("Nb") == 2 and elems.get("O") == 2 and elems.get("Cl") == 4, f"unexpected comp {elems}"
print("STRUCTURE GATE OK: 8 atoms, Nb2 O2 Cl4, SG C2 #5 polar", flush=True)

# ---------- job1: MACE-MP-0 pre-relax ----------
from atomate2.forcefields.jobs import ForceFieldRelaxMaker
j1 = ForceFieldRelaxMaker(
    force_field_name="MACE-MP-0",
    relax_cell=True,
    fix_symmetry=True,
    symprec=0.01,
    relax_kwargs={"fmax": 0.02},
).make(s)

# ---------- job2: PBE + D3-BJ VASP relax (ISIF=3, vasp_std) ----------
from atomate2.vasp.jobs.core import RelaxMaker
from atomate2.vasp.sets.core import RelaxSetGenerator
relax_incar = {
    "ENCUT": 520, "EDIFF": 1e-6, "EDIFFG": -0.015,
    "ISIF": 3, "IBRION": 2, "NSW": 99,
    "ISMEAR": 0, "SIGMA": 0.05, "ISPIN": 1,
    "PREC": "Accurate", "LREAL": False, "LASPH": True,
    "NCORE": 1, "KPAR": 1, "ALGO": "Normal", "NELM": 200,
    "LWAVE": False, "LCHARG": False,
    "IVDW": 12, "LMAXMIX": 4, "LORBIT": 11,
}
relax_gen = RelaxSetGenerator(
    user_incar_settings=relax_incar,
    user_kpoints_settings={"reciprocal_density": 64},
    user_potcar_functional="PBE_64",
)
j2 = RelaxMaker(input_set_generator=relax_gen, name="NbOCl2 PBE+D3 relax").make(j1.output.structure)

# ---------- job3: static + SOC (noncollinear) -> vasp_ncl ----------
from atomate2.vasp.jobs.core import StaticMaker
from atomate2.vasp.sets.core import StaticSetGenerator
soc_incar = {
    "ENCUT": 520, "EDIFF": 1e-6,
    "LSORBIT": True, "ISYM": -1, "ISMEAR": -5, "SAXIS": [0, 0, 1],
    "MAGMOM": {"Nb": [0, 0, 0.6], "Cl": [0, 0, 0.0], "O": [0, 0, 0.0]},
    "PREC": "Accurate", "LREAL": False, "LASPH": True,
    "NCORE": 1, "KPAR": 1, "ALGO": "Normal", "NELM": 200,
    "LWAVE": True, "LCHARG": True,
    "IVDW": 12, "LMAXMIX": 4, "LORBIT": 11,
}
soc_gen = StaticSetGenerator(
    user_incar_settings=soc_incar,
    user_kpoints_settings={"reciprocal_density": 200},
    user_potcar_functional="PBE_64",
)
soc_maker = StaticMaker(
    input_set_generator=soc_gen,
    name="NbOCl2 SOC static",
    # Defer vasp_ncl resolution to RUNTIME via worker pre_run env var (V2 finding).
    run_vasp_kwargs={"vasp_cmd": "$ATOMATE2_VASP_NCL_CMD"},
)
j3 = soc_maker.make(j2.output.structure)

flow = Flow([j1, j2, j3], name="NbOCl2 PRODUCTION MACE->PBE+D3 relax->SOC static")

# Build-time round-trip sanity (no compute)
from monty.json import MontyDecoder
MontyDecoder().process_decoded(flow.as_dict())
print("FLOW BUILDS OK:", [j.name for j in flow.jobs], flush=True)
print("SOC vasp_cmd ->", soc_maker.run_vasp_kwargs, flush=True)
print("FLOW UUID (pre-submit) ->", flow.uuid, flush=True)

# ---------- PRODUCTION SUBMIT (worker default resources: gpu_ai, 06:00:00 per-step) ----------
from jobflow_remote import submit_flow
result = submit_flow(flow, project="matclaw")
print("SUBMIT RESULT ->", result, flush=True)
print("FLOW UUID ->", flow.uuid, flush=True)
print("JOB UUIDS ->", [j.uuid for j in flow.jobs], flush=True)
