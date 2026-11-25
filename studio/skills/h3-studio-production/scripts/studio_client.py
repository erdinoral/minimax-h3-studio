"""Small explicit H3 Studio HTTP client. No retries, cancellation or settings writes."""
import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path


def request(base, path, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as response:
        return json.load(response)


def job_id(value):
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Expected an existing Studio job UUID") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    job = commands.add_parser("job")
    job.add_argument("id", type=job_id)
    watch = commands.add_parser("watch")
    watch.add_argument("id", type=job_id)
    watch.add_argument("--timeout", type=int, default=600)
    submit = commands.add_parser("submit")
    submit.add_argument("--request", required=True, type=Path)
    submit.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args(argv)
    base = args.base_url.rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path:
        parser.error("Use a base http(s) origin without credentials, path, query or fragment")
    if args.command == "status":
        result = {"health": request(base, "/api/health"), "jobs": request(base, "/api/jobs")}
    elif args.command == "job":
        result = request(base, "/api/jobs/" + args.id)
    elif args.command == "watch":
        if args.timeout <= 0:
            parser.error("--timeout must be positive")
        end = time.monotonic() + args.timeout
        while True:
            result = request(base, "/api/jobs/" + args.id)
            if result.get("status") in ("done", "failed", "error", "cancelled"):
                break
            if time.monotonic() >= end:
                print(json.dumps({"watch_timeout": True, "job": result}, ensure_ascii=False))
                return 2
            time.sleep(min(5, max(0, end - time.monotonic())))
    else:
        payload = json.loads(args.request.read_text(encoding="utf-8-sig"))
        if not isinstance(payload, dict) or not str(payload.get("prompt") or "").strip():
            parser.error("Request must be an object with a nonempty prompt")
        # Inspect the API before sending a mutation; never retry POST automatically.
        schema = request(base, "/openapi.json")
        if "post" not in schema.get("paths", {}).get("/api/generate", {}):
            parser.error("This runtime does not advertise POST /api/generate")
        receipt = {"state": "submission_pending", "base_url": base, "request": payload}
        with args.receipt.open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, ensure_ascii=False, indent=2)
        try:
            result = request(base, "/api/generate", payload)
        except Exception as exc:
            receipt.update(state="submission_unknown", error=str(exc))
            args.receipt.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
            raise RuntimeError("Submission not retried. Check /api/jobs before another attempt; see receipt.") from exc
        receipt.update(state="accepted", job=result)
        args.receipt.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result.get("status") in ("failed", "error", "cancelled") else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, urllib.error.URLError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
