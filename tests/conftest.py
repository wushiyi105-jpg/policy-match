"""Shared fixtures for the policy_match suite."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from policy_match.domain import facts as facts_mod  # noqa: E402
from policy_match.domain import model as model_mod  # noqa: E402
from policy_match.domain.store import Store  # noqa: E402
from tests import fixture_model  # noqa: E402

SAMPLE = ROOT / "examples" / "policy-match-case.json"


@pytest.fixture
def sample_case() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


@pytest.fixture
def case(sample_case: dict) -> dict:
    return copy.deepcopy(sample_case)


@pytest.fixture
def facts(case: dict) -> dict:
    return facts_mod.compute_facts(case)


@pytest.fixture
def output(facts: dict) -> dict:
    return fixture_model.build_output(model_mod.build_payload(facts))


@pytest.fixture
def stub():
    server = fixture_model.StubModel().start()
    try:
        yield server
    finally:
        server.close()


@pytest.fixture
def model_env(stub, monkeypatch):
    monkeypatch.setenv("POLICY_MATCH_MODEL_BASE_URL", stub.base_url)
    monkeypatch.setenv("POLICY_MATCH_MODEL_API_KEY", "synthetic-key")
    monkeypatch.setenv("POLICY_MATCH_MODEL_NAME", "synthetic-model")
    monkeypatch.setenv("POLICY_MATCH_MODEL_TIMEOUT", "10")
    return stub


@pytest.fixture
def store(tmp_path) -> Store:
    runner = Store(tmp_path / "policy-match.sqlite3")
    try:
        yield runner
    finally:
        runner.close()
