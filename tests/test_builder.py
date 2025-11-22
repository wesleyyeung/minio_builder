from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from minio.error import S3Error

from minio_builder.builder import BucketBuilder


def make_builder_with_client(client: Any) -> BucketBuilder:
    return BucketBuilder(
        endpoint="example.com", access_key="ak", secret_key="sk", secure=True, client=client
    )


def test_build_from_names_copies_objects(tmp_path: Path) -> None:
    client = MagicMock()
    client.bucket_exists.side_effect = lambda bucket: bucket == "source"
    builder = make_builder_with_client(client)

    result = builder.build_from_names(
        source_bucket="source",
        target_bucket="dest",
        object_names=["foo.txt", "bar.csv"],
    )

    assert result.copied_objects == ["foo.txt", "bar.csv"]
    assert client.make_bucket.called
    assert client.copy_object.call_count == 2


def test_build_from_names_fails_when_target_exists() -> None:
    client = MagicMock()
    client.bucket_exists.side_effect = lambda bucket: True
    builder = make_builder_with_client(client)

    with pytest.raises(ValueError):
        builder.build_from_names(
            source_bucket="source", target_bucket="dest", object_names=["foo.txt"]
        )
    client.make_bucket.assert_not_called()


def test_build_from_names_fails_fast_on_missing_object() -> None:
    missing = S3Error(None, "NoSuchKey", "not found", "resource", "req", "host")
    client = MagicMock()
    client.bucket_exists.side_effect = lambda bucket: bucket == "source"
    client.stat_object.side_effect = missing
    builder = make_builder_with_client(client)

    with pytest.raises(ValueError):
        builder.build_from_names(
            source_bucket="source", target_bucket="dest", object_names=["missing.txt"]
        )


def test_read_csv_missing_column(tmp_path: Path) -> None:
    csv_path = tmp_path / "objects.csv"
    csv_path.write_text("id,name\n1,foo\n", encoding="utf-8")
    builder = make_builder_with_client(MagicMock())

    with pytest.raises(ValueError):
        builder.build_from_csv_file(
            path=csv_path,
            column="object_name",
            source_bucket="source",
            target_bucket="dest",
        )


def test_read_postgres_names(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [("obj1",), ("obj2",)]

    class FakeCursor:
        def __enter__(self) -> "FakeCursor":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def execute(self, query) -> None:
            self.query = query

        def fetchall(self):
            return rows

    class FakeConnection:
        def __enter__(self) -> "FakeConnection":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def cursor(self) -> FakeCursor:
            return FakeCursor()

    monkeypatch.setattr("minio_builder.builder.psycopg2.connect", lambda dsn: FakeConnection())
    builder = make_builder_with_client(MagicMock())

    names = builder._read_postgres_names(
        dsn="postgres://example", table="tbl", column="col", where="active = true"
    )
    assert names == ["obj1", "obj2"]


def test_build_from_names_with_basename_mode_resolves_nested_objects() -> None:
    class Obj:
        def __init__(self, object_name: str) -> None:
            self.object_name = object_name

    client = MagicMock()
    client.bucket_exists.side_effect = lambda bucket: bucket == "source"
    client.list_objects.return_value = [
        Obj("nested/path/foo.txt"),
        Obj("another/bar.txt"),
    ]
    builder = make_builder_with_client(client)

    result = builder.build_from_names(
        source_bucket="source",
        target_bucket="dest",
        object_names=["foo.txt"],
        name_mode="basename",
    )

    assert result.copied_objects == ["nested/path/foo.txt"]
    args, kwargs = client.copy_object.call_args
    assert args[0] == "dest"
    assert args[1] == "nested/path/foo.txt"


def test_build_from_names_with_basename_mode_ambiguous_raises() -> None:
    class Obj:
        def __init__(self, object_name: str) -> None:
            self.object_name = object_name

    client = MagicMock()
    client.bucket_exists.side_effect = lambda bucket: bucket == "source"
    client.list_objects.return_value = [
        Obj("nested/path/foo.txt"),
        Obj("other/foo.txt"),
    ]
    builder = make_builder_with_client(client)

    with pytest.raises(ValueError):
        builder.build_from_names(
            source_bucket="source",
            target_bucket="dest",
            object_names=["foo.txt"],
            name_mode="basename",
        )
