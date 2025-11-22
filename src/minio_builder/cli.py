import argparse
import os
import sys
from typing import Any

from .builder import BucketBuilder


def _env_default(name: str, fallback: str | None = None) -> str | None:
    return os.environ.get(name, fallback)


def _env_bool(name: str, fallback: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return fallback
    return val.lower() in {"1", "true", "yes", "on"}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a MinIO bucket from a list of object names."
    )
    parser.add_argument(
        "--endpoint",
        required=not bool(_env_default("MINIO_ENDPOINT")),
        default=_env_default("MINIO_ENDPOINT"),
        help="MinIO endpoint (env: MINIO_ENDPOINT).",
    )
    parser.add_argument(
        "--access-key",
        required=not bool(_env_default("MINIO_ACCESS_KEY")),
        default=_env_default("MINIO_ACCESS_KEY"),
        help="MinIO access key (env: MINIO_ACCESS_KEY).",
    )
    parser.add_argument(
        "--secret-key",
        required=not bool(_env_default("MINIO_SECRET_KEY")),
        default=_env_default("MINIO_SECRET_KEY"),
        help="MinIO secret key (env: MINIO_SECRET_KEY).",
    )
    parser.add_argument(
        "--secure",
        action="store_true",
        default=_env_bool("MINIO_SECURE", True),
        help="Use HTTPS to connect (env: MINIO_SECURE).",
    )
    parser.add_argument(
        "--source-bucket",
        required=True,
        help="Existing bucket to copy objects from.",
    )
    parser.add_argument(
        "--target-bucket",
        required=True,
        help="New bucket to create.",
    )
    parser.add_argument(
        "--from",
        dest="input_type",
        choices=["text", "csv", "postgres"],
        required=True,
        help="Input type providing object names.",
    )
    parser.add_argument(
        "--path",
        help="Path to text or CSV file with object names.",
    )
    parser.add_argument(
        "--column",
        help="Column name (CSV or Postgres) containing object names.",
    )
    parser.add_argument(
        "--dsn",
        help="Postgres connection string.",
    )
    parser.add_argument(
        "--table",
        help="Postgres table name.",
    )
    parser.add_argument(
        "--where",
        help="Optional Postgres WHERE clause (without 'WHERE').",
    )
    parser.add_argument(
        "--name-mode",
        choices=["full", "basename"],
        default="full",
        help="Interpret provided names as full object paths or basenames within the source bucket.",
    )

    args = parser.parse_args(argv)

    if args.input_type in {"text", "csv"} and not args.path:
        parser.error("--path is required for text and csv inputs.")
    if args.input_type == "csv" and not args.column:
        parser.error("--column is required for csv inputs.")
    if args.input_type == "postgres":
        missing = [flag for flag in ("dsn", "table", "column") if not getattr(args, flag)]
        if missing:
            parser.error(f"--dsn, --table, --column are required for postgres inputs. Missing: {', '.join(missing)}")

    return args


def build_from_cli(args: argparse.Namespace) -> Any:
    builder = BucketBuilder(
        endpoint=args.endpoint,
        access_key=args.access_key,
        secret_key=args.secret_key,
        secure=args.secure,
    )

    if args.input_type == "text":
        return builder.build_from_text_file(
            args.path,
            source_bucket=args.source_bucket,
            target_bucket=args.target_bucket,
            name_mode=args.name_mode,
        )
    if args.input_type == "csv":
        return builder.build_from_csv_file(
            args.path,
            args.column,
            source_bucket=args.source_bucket,
            target_bucket=args.target_bucket,
            name_mode=args.name_mode,
        )
    return builder.build_from_postgres(
        args.dsn,
        args.table,
        args.column,
        source_bucket=args.source_bucket,
        target_bucket=args.target_bucket,
        where=args.where,
        name_mode=args.name_mode,
    )


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    try:
        result = build_from_cli(args)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    print(result)
    print("Details:", result.to_dict())


if __name__ == "__main__":
    main()
