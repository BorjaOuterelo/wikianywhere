from pathlib import Path

import pytest

from wikianywhere.engines.claude_obsidian.core import Core, CoreError, VaultChangedError


def save_bundle(operation_id: str = "save-1") -> dict[str, object]:
    return {
        "schema": "claude-obsidian.transaction.v1",
        "operation_id": operation_id,
        "operation_type": "markdown",
        "expected_hashes": {"wiki/concepts/Tea.md": None},
        "writes": [{"path": "wiki/concepts/Tea.md", "mode": "create", "content": "# Tea\n"}],
    }


def test_init_creates_a_healthy_vault(tmp_path: Path) -> None:
    core = Core(tmp_path / "new")

    core.init()

    assert (tmp_path / "new" / "wiki" / "index.md").is_file()
    assert core.doctor()["ok"] is True


def test_init_leaves_an_existing_vault_unchanged(core: Core, vault: Path) -> None:
    index = vault / "wiki" / "index.md"
    index.write_text("# Mine\n")

    assert core.init() is False
    assert index.read_text() == "# Mine\n"


def test_lint_reports_issue_count(core: Core) -> None:
    assert core.lint()["summary"]["issues_found"] == 0


def test_errors_carry_the_core_code_and_hide_the_host_path(tmp_path: Path) -> None:
    missing = tmp_path / "missing"

    with pytest.raises(CoreError) as error:
        Core(missing).lint()

    assert error.value.code == "VAULT_MISSING"
    assert str(tmp_path) not in str(error.value)


def test_inspect_then_apply_writes_the_note(core: Core, vault: Path) -> None:
    plan = core.inspect(save_bundle())
    assert not (vault / "wiki/concepts/Tea.md").exists()

    core.apply(save_bundle(), plan["approval_sha256"])

    assert (vault / "wiki/concepts/Tea.md").read_text() == "# Tea\n"


def test_apply_refuses_when_the_vault_changed_after_the_preview(core: Core, vault: Path) -> None:
    plan = core.inspect(save_bundle())
    (vault / "wiki/concepts").mkdir()
    (vault / "wiki/concepts/Tea.md").write_text("written in Obsidian\n")

    with pytest.raises(VaultChangedError):
        core.apply(save_bundle(), plan["approval_sha256"])

    assert (vault / "wiki/concepts/Tea.md").read_text() == "written in Obsidian\n"


def test_an_incomplete_workflow_returns_findings_instead_of_failing(core: Core) -> None:
    report = core.inspect({**save_bundle(), "operation_type": "save"}, workflow=True)

    assert report["workflow_complete"] is False
    assert report["workflow_findings"]


def test_the_core_does_not_inherit_secrets(core: Core, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WIKIANYWHERE_PASSWORD_HASH", "secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")

    assert "secret" not in core.environment().values()


def test_a_hung_core_is_reported_as_a_timeout(vault: Path) -> None:
    with pytest.raises(CoreError) as error:
        Core(vault, timeout=0.001).doctor()

    assert error.value.code == "CORE_TIMEOUT"


def test_source_ids_come_from_the_core(core: Core) -> None:
    first, second = core.source_ids(
        [("url", "https://EXAMPLE.com:443/tea", None), ("url", "https://example.com/tea", None)]
    )

    assert first == second
    assert first.startswith("src-")


def test_no_source_ids_are_needed_for_no_sources(core: Core) -> None:
    assert core.source_ids([]) == []
