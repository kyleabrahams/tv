#!/usr/bin/env python3
import re
import time
import base64
from curl_cffi import requests
from flask import Flask, redirect, abort

app = Flask(__name__)

# Map channel slugs to the exact webpage URL containing the embedded player
CHANNELS = {
    "itv1": "https://wideiptv.top",
}

HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://wideiptv.top/",
}

# In-memory cache: { slug: (fresh_m3u8_url, expiry_timestamp) }
TOKEN_CACHE = {}

def extract_expiry(m3u8_url):
    """Decodes the Base64 token payload to read its exact Unix expiration timestamp."""
    try:
        token = m3u8_url.split("token=")[1].split(".")[0]
        # Pad Base64 string if needed
        token += "=" * ((4 - len(token) % 4) % 4)
        decoded = base64.b64decode(token).decode("utf-8")
        # Format: CHANNEL|no_check_ip|1797898069
        return int(decoded.split("|")[-1])
    except Exception:
        return int(time.time()) + 60  # Default 60s cache if parsing fails

from curl_cffi import requests

def fetch_fresh_url(page_url):
    """Fetches the embed page over HTTP/1.1 with a Chrome TLS fingerprint."""
    resp = requests.get(
        page_url,
        headers=HEADERS,
        impersonate="chrome120",
        http_version="v1",
        timeout=12
    )
    resp.raise_for_status()

    # 1. Check if the .m3u8 URL is directly in the page source
    cleaned = resp.text.replace("\\/", "/")
    match = re.search(r'(https?://[^\s"\'<>\\]+?\.m3u8\?token=[^\s"\'<>\\]+)', cleaned)
    if match:
        return match.group(1)

    # 2. Otherwise follow the player iframe src
    iframe_match = re.search(r'<iframe[^>]+src=["\'](https?://[^"\']+)["\']', resp.text, re.IGNORECASE)
    if iframe_match:
        iframe_url = iframe_match.group(1)
        iframe_resp = requests.get(
            iframe_url,
            headers={**HEADERS, "Referer": page_url},
            impersonate="chrome120",
            http_version="v1",
            timeout=12
        )
        iframe_cleaned = iframe_resp.text.replace("\\/", "/")
        m3u8_match = re.search(r'(https?://[^\s"\'<>\\]+?\.m3u8\?token=[^\s"\'<>\\]+)', iframe_cleaned)
        if m3u8_match:
            return m3u8_match.group(1)

    return None

@app.route("/play/<slug>")
def play_channel(slug):
    page_url = CHANNELS.get(slug.lower())
    if not page_url:
        abort(404, description="Channel not configured")

    now = time.time()
    cached_url, expiry = TOKEN_CACHE.get(slug, (None, 0))

    if cached_url and now < (expiry - 30):
        return redirect(cached_url, code=302)

    try:
        fresh_url = fetch_fresh_url(page_url)
    except Exception as e:
        app.logger.error(f"Error fetching {slug}: {e}")
        abort(502, description=f"Upstream connection error: {e}")

    if not fresh_url:
        abort(502, description="Failed to extract fresh stream token")

    TOKEN_CACHE[slug] = (fresh_url, extract_expiry(fresh_url))
    return redirect(fresh_url, code=302)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8888)
