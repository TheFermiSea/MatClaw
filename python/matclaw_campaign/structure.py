"""The bulk NbOCl2 cell, defined ONCE (was duplicated 3x across scf.in /
nscf_*.in / make_grid.py).

QE ibrav=-13 base-centered monoclinic, unique axis b. spglib: space group
C2 (#5), C2 axis EXACTLY || cartesian +y (the polar axis). The two Nb (and each
Cl/O pair) are exact C2 swap-partners under crystal coords (x,y,z)->(y,x,-z).
Source: docs/nbocl2/control_c2closed/{scf.in,nscf_666.in}.
"""

from __future__ import annotations

# &SYSTEM cell parameters (verbatim from the validated control deck).
CELLDM = {
    "ibrav": -13,
    "celldm(1)": 25.5773290980,
    "celldm(2)": 0.2893834292,
    "celldm(3)": 0.4981125929,
    "celldm(5)": -0.2600336397,
}
NAT = 8
NTYP = 3
ECUTWFC = 80.0
ECUTRHO = 320.0

# (symbol, mass, pseudopotential filename) — order matters for QE.
SPECIES = (
    ("Nb", 92.906, "Nb.upf"),
    ("O", 15.999, "O.upf"),
    ("Cl", 35.453, "Cl.upf"),
)

# (symbol, x, y, z) in crystal coordinates. The Nb-Nb / Cl-Cl / O-O pairs are
# C2 swap-partners (x,y,z)<->(y,x,-z) — do not reorder.
POSITIONS = (
    ("Nb", 0.9634352100, 0.9632736500, 0.2812888200),
    ("Nb", 0.9632736500, 0.9634352100, 0.7187111800),
    ("Cl", 0.1342541700, 0.8762812800, 0.0666293700),
    ("Cl", 0.8762812800, 0.1342541700, 0.9333706300),
    ("Cl", 0.1500628000, 0.8505275500, 0.5784809400),
    ("Cl", 0.8505275500, 0.1500628000, 0.4215190600),
    ("O", 0.4955616500, 0.4945997400, 0.2730684000),
    ("O", 0.4945997400, 0.4955616500, 0.7269316000),
)


def system_block(nbnd: int, nosym: bool) -> str:
    """Render the QE &SYSTEM namelist body (shared by scf and nscf).

    nosym=False -> symmetry-ON density grid (scf); nosym=True -> nosym/noinv
    optical grid (nscf). The SCF density grid stays symmetry-ON automatic; only
    the nscf carries nosym/noinv (gotcha: do NOT propagate nosym to SCF).
    """
    lines = [
        "&SYSTEM",
        "  ibrav        = -13",
        f"  celldm(1)    = {CELLDM['celldm(1)']:.10f}",
        f"  celldm(2)    = {CELLDM['celldm(2)']:.10f}",
        f"  celldm(3)    = {CELLDM['celldm(3)']:.10f}",
        f"  celldm(5)    = {CELLDM['celldm(5)']:.10f}",
        f"  nat={NAT}, ntyp={NTYP}, ecutwfc={ECUTWFC}, ecutrho={ECUTRHO}",
    ]
    flags = "occupations='fixed', noncolin=.true., lspinorb=.true."
    if nosym:
        flags += ", nosym=.true., noinv=.true."
    flags += f", nbnd={nbnd}"
    lines.append("  " + flags)
    lines.append("/")
    return "\n".join(lines)


def species_block() -> str:
    rows = "\n".join(f"  {s:<3} {m:<7} {p}" for s, m, p in SPECIES)
    return "ATOMIC_SPECIES\n" + rows


def positions_block() -> str:
    rows = "\n".join(f"  {s:<3} {x:.10f} {y:.10f} {z:.10f}" for s, x, y, z in POSITIONS)
    return "ATOMIC_POSITIONS crystal\n" + rows
