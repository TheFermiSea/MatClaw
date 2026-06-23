#!/usr/bin/env python3
"""Generate a C2-closed nscf input for bulk NbOCl2 on an N1 x N2 x N3 Gamma-centered
explicit-crystal nosym grid. ENFORCES N1==N2 (the C2 axis swaps reciprocal axes 1<->2,
so the mesh is only closed under C2 when N1==N2 — see ../shg-campaign-synthesis.md sec 4).

Usage:  python make_grid.py N M [nbnd]      # grid = N x N x M  (N=in-plane, M=stacking)
Example: python make_grid.py 9 9            # -> nscf_9x9x9.in  (next convergence step)
         python make_grid.py 12 9 100       # -> nscf_12x12x9.in (cheaper c-axis)
Then copy 01_dft.sbatch, point it at the new nscf_*.in + a fresh outdir/prefix, and run.
"""
import sys
if len(sys.argv) < 3:
    print(__doc__); sys.exit(1)
N = int(sys.argv[1]); M = int(sys.argv[2]); nbnd = int(sys.argv[3]) if len(sys.argv) > 3 else 100
N1 = N2 = N; N3 = M                      # C2-closure: N1==N2 enforced by construction
HEAD = f"""&CONTROL
  calculation='nscf'
  outdir='/scratch/shg_{N1}x{N2}x{N3}/'
  pseudo_dir='/home/brian/pseudo_dojo_fr04/'
  prefix='NbOCl2_g{N1}{N2}{N3}'
  verbosity='high'
/
&SYSTEM
  ibrav        = -13
  celldm(1)    = 25.5773290980
  celldm(2)    = 0.2893834292
  celldm(3)    = 0.4981125929
  celldm(5)    = -0.2600336397
  nat=8, ntyp=3, ecutwfc=80.0, ecutrho=320.0
  occupations='fixed', noncolin=.true., lspinorb=.true., nosym=.true., noinv=.true., nbnd={nbnd}
/
&ELECTRONS
  conv_thr=1.0d-9, mixing_beta=0.30, electron_maxstep=200
/
ATOMIC_SPECIES
  Nb  92.906  Nb.upf
  O   15.999  O.upf
  Cl  35.453  Cl.upf
ATOMIC_POSITIONS crystal
  Nb  0.9634352100 0.9632736500 0.2812888200
  Nb  0.9632736500 0.9634352100 0.7187111800
  Cl  0.1342541700 0.8762812800 0.0666293700
  Cl  0.8762812800 0.1342541700 0.9333706300
  Cl  0.1500628000 0.8505275500 0.5784809400
  Cl  0.8505275500 0.1500628000 0.4215190600
  O   0.4955616500 0.4945997400 0.2730684000
  O   0.4945997400 0.4955616500 0.7269316000
"""
pts = [(i/N1, j/N2, k/N3) for i in range(N1) for j in range(N2) for k in range(N3)]
# verify C2 closure (k1,k2,k3)->(k2,k1,-k3) by integer indices
grid = set((i, j, k) for i in range(N1) for j in range(N2) for k in range(N3))
closed = all((j, i, (N3-k) % N3) in grid for (i, j, k) in grid)
assert N1 == N2 and closed, "grid NOT C2-closed (need N1==N2)"
klist = f"K_POINTS crystal\n{len(pts)}\n" + "".join(f" {a:.10f} {b:.10f} {c:.10f} 1.0\n" for a, b, c in pts)
fn = f"nscf_{N1}x{N2}x{N3}.in"
open(fn, "w").write(HEAD + klist)
print(f"wrote {fn}: {len(pts)} k-points, nbnd={nbnd}, C2-closed={closed}")
