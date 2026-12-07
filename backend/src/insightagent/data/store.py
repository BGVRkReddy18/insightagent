"""Dataset storage: turn an uploaded CSV/Excel file into a small DuckDB database file,
then open it READ-ONLY for the agent.

Layout on disk:  <data_dir>/datasets/<dataset_id>/data.duckdb  +  meta.json
"""
from __future__ import annotations

import json
import re
import shutil
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from insightagent.config import get_settings

SUPPORTED_EXTENSIONS = {".csv", ".tsv", ".txt", ".xlsx", ".xls"}


class DatasetError(ValueError):
    """A clear, user-facing problem with a dataset (bad file, unknown id...)."""


@dataclass
class Dataset:
    id: str
    name: str  # display name, e.g. "shopco_sales.csv"
    table: str  # SQL table name, e.g. "shopco_sales"
    row_count: int
    columns: list[str]
    source: str = "upload"  # "upload" | "sample"
    original_columns: dict[str, str] = field(default_factory=dict)  # sql name -> original header
    created_at: str = ""

    @property
    def dir(self) -> Path:
        return datasets_root() / self.id

    @property
    def db_path(self) -> Path:
        return self.dir / "data.duckdb"


def datasets_root() -> Path:
    root = get_settings().data_dir / "datasets"
    root.mkdir(parents=True, exist_ok=True)
    return root


def to_identifier(text: str, fallback: str = "col") -> str:
    """'Order Date (UTC)' -> 'order_date_utc'. Always a safe, unquoted SQL identifier."""
    s = re.sub(r"[^0-9a-zA-Z]+", "_", text.strip()).strip("_").lower()
    if not s:
        s = fallback
    if s[0].isdigit():
        s = f"{fallback}_{s}"
    return s[:60]


def _unique(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for n in names:
        if n in seen:
            seen[n] += 1
            out.append(f"{n}_{seen[n]}")
        else:
            seen[n] = 0
            out.append(n)
    return out


def _safe_id(dataset_id: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", dataset_id or ""):
        raise DatasetError("Invalid dataset id.")
    return dataset_id


def ingest_file(path: Path, display_name: str | None = None, *, source: str = "upload",
                dataset_id: str | None = None) -> Dataset:
    """Load a CSV/Excel file into a fresh DuckDB file and return its Dataset record."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise DatasetError(f"Unsupported file type '{ext}'. Please upload a CSV or Excel (.xlsx) file.")

    display_name = display_name or path.name
    table = to_identifier(Path(display_name).stem, fallback="t")
    ds_id = _safe_id(dataset_id) if dataset_id else uuid.uuid4().hex[:12]
    ds_dir = datasets_root() / ds_id
    if ds_dir.exists():
        shutil.rmtree(ds_dir)
    ds_dir.mkdir(parents=True)
    db_path = ds_dir / "data.duckdb"

    settings = get_settings()
    con = duckdb.connect(str(db_path), config={"memory_limit": settings.duckdb_memory_limit, "threads": 1})
    try:
        if ext in {".xlsx", ".xls"}:
            import pandas as pd  # only needed for Excel

            try:
                frame = pd.read_excel(path)  # first sheet
            except Exception as e:  # noqa: BLE001 - surface a friendly message
                raise DatasetError(f"Could not read the Excel file: {e}") from e
            con.register("_src", frame)
            src = "_src"
        else:
            src = "read_csv(?, auto_detect=true, sample_size=-1)"
        try:
            rel = con.sql(f"SELECT * FROM {src} LIMIT 0", params=[str(path)] if src != "_src" else None)
            original = list(rel.columns)
        except duckdb.Error as e:
            raise DatasetError(f"Could not read the file as a table: {str(e).splitlines()[0]}") from e
        if not original:
            raise DatasetError("The file has no columns.")

        sql_names = _unique([to_identifier(c) for c in original])
        select_list = ", ".join(f'"{o.replace(chr(34), chr(34) * 2)}" AS {n}' for o, n in zip(original, sql_names))
        con.execute(
            f"CREATE TABLE {table} AS SELECT {select_list} FROM {src}",
            [str(path)] if src != "_src" else None,
        )
        row_count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if row_count == 0:
            raise DatasetError("The file has no data rows.")
    except Exception:
        con.close()
        shutil.rmtree(ds_dir, ignore_errors=True)
        raise
    con.close()

    ds = Dataset(
        id=ds_id,
        name=display_name,
        table=table,
        row_count=int(row_count),
        columns=sql_names,
        source=source,
        original_columns={n: o for n, o in zip(sql_names, original) if n != o},
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    (ds_dir / "meta.json").write_text(json.dumps(asdict(ds), indent=2), encoding="utf-8")
    return ds


def get_dataset(dataset_id: str) -> Dataset:
    meta = datasets_root() / _safe_id(dataset_id) / "meta.json"
    if not meta.exists():
        raise DatasetError(f"Dataset '{dataset_id}' was not found (it may have expired).")
    return Dataset(**json.loads(meta.read_text(encoding="utf-8")))


def list_datasets() -> list[Dataset]:
    out = []
    for meta in sorted(datasets_root().glob("*/meta.json")):
        try:
            out.append(Dataset(**json.loads(meta.read_text(encoding="utf-8"))))
        except Exception:  # noqa: BLE001 - skip corrupt entries
            continue
    return out


def delete_dataset(dataset_id: str) -> None:
    shutil.rmtree(datasets_root() / _safe_id(dataset_id), ignore_errors=True)


def open_readonly(ds: Dataset) -> duckdb.DuckDBPyConnection:
    """Open the dataset with every safety switch on: read-only, no file/network access, config locked."""
    settings = get_settings()
    return duckdb.connect(
        str(ds.db_path),
        read_only=True,
        config={
            "enable_external_access": False,
            "autoload_known_extensions": False,
            "autoinstall_known_extensions": False,
            "memory_limit": settings.duckdb_memory_limit,
            "threads": 1,
            "lock_configuration": True,
        },
    )
