"""Deck renderers. QE/yambo .in files via f-strings; the two SLURM scripts via
@NAME@ placeholder substitution (shell ${...} + awk {...} make f-strings/.format
hostile). Every hard-won gotcha (set+u/-u around the env script, r*setup glob,
--gres for the GPU build, transport keyed on node count, computed k-count,
unified prefix, abort-on-RC, multi-condition gate, multi-criterion verdict) is
baked in here, not re-typed per run.
"""

from __future__ import annotations

from matclaw_campaign import mpi, structure
from matclaw_campaign.config import CampaignConfig


# --------------------------------------------------------------------------- #
# QE / yambo input decks (.in)
# --------------------------------------------------------------------------- #
def scf_in(cfg: CampaignConfig) -> str:
    g = cfg.scf_density_grid
    return "\n".join([
        "&CONTROL",
        "  calculation='scf'",
        f"  outdir='{cfg.scratch_dir}/'",
        f"  pseudo_dir='{cfg.pseudo_dir}'",
        f"  prefix='{cfg.prefix}'",
        "  verbosity='high'",
        "/",
        structure.system_block(cfg.nbnd, nosym=False),
        "&ELECTRONS",
        "  conv_thr=1.0d-9, mixing_beta=0.30, electron_maxstep=200",
        "/",
        structure.species_block(),
        structure.positions_block(),
        "K_POINTS automatic",
        f"  {g[0]} {g[1]} {g[2]}  0 0 0",
        "",
    ])


def nscf_in(cfg: CampaignConfig) -> str:
    from matclaw_campaign import grid
    return "\n".join([
        "&CONTROL",
        "  calculation='nscf'",
        f"  outdir='{cfg.scratch_dir}/'",
        f"  pseudo_dir='{cfg.pseudo_dir}'",
        f"  prefix='{cfg.prefix}'",
        "  verbosity='high'",
        "/",
        structure.system_block(cfg.nbnd, nosym=True),
        "&ELECTRONS",
        "  conv_thr=1.0d-9, mixing_beta=0.30, electron_maxstep=200",
        "/",
        structure.species_block(),
        structure.positions_block(),
        grid.kpoints_block(*cfg.grid),
        "",
    ])


def setup_in(_cfg: CampaignConfig) -> str:
    return "setup\nNoDiagSC\n"


def nl_in(cfg: CampaignConfig) -> str:
    fx, fy, fz = cfg.field_vector()
    lo, hi = cfg.freq_range
    lines = [
        "nloptics",
        "% NLBands",
        f" {cfg.nl_bands[0]} | {cfg.nl_bands[1]} |",
        "%",
        f"NLstep= {cfg.nlstep:.6f}        fs",
        'NLverbosity= "high"',
        f"NLtime= {cfg.nltime:.6f}       fs",
        f'NLintegrator= "{cfg.integrator}"',
        f'NLCorrelation= "{cfg.correlation}"',
        "% NLEnRange",
        f" {lo:.6f} | {hi:.6f} |   eV",
        "%",
        f"NLEnSteps= {cfg.freq_steps}",  # = number of sampled frequencies (ROW count), verbatim
        f"NLDamping= {cfg.nldamping:.6f}     eV",
        "% Field1_Freq",
        " 0.100000 | 0.100000 |   eV",
        "%",
        "Field1_NFreqs= 1",
        "Field1_Int= 1000.00     kWLm2",
        "Field1_Width= 0.000000  fs",
        'Field1_kind= "SOFTSIN"',
        'Field1_pol= "linear"',
        "% Field1_Dir",
        f" {fx:.6f} | {fy:.6f} | {fz:.6f} |",
        "%",
    ]
    # QP source: rigid scissor block XOR full-QP db (mutually exclusive).
    if cfg.gfnqpdb:
        lines.append('GfnQPdb= "E < SAVE/ndb.QP"')
    else:
        lines += [
            "% GfnQP_E",
            f" {cfg.scissor:.6f} | 1.000000 | 1.000000 |",
            "%",
        ]
    lines += [
        f'NL_CPU= "{cfg.nl_cpu}"',
        'NL_ROLEs= "w k"',
        "",
    ]
    return "\n".join(lines)


def ppnl_in(cfg: CampaignConfig) -> str:
    lo, hi = cfg.enrngert
    return "\n".join([
        "nonlinear",
        f"Xorder= {cfg.xorder}",
        "% TimeRange",
        " -1.000000 | -1.000000 | fs",
        "%",
        f"ETStpsRt= {cfg.etstpsrt}",
        "% EnRngeRt",
        f"  {lo:.5f} |  {hi:.5f} |  eV",
        "%",
        f'DampMode= "{cfg.dampmode}"',
        "DampFactor= 0.000000    eV",
        "",
    ])


# --------------------------------------------------------------------------- #
# SLURM scripts (@NAME@ placeholders)
# --------------------------------------------------------------------------- #
def _export_line(env: dict[str, str]) -> str:
    return " ".join(f"{k}={v}" for k, v in env.items())


def _yambo_env_exports(cfg: CampaignConfig) -> str:
    """The NVHPC/OMPI PATH + LD_LIBRARY_PATH prelude shared by both stages."""
    petsc = ":".join(cfg.petsc_slepc_libs)
    return "\n".join([
        f"NVHPC={cfg.nvhpc_root}; OMPI=$NVHPC/{cfg.ompi_subpath}",
        "export PATH=$OMPI/bin:$NVHPC/compilers/bin:$NVHPC/cuda/12.6/bin:$PATH",
        "export LD_LIBRARY_PATH=$OMPI/lib:$NVHPC/compilers/lib:$NVHPC/cuda/12.6/lib64:"
        f"$NVHPC/math_libs/12.6/lib64:{petsc}",
    ])


_DFT_SBATCH = r"""#!/bin/bash
#SBATCH --job-name=@JOB@_dft
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --gres=gpu:v100s:1
#SBATCH --partition=normal
#SBATCH --exclusive
#SBATCH --time=4:00:00
#SBATCH --output=@SH@/01_dft.%j.out
# ---------------------------------------------------------------------------
# Stage 1 of 2 (DFT + yambo SAVE) for @GRIDLABEL@ (C2-closed, N1==N2).
# Self-contained: SCF (sym-ON density grid @SCFGRID@) -> nscf on the C2-closed
# @GRIDLABEL@ explicit Gamma-centered nosym grid (@KCOUNT@ k) -> p2y -> yambo
# setup (NoDiagSC). NON-DESTRUCTIVE: own outdir @SCRATCHW@, own prefix @PREFIX@.
# Generated by matclaw_campaign; aborts on ANY step failure; multi-condition gate.
# ---------------------------------------------------------------------------
set -uo pipefail
die(){ echo "ABORT: $*" >&2; exit 1; }
IN=@SH@/inputs
OUTSHARE=@SH@
W=@SCRATCHW@; rm -rf "$W"; mkdir -p "$W"; cd "$W" || die "cd $W"
cp "$IN"/scf.in "$IN"/nscf.in "$IN"/setup.in . || die "stage inputs"

# --- QE (GPU, single rank) ---
# relax nounset around the external env script (it references unset vars, fatal
# under set -u; the abort is INSIDE the sourced script so || true cannot save it).
set +u; source @ENVSCRIPT@ 2>/dev/null || true; set -u
export @SHMEM_ENV@ OMP_NUM_THREADS=8 CUDA_VISIBLE_DEVICES=0
PW=@PWX@
echo "=== SCF (density, @SCFGRID@) $(date) ==="
nice -n 10 mpirun -np 1 "$PW" -inp scf.in  > scf.out  2>&1; rc=$?; echo "SCF RC=$rc"
[ $rc -eq 0 ] || die "SCF rc=$rc"; grep -q "convergence has been achieved" scf.out || die "SCF not converged"
echo "=== NSCF (C2-closed @GRIDLABEL@ explicit nosym, @KCOUNT@ k) $(date) ==="
nice -n 10 mpirun -np 1 "$PW" -inp nscf.in > nscf.out 2>&1; rc=$?; echo "NSCF RC=$rc"
[ $rc -eq 0 ] || die "NSCF rc=$rc"
NK=$(grep -i "number of k points" nscf.out | tail -1 | grep -oE "[0-9]+" | head -1)
echo "nscf kpts = $NK (expect @KCOUNT@)"; [ "$NK" = "@KCOUNT@" ] || die "nscf kpts=$NK != @KCOUNT@ (grid not full/nosym broken)"

# --- yambo env ---
@YAMBO_ENV@
export OPAL_PREFIX=$OMPI @SHMEM_ENV@
BIN=@BIN@

cd "$W/@PREFIX@.save" || die "cd save dir"; rm -rf SAVE
echo "=== p2y $(date) ==="; mpirun -np 1 "$BIN/p2y" > p2y.log 2>&1; rc=$?; echo "p2y RC=$rc"
[ $rc -eq 0 ] || die "p2y rc=$rc"; [ -f SAVE/ns.db1 ] || die "p2y produced no SAVE/ns.db1"
cp "$IN/setup.in" .
echo "=== yambo setup (NoDiagSC) $(date) ==="; mpirun -np 1 "$BIN/yambo" -F setup.in -C . > l_setup 2>&1; rc=$?; echo "setup RC=$rc"
[ $rc -eq 0 ] || die "setup rc=$rc"

echo "=== MULTI-CONDITION GATE ==="
R=$(ls r*setup 2>/dev/null | head -1); [ -n "$R" ] || die "no setup report"
grep -aiE "X grid is uniform|Grid dimensions|G1-G2|RL indx|\[ERROR\]" "$R" | head
UNI=$(grep -aiE "X grid is uniform" "$R" | tail -1)
echo "UNIFORM LINE: $UNI"
echo "uniform=yes?      $(echo "$UNI" | grep -qi yes && echo PASS || echo FAIL)"
echo "no [ERROR]?       $(grep -qaE '\[ERROR\]' "$R" && echo FAIL || echo PASS)"
echo "no G1-G2/RL indx? $(grep -qaiE 'G1-G2|RL indx' "$R" && echo FAIL || echo PASS)"
echo "kpts==@KCOUNT@?       $([ "$NK" = "@KCOUNT@" ] && echo PASS || echo FAIL)"
echo "ndb.kindx?        $([ -f SAVE/ndb.kindx ] && echo PASS || echo FAIL)"
if echo "$UNI" | grep -qi yes \
   && ! grep -qaE '\[ERROR\]' "$R" \
   && ! grep -qaiE 'G1-G2|RL indx' "$R" \
   && [ "$NK" = "@KCOUNT@" ] \
   && [ -f SAVE/ndb.kindx ]; then
  echo "GATE PASS — staging SAVE -> shared."
  rm -rf "$OUTSHARE/SAVE"; cp -a SAVE "$OUTSHARE/SAVE" || die "stage SAVE"
  [ -f "$OUTSHARE/SAVE/ndb.kindx" ] || die "staged SAVE missing ndb.kindx"
  ls -la "$OUTSHARE/SAVE" | head
  echo "STAGE1_DONE_OK $(date)  -> now submit 02_shg.sbatch"
else
  die "GATE FAIL — DO NOT proceed to stage 2; inspect $R."
fi
"""


_SHG_SBATCH = r"""#!/bin/bash
#SBATCH --job-name=@JOB@_shg
#SBATCH --nodes=@NODES@
#SBATCH --ntasks-per-node=@NTPN@
#SBATCH --cpus-per-task=1
#SBATCH --gres=gpu:v100s:1
#SBATCH --partition=normal
#SBATCH --exclusive
#SBATCH --time=@WALLTIME@
@EXCLUDE_LINE@#SBATCH --output=@SH@/02_shg.%j.out
# ---------------------------------------------------------------------------
# Stage 2 of 2 (SHG via yambo_nl) for @GRIDLABEL@, field @FIELD@, @CORR@.
# Reads the C2-closed SAVE from stage 1; @NODES@ node(s) via native InfiniBand;
# NL_CPU="@NLCPU@" (product == @NTASKS@ tasks, frequency-first). HARDENED:
# aborts on failure; multi-criterion verdict. Generated by matclaw_campaign.
# ---------------------------------------------------------------------------
set -uo pipefail
die(){ echo "ABORT: $*" >&2; exit 1; }
IN=@SH@/inputs
SH=@SH@
[ -f "$SH/SAVE/ndb.kindx" ] || die "no staged SAVE/ndb.kindx — run+pass 01_dft.sbatch first"
echo "GRID_FINGERPRINT=@GRIDLABEL@ KCOUNT=@KCOUNT@ FIELD=@FIELD@ CORR=@CORR@"

@YAMBO_ENV@
export OPAL_PREFIX=$OMPI
# MULTI-NODE native InfiniBand RDMA (mlx5_0:1); a shmem-only btl cannot cross nodes:
export @IB_ENV@
export OMP_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=0
BIN=@BIN@

W=$SH/run; rm -rf "$W"; mkdir -p "$W/nlc"; cd "$W" || die "cd $W"
ln -sf "$SH/SAVE" SAVE
@REUSE_BLOCK@cp "$IN/nl.in" "$IN/ppnl.in" . || die "stage nl/ppnl inputs"
echo "NODELIST=$SLURM_NODELIST NTASKS=$SLURM_NTASKS"
@COLLISIONS_BLOCK@
echo "=== yambo_nl SHG START $(date) ==="; T0=$(date +%s)
@LAUNCH_NL@ "$BIN/yambo_nl" -F nl.in -J nl -C nlc; rc=$?
echo "NL_RC=$rc WALL=$(( ($(date +%s)-T0)/60 ))m $(date)"
[ $rc -eq 0 ] || die "yambo_nl rc=$rc"
grep -aiE "Spinor comp|MPI Cores|G1-G2|\[ERROR\]" nlc/r-nl_nloptics 2>/dev/null | head
grep -qaiE "G1-G2|\[ERROR\]" nlc/r-nl_nloptics && die "yambo_nl report has G1-G2/[ERROR]"

echo "=== ypp_nl extraction $(date) ==="
mpirun -np 1 "$BIN/ypp_nl" -F ppnl.in -J nl -C nlc > l_ppnl 2>&1; rc=$?; echo "PPNL_RC=$rc"
[ $rc -eq 0 ] || die "ypp_nl rc=$rc"
O2=$(ls nlc/o-nl.YPP-X_probe_order_2 o-nl.YPP-X_probe_order_2 2>/dev/null | head -1)
[ -n "$O2" ] && [ -s "$O2" ] || die "no/empty o-nl.YPP-X_probe_order_2"
[ "$(grep -vcE '^#' "$O2")" -ge 20 ] || die "order_2 has <20 data rows (incomplete)"

echo "=== chi(2) pm/V (cols: E, Im_x,Re_x, Im_y,Re_y, Im_z,Re_z; |chi|=hypot/2.38721e-9) ==="
echo "   E[eV]   |@LBL0@|  |@LBL1@|  |@LBL2@|"
grep -vE "^#" "$O2" | awk 'NF>=7{k=2.38721e-9;
  printf "%8.3f %9.2f %9.2f %9.2f\n",$1,sqrt($2*$2+$3*$3)/k,sqrt($4*$4+$5*$5)/k,sqrt($6*$6+$7*$7)/k}' | tee "$SH/chi_@TAG@.dat"

@VERDICT_BLOCK@
echo "SHG_@TAG@_DONE $(date)"
"""


def _verdict_artifact_control(cfg: CampaignConfig) -> str:
    l0, l1, l2 = cfg.component_labels()
    return (
        'echo "=== MULTI-CRITERION VERDICT (artifact-control; baseline 6x3x6: '
        f'max|{l0}|=18.5, |{l1}|peak=61, ratio~0.30) ==="\n'
        'grep -vE "^#" "$O2" | awk \'NF>=7{k=2.38721e-9; e=$1; '
        "xy=sqrt($2*$2+$3*$3)/k; yy=sqrt($4*$4+$5*$5)/k; zy=sqrt($6*$6+$7*$7)/k;\n"
        "  if(xy>mxx)mxx=xy; if(yy>myy)myy=yy; if(zy>mzz)mzz=zy;\n"
        "  if(e>=1.5&&e<=3.0){sx+=xy*xy; sy+=yy*yy; n++}}\n"
        "  END{ rmsx=sqrt(sx/n); rmsy=sqrt(sy/n);\n"
        f'    printf "max|{l0}|=%.2f  max|{l1}|=%.2f  max|{l2}|=%.2f\\n", mxx,myy,mzz;\n'
        '    printf "ratio max-forbidden/max-allowed = %.3f (was ~0.30)\\n", mxx/myy;\n'
        '    printf "RMS(1.5-3eV): forbidden=%.2f allowed=%.2f ratio=%.3f\\n", rmsx,rmsy,rmsx/rmsy;\n'
        "    abs=(mxx<5.0); rel=(mxx<0.05*myy); rms=(rmsx<0.05*rmsy); yyok=(myy>20.0 && myy<400.0);\n"
        '    printf "criteria: abs(<5)=%d rel(<0.05)=%d rms(<0.05)=%d allowed-sane=%d\\n", abs,rel,rms,yyok;\n'
        '    if(abs&&rel&&rms&&yyok) print "=> forbidden component COLLAPSED on the C2-closed grid: artifact CONFIRMED.";\n'
        '    else if(!yyok) print "=> allowed component pathological -> setup problem; investigate.";\n'
        '    else print "=> forbidden did NOT collapse: check symmetry-ON extraction + axis/frame convention." }\''
    )


def _verdict_kconvergence(cfg: CampaignConfig) -> str:
    l1 = cfg.component_labels()[1]
    prev = cfg.prev_run_dir or ""
    return (
        f'echo "=== K-CONVERGENCE VERDICT ({l1} peak vs prior grid) ==="\n'
        f'PREV="{prev}"\n'
        'THIS=$(grep -vE "^#|E\\[eV\\]" "$SH/chi_@TAG@.dat" | awk \'{if($3>m){m=$3; e=$1}} END{printf "%.2f %.3f", m, e}\')\n'
        'echo "this-grid peak |allowed| = $THIS pm/V @ eV"\n'
        'if [ -n "$PREV" ] && [ -f "$PREV" ]; then\n'
        '  P=$(grep -vE "^#|E\\[eV\\]" "$PREV" | awk \'{if($3>m)m=$3} END{printf "%.2f", m}\')\n'
        '  echo "prev-grid peak |allowed| = $P pm/V"\n'
        '  awk -v a="${THIS%% *}" -v b="$P" \'BEGIN{ d=(b>0)?(a-b)/b*100:999;\n'
        '    printf "successive change = %.1f%% (target |delta|<=10%% to declare plateau)\\n", d;\n'
        '    if (d<=10 && d>=-10) print "=> PLATEAU: chi_yyy k-converged at this grid."; else print "=> NOT converged: climb the next C2-closed grid." }\'\n'
        'else echo "(no prev_run_dir chi table -> first rung; record this as the baseline)"; fi'
    )


def _collisions_block(cfg: CampaignConfig) -> str:
    """TD-SEX only: build the h+sex collisions before nloptics. IPA -> empty."""
    if cfg.correlation != "SEX":
        return ""
    return (
        '\n# --- TD-SEX: link static screening + QP db, build h+sex collisions ---\n'
        f'ln -sf "{cfg.em1s_path}" SAVE/ndb.em1s || die "link ndb.em1s"\n'
        'cat > collisions.in <<EOF\n'
        'collisions\n'
        'em1s\n'
        '"HARTREE+SEX"\n'
        '% COLLBands\n'
        f' {cfg.nl_bands[0]} | {cfg.nl_bands[1]} |\n'
        '%\n'
        'EOF\n'
        f'{mpi.launcher("yambo_rt", cfg.nodes, cfg.ntasks_per_node)} '
        '"$BIN/yambo_rt" -e -v h+sex -F collisions.in -J nl -C nlc; rc=$?\n'
        '[ $rc -eq 0 ] || die "collisions rc=$rc"\n'
    )


def sbatch_dft(cfg: CampaignConfig) -> str:
    shmem = _export_line(mpi.transport_env(1))
    repl = {
        "@JOB@": cfg.run_name,
        "@SH@": cfg.shared_dir,
        "@SCRATCHW@": cfg.scratch_dir,
        "@PREFIX@": cfg.prefix,
        "@GRIDLABEL@": cfg.grid_label,
        "@SCFGRID@": " ".join(str(n) for n in cfg.scf_density_grid),
        "@KCOUNT@": str(cfg.n_kpoints),
        "@ENVSCRIPT@": cfg.env_script,
        "@PWX@": cfg.qe_pwx,
        "@SHMEM_ENV@": shmem,
        "@YAMBO_ENV@": _yambo_env_exports(cfg),
        "@BIN@": cfg.yambo_bin_dir,
    }
    return _apply(_DFT_SBATCH, repl)


def sbatch_shg(cfg: CampaignConfig) -> str:
    ib = _export_line(mpi.transport_env(cfg.nodes))
    l0, l1, l2 = cfg.component_labels()
    exclude_line = (
        f"#SBATCH --exclude={','.join(cfg.exclude)}\n" if cfg.exclude and cfg.nodes > 1 else ""
    )
    reuse = (
        f'cp -a "{cfg.overlap_reuse_from}"/run/nlc/ndb.Overlap* nlc/ 2>/dev/null || true\n'
        if cfg.overlap_reuse_from else ""
    )
    verdict = (
        _verdict_artifact_control(cfg)
        if cfg.mode == "artifact-control"
        else _verdict_kconvergence(cfg)
    )
    repl = {
        "@JOB@": cfg.run_name,
        "@SH@": cfg.shared_dir,
        "@NODES@": str(cfg.nodes),
        "@NTPN@": str(cfg.ntasks_per_node),
        "@NTASKS@": str(cfg.total_tasks),
        "@NLCPU@": cfg.nl_cpu,
        "@WALLTIME@": cfg.walltime,
        "@EXCLUDE_LINE@": exclude_line,
        "@GRIDLABEL@": cfg.grid_label,
        "@KCOUNT@": str(cfg.n_kpoints),
        "@FIELD@": cfg.field_dir,
        "@CORR@": cfg.correlation,
        "@YAMBO_ENV@": _yambo_env_exports(cfg),
        "@IB_ENV@": ib,
        "@BIN@": cfg.yambo_bin_dir,
        "@REUSE_BLOCK@": reuse,
        "@COLLISIONS_BLOCK@": _collisions_block(cfg),
        "@LAUNCH_NL@": mpi.launcher("yambo_nl", cfg.nodes, cfg.ntasks_per_node),
        "@LBL0@": l0, "@LBL1@": l1, "@LBL2@": l2,
        "@TAG@": cfg.tag or cfg.grid_str,
        "@VERDICT_BLOCK@": verdict,
    }
    return _apply(_SHG_SBATCH, repl)


def _apply(template: str, repl: dict[str, str]) -> str:
    out = template
    # longest keys first so @NTASKS@ isn't clobbered by @NT...@ etc.
    for key in sorted(repl, key=len, reverse=True):
        out = out.replace(key, repl[key])
    return out
