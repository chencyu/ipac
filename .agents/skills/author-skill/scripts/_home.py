"""Where author-skill keeps the spec clone and its tools' own state."""

from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
CLONE = SKILL_ROOT / "references" / "agentskills"
SPEC_URL = "https://github.com/agentskills/agentskills.git"
# ipac's .gitignore ignores every `.scratch/` directory, so nothing the tools keep here shows in git status.
SCRATCH = SKILL_ROOT / "references" / ".scratch"
SYNC_SCRIPT = SKILL_ROOT / "scripts" / "sync_spec.py"
