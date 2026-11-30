"""Testes offline da metodologia da Parte 2: sem acessar EC2 nem arquivos de usuarios."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


_SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "part2_benchmark.py"
spec = importlib.util.spec_from_file_location("part2_benchmark", _SOURCE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_ci95_three_identical_repetitions():
    stats = mod.confidence95([4.0, 4.0, 4.0])
    assert stats == {"n": 3, "mean": 4.0, "ci95_half": 0.0}


def test_ci95_one_repeat_is_unavailable():
    stats = mod.confidence95([5.0])
    assert stats["mean"] == 5
    assert stats["ci95_half"] is None


def test_ci95_matches_t_student_with_three_repetitions():
    actual = mod.confidence95([1.0, 2.0, 3.0])
    assert actual["mean"] == 2.0
    assert actual["ci95_half"] == pytest.approx(4.303 / (3 ** 0.5))


def test_p95_nearest_rank():
    assert mod.percentile95([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]) == 10
    assert mod.percentile95([]) is None


@pytest.mark.parametrize("bad", [
    "https://34.193.62.218", "https://controller:8000",
    "http://192.168.0.2:8000", "http://storage-1:9000",
    "http://controller:8000/files/entry", "http://user:pass@controller:8000",
])
def test_no_remote_or_public_benchmark_target(bad):
    with pytest.raises(ValueError):
        mod.assert_private_target(bad)


def test_private_benchmark_target_and_storage():
    mod.assert_private_target("http://controller:8000")
    mod.assert_private_target("http://127.0.0.1:8000")
    assert mod.trusted_storage("http://storage-3:9000/") == "http://storage-3:9000"
    with pytest.raises(ValueError):
        mod.trusted_storage("http://169.254.169.254:9000")


def test_scenario_sweeps_respect_one_variable():
    args = SimpleNamespace(
        experiment="E2", clients="1,2,4", sizes_kib="1,1024",
        replicas="1,2,3,4", max_mib=16)
    assert mod.scenarios(args) == [
        (1, 1024, 1), (2, 1024, 1), (4, 1024, 1)]
    args.experiment = "E3"
    assert mod.scenarios(args) == [(1, 1024, 1), (1, 1024 * 1024, 1)]
    args.experiment = "E5"
    assert mod.scenarios(args) == [
        (1, 1024, 1), (1, 1024, 2), (1, 1024, 3), (1, 1024, 4)]


def test_scenario_rejects_oversized_payloads():
    args = SimpleNamespace(
        experiment="E3", clients="1", sizes_kib="10240",
        replicas="3", max_mib=1)
    with pytest.raises(ValueError):
        mod.scenarios(args)
