"""matclaw_campaign — the v4 Materials Campaign Engine.

Config-driven generation of the NbOCl2 many-body SHG pipeline (QE scf/nscf +
yambo nloptics/ypp inputs + hardened two-stage SLURM scripts), with every
hard-won gotcha from the GW->BSE->SHG campaign baked into the templates instead
of re-typed per run.

DESIGN INVARIANT (execution locality): this package is **codegen + analysis
only**. It NEVER subprocesses a solver (pw.x / vasp_* / yambo* / lmp / raspa3)
and never does in-process DFT/MLIP compute. It emits inputs + sbatch text that
the agent submits to SLURM via mcp__jobflow_remote__submit_flow / sbatch. See
docs/nbocl2/v4-prep-analysis.md sec 4.8 and container/agent-runner/src/engines/
claude.ts (findHeavyCompute, TOOL_USE_POLICY rule 6).
"""

from matclaw_campaign.config import CampaignConfig
from matclaw_campaign.grid import is_c2_closed, kpoints

__all__ = ["CampaignConfig", "is_c2_closed", "kpoints", "__version__"]
__version__ = "0.1.0"
