"""
Downloads a documented subset of the Amazon Last Mile Routing Research Challenge (2021) training data.

Bucket: s3://amazon-last-mile-challenges/almrrc2021/ (public, read with unsigned requests; licence CC BY-NC 4.0,
see License.txt in the bucket). The full training set is ~2.3 GB, almost all of it the travel-time matrices.

Subset rule: the first SUBSET_BYTES of route_data.json (routes appear in route-id order), the matching routes'
package data, and the actual stop sequences for those routes. Travel-time matrices are not downloaded; distances
between stops are computed as great-circle distances instead.
"""

import json
from pathlib import Path

import boto3
from botocore import UNSIGNED
from botocore.config import Config

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
BUCKET = "amazon-last-mile-challenges"
PREFIX = "almrrc2021/almrrc2021-data-training/model_build_inputs/"
SUBSET_BYTES = 5_000_000
CHUNK = 4_000_000


def _client():
    return boto3.client("s3", config=Config(signature_version=UNSIGNED, retries={"max_attempts": 10}), region_name="us-west-2")


def _truncated_dict(raw: bytes) -> dict:
    """Parses the leading complete entries of a top-level JSON object cut off mid-stream."""
    text = raw.decode("utf-8", errors="ignore")
    cut = text.rfind(', "RouteID_')
    return json.loads(text[:cut] + "}")


def _read_range(s3, key: str, start: int, end: int) -> bytes:
    return s3.get_object(Bucket=BUCKET, Key=key, Range=f"bytes={start}-{end}")["Body"].read()


def download() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    s3 = _client()
    routes_path, packages_path, seq_path = RAW / "route_data.json", RAW / "package_data.json", RAW / "actual_sequences.json"

    if not routes_path.exists():
        routes = _truncated_dict(_read_range(s3, PREFIX + "route_data.json", 0, SUBSET_BYTES - 1))
        routes_path.write_text(json.dumps(routes))
    routes = json.loads(routes_path.read_text())
    wanted = set(routes)
    print(f"routes in subset: {len(wanted)}")

    if not packages_path.exists():
        # package_data is in the same route order; read chunks until every wanted route is complete
        buf, start, got = b"", 0, {}
        while True:
            part = _read_range(s3, PREFIX + "package_data.json", start, start + CHUNK - 1)
            buf += part
            start += CHUNK
            got = _truncated_dict(buf)
            if wanted <= set(got) or len(part) < CHUNK:
                break
            print(f"package data: {start / 1e6:.0f} MB read, {len(wanted & set(got))} routes complete")
        packages_path.write_text(json.dumps({k: v for k, v in got.items() if k in wanted}))

    if not seq_path.exists():
        seqs = json.loads(s3.get_object(Bucket=BUCKET, Key=PREFIX + "actual_sequences.json")["Body"].read())
        seq_path.write_text(json.dumps({k: v for k, v in seqs.items() if k in wanted}))

    for name in ("License.txt", "Readme.txt"):
        target = RAW / name
        if not target.exists():
            target.write_bytes(s3.get_object(Bucket=BUCKET, Key="almrrc2021/" + name)["Body"].read())
    print("subset complete")


if __name__ == "__main__":
    download()
