#!/bin/bash
# Build the MatClaw agent container image
#
# Usage:
#   ./build.sh              # Build CPU image (matclaw-agent:latest)
#   ./build.sh --controller # Build lightweight controller image (no local solvers)
#   ./build.sh --cuda       # Build CUDA/GPU image (matclaw-agent:cuda)
#   ./build.sh --smoke-test # Build CPU image and run smoke test
#   ./build.sh v1.0         # Build CPU image with custom tag
#   ./build.sh v1.0 --cuda  # Build CUDA/GPU image with custom tag

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

IMAGE_NAME="matclaw-agent"
CONTAINER_RUNTIME="${CONTAINER_RUNTIME:-docker}"
BEEFCAKE_SWARM_DIR="${BEEFCAKE_SWARM_DIR:-$(cd "$SCRIPT_DIR/../.." && pwd)/beefcake-swarm}"
V2_STAGE_DIR="$SCRIPT_DIR/.matclaw-v2-python"
TAG=""
CUDA=false
CONTROLLER=false
SMOKE_TEST=false

# Parse arguments
for arg in "$@"; do
  case "$arg" in
    --cuda)
      CUDA=true
      ;;
    --controller)
      CONTROLLER=true
      ;;
    --smoke-test)
      SMOKE_TEST=true
      ;;
    *)
      TAG="$arg"
      ;;
  esac
done

BUILD_ARGS=""
DOCKERFILE="Dockerfile"

if [ "$CONTROLLER" = true ] && [ "$CUDA" = true ]; then
  echo "ERROR: --controller and --cuda are mutually exclusive" >&2
  exit 1
fi

if [ "$CONTROLLER" = true ]; then
  TAG="${TAG:-controller}"
  DOCKERFILE="Dockerfile.controller"
  echo "Building MatClaw controller image (no local QE/LAMMPS/RASPA solvers)..."
  echo "  Heavy computation: delegated to SLURM/vasp-0x via cluster tools"
elif [ "$CUDA" = true ]; then
  TAG="${TAG:-cuda}"
  # Runtime stage: CUDA runtime image + GPU PyTorch
  BUILD_ARGS="--build-arg BASE_IMAGE=nvidia/cuda:12.8.1-cudnn-runtime-ubuntu24.04"
  BUILD_ARGS="$BUILD_ARGS --build-arg PYTORCH_INDEX=https://download.pytorch.org/whl/cu128"
  # LAMMPS builder stage: CUDA devel image (has nvcc) + enable CUDA build
  BUILD_ARGS="$BUILD_ARGS --build-arg CUDA_BUILDER_IMAGE=nvidia/cuda:12.8.1-devel-ubuntu24.04"
  BUILD_ARGS="$BUILD_ARGS --build-arg ENABLE_CUDA=ON"
  echo "Building MatClaw agent container image (CUDA/GPU)..."
  echo "  QE: CPU (CUDA Fortran requires NVHPC — use vasp-remote for GPU DFT)"
  echo "  LAMMPS: KOKKOS/CUDA"
  echo "  PyTorch/MACE/CHGNet: CUDA"
else
  TAG="${TAG:-latest}"
  echo "Building MatClaw agent container image (CPU)..."
fi

echo "Image: ${IMAGE_NAME}:${TAG}"
echo ""

# BUILD_NETWORK=host to use host networking (useful behind proxies)
NETWORK_ARG=""
if [ -n "$BUILD_NETWORK" ]; then
  NETWORK_ARG="--network=${BUILD_NETWORK}"
fi

stage_matclaw_v2_python() {
  local wrappers_src="$BEEFCAKE_SWARM_DIR/python/matclaw_wrappers"
  local schemas_src="$BEEFCAKE_SWARM_DIR/python/matclaw_schemas"

  if [ ! -d "$wrappers_src" ] || [ ! -d "$schemas_src" ]; then
    echo "ERROR: MatClaw v2 wrapper packages not found." >&2
    echo "Expected:" >&2
    echo "  $wrappers_src" >&2
    echo "  $schemas_src" >&2
    echo "Set BEEFCAKE_SWARM_DIR=/path/to/beefcake-swarm if the repos are not siblings." >&2
    exit 1
  fi

  rm -rf "$V2_STAGE_DIR"
  mkdir -p "$V2_STAGE_DIR"
  cp -a "$wrappers_src" "$V2_STAGE_DIR/"
  cp -a "$schemas_src" "$V2_STAGE_DIR/"

  # v4 Materials Campaign Engine (in-repo; no cross-repo BEEFCAKE_SWARM_DIR dep).
  # Existence-gated so the build is unaffected if the package is absent.
  local campaign_src="$SCRIPT_DIR/../python/matclaw_campaign"
  if [ -d "$campaign_src" ]; then
    cp -a "$campaign_src" "$V2_STAGE_DIR/"
    echo "staged matclaw_campaign -> /opt/matclaw-v2-python/matclaw_campaign"
  fi
}

cleanup_matclaw_v2_python() {
  rm -rf "$V2_STAGE_DIR"
}

trap cleanup_matclaw_v2_python EXIT
stage_matclaw_v2_python

${CONTAINER_RUNTIME} build ${NETWORK_ARG} ${BUILD_ARGS} -f "${DOCKERFILE}" -t "${IMAGE_NAME}:${TAG}" .

echo ""
echo "Build complete!"
echo "Image: ${IMAGE_NAME}:${TAG}"

# Run smoke test if requested
if [ "$SMOKE_TEST" = true ]; then
  echo ""
  echo "Running smoke test..."
  ${CONTAINER_RUNTIME} run --rm --entrypoint python3 \
    -v "${SCRIPT_DIR}/smoke-test.py:/tmp/smoke-test.py:ro" \
    "${IMAGE_NAME}:${TAG}" \
    /tmp/smoke-test.py
fi

if [ "$CUDA" = true ]; then
  echo ""
  echo "To use GPU containers, set in .env:"
  echo "  CONTAINER_GPU=true"
  echo "  CONTAINER_IMAGE=matclaw-agent:cuda"
  echo ""
  echo "Test with:"
  echo "  echo '{\"prompt\":\"What GPU is available?\",\"groupFolder\":\"test\",\"chatJid\":\"test@g.us\",\"isMain\":false}' | ${CONTAINER_RUNTIME} run --gpus all -i ${IMAGE_NAME}:${TAG}"
else
  echo ""
  echo "Test with:"
  echo "  echo '{\"prompt\":\"What is 2+2?\",\"groupFolder\":\"test\",\"chatJid\":\"test@g.us\",\"isMain\":false}' | ${CONTAINER_RUNTIME} run -i ${IMAGE_NAME}:${TAG}"
fi
