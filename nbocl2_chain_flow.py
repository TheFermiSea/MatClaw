#!/usr/bin/env python3
"""
NbOCl2 (mp-1025567) overnight chained VASP flow — V1 validated design.

Chain (one submit_flow -> jobflow-remote auto-advances the DAG):
  job1  MACE-MP-0 ion+cell pre-relax (fix_symmetry=True to hold polar C2)
  job2  PBE + D3-BJ VASP relax  (ISIF=3, vasp_std)
  job3  static + SOC noncollinear (vasp_ncl via run_vasp_kwargs)

Run inside the runner container, NOT on the host:
  docker exec -e MP_API_KEY=... matclaw-jf-runner python3 /path/nbocl2_chain_flow.py
The submit line is COMMENTED OUT — this is the V1 design artifact, no production submit.
"""
import os
from pymatgen.core import Structure
from jobflow import Flow
from atomate2 import SETTINGS

# ---------- structure ----------
# Fetch fresh, or load the validated CIF written in V1:
#   from mp_api.client import MPRester
#   with MPRester(os.environ["MP_API_KEY"]) as m:
#       s = m.get_structure_by_material_id("mp-1025567")
s = Structure.from_file("/home/node/jfremote-state/nbocl2/mp-1025567.cif")
nsites = len(s)  # 8: Nb2 Cl4 O2, C2 (#5) polar
assert nsites == 8

# ---------- job1: MACE-MP-0 pre-relax ----------
from atomate2.forcefields.jobs import ForceFieldRelaxMaker
mace_maker = ForceFieldRelaxMaker(
    force_field_name="MACE-MP-0",
    relax_cell=True,
    fix_symmetry=True,        # hold the polar C2 symmetry during cheap pre-relax
    symprec=0.01,
    relax_kwargs={"fmax": 0.02},
)
j1 = mace_maker.make(s)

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
    "IVDW": 12,                 # Grimme D3 with Becke-Johnson damping
    "LMAXMIX": 4, "LORBIT": 11,
}
relax_gen = RelaxSetGenerator(
    user_incar_settings=relax_incar,
    user_kpoints_settings={"reciprocal_density": 64},   # -> 6x3x3 Gamma (paper-level in-plane density, full 3D)
    user_potcar_functional="PBE_64",
)
relax_maker = RelaxMaker(input_set_generator=relax_gen, name="NbOCl2 PBE+D3 relax")
j2 = relax_maker.make(j1.output.structure)

# ---------- job3: static + SOC (noncollinear) -> vasp_ncl ----------
from atomate2.vasp.jobs.core import StaticMaker
from atomate2.vasp.sets.core import StaticSetGenerator
soc_incar = {
    "ENCUT": 520, "EDIFF": 1e-6,
    "LSORBIT": True,            # noncollinear -> REQUIRES vasp_ncl
    "ISYM": -1,                 # no symmetry under SOC
    "ISMEAR": -5,               # tetrahedron for DOS (SIGMA ignored)
    "SAXIS": [0, 0, 1],
    # MAGMOM MUST be a dict species->3-vector (a flat list crashes pymatgen 2026.5.4):
    "MAGMOM": {"Nb": [0, 0, 0.6], "Cl": [0, 0, 0.0], "O": [0, 0, 0.0]},
    "PREC": "Accurate", "LREAL": False, "LASPH": True,
    "NCORE": 1, "KPAR": 1, "ALGO": "Normal", "NELM": 200,
    "LWAVE": True, "LCHARG": True,   # hand off to downstream GW
    "IVDW": 12, "LMAXMIX": 4, "LORBIT": 11,
}
soc_gen = StaticSetGenerator(
    user_incar_settings=soc_incar,
    user_kpoints_settings={"reciprocal_density": 200},   # -> 9x5x5 Gamma (denser for DOS/GW handoff)
    user_potcar_functional="PBE_64",
)
soc_maker = StaticMaker(
    input_set_generator=soc_gen,
    name="NbOCl2 SOC static",
    # KEY: atomate2 run_vasp does NOT auto-select VASP_NCL_CMD on LSORBIT.
    # Route this job's binary to vasp_ncl explicitly.
    # IMPORTANT (V2 smoke finding): do NOT use SETTINGS.VASP_NCL_CMD here.
    # SETTINGS is read at flow-BUILD time inside the runner container, where
    # ATOMATE2_VASP_NCL_CMD is NOT exported (it lives only in the worker pre_run,
    # which runs at job RUNTIME on the compute node). SETTINGS.VASP_NCL_CMD therefore
    # bakes in the bare default 'vasp_ncl' (no mpirun wrapper) -> single-rank launch.
    # atomate2.vasp.run.run_vasp does vasp_cmd = expandvars(vasp_cmd) at RUNTIME, so
    # passing the literal env-var reference defers resolution to the node, where the
    # pre_run has exported the full mpirun-wrapped command. Verified in V2 smoke.
    run_vasp_kwargs={"vasp_cmd": "$ATOMATE2_VASP_NCL_CMD"},
)
j3 = soc_maker.make(j2.output.structure)

flow = Flow([j1, j2, j3], name="NbOCl2 MACE->PBE+D3 relax->SOC static")

if __name__ == "__main__":
    # V1: build-only verification (no compute, no submit).
    d = flow.as_dict()
    from monty.json import MontyDecoder
    MontyDecoder().process_decoded(d)
    print("FLOW BUILDS OK:", [j.name for j in flow.jobs])
    print("SOC vasp_cmd ->", soc_maker.run_vasp_kwargs)
    # PRODUCTION (V2 only, after GO):
    # from jobflow_remote import submit_flow
    # submit_flow(flow, project="matclaw",
    #             resources={"time": "8:00:00", "partition": "gpu_ai", "qos": "ai_opportunistic",
    #                        "nodes": 1, "ntasks": 1, "gres": "gpu:1"})
