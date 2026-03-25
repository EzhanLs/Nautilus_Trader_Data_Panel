from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from market_dashboard.app.nt_catalog import catalog_status_payload
from market_dashboard.app.nt_catalog import discover_catalog_datasets


def main() -> int:
    status = catalog_status_payload()
    datasets = [
        {
            "dataset_id": item.dataset_id,
            "label": item.label,
            "native_kind": item.native_kind,
            "instrument": item.instrument,
            "venue": item.venue,
            "description": item.description,
            "catalog_path": str(item.catalog_path) if item.catalog_path else None,
        }
        for item in discover_catalog_datasets()
    ]

    payload = {
        "catalog_status": status,
        "datasets": datasets,
    }

    output_dir = Path(__file__).resolve().parents[1] / "runtime" / "catalog_probe"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "summary.json"
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(payload, indent=2, ensure_ascii=False))
    print(f"[catalog-probe] summary file: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
