"""C2-closed k-grid generation + the integer closure verifier.

Ports docs/nbocl2/control_c2closed/make_grid.py. The C2||y operation in reduced
coords is the swap (k1,k2,k3)->(k2,k1,-k3): it exchanges reciprocal axes 1<->2,
so a Gamma-centered mesh is closed under C2 ONLY when N1==N2 (the z-flip is
always closed). N1!=N2 leaks a C2-odd contribution into the forbidden chi_xyy
(the ARTIFACT diagnosed in shg-campaign-synthesis.md sec 4). The grid is ALWAYS
generated programmatically — never shipped as a static hand-editable list.
"""

from __future__ import annotations


def kpoints(n1: int, n2: int, n3: int) -> list[tuple[float, float, float]]:
    """Gamma-centered explicit crystal-coord k-list, i (axis-1) slowest.

    Matches make_grid.py ordering exactly so emitted nscf decks are byte-stable.
    """
    return [
        (i / n1, j / n2, k / n3)
        for i in range(n1)
        for j in range(n2)
        for k in range(n3)
    ]


def is_c2_closed(n1: int, n2: int, n3: int) -> bool:
    """True iff the Gamma-centered NxMxL grid is closed under C2 (k1,k2,k3)->
    (k2,k1,-k3), checked by integer index arithmetic (not floats)."""
    grid = {
        (i, j, k)
        for i in range(n1)
        for j in range(n2)
        for k in range(n3)
    }
    return all((j, i, (n3 - k) % n3) in grid for (i, j, k) in grid)


def n_kpoints(n1: int, n2: int, n3: int) -> int:
    return n1 * n2 * n3


def kpoints_block(n1: int, n2: int, n3: int) -> str:
    """Render the QE 'K_POINTS crystal' block (explicit nosym list)."""
    if n1 != n2 or not is_c2_closed(n1, n2, n3):
        raise ValueError(
            f"grid {n1}x{n2}x{n3} is NOT C2-closed (need N1==N2); refusing to "
            "emit a symmetry-broken k-list (would resurrect the chi_xyy artifact)."
        )
    pts = kpoints(n1, n2, n3)
    body = "".join(f" {a:.10f} {b:.10f} {c:.10f} 1.0\n" for a, b, c in pts)
    return f"K_POINTS crystal\n{len(pts)}\n{body}".rstrip("\n")
