import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from engineer_wiki_web.run_store import RunStore


REPOSITORY = Path(__file__).resolve().parents[4]


@pytest.fixture(scope="module")
def schema_version(tmp_path_factory):
    database = tmp_path_factory.mktemp("schema-docs") / "runs.sqlite3"
    RunStore(database)
    with closing(sqlite3.connect(database)) as connection:
        return connection.execute("PRAGMA user_version").fetchone()[0]


@pytest.mark.parametrize("document", [
    "README.md",
    "docs/architecture.md",
    "docs/data-contracts.md",
    "apps/web/README.md",
    "apps/web/docs/architecture.md",
])
def test_documented_run_store_version(document, schema_version):
    text = (REPOSITORY / document).read_text(encoding="utf-8")
    declarations = re.findall(r"当前 RunStore schema：`v(\d+)`", text)
    assert declarations == [str(schema_version)], f"{document}: expected one current schema v{schema_version}"


def test_migration_history_reaches_current_schema(schema_version):
    text = (REPOSITORY / "docs/data-contracts.md").read_text(encoding="utf-8")
    history = text.split("### RunStore 迁移\n", 1)[1].split("\n## ", 1)[0]
    versions = re.findall(r"^\| v(\d+) \|", history, re.MULTILINE)
    assert list(map(int, versions)) == list(range(6, schema_version + 1))
