import importlib.util
from io import StringIO
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations


def _load_revision():
    migration_path = (
        Path(__file__).resolve().parents[2]
        / "alembic"
        / "versions"
        / "0009_company_source_registry.py"
    )
    spec = importlib.util.spec_from_file_location("company_source_registry_revision", migration_path)
    assert spec is not None and spec.loader is not None
    revision = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(revision)
    return revision


def _render_revision(operation_name):
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={"as_sql": True, "output_buffer": output},
    )
    with Operations.context(context):
        getattr(_load_revision(), operation_name)()
    return output.getvalue()


def test_company_source_migration_upgrade_and_downgrade_render_postgresql_ddl():
    upgrade_sql = _render_revision("upgrade")
    downgrade_sql = _render_revision("downgrade")

    assert "CREATE TABLE company_sources" in upgrade_sql
    assert "uq_company_sources_verified_identifier" in upgrade_sql
    assert "ck_company_sources_automation_requires_verification" in upgrade_sql
    assert "DROP TABLE company_sources" in downgrade_sql
