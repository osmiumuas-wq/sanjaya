"""Owner-run fetch of one Upstox daily cash-equity window into the receipt store."""

import argparse
import re
import ssl
import sys
import time
from datetime import UTC, datetime
from http.client import HTTPException, HTTPSConnection
from pathlib import Path

from pydantic import SecretStr

from sanjaya.core.object_store import ObjectRef, ObjectStore
from sanjaya.core.settings import load_settings
from sanjaya.ingest.exchange import upstox
from sanjaya.ingest.exchange.eod import IST, MAX_PAYLOAD_BYTES, EodQuery
from sanjaya.ingest.exchange.receipts import archive


class FetchError(ValueError):
    """Upstox fetch failed. Messages never include request or response data."""


def fetch_receipt(store: ObjectStore, query: EodQuery, analytics_token: SecretStr) -> ObjectRef:
    token = analytics_token.get_secret_value()
    if re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,8192}", token) is None:
        raise FetchError("Set a valid UPSTOX_ANALYTICS_TOKEN in your local .env")
    if query.end >= datetime.now(IST).date():
        raise FetchError("Choose completed historical dates in the Indian trading timezone")
    request = upstox.plan(query)
    connection: HTTPSConnection | None = None
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_default_certs()
        connection = HTTPSConnection("api.upstox.com", timeout=15, context=context)
        connection.request(
            "GET",
            request.path,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Accept-Encoding": "identity",
            },
        )
        with connection.getresponse() as response:
            if response.status in (401, 403):
                raise FetchError("Upstox denied history access. Check Analytics Token entitlement")
            if response.status == 429:
                raise FetchError("Upstox rate limit reached. Wait before retrying")
            if response.status != 200:
                raise FetchError("Upstox did not return a successful history response")
            raw_ct = response.headers.get_all("Content-Type")
            if isinstance(raw_ct, list) and len(raw_ct) != 1:
                raise FetchError("Upstox returned ambiguous Content-Type headers")
            raw_te = response.headers.get_all("Transfer-Encoding")
            raw_cl = response.headers.get_all("Content-Length")
            te_list = raw_te if isinstance(raw_te, list) else []
            cl_list = raw_cl if isinstance(raw_cl, list) else []
            if len(cl_list) > 1 or (te_list and cl_list):
                raise FetchError("Upstox returned conflicting HTTP framing headers")
            if te_list and (len(te_list) != 1 or te_list[0].strip().lower() != "chunked"):
                raise FetchError("Upstox returned an unsupported Transfer-Encoding")
            if cl_list and response.length is None:
                raise FetchError("Upstox returned an invalid Content-Length header")
            if response.headers.get_content_type() != "application/json" or response.getheader(
                "Content-Encoding"
            ) not in (None, "identity"):
                raise FetchError("Upstox returned an unsupported content type or encoding")
            size = response.length
            if size is not None and not 0 < size <= MAX_PAYLOAD_BYTES:
                raise FetchError("Upstox response exceeds the allowed size or is empty")
            if size is None and not getattr(response, "chunked", False) and (te_list or cl_list):
                raise FetchError("Upstox response lacks valid HTTP framing")
            deadline = time.monotonic() + 15.0
            chunks: list[bytes] = []
            total = 0
            while True:
                if time.monotonic() > deadline:
                    raise FetchError("Upstox history response timed out")
                remaining = MAX_PAYLOAD_BYTES + 1 - total
                chunk = response.read(min(65536, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > MAX_PAYLOAD_BYTES:
                    break
                if size is not None and total >= size:
                    break
            raw = b"".join(chunks)
            if not 0 < len(raw) <= MAX_PAYLOAD_BYTES or (size is not None and len(raw) != size):
                raise FetchError("Upstox response is empty, oversized or incomplete")
            observed_at = datetime.now(UTC)
    except (OSError, HTTPException):
        raise FetchError("Could not retrieve Upstox historical candles") from None
    finally:
        if connection is not None:
            connection.close()
    return archive(
        store,
        raw,
        provider="upstox",
        query=query,
        observed_at=observed_at,
        timestamp_convention="offset",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True, help="explicit private .env file")
    parser.add_argument("--store", type=Path, required=True, help="existing private receipt store")
    parser.add_argument("--exchange", choices=("NSE", "BSE"), required=True)
    parser.add_argument("--isin", required=True)
    parser.add_argument("--symbol", required=True)
    parser.add_argument(
        "--identity-reference", required=True, help="dated security-master reference"
    )
    parser.add_argument("--start", required=True, help="inclusive YYYY-MM-DD")
    parser.add_argument("--end", required=True, help="inclusive YYYY-MM-DD")
    args = parser.parse_args(argv)
    try:
        query = EodQuery.model_validate(
            {
                "exchange": args.exchange,
                "isin": args.isin,
                "symbol": args.symbol,
                "identity_reference": args.identity_reference,
                "start": args.start,
                "end": args.end,
            }
        )
    except ValueError:
        print("Invalid cash-equity identity or date window", file=sys.stderr)
        return 2
    try:
        settings = load_settings(env_file=args.env_file, environ={})
        receipt = fetch_receipt(ObjectStore(args.store), query, settings.upstox_analytics_token)
    except FetchError as error:
        print(error, file=sys.stderr)
        return 2
    except (OSError, ValueError):
        print("Could not validate settings, decode history or write the receipt", file=sys.stderr)
        return 2
    print(receipt.digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
