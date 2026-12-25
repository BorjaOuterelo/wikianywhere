"""Run upstream's own functional tests with wikianywhere's tools in place of its functions.

Every test in these files either passes this way or is listed with a reason in
`not_applicable.toml`. A test that upstream adds later runs automatically.
"""

import inspect
import tomllib
import unittest
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.conformance.conftest import UPSTREAM, load
from tests.conformance.through_api import Api

FILES = [
    "capture",
    "cli_mode",
    "ledgers",
    "lint_engine",
    "native_artifacts",
    "transaction",
    "wiki_mode",
    "workflow",
]


def upstream(file: str) -> ModuleType:
    return load(UPSTREAM / f"tests/test_{file}.py")


def contents(vault: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in vault.rglob("*") if path.is_file()}


def names(module: ModuleType) -> Iterator[str]:
    for name, value in vars(module).items():
        if name.startswith("test_") and inspect.isfunction(value):
            yield name
        elif isinstance(value, type) and issubclass(value, unittest.TestCase):
            for method in unittest.TestLoader().getTestCaseNames(value):
                yield f"{name}.{method}"


def not_applicable() -> dict[str, str]:
    groups = tomllib.loads(Path(__file__).with_name("not_applicable.toml").read_text())
    return {test: group["reason"] for group in groups["group"] for test in group["tests"]}


ALL = [f"{file}:{name}" for file in FILES for name in names(upstream(file))]
SKIPPED = not_applicable()


def use_tools(file: str, module: Any, api: Api) -> None:
    """Swap upstream's functions for the ones that go through the tools."""
    known = vars(module)
    if "inspect_bundle" in known:
        inspect_bundle, apply_bundle = module.inspect_bundle, known.get("apply_bundle")
        module.inspect_bundle = api.inspect(inspect_bundle, workflow=False)
        if apply_bundle:
            module.apply_bundle = api.apply(inspect_bundle, apply_bundle)
    if file == "workflow":
        inspect_workflow, apply_workflow = module.inspect_workflow, module.apply_workflow
        module.inspect_workflow = api.inspect(inspect_workflow, workflow=True)
        module.apply_workflow = api.apply(inspect_workflow, apply_workflow)
    if file == "lint_engine":
        module.lint_engine.lint_vault = api.lint(module.lint_engine.lint_vault)
    if file == "wiki_mode":
        module.wm.route_path = api.route(module.wm)
    if file == "capture":
        batch = api.capture(module.capture_filesystem_batch)
        module.capture_filesystem_batch = batch
        module.capture_filesystem = lambda vault, source, **options: batch(
            vault, [source], **options
        )[0]
    if "subprocess" in known:
        module.subprocess = api.shell()


@pytest.mark.parametrize("several", [False, True], ids=["one wiki", "several wikis"])
@pytest.mark.parametrize(
    "test", [test for test in ALL if test not in SKIPPED], ids=lambda test: test
)
def test_upstream_scenario_through_the_tools(test: str, several: bool, vault: Path) -> None:
    file, name = test.split(":")
    module, api = upstream(file), Api(neighbor=vault if several else None)
    before = contents(vault)
    use_tools(file, module, api)
    case, _, method = name.rpartition(".")

    if case:
        result = unittest.TestResult()
        getattr(module, case)(method).run(result)
        for _, trace in result.failures + result.errors:
            pytest.fail(trace, pytrace=False)
        for _, reason in result.skipped:
            pytest.skip(reason)
    else:
        getattr(module, name)()

    assert api.calls, "this test never used a tool: list it in not_applicable.toml"
    assert contents(vault) == before, "a change reached the other wiki"


def test_the_list_of_exceptions_is_current() -> None:
    assert set(SKIPPED) <= set(ALL)
