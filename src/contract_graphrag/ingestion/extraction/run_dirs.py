"""Where one extraction model's output lives (phase 16, Task 1).

What: every model gets its own folder, data/interim/extractions/<model>/,
with the graphs, the checked graphs, the verdicts and the reports in it.
Every command that writes or reads them asks run_dirs(model) for the paths.

Why: a failed extraction deletes the contract's old graph, so that a stale
graph never looks current. With one folder for all models, a failure of a
new model deleted the graph another model had already been paid for.
"""

from dataclasses import dataclass
from pathlib import Path

EXTRACTIONS_DIR = Path("data/interim/extractions")  # not versioned


@dataclass(frozen=True)
class RunDirs:
    root: Path  # data/interim/extractions/<model>

    @property
    def facts(self) -> Path:
        """One graph per contract, as extracted."""
        return self.root / "facts"

    @property
    def reports(self) -> Path:
        """The quote-check report of each contract, kept apart from the graphs
        because the clause check reads every .json in `facts` as a graph."""
        return self.root / "reports"

    @property
    def checks(self) -> Path:
        """One list of clause verdicts per contract."""
        return self.root / "clause_checks"

    @property
    def checked(self) -> Path:
        """The graphs after the clause check: what the load and the evaluation read."""
        return self.root / "facts_checked"

    @property
    def audit(self) -> Path:
        """The clauses picked for the blind audit (evaluation/clause_audit.py)."""
        return self.root / "audit"

    @property
    def scores(self) -> Path:
        """The scores against CUAD (evaluation/extraction_eval.py)."""
        return self.root / "evaluation.json"

    @property
    def report(self) -> Path:
        """The same scores as a page to read."""
        return self.root / "evaluation.md"


def run_dirs(model: str) -> RunDirs:
    """The folders of one extraction model."""
    return RunDirs(EXTRACTIONS_DIR / model)
