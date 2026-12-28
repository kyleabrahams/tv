import html
import os
import re
from datetime import datetime
import requests

# --- CONFIGURATION ---
DEDUPLICATE_CHANNELS = True  # Set to True to remove duplicate channel names (prioritizing Canada), False to keep all
OMIT_ESPANOL = True          # Set to True to skip channels containing "Español" / "Espanol", False to keep them

GITHUB_M3U_URLS = [
    # Example format:
    "https://raw.githubusercontent.com/BuddyChewChew/plutorefs/heads/main/pluto_us.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/pluto/refs/heads/main/pluto_ca.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/plutorefs/heads/main/pluto_gb.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/fast-channels/refs/heads/main/lg/lg-channels.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/fast-channels/refs/heads/main/roku/roku.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/xumo-playlist-generator/refs/heads/main/playlists/xumo_playlist.m3u",
    # "https://raw.githubusercontent.com/BuddyChewChew/buddylive-combined/refs/heads/main/combined_playlist.m3u",
    # "https://raw.githubusercontent.com/BuddyChewChew/My-Streams/refs/heads/main/TheTVApp.m3u8",
    # "https://raw.githubusercontent.com/BuddyChewChew/My-Streams/refs/heads/main/tv.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/plex_ca.m3u",
    # "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/plex_au.m3u",
    # "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/plex_us.m3u",
    # "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/plex_gb.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/plutotv_ca.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/plutotv_gb.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/plutotv_us.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/samsungtvplus_ca.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/samsungtvplus_gb.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/samsungtvplus_us.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/refs/heads/main/playlists/tubi_all.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/RakutenTV/refs/heads/main/playlist.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/tcl-playlist-generator/refs/heads/main/tcl.m3u8",
    "https://raw.githubusercontent.com/BuddyChewChew/airy-playlist-generator/main/airy_channels.m3u"
]

OUTPUT_FILE = "/Volumes/Kyle4tb1223/Documents/Github/tv/list/buddychewchew_Fast.m3u"
M3U_HEADER = '#EXTM3U url-tvg="https://raw.githubusercontent.com/kyleabrahams/tv/main/scripts/www/epg.xml.gz"'


def get_playlist_name(url):
    """Derives the playlist name from the URL filename (and repo name if generic)."""
    filename = url.rstrip("/").split("/")[-1]
    name = os.path.splitext(filename)[0]
    if name.lower() in ("playlist", "combined_playlist"):
        parts = url.split("/")
        if len(parts) >= 5:
            return parts[4]
    return name


def clean_and_tag_extinf(extinf_line, playlist_name):
    """Unescapes HTML entities, cleans messy sports UTC timestamps, removes stray commas, and appends a short tag."""
    if not extinf_line:
        return "", "", ""

    extinf_line = html.unescape(extinf_line)

    # Split on the comma after the last quoted attribute
    match = re.match(r'^(#EXTINF:[^"\s]*(?:\s+[a-zA-Z0-9_-]+="[^"]*"\s*,?)*)\s*,(.*)$', extinf_line)
    if match:
        meta = match.group(1)
        raw_name = match.group(2)
    elif "," in extinf_line:
        meta, raw_name = extinf_line.rsplit(",", 1)
    else:
        return "", "", extinf_line

    # Clean stray commas between quoted attribute values
    meta = re.sub(r'"\s*,\s*', '" ', meta).strip()

    # Strip duplicate UTC timestamps like " - 6/6/26 - 1:40:00 AM UTC" or " - 6/6/26, 1:40:00 AM UTC"
    utc_pattern = r'\s*-\s*\d{1,2}/\d{1,2}/\d{2,4}[,\s-]+\d{1,2}:\d{2}:\d{2}\s*[AP]M\s*UTC'
    meta = re.sub(utc_pattern, '', meta)
    clean_name = re.sub(utc_pattern, '', raw_name).strip()

    # Custom abbreviations and single-word shortening
    custom_tags = {
        "samsungtvplus": "samsung.",
        "samsung_tv_plus": "samsung.",
        "plutotv": "pluto.",
        "rakutentv": "rakuten.",
        "pluto": "pluto.",
        "plex": "plex.",
        "roku": "roku.",
        "tubi": "tubi.",
        "xumo": "xumo.",
        "airy": "airy.",
        "tcl": "tcl.",
        "lg": "lg.",

    }

    short_tag = ""
    if playlist_name:
        base_name = re.split(r'[_\-\s]+', playlist_name.strip())[0].lower()
        short_tag = custom_tags.get(playlist_name.strip().lower()) or custom_tags.get(base_name) or base_name

    tagged_name = f"{clean_name} {short_tag}" if short_tag else clean_name
    return clean_name, tagged_name, f"{meta},{tagged_name}"


def is_espanol_channel(base_name, extinf_line):
    """Checks if 'español' or 'espanol' appears in the channel name or #EXTINF metadata."""
    text = f"{base_name} {extinf_line}".lower()
    return "español" in text or "espanol" in text


def get_region_priority(playlist_name, extinf_line):
    """
    Returns a priority score (lower = higher priority).
    Canada = 1, US = 2, UK/GB = 3, AU = 4, Other = 5.
    """
    pl = playlist_name.lower()
    ext = extinf_line.lower()

    if pl.endswith("_ca") or "canada" in pl or 'group-title="canada"' in ext:
        return 1
    if pl.endswith("_us") or pl in ("roku", "xumo_playlist", "tcl", "airy_channels", "thetvapp"):
        return 2
    if pl.endswith("_gb") or pl == "rakutentv":
        return 3
    if pl.endswith("_au"):
        return 4
    return 5


def normalize_channel_key(base_name):
    """Normalizes channel names so minor punctuation/spacing differences still match as duplicates."""
    name = re.sub(r"\s*\((canada|ca|us|usa|uk|gb|au)\)\s*$", "", base_name, flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def fetch_and_merge_m3u(urls, output_path):
    if not os.path.exists("/Volumes/Kyle4tb1223"):
        print("Error: External drive '/Volumes/Kyle4tb1223' is not mounted.")
        return

    if not urls:
        print("No URLs provided in GITHUB_M3U_URLS.")
        return

    seen_stream_urls = set()
    channels = []
    headers = {"User-Agent": "Mozilla/5.0"}

    for url in urls:
        playlist_name = get_playlist_name(url)
        print(f"Fetching [{playlist_name}]: {url}")
        try:
            response = requests.get(url, headers=headers, timeout=15)
            response.raise_for_status()
            lines = response.text.splitlines()

            current_extinf = None
            extra_tags = []

            for line in lines:
                line = line.strip()
                if not line or line.startswith("#EXTM3U"):
                    continue

                if line.startswith("#EXTINF"):
                    current_extinf = line
                    extra_tags = []
                elif line.startswith("#EXTVLCOPT") or line.startswith("#KODIPROP"):
                    extra_tags.append(line)
                elif line.startswith("#"):
                    continue
                else:
                    stream_url = line
                    if stream_url not in seen_stream_urls:
                        seen_stream_urls.add(stream_url)
                        base_name, tagged_name, updated_extinf = clean_and_tag_extinf(current_extinf, playlist_name)

                        if OMIT_ESPANOL and is_espanol_channel(base_name, updated_extinf):
                            current_extinf = None
                            extra_tags = []
                            continue

                        channels.append({
                            "base_name": base_name,
                            "name": tagged_name,
                            "extinf": updated_extinf,
                            "tags": list(extra_tags),
                            "url": stream_url,
                            "priority": get_region_priority(playlist_name, updated_extinf),
                        })

                    current_extinf = None
                    extra_tags = []

        except requests.RequestException as e:
            print(f"Error fetching {url}: {e}")

    # Optional deduplication prioritizing Canadian sources
    if DEDUPLICATE_CHANNELS:
        best_by_channel = {}
        for ch in channels:
            key = normalize_channel_key(ch["base_name"]) or ch["url"]
            if key not in best_by_channel or ch["priority"] < best_by_channel[key]["priority"]:
                best_by_channel[key] = ch
        channels = list(best_by_channel.values())

    # Sort channels A-Z by output channel name (case-insensitive)
    channels.sort(key=lambda ch: ch["name"].lower())

    # Stamp the first channel (both display name after comma and tvg-name if present)
    if channels and channels[0]["extinf"]:
        stamp = datetime.now().strftime("%I:%M %p %b %d").lstrip("0").replace(" 0", " ")
        ext = f"{channels[0]['extinf']} ({stamp})"
        if 'tvg-name="' in ext:
            ext = re.sub(r'tvg-name="([^"]*)"', rf'tvg-name="\1 ({stamp})"', ext)
        channels[0]["extinf"] = ext

    merged_entries = [M3U_HEADER]
    for ch in channels:
        if ch["extinf"]:
            merged_entries.append(ch["extinf"])
        merged_entries.extend(ch["tags"])
        merged_entries.append(ch["url"])

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(merged_entries) + "\n")

    mode_label = "deduplicated (Canada prioritized)" if DEDUPLICATE_CHANNELS else "all unique URL"
    print(f"\nDone! Saved {len(channels)} {mode_label} streams to '{output_path}'.")


if __name__ == "__main__":
    fetch_and_merge_m3u(GITHUB_M3U_URLS, OUTPUT_FILE)
