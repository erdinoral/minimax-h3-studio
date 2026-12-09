"""Local Civitai access key; never returned by the public API."""
import json
import os
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler

STORE = Path(__file__).resolve().parents[1] / "data" / "lora_access.json"


class DownloadRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and urlparse(newurl).hostname != "civitai.com":
            redirected.remove_header("Authorization")
        return redirected


def key():
    if os.environ.get("CIVITAI_API_KEY"):
        return os.environ["CIVITAI_API_KEY"]
    if STORE.is_file():
        return str(json.loads(STORE.read_text(encoding="utf-8")).get("civitai_api_key") or "")
    return ""


def save(value):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STORE.with_suffix(".tmp")
    temporary.write_text(json.dumps({"civitai_api_key":value.strip()}), encoding="utf-8")
    temporary.replace(STORE)


def request_headers(url):
    headers={"User-Agent":"H3-Studio"}
    if urlparse(url).hostname == "civitai.com" and key():
        headers["Authorization"]="Bearer " + key()
    return headers


_REDIRECTS = {301, 302, 303, 307, 308}


async def open_stream(client, url, extra_headers=None):
    """GET a download, following redirects without sending the Civitai key to the CDN.

    Civitai answers 401 immediately when the creator requires a login. Forwarding
    that Authorization header onto the CDN redirect can stall the connection,
    which left Detail Slider and Focus Slider on Downloading.
    """
    extra = {k: v for k, v in (extra_headers or {}).items() if k.lower() != "authorization"}
    current = url
    for _ in range(8):
        request = client.build_request("GET", current, headers={**request_headers(current), **extra})
        response = await client.send(request, stream=True)
        location = response.headers.get("location")
        if response.status_code in _REDIRECTS and location:
            current = urljoin(current, location)
            await response.aclose()
            continue
        return response
    raise ValueError("Too many download redirects")
