# MinIO Builder

Python library and CLI to build a new MinIO bucket from a list of object names sourced from text/CSV files or a Postgres table column.

## Install (editable)

```
pip install -e .
```

## CLI usage

```
minio-builder \
  --endpoint https://play.min.io \
  --access-key YOUR_KEY \
  --secret-key YOUR_SECRET \
  --secure \
--source-bucket existing-bucket \
--target-bucket new-bucket \
--from text --path objects.txt \
--name-mode basename
```

Input modes:
- `--from text --path /path/to/list.txt`
- `--from csv --path data.csv --column object_name`
- `--from postgres --dsn "postgresql://user:pass@host/db" --table items --column object_name [--where "active = true"]`
- `--name-mode basename` if inputs are basenames; default `full` expects full object paths.

Behavior:
- Fails if target bucket already exists.
- Fails fast on missing objects.
- Prints a summary to stdout.

## Library

```python
from minio_builder.builder import BucketBuilder

builder = BucketBuilder(endpoint, access_key, secret_key, secure=True)
result = builder.build_from_names(
    source_bucket="existing",
    target_bucket="new",
    object_names=["a.txt", "b.csv"],
    name_mode="basename",  # use "full" if you already provide full object paths
)
print(result)
```

### Library usage details

```python
#1) Create a `BucketBuilder`
builder = BucketBuilder(
    endpoint="localhost:9000",  # or "https://play.min.io"
    access_key="minioadmin",
    secret_key="minioadmin",
    secure=False,  # set True when using https
)

#2) Provide object names and build

#Direct list you already have:
result = builder.build_from_names(
    source_bucket="source-bucket",
    target_bucket="new-bucket",
    object_names=["path/to/file1.parquet", "nested/file2.json"],
    name_mode="full",  # set to "basename" if the list has only filenames
)

#From a text file (one object per line):
result = builder.build_from_text_file(
    "/tmp/objects.txt",
    source_bucket="source-bucket",
    target_bucket="new-bucket",
    name_mode="basename",
)

#From a CSV column:
result = builder.build_from_csv_file(
    "/tmp/objects.csv",
    column="object_name",
    source_bucket="source-bucket",
    target_bucket="new-bucket",
    name_mode="full",
)

#From Postgres:
result = builder.build_from_postgres(
    dsn="postgresql://user:pass@localhost/db",
    table="files",
    column="object_name",
    where="active = true",  # optional
    source_bucket="source-bucket",
    target_bucket="new-bucket",
    name_mode="basename",
)
print(result)          # human-readable summary
print(result.to_dict())  # structured data with counts and copied object names
```

Notes:
- The builder fails if the target bucket already exists.
- It fails fast if any requested object is missing.
- With `name_mode="basename"`, duplicates under different prefixes cause an error (ambiguous names).

## Tests

```
pytest
```
