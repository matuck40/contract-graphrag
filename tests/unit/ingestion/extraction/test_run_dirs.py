"""Every command works in the folder of EXTRACTION_MODEL, whatever LLM_MODEL is:
changing the agent's model must not change which graphs are read (phase 16, D3)."""

import sys

import pytest

from contract_graphrag.config import Settings
from contract_graphrag.evaluation import clause_audit
from contract_graphrag.ingestion.extraction import clause_check
from contract_graphrag.ingestion.extraction.run_dirs import run_dirs
from contract_graphrag.ingestion.graph import load


@pytest.fixture(autouse=True)
def two_models(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # no data here: each command stops at its empty folder
    settings = Settings(_env_file=None, openai_api_key="k", llm_model="agent-m", extraction_model="extract-m")
    for module in (load, clause_check, clause_audit):
        monkeypatch.setattr(module, "get_settings", lambda: settings)


@pytest.mark.parametrize("command, folder", [(load, "facts_checked"), (clause_check, "facts")], ids=["load", "check"])
def test_the_command_reads_the_extraction_models_folder(command, folder, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["command"])
    with pytest.raises(SystemExit, match=f"extractions/extract-m/{folder}"):
        command.main()


def test_the_audit_works_in_the_extraction_models_folder(monkeypatch):
    used = []
    monkeypatch.setattr(clause_audit, "_sample", lambda dirs, contract_list: used.append(dirs))
    monkeypatch.setattr(sys, "argv", ["clause_audit", "sample"])
    clause_audit.main()
    assert used == [run_dirs("extract-m")]
