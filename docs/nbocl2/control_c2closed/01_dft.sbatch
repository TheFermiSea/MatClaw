#!/bin/bash
#SBATCH --job-name=c2_dft
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --gres=gpu:v100s:1
#SBATCH --partition=normal
#SBATCH --exclusive
#SBATCH --time=4:00:00
#SBATCH --output=/cluster/shared/matclaw/shg_c2closed/01_dft.%j.out
# ---------------------------------------------------------------------------
# C2-closed-grid CONTROL, stage 1 of 2 (DFT + yambo SAVE).
# Self-contained: fresh SCF (density) -> nscf on the C2-CLOSED 6x6x6 grid
# (N1=N2=6, explicit Gamma-centered nosym, 216 k) -> p2y -> yambo setup (NoDiagSC).
# NON-DESTRUCTIVE: own outdir /scratch/shg_c2closed, own prefix NbOCl2_c2.
# HARDENED (per Codex review): aborts on ANY step failure; multi-condition gate.
# ---------------------------------------------------------------------------
set -uo pipefail
die(){ echo "ABORT: $*" >&2; exit 1; }
IN=/cluster/shared/matclaw/shg_c2closed/inputs
OUTSHARE=/cluster/shared/matclaw/shg_c2closed
W=/scratch/shg_c2closed; rm -rf "$W"; mkdir -p "$W"; cd "$W" || die "cd $W"
cp "$IN"/scf.in "$IN"/nscf_666.in "$IN"/setup.in . || die "stage inputs"

# --- QE (GPU, single rank) ---
# NOTE: relax nounset around the external env script — /opt/vasp-env.sh references
# unset vars, which is fatal under `set -u` (kills the job before any output).
set +u; source /opt/vasp-env.sh 2>/dev/null || true; set -u
export OMPI_MCA_pml=ob1 OMPI_MCA_btl=self,vader UCX_TLS=sm,self OMP_NUM_THREADS=8 CUDA_VISIBLE_DEVICES=0
PW=/opt/qe-7.3.1/build_nvhpc/bin/pw.x
echo "=== SCF (density, 6x3x6) $(date) ==="
nice -n 10 mpirun -np 1 "$PW" -inp scf.in  > scf.out  2>&1; rc=$?; echo "SCF RC=$rc"
[ $rc -eq 0 ] || die "SCF rc=$rc"; grep -q "convergence has been achieved" scf.out || die "SCF not converged"
echo "=== NSCF (C2-closed 6x6x6 explicit nosym, 216 k) $(date) ==="
nice -n 10 mpirun -np 1 "$PW" -inp nscf_666.in > nscf.out 2>&1; rc=$?; echo "NSCF RC=$rc"
[ $rc -eq 0 ] || die "NSCF rc=$rc"
NK=$(grep -i "number of k points" nscf.out | tail -1 | grep -oE "[0-9]+" | head -1)
echo "nscf kpts = $NK (expect 216)"; [ "$NK" = "216" ] || die "nscf kpts=$NK != 216 (grid not full/nosym broken)"

# --- yambo env ---
NVHPC=/opt/nvidia/hpc_sdk/Linux_x86_64/24.11; OMPI=$NVHPC/comm_libs/12.6/openmpi4/openmpi-4.1.5
export PATH=$OMPI/bin:$NVHPC/compilers/bin:$NVHPC/cuda/12.6/bin:$PATH
export LD_LIBRARY_PATH=$OMPI/lib:$NVHPC/compilers/lib:$NVHPC/cuda/12.6/lib64:$NVHPC/math_libs/12.6/lib64:/cluster/shared/matclaw/petsc-slepc/petsc/lib:/cluster/shared/matclaw/petsc-slepc/slepc/lib
export OPAL_PREFIX=$OMPI OMPI_MCA_pml=ob1 OMPI_MCA_btl=self,vader UCX_TLS=sm,self
BIN=/cluster/shared/matclaw/yambo-5.3.0-full/bin

cd "$W/NbOCl2_c2.save" || die "cd save dir"; rm -rf SAVE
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
echo "ndb.kindx?        $([ -f SAVE/ndb.kindx ] && echo PASS || echo FAIL)"
if echo "$UNI" | grep -qi yes \
   && ! grep -qaE '\[ERROR\]' "$R" \
   && ! grep -qaiE 'G1-G2|RL indx' "$R" \
   && [ -f SAVE/ndb.kindx ]; then
  echo "GATE PASS — staging SAVE -> shared."
  rm -rf "$OUTSHARE/SAVE"; cp -a SAVE "$OUTSHARE/SAVE" || die "stage SAVE"
  [ -f "$OUTSHARE/SAVE/ndb.kindx" ] || die "staged SAVE missing ndb.kindx"
  ls -la "$OUTSHARE/SAVE" | head
  echo "STAGE1_DONE_OK $(date)  -> now submit 02_shg.sbatch"
else
  die "GATE FAIL — DO NOT proceed to stage 2; inspect $R."
fi
