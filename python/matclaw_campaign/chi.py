"""THE canonical chi(2)/chi(3) reader — the convention lives here ONCE.

Was reimplemented 3x (02_shg.sbatch table awk, 02_shg.sbatch verdict awk,
docs/nbocl2/analyze.py numpy) with the (Im,Re) pairing and the /2.38721e-9
constant copied independently. This module is the single implementation that
the generated sbatch verdict and the analysis both defer to.

Convention (source-verified, shg-campaign-synthesis.md sec 1):
  o-nl.YPP-X_probe_order_n columns = [E, Im_x,Re_x, Im_y,Re_y, Im_z,Re_z];
  build chi = Re + i*Im (the file order is (Im,Re) per pair);
  E-axis = the FUNDAMENTAL hbar*omega (never scaled by harmonic order);
  cm/statvolt -> pm/V via /CHI_CM_STV_TO_PMV.
  With field || d, order_2's 3 columns are the cartesian (x,y,z) components of
  the d-field response: field y -> (chi_xyy, chi_yyy, chi_zyy).
  order_1 is a single along-field scalar (slots 2,3 force-zeroed) — NOT a
  cartesian tensor; do not read it as one.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from matclaw_campaign.constants import CHI_CM_STV_TO_PMV

_CART = ("x", "y", "z")


def component_labels(field_dir: str) -> tuple[str, str, str]:
    """Cartesian component labels for the 3 order_2 columns, given the field.

    field y -> chi_xyy, chi_yyy, chi_zyy (the validated case).
    """
    f = field_dir.lower()
    if f not in _CART:
        raise ValueError(f"field_dir must be x|y|z, got {field_dir!r}")
    return tuple(f"chi_{c}{f}{f}" for c in _CART)  # type: ignore[return-value]


@dataclass(frozen=True)
class ChiRow:
    energy_ev: float
    comps: tuple[complex, complex, complex]  # cartesian x,y,z


def read_order(path: str) -> list[ChiRow]:
    """Parse a yambo o-nl.YPP-X_probe_order_n file into complex rows.

    Skips '#'-comment lines (incl. the ASCII-art header). Requires >=7 columns;
    builds chi = Re + i*Im from the (Im,Re) pairs. Reads files only — never
    shells out (execution-locality invariant).
    """
    rows: list[ChiRow] = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            f = s.split()
            if len(f) < 7:
                continue
            try:
                e = float(f[0])
                cx = complex(float(f[2]), float(f[1]))  # Re=col2, Im=col1
                cy = complex(float(f[4]), float(f[3]))
                cz = complex(float(f[6]), float(f[5]))
            except ValueError:
                continue
            rows.append(ChiRow(e, (cx, cy, cz)))
    return rows


def pmv(c: complex) -> float:
    """|chi| in pm/V from a complex chi in cm/statvolt."""
    return math.hypot(c.real, c.imag) / CHI_CM_STV_TO_PMV


def peak(rows: list[ChiRow], comp_index: int) -> tuple[float, float]:
    """(energy_eV, |chi|_pmV) at the peak magnitude of a cartesian component."""
    if not rows:
        raise ValueError("no chi rows")
    best = max(rows, key=lambda r: pmv(r.comps[comp_index]))
    return best.energy_ev, pmv(best.comps[comp_index])


def max_pmv(rows: list[ChiRow], comp_index: int) -> float:
    return max(pmv(r.comps[comp_index]) for r in rows)


def summary(path: str, field_dir: str) -> dict:
    """Per-component peak + max magnitudes (pm/V) with proper labels."""
    rows = read_order(path)
    labels = component_labels(field_dir)
    out = {"n_rows": len(rows), "field_dir": field_dir, "components": {}}
    for idx, lab in enumerate(labels):
        e, p = peak(rows, idx)
        out["components"][lab] = {
            "peak_pmV": round(p, 4),
            "peak_eV": round(e, 4),
            "max_pmV": round(max_pmv(rows, idx), 4),
        }
    return out
