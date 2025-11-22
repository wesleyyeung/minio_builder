from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Literal

import psycopg2
from psycopg2 import sql
from minio import Minio
from minio.commonconfig import CopySource
from minio.error import S3Error


@dataclass
class BuildResult:
    source_bucket: str
    target_bucket: str
    copied_objects: List[str]

    def to_dict(self) -> dict:
        return {
            "source_bucket": self.source_bucket,
            "target_bucket": self.target_bucket,
            "copied_objects": list(self.copied_objects),
            "copied_count": len(self.copied_objects),
        }

    def __str__(self) -> str:
        return (
            f"Built bucket '{self.target_bucket}' from '{self.source_bucket}' "
            f"with {len(self.copied_objects)} objects."
        )


class BucketBuilder:
    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        secure: bool = True,
        *,
        client: Optional[Minio] = None,
    ) -> None:
        self.client = client or Minio(
            endpoint=endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        )

    def build_from_text_file(
        self,
        path: str | Path,
        *,
        source_bucket: str,
        target_bucket: str,
        name_mode: Literal["full", "basename"] = "full",
    ) -> BuildResult:
        names = self._read_text_names(path)
        return self.build_from_names(
            source_bucket=source_bucket,
            target_bucket=target_bucket,
            object_names=names,
            name_mode=name_mode,
        )

    def build_from_csv_file(
        self,
        path: str | Path,
        column: str,
        *,
        source_bucket: str,
        target_bucket: str,
        name_mode: Literal["full", "basename"] = "full",
    ) -> BuildResult:
        names = self._read_csv_names(path, column)
        return self.build_from_names(
            source_bucket=source_bucket,
            target_bucket=target_bucket,
            object_names=names,
            name_mode=name_mode,
        )

    def build_from_postgres(
        self,
        dsn: str,
        table: str,
        column: str,
        *,
        source_bucket: str,
        target_bucket: str,
        where: Optional[str] = None,
        name_mode: Literal["full", "basename"] = "full",
    ) -> BuildResult:
        names = self._read_postgres_names(dsn, table, column, where)
        return self.build_from_names(
            source_bucket=source_bucket,
            target_bucket=target_bucket,
            object_names=names,
            name_mode=name_mode,
        )

    def build_from_names(
        self,
        *,
        source_bucket: str,
        target_bucket: str,
        object_names: Sequence[str],
        name_mode: Literal["full", "basename"] = "full",
    ) -> BuildResult:
        names = [name for name in object_names if name]
        if not names:
            raise ValueError("No object names provided.")

        self._ensure_source_bucket(source_bucket)
        self._prepare_target_bucket(target_bucket)

        resolved_names = self._resolve_object_names(names, source_bucket, name_mode)

        copied: List[str] = []
        for name in resolved_names:
            self._ensure_object_exists(source_bucket, name)
            try:
                self.client.copy_object(
                    target_bucket, name, CopySource(source_bucket, name)
                )
            except S3Error as exc:
                raise RuntimeError(f"Failed to copy object '{name}': {exc}") from exc
            copied.append(name)

        return BuildResult(
            source_bucket=source_bucket,
            target_bucket=target_bucket,
            copied_objects=copied,
        )

    def _prepare_target_bucket(self, target_bucket: str) -> None:
        try:
            exists = self.client.bucket_exists(target_bucket)
        except S3Error as exc:
            raise RuntimeError(f"Could not check bucket '{target_bucket}': {exc}") from exc
        if exists:
            raise ValueError(f"Target bucket '{target_bucket}' already exists.")
        try:
            self.client.make_bucket(target_bucket)
        except S3Error as exc:
            raise RuntimeError(f"Could not create bucket '{target_bucket}': {exc}") from exc

    def _ensure_source_bucket(self, source_bucket: str) -> None:
        try:
            exists = self.client.bucket_exists(source_bucket)
        except S3Error as exc:
            raise RuntimeError(f"Could not check bucket '{source_bucket}': {exc}") from exc
        if not exists:
            raise ValueError(f"Source bucket '{source_bucket}' does not exist.")

    def _ensure_object_exists(self, bucket: str, object_name: str) -> None:
        try:
            self.client.stat_object(bucket, object_name)
        except S3Error as exc:
            if exc.code == "NoSuchKey":
                raise ValueError(f"Object '{object_name}' not found in bucket '{bucket}'.") from exc
            raise RuntimeError(
                f"Could not stat object '{object_name}' in bucket '{bucket}': {exc}"
            ) from exc

    def _resolve_object_names(
        self,
        requested_names: Sequence[str],
        bucket: str,
        name_mode: Literal["full", "basename"],
    ) -> List[str]:
        if name_mode == "full":
            return list(requested_names)
        if name_mode != "basename":
            raise ValueError(f"Unknown name_mode '{name_mode}'.")

        object_map: dict[str, List[str]] = {}
        try:
            for obj in self.client.list_objects(bucket, recursive=True):
                base = Path(obj.object_name).name
                object_map.setdefault(base, []).append(obj.object_name)
        except S3Error as exc:
            raise RuntimeError(f"Could not list objects in bucket '{bucket}': {exc}") from exc

        resolved: List[str] = []
        for name in requested_names:
            base = Path(name).name
            matches = object_map.get(base, [])
            if not matches:
                raise ValueError(f"Object '{name}' not found in bucket '{bucket}'.")
            if len(matches) > 1:
                raise ValueError(
                    f"Ambiguous object name '{name}' in bucket '{bucket}'. Matches: {matches}"
                )
            resolved.append(matches[0])
        return resolved

    def _read_text_names(self, path: str | Path) -> List[str]:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Text file not found: {p}")
        with p.open("r", encoding="utf-8") as handle:
            return [line.strip() for line in handle if line.strip()]

    def _read_csv_names(self, path: str | Path, column: str) -> List[str]:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"CSV file not found: {p}")
        with p.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = reader.fieldnames or []
            if column not in fieldnames:
                raise ValueError(f"Column '{column}' not found in CSV.")
            names = [row[column].strip() for row in reader if row.get(column)]
        if not names:
            raise ValueError("No object names found in CSV.")
        return names

    def _read_postgres_names(
        self, dsn: str, table: str, column: str, where: Optional[str] = None
    ) -> List[str]:
        query = sql.SQL("SELECT {col} FROM {table}").format(
            col=sql.Identifier(column), table=sql.Identifier(table)
        )
        if where:
            query += sql.SQL(" WHERE ") + sql.SQL(where)

        try:
            with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
                cur.execute(query)
                rows = cur.fetchall()
        except psycopg2.Error as exc:
            raise RuntimeError(f"Postgres query failed: {exc}") from exc

        names = [str(row[0]).strip() for row in rows if row and row[0]]
        if not names:
            raise ValueError("No object names returned from Postgres query.")
        return names
