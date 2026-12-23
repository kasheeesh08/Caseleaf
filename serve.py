"""Run or probe the local Caseleaf service."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

import httpx
import uvicorn

from configuration import ConfigurationError, validate_environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.getenv("CASELEAF_HOST") or "127.0.0.1")
    parser.add_argument(
        "--port", type=int, default=os.getenv("CASELEAF_PORT") or "8001"
    )
    parser.add_argument(
        "--demo",
        type=Path,
        help="Create or reuse a separate synthetic SQLite workspace.",
    )
    parser.add_argument(
        "--check", action="store_true", help="Probe the local HTTP service."
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Choose a port between 1 and 65535.")
    if sys.version_info[:2] != (3, 11):
        parser.error("Caseleaf requires Python 3.11 for its pinned dependencies.")
    if args.check:
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{args.port}", timeout=6, trust_env=False
            ) as client:
                client.get("/api/health").raise_for_status()
                ocr = client.get("/api/health/ocr").raise_for_status().json()
                model = client.get("/api/health/llm").raise_for_status().json()
        except httpx.HTTPError:
            raise SystemExit(
                "Health check failed. Check the selected port and service startup log."
            ) from None
        print(
            f"Application and database ready. OCR {'ready' if ocr['available'] else 'unavailable'}. "
            f"Local model {'ready' if model['available'] else 'unavailable'}."
        )
        return
    if args.demo:
        demo = args.demo.resolve()
        if (
            demo == Path(__file__).resolve().with_name("cases.sqlite")
            or demo.suffix.lower() != ".sqlite"
        ):
            parser.error("Choose a separate .sqlite file for the demo.")
        if not demo.exists():
            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("demo_seed.py")),
                    "--output",
                    str(demo),
                ]
            )
            if result.returncode:
                parser.error("Could not create the synthetic workspace.")
        elif not demo.is_file():
            parser.error("The demo path must be a SQLite file.")
        os.environ.pop("DATABASE_URL", None)
        os.environ["CASELEAF_DB"] = str(demo)
        os.environ["CASELEAF_PRODUCT_POLISH"] = "1"
    try:
        validate_environment()
    except ConfigurationError as error:
        parser.error(str(error))
    uvicorn.run("app:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
