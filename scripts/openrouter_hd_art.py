"""Generate HD variants of project-authored replacement artwork via OpenRouter."""
import argparse
import base64
import binascii
from contextlib import closing
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


from project_paths import ARTWORK, WORK


DEFAULT_OUTPUT = WORK / "openrouter-hd"
ENDPOINT = "https://openrouter.ai/api/v1/images"
MODEL = "google/gemini-nano-banana-2.1"
LITE_MODEL = "google/gemini-3.1-flash-lite-image"
ANIMATION_FOLDERS = {"animation", "animations", "animation frames"}
INPUT_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
OUTPUT_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
DEFAULT_PROMPT = (
    "Refine this project-authored replacement illustration at high resolution. "
    "Preserve its original layout, colours, framing and relative object positions. "
    "Render clean outlines and natural fine texture. Preserve the transparent "
    "background where present. Return one finished image."
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_key TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    model TEXT NOT NULL,
    resolution TEXT NOT NULL,
    aspect_ratio TEXT NOT NULL,
    status TEXT NOT NULL,
    output TEXT,
    cost_usd TEXT,
    detail TEXT,
    created_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""


def print_total(ledger):
    bills = ledger.execute("SELECT cost_usd FROM jobs").fetchall()
    known = sum((Decimal(cost) for (cost,) in bills if cost is not None), Decimal(0))
    unknown = sum(cost is None for (cost,) in bills)
    suffix = f" · {unknown} without a confirmed cost" if unknown else ""
    print(f"Total confirmed spend: ${known:f} USD across {len(bills) - unknown} requests{suffix}", flush=True)


def is_animated_image(path):
    suffix = path.suffix.lower()
    if suffix not in {".png", ".webp"}:
        return False

    with path.open("rb") as image:
        if suffix == ".webp":
            header = image.read(21)
            return (len(header) == 21 and header[:4] == b"RIFF"
                    and header[8:16] == b"WEBPVP8X" and bool(header[20] & 0x02))

        if image.read(8) != b"\x89PNG\r\n\x1a\n":
            return False
        # APNG declares animation before its first image-data chunk.
        while len(chunk := image.read(8)) == 8:
            kind = chunk[4:]
            if kind in {b"IDAT", b"IEND"}:
                return False
            if kind == b"acTL":
                return True
            image.seek(int.from_bytes(chunk[:4], "big") + 4, os.SEEK_CUR)
        return False


def in_animation_folder(path, artwork):
    return any(part.casefold() in ANIMATION_FOLDERS for part in path.relative_to(artwork).parts)


def sources_from(path):
    artwork = ARTWORK.resolve(strict=True)
    path = path.resolve(strict=True)
    if not path.is_relative_to(artwork):
        raise ValueError(f"Choose a user-authored replacement file or folder under {ARTWORK}.")

    candidates = [path] if path.is_file() else sorted(path.rglob("*"))
    sources = []
    skipped = 0
    for candidate in candidates:
        if not candidate.is_file() or candidate.suffix.lower() not in INPUT_TYPES:
            continue
        source = candidate.resolve(strict=True)
        if not source.is_relative_to(artwork):
            raise ValueError(f"Artwork link points outside {ARTWORK}: {candidate}")
        if in_animation_folder(candidate, artwork) or in_animation_folder(source, artwork) or is_animated_image(source):
            skipped += 1
            continue
        sources.append(source)
    return list(dict.fromkeys(sources)), skipped


def submit(api_key, image_bytes, mime, args):
    encoded = base64.b64encode(image_bytes).decode("ascii")
    payload = {
        "model": args.model,
        "prompt": args.prompt,
        "resolution": args.resolution,
        "aspect_ratio": args.aspect_ratio,
        "input_references": [
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}}
        ],
    }
    request = Request(ENDPOINT, data=json.dumps(payload).encode("utf-8"), headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    })
    with urlopen(request, timeout=180) as response:
        return json.load(response, parse_float=Decimal)


def reported_cost(response):
    usage = response.get("usage")
    value = usage.get("cost") if isinstance(usage, dict) else None
    try:
        number = Decimal(str(value))
    except (ValueError, ArithmeticError):
        return None
    return format(number, "f") if number.is_finite() and number >= 0 else None


def save_image(response, destination):
    items = response.get("data") or []
    if (not isinstance(items, list) or len(items) != 1
            or not isinstance(items[0], dict) or not items[0].get("b64_json")):
        raise ValueError("OpenRouter did not return one inline image.")
    data = base64.b64decode(items[0]["b64_json"], validate=True)
    extension = OUTPUT_TYPES.get(items[0].get("media_type"))
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        actual_extension = ".png"
    elif data.startswith(b"\xff\xd8\xff"):
        actual_extension = ".jpg"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        actual_extension = ".webp"
    else:
        raise ValueError("OpenRouter returned an unsupported image format.")
    if extension and actual_extension != extension:
        raise ValueError("The returned image format did not match the response metadata.")

    path = destination.with_suffix(actual_extension)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        file.write(data)
    return path


def process_one(source, args, ledger, api_key):
    relative = source.relative_to(ARTWORK.resolve()).as_posix()
    image = source.read_bytes()
    settings = (relative, args.model, args.resolution, args.aspect_ratio, args.prompt)
    identity = hashlib.sha256(json.dumps(settings).encode("utf-8") + image).hexdigest()
    with ledger:
        started = ledger.execute(
            "INSERT OR IGNORE INTO jobs (job_key, source, model, resolution, aspect_ratio, status) "
            "VALUES (?, ?, ?, ?, ?, 'submitted')",
            (identity, relative, args.model, args.resolution, args.aspect_ratio),
        ).rowcount
    if not started:
        status, output = ledger.execute(
            "SELECT status, output FROM jobs WHERE job_key=?", (identity,)
        ).fetchone()
        print(f"Skipped {relative} · recorded status: {status}" + (f" · {output}" if output else ""))
        return status == "saved"

    cost = None
    output = None
    detail = None
    try:
        response = submit(api_key, image, INPUT_TYPES[source.suffix.lower()], args)
        if not isinstance(response, dict):
            raise ValueError("Invalid OpenRouter response.")
        cost = reported_cost(response)
        # Record the charge independently of image decoding and local file writes.
        with ledger:
            ledger.execute("UPDATE jobs SET cost_usd=? WHERE job_key=?", (cost, identity))
        name = f"{source.name}-{args.resolution}-{identity[:12]}.image"
        output = save_image(response, args.output / Path(relative).parent / name)
    except HTTPError as error:
        detail = f"OpenRouter HTTP {error.code}"
        try:
            body = json.load(error, parse_float=Decimal)
            if isinstance(body, dict):
                cost = reported_cost(body)
        except (ValueError, OSError):
            pass
    except (URLError, TimeoutError):
        detail = "Connection or timeout error. Check OpenRouter activity before resubmitting."
    except (OSError, ValueError, TypeError, binascii.Error) as error:
        detail = f"Could not save an image ({type(error).__name__})."

    status = "saved" if output else "failed"
    with ledger:
        ledger.execute(
            "UPDATE jobs SET status=?, output=?, cost_usd=?, detail=? WHERE job_key=?",
            (status, str(output) if output else None, cost, detail, identity),
        )
    charge = f"${cost} USD" if cost is not None else "cost unavailable"
    print(f"{relative} · {charge} · {output or detail}", flush=True)
    print_total(ledger)
    return output is not None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="?", help="Replacement image or folder under assets/artwork")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Destination for images and cost ledger")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--resolution", choices=("1K", "2K", "4K"), default="2K")
    parser.add_argument("--aspect-ratio", choices=("1:1", "3:2", "2:3", "4:3", "3:4", "16:9", "9:16"), default="4:3")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--limit", type=int, help="Consider the first N images in filename order")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="Send requests to OpenRouter and incur charges")
    mode.add_argument("--report", action="store_true", help="Print recorded spend without contacting OpenRouter")
    args = parser.parse_args()
    args.output = args.output.resolve()
    if args.output.is_relative_to(ARTWORK.resolve()):
        parser.error("--output must be outside assets/artwork so results cannot become new inputs")
    database = args.output / "costs.sqlite"
    if args.report:
        if database.is_file():
            with closing(sqlite3.connect(database)) as ledger:
                print_total(ledger)
        else:
            print("No charges recorded.")
        return 0

    if args.input is None:
        parser.error("provide an input file or folder")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if args.model == LITE_MODEL and args.resolution != "1K":
        parser.error("Nano Banana 2 Lite supports 1K. Select --resolution 1K.")
    sources, skipped = sources_from(args.input)
    sources = sources[:args.limit]
    if skipped:
        print(f"Skipped animation inputs: {skipped}", flush=True)
    if not sources:
        print("No eligible still images. No requests sent.")
        return 0
    print(f"{len(sources)} still replacement images · {args.model} · {args.resolution} · {args.aspect_ratio}", flush=True)
    if not args.run:
        for source in sources:
            print(source.relative_to(ARTWORK.resolve()))
        print("Preview only. Add --run to send these images to OpenRouter.")
        return 0

    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        parser.error("set OPENROUTER_API_KEY before running a paid batch")
    args.output.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as ledger:
        ledger.execute(SCHEMA)
        for source in sources:
            if not process_one(source, args, ledger, api_key):
                print("Batch paused. The ledger preserves the attempt and any reported charge.", file=sys.stderr)
                return 1
        print_total(ledger)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, sqlite3.Error) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
