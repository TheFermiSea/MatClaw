#!/bin/bash
#SBATCH --job-name=c2_shg
#SBATCH --nodes=3
#SBATCH --ntasks-per-node=32
#SBATCH --cpus-per-task=1
#SBATCH --gres=gpu:v100s:1
#SBATCH --partition=normal
#SBATCH --exclusive
#SBATCH --time=12:00:00
#SBATCH --output=/cluster/shared/matclaw/shg_c2closed/02_shg.%j.out
# ---------------------------------------------------------------------------
# C2-closed-grid CONTROL, stage 2 of 2 (SHG via yambo_nl).
# Reads the C2-closed 6x6x6 SAVE from stage 1; runs the EXACT validated yambo_nl
# nloptics (NLBands 55|80, 24 freq 0.5-3.5 eV, scissor 1.035, field y, IPA) over
# 3 nodes via native InfiniBand. HARDENED (per Codex review): aborts on failure;
# multi-criterion verdict (absolute + relative + RMS), not a single threshold.
#
# DECISIVE for chi_xyy ONLY (NOT a chi_yyy convergence study: axis-2 changed 3->6).
# ---------------------------------------------------------------------------
set -uo pipefail
die(){ echo "ABORT: $*" >&2; exit 1; }
IN=/cluster/shared/matclaw/shg_c2closed/inputs
SH=/cluster/shared/matclaw/shg_c2closed
[ -f "$SH/SAVE/ndb.kindx" ] || die "no staged SAVE/ndb.kindx — run+pass 01_dft.sbatch first"

NVHPC=/opt/nvidia/hpc_sdk/Linux_x86_64/24.11; OMPI=$NVHPC/comm_libs/12.6/openmpi4/openmpi-4.1.5
export PATH=$OMPI/bin:$NVHPC/compilers/bin:$NVHPC/cuda/12.6/bin:$PATH
export LD_LIBRARY_PATH=$OMPI/lib:$NVHPC/compilers/lib:$NVHPC/cuda/12.6/lib64:$NVHPC/math_libs/12.6/lib64:/cluster/shared/matclaw/petsc-slepc/petsc/lib:/cluster/shared/matclaw/petsc-slepc/slepc/lib
export OPAL_PREFIX=$OMPI
# MULTI-NODE native InfiniBand (NOT self,vader):
export OMPI_MCA_pml=ucx OMPI_MCA_btl='^openib,uct' UCX_NET_DEVICES=mlx5_0:1 UCX_TLS=rc,sm,self
export OMP_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=0
BIN=/cluster/shared/matclaw/yambo-5.3.0-full/bin

W=$SH/run; rm -rf "$W"; mkdir -p "$W/nlc"; cd "$W" || die "cd $W"
ln -sf "$SH/SAVE" SAVE
cp "$IN/nl.in" "$IN/ppnl.in" . || die "stage nl/ppnl inputs"
echo "NODELIST=$SLURM_NODELIST NTASKS=$SLURM_NTASKS"

echo "=== C2-closed yambo_nl SHG START $(date) ==="; T0=$(date +%s)
mpirun --map-by ppr:32:node --bind-to core "$BIN/yambo_nl" -F nl.in -J nl -C nlc; rc=$?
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
echo "   E[eV]   |chi_xyy|  |chi_yyy|  |chi_zyy|"
grep -vE "^#" "$O2" | awk 'NF>=7{k=2.38721e-9;
  printf "%8.3f %9.2f %9.2f %9.2f\n",$1,sqrt($2*$2+$3*$3)/k,sqrt($4*$4+$5*$5)/k,sqrt($6*$6+$7*$7)/k}' | tee "$SH/chi_c2closed.dat"

echo "=== MULTI-CRITERION VERDICT (baseline 6x3x6: |chi_xyy|max=18.5, |chi_yyy|peak=61, ratio~0.30) ==="
grep -vE "^#" "$O2" | awk 'NF>=7{k=2.38721e-9; e=$1; xy=sqrt($2*$2+$3*$3)/k; yy=sqrt($4*$4+$5*$5)/k; zy=sqrt($6*$6+$7*$7)/k;
  if(xy>mxx)mxx=xy; if(yy>myy)myy=yy; if(zy>mzz)mzz=zy;
  if(e>=1.5&&e<=3.0){sx+=xy*xy; sy+=yy*yy; n++}}
  END{ rmsx=sqrt(sx/n); rmsy=sqrt(sy/n);
    printf "max|chi_xyy|=%.2f  max|chi_yyy|=%.2f  max|chi_zyy|=%.2f\n", mxx,myy,mzz;
    printf "ratio max|xyy|/max|yyy| = %.3f (was ~0.30)\n", mxx/myy;
    printf "RMS(1.5-3eV): |xyy|=%.2f  |yyy|=%.2f  ratio=%.3f\n", rmsx,rmsy,rmsx/rmsy;
    abs=(mxx<5.0); rel=(mxx<0.05*myy); rms=(rmsx<0.05*rmsy); yyok=(myy>20.0 && myy<400.0);
    printf "criteria: abs(<5)=%d rel(<0.05*yyy)=%d rms(<0.05)=%d yyy-sane=%d\n", abs,rel,rms,yyok;
    if(abs&&rel&&rms&&yyok) print "=> chi_xyy COLLAPSED on the C2-closed grid: artifact (k-grid-not-C2-closed) CONFIRMED.";
    else if(!yyok) print "=> chi_yyy pathological -> setup problem, NOT a clean verdict; investigate.";
    else print "=> chi_xyy did NOT collapse: diagnosis WRONG -> do NOT jump to SOC; first check symmetry-ON extraction + axis/frame convention." }'
echo "SHG_C2CLOSED_DONE $(date)"
