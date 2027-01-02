"""Workspace Manifest v1 (Connect H0): export/import preview, secrets excluded, idempotency."""

import json

import pytest
from typer.testing import CliRunner

from app.models.context_pack import ContextPack
from app.models.project import Project
from app.models.setting import Setting
from app.services import workspace_manifest, workspace_registry
from cli import app

runner = CliRunner()
FAKE_TOKEN = "ghp_" + "SYNTHETICTOKEN000000000000000000"


def _seed(db, tmp_path):
    folder = tmp_path / "proj"
    folder.mkdir()
    (folder / "README.md").write_text("# demo\n", encoding="utf-8")
    workspace_registry.add_root(db, folder, kind="project")
    db.add(Setting(key="GITHUB_TOKEN", value=FAKE_TOKEN))
    db.add(Setting(key="LLM_PROVIDER", value="simulated"))
    db.add(ContextPack(title="Notes pack", source="conciencia", target="onboarding",
                       content={"k": "v", "api_key": "x", "note": "hello"}))
    db.commit()
    return folder


def _resign(manifest):
    manifest["checksum"] = workspace_manifest.checksum(manifest["payload"])
    return manifest


def test_export_excludes_secrets_and_has_checksum(db, tmp_path):
    _seed(db, tmp_path)
    manifest = workspace_manifest.build_manifest(db)
    blob = json.dumps(manifest)
    assert manifest["manifest_version"] == workspace_manifest.MANIFEST_VERSION
    assert manifest["kind"] == "conciencia.workspace.manifest"
    assert manifest["secrets_excluded"] is True
    assert manifest["checksum"] == workspace_manifest.checksum(manifest["payload"])
    assert "GITHUB_TOKEN" not in manifest["payload"]["settings"]
    assert FAKE_TOKEN not in blob
    assert "api_key" not in json.dumps(manifest["payload"]["context_packs"])
    assert manifest["payload"]["settings"].get("LLM_PROVIDER") == "simulated"
    assert any(w["label"] == "proj" for w in manifest["payload"]["workspaces"])


def test_tampered_manifest_is_rejected(db, tmp_path):
    _seed(db, tmp_path)
    manifest = workspace_manifest.build_manifest(db)
    manifest["payload"]["settings"]["LLM_PROVIDER"] = "tampered"
    with pytest.raises(ValueError, match="checksum"):
        workspace_manifest.preview_import(db, manifest)


def test_preview_is_read_only_and_apply_is_idempotent(db, tmp_path):
    _seed(db, tmp_path)
    manifest = workspace_manifest.build_manifest(db)
    manifest["payload"]["projects"].append({"name": "Imported Project", "description": "from manifest"})
    manifest["payload"]["settings"]["NEW_SETTING"] = "value"
    manifest["payload"]["workspaces"].append({"label": "ghost", "kind": "folder", "path": str(tmp_path / "missing"), "active": True, "exclude_globs": []})
    _resign(manifest)

    projects_before = db.query(Project).count()
    preview = workspace_manifest.import_manifest(db, manifest, apply=False)
    assert preview["applied"] is False
    assert "Imported Project" in preview["projects"]["new"]
    assert "ghost" in preview["workspaces"]["missing_path"]
    assert "NEW_SETTING" in preview["settings"]["new"]
    assert db.query(Project).count() == projects_before  # nothing mutated

    applied = workspace_manifest.import_manifest(db, manifest, apply=True)
    assert applied["created"]["projects"] == 1
    assert applied["created"]["settings"] == 1
    assert db.query(Project).filter(Project.name == "Imported Project").count() == 1
    assert db.query(Setting).filter(Setting.key == "NEW_SETTING").first().value == "value"

    again = workspace_manifest.import_manifest(db, manifest, apply=True)
    assert again["created"]["projects"] == 0
    assert again["created"]["settings"] == 0
    assert "Imported Project" in again["projects"]["existing"]


def test_export_import_cli_roundtrip(db, tmp_path):
    _seed(db, tmp_path)
    out_file = tmp_path / "manifest.json"
    exported = runner.invoke(app, ["workspace", "export", "--out", str(out_file)])
    assert exported.exit_code == 0, exported.stdout
    assert out_file.is_file()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["secrets_excluded"] is True

    preview = runner.invoke(app, ["workspace", "import", str(out_file), "--json"])
    assert preview.exit_code == 0, preview.stdout
    payload = json.loads(preview.stdout)
    assert payload["applied"] is False
    assert payload["requires_confirmation"] is True
