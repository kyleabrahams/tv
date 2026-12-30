import html
import os
import re
from datetime import datetime
import requests


# --- CONFIGURATION ---
DEDUPLICATE_CHANNELS = True  # Set to True to remove duplicate channel names (prioritizing Canada), False to keep all
ONLY_ENGLISH = True          # Set to True to keep only English countries & English-language channels

# --- OUTPUT & CHANGE DETECTION CONFIG ---
ENABLE_URL_UPDATER = True
ONLY_PUSH_IF_CHANGED = True  # True = only update list.m3u when BuddyChewChew's URL actually changes

IS_GITHUB_ACTIONS = os.getenv("GITHUB_ACTIONS") == "true"

if IS_GITHUB_ACTIONS:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    OUTPUT_FILE = os.path.join(BASE_DIR, "list", "buddychewchew_Fast.m3u")
    TARGET_M3U_TO_UPDATE = os.path.join(BASE_DIR, "list", "list.m3u")
    TARGET_M3U_OUTPUT = None  # Overwrites list.m3u directly on GitHub Actions
else:
    OUTPUT_FILE = "/Volumes/Kyle4tb1223/Documents/Github/tv/list/buddychewchew_Fast.m3u"
    TARGET_M3U_TO_UPDATE = "/Volumes/Kyle4tb1223/Documents/Github/tv/list/list.m3u"
    TARGET_M3U_OUTPUT = "/Volumes/Kyle4tb1223/Documents/Github/tv/list/list_TEST.m3u"  # Set to None when ready to overwrite list.m3u locally

M3U_HEADER = '#EXTM3U url-tvg="https://raw.githubusercontent.com/kyleabrahams/tv/main/scripts/www/epg.xml.gz"'

# Specify exact channel names OR tvg-ids to monitor and update in TARGET_M3U_TO_UPDATE (case-insensitive).
# Leave empty [] to monitor and update ALL matching channels found in the target M3U.
CHANNELS_TO_UPDATE = []  # Empty [] = automatically check and update ALL matching channels in list.m3u

GITHUB_M3U_URLS = [
    # Example format:
    # "https://raw.githubusercontent.com/BuddyChewChew/pluto/refs/heads/main/pluto_us.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/pluto/refs/heads/main/pluto_ca.m3u",
    # "https://raw.githubusercontent.com/BuddyChewChew/pluto/refs/heads/main/pluto_gb.m3u",
    "https://raw.githubusercontent.com/BuddyChewChew/pluto/refs/heads/main/pluto_all.m3u",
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
    "https://raw.githubusercontent.com/BuddyChewChew/airy-playlist-generator/main/airy_channels.m3u",
    "https://raw.githubusercontent.com/amazeyourself/m3u/refs/heads/main/yupptvfast.m3u"
]



def get_playlist_name(url):
    """Derives the playlist name from the URL filename (and repo name if generic)."""
    filename = url.rstrip("/").split("/")[-1]
    name = os.path.splitext(filename)[0]
    if name.lower() in ("playlist", "combined_playlist"):
        parts = url.split("/")
        if len(parts) >= 5:
            return parts[4]
    return name


def extract_tvg_id(extinf_line):
    """Extracts tvg-id attribute value from an #EXTINF line."""
    if not extinf_line:
        return ""
    match = re.search(r'tvg-id="([^"]*)"', extinf_line, re.IGNORECASE)
    return match.group(1).strip() if match else ""


def extract_display_name(extinf_line):
    """Extracts the channel display name after the last comma in an #EXTINF line."""
    if not extinf_line:
        return ""
    match = re.match(r'^(#EXTINF:[^"\s]*(?:\s+[a-zA-Z0-9_-]+="[^"]*"\s*,?)*)\s*,(.*)$', extinf_line)
    if match:
        return match.group(2).strip()
    if "," in extinf_line:
        return extinf_line.rsplit(",", 1)[1].strip()
    return ""


def clean_and_tag_extinf(extinf_line, playlist_name):
    """Unescapes HTML entities, cleans messy sports UTC timestamps, removes leading YuppTV numbers and stray commas, and appends a short tag."""
    if not extinf_line:
        return "", "", ""

    extinf_line = html.unescape(extinf_line)

    match = re.match(r'^(#EXTINF:[^"\s]*(?:\s+[a-zA-Z0-9_-]+="[^"]*"\s*,?)*)\s*,(.*)$', extinf_line)
    if match:
        meta = match.group(1)
        raw_name = match.group(2)
    elif "," in extinf_line:
        meta, raw_name = extinf_line.rsplit(",", 1)
    else:
        return "", "", extinf_line

    meta = re.sub(r'"\s*,\s*', '" ', meta).strip()

    utc_pattern = r'\s*-\s*\d{1,2}/\d{1,2}/\d{2,4}[,\s-]+\d{1,2}:\d{2}:\d{2}\s*[AP]M\s*UTC'
    meta = re.sub(utc_pattern, '', meta)
    clean_name = re.sub(utc_pattern, '', raw_name).strip()

    if playlist_name and "yupptv" in playlist_name.lower():
        clean_name = re.sub(r'^\d+\s+', '', clean_name).strip()

    custom_tags = {
        "samsungtvplus": "samsung.",
        "samsung_tv_plus": "samsung.",
        "plutotv": "pluto.",
        "rakutentv": "rakuten.",
        "pluto": "pluto.",
        "yupptvfast": "yupptv.",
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



ENGLISH_COUNTRIES = {
    "ca", "canada", "us", "usa", "united states",
    "uk", "gb", "united kingdom", "au", "australia",
    "nz", "new zealand", "ie", "ireland"
}

NON_ENGLISH_KEYWORDS = {
    "español", "espanol", "spanish", "french", "français", "francais",
    "german", "deutsch", "italian", "italiano", "portuguese", "português",
    "hindi", "telugu", "tamil", "punjabi", "arabic", "korean", "japanese",
    "chinese", "mandarin", "cantonese", "russian", "turkish", "tagalog"
}

NON_ENGLISH_GROUPS = {
    "france", "germany", "spain", "italy", "brazil", "mexico",
    "latin america", "latino", "india", "japan", "korea", "china"
}


def get_region_priority(playlist_name, extinf_line):
    """Returns a priority score (lower = higher priority). Canada = 1, US = 2, UK/GB = 3, AU = 4, Other = 5."""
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


def is_english_channel(playlist_name, base_name, extinf_line):
    """Returns True only if the channel belongs to an English-speaking region and uses English text."""
    pl = playlist_name.lower()
    ext = extinf_line.lower()
    combined_text = f"{base_name} {ext}".lower()

    if re.search(r'[^\x00-\x7F\u00C0-\u024F]', base_name):
        return False

    if any(lang in combined_text for lang in NON_ENGLISH_KEYWORDS):
        return False

    english_sources = ("roku", "xumo_playlist", "tcl", "airy_channels", "thetvapp", "tubi_all", "rakutentv")
    if get_region_priority(playlist_name, extinf_line) in (1, 2, 3, 4) or pl in english_sources:
        group_match = re.search(r'group-title="([^"]*)"', ext)
        if group_match:
            group_val = group_match.group(1).strip().lower()
            if any(bad in group_val for bad in NON_ENGLISH_GROUPS):
                return False
        return True

    return False



def normalize_channel_key(base_name):
    """Normalizes channel names so minor punctuation/spacing differences still match as duplicates."""
    name = re.sub(r"\s*\(\d{1,2}:\d{2}\s*[AP]M\s+[A-Za-z]+\s+\d{1,2}\)\s*$", "", base_name, flags=re.IGNORECASE)
    name = re.sub(r"\s+(samsung|pluto|rakuten|plex|roku|tubi|xumo|airy|tcl|lg)\.\s*$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\s*\((canada|ca|us|usa|uk|gb|au)\)\s*$", "", name, flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def load_existing_m3u_index(file_path):
    """Reads an existing M3U file and indexes its current URLs by tvg-id and normalized channel name."""
    by_id = {}
    by_name = {}
    if not os.path.isfile(file_path):
        return by_id, by_name

    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.read().splitlines()

    current_extinf = None
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#EXTINF"):
            current_extinf = stripped
        elif stripped.startswith("#") or not stripped:
            continue
        else:
            if current_extinf:
                tid = extract_tvg_id(current_extinf).lower()
                tname = normalize_channel_key(extract_display_name(current_extinf))
                if tid:
                    by_id[tid] = stripped
                if tname:
                    by_name[tname] = stripped
            current_extinf = None

    return by_id, by_name



def format_compact_stamp():
    """Formats current time as 'Dec 29 1050 a' (Month Day HHMM a/p)."""
    now = datetime.now()
    month = now.strftime("%b")
    day = str(now.day)
    hour = now.strftime("%I").lstrip("0") or "12"
    minute = now.strftime("%M")
    ampm = "a" if now.hour < 12 else "p"
    return f"{month} {day} {hour}{minute} {ampm}"


def update_target_timestamp(extinf_line, stamp):
    """
    Replaces an existing timestamp like 'Dec 29 1050 a' in an #EXTINF line
    with the current `stamp` (e.g. 'Dec 29 1122 a').
    """
    stamp_pattern = r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}\s+\d{3,4}\s+[ap]\b'
    updated_line, count = re.subn(stamp_pattern, stamp, extinf_line)
    return updated_line, count > 0



def detect_and_push_changes(target_path, fresh_channels, prev_buddy_path, allowlist, only_if_changed=True, output_target_path=None):
    """
    Compares BuddyChewChew URLs against `target_path`, updates matching stream URLs,
    refreshes any 'Dec 29 1050 a' style timestamp in #EXTINF lines, and writes to `output_target_path`
    (or overwrites `target_path` if `output_target_path` is None).
    """
    dest_path = output_target_path if output_target_path else target_path
    read_path = dest_path if (output_target_path and os.path.isfile(output_target_path)) else target_path

    if not os.path.isfile(read_path):
        print(f"⚠️ Target M3U not found: {read_path}")
        return

    prev_by_id, prev_by_name = load_existing_m3u_index(prev_buddy_path)

    fresh_by_id = {}
    fresh_by_name = {}

    for ch in fresh_channels:
        tvg_id = ch.get("tvg_id", "").lower()
        name_key = normalize_channel_key(ch["base_name"])

        if tvg_id:
            if tvg_id not in fresh_by_id or ch["priority"] < fresh_by_id[tvg_id]["priority"]:
                fresh_by_id[tvg_id] = ch

        if name_key:
            if name_key not in fresh_by_name or ch["priority"] < fresh_by_name[name_key]["priority"]:
                fresh_by_name[name_key] = ch

    allowed_raw = {item.strip().lower() for item in allowlist if item.strip()}
    allowed_norm = {normalize_channel_key(item) for item in allowlist if item.strip()}

    with open(read_path, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.read().splitlines()

    current_stamp = format_compact_stamp()
    updated_lines = []
    current_extinf = None
    pushed_changes = []
    matched_but_same = 0
    timestamp_updated = False

    for line in lines:
        stripped = line.strip()

        if stripped.startswith("#EXTINF"):
            new_extinf, did_stamp = update_target_timestamp(stripped, current_stamp)
            if did_stamp:
                timestamp_updated = True
            current_extinf = new_extinf
            updated_lines.append(new_extinf)
        elif stripped.startswith("#") or not stripped:
            updated_lines.append(line)
        else:
            new_url = stripped
            if current_extinf:
                target_id = extract_tvg_id(current_extinf).lower()
                target_name = extract_display_name(current_extinf)
                target_name_norm = normalize_channel_key(target_name)

                is_allowed = (
                    not allowed_raw
                    or (target_id and target_id in allowed_raw)
                    or (target_name.lower() in allowed_raw)
                    or (target_name_norm and target_name_norm in allowed_norm)
                )

                if is_allowed:
                    matched_ch = None
                    if target_id and target_id in fresh_by_id:
                        matched_ch = fresh_by_id[target_id]
                    elif target_name_norm and target_name_norm in fresh_by_name:
                        matched_ch = fresh_by_name[target_name_norm]

                    if matched_ch:
                        prev_buddy_url = prev_by_id.get(target_id) or prev_by_name.get(target_name_norm)
                        buddy_changed = (prev_buddy_url is not None and prev_buddy_url != matched_ch["url"])
                        target_differs = (stripped != matched_ch["url"])

                        if target_differs and (not only_if_changed or buddy_changed):
                            new_url = matched_ch["url"]
                            pushed_changes.append(f"{target_name} (id: {target_id or 'none'})")
                        elif not target_differs:
                            matched_but_same += 1

            updated_lines.append(new_url)
            current_extinf = None

    if pushed_changes or timestamp_updated or not os.path.isfile(dest_path):
        os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
        with open(dest_path, "w", encoding="utf-8") as f:
            f.write("\n".join(updated_lines) + "\n")

    if not pushed_changes:
        print(f"No URL updates in {os.path.basename(dest_path)} (0 changes).")
        return

    print(f"Updated {len(pushed_changes)} URL(s) in {os.path.basename(dest_path)}:")
    for item in pushed_changes:
        print(f"  - {item}")




def fetch_and_merge_m3u(urls, output_path):
    if not IS_GITHUB_ACTIONS and not os.path.exists("/Volumes/Kyle4tb1223"):
        print("Error: External drive '/Volumes/Kyle4tb1223' is not mounted.")
        return

    if not urls:
        print("No URLs provided in GITHUB_M3U_URLS.")
        return

    seen_stream_urls = set()
    all_fetched_channels = []
    headers = {"User-Agent": "Mozilla/5.0"}

    for url in urls:
        playlist_name = get_playlist_name(url)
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
                        tvg_id = extract_tvg_id(current_extinf)
                        base_name, tagged_name, updated_extinf = clean_and_tag_extinf(current_extinf, playlist_name)

                        if ONLY_ENGLISH and not is_english_channel(playlist_name, base_name, updated_extinf):
                            current_extinf = None
                            extra_tags = []
                            continue


                        all_fetched_channels.append({
                            "tvg_id": tvg_id,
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
            print(f"Fetch error [{playlist_name}]: {e}")

    # Detect changes & push to target M3U before overwriting buddychewchew_Fast.m3u
    if ENABLE_URL_UPDATER and TARGET_M3U_TO_UPDATE:
        detect_and_push_changes(
            target_path=TARGET_M3U_TO_UPDATE,
            fresh_channels=all_fetched_channels,
            prev_buddy_path=output_path,
            allowlist=CHANNELS_TO_UPDATE,
            only_if_changed=ONLY_PUSH_IF_CHANGED,
            output_target_path=TARGET_M3U_OUTPUT,
        )

    # Save updated buddychewchew_Fast.m3u silently
    channels = list(all_fetched_channels)
    if DEDUPLICATE_CHANNELS:
        best_by_channel = {}
        for ch in channels:
            key = normalize_channel_key(ch["base_name"]) or ch["url"]
            if key not in best_by_channel or ch["priority"] < best_by_channel[key]["priority"]:
                best_by_channel[key] = ch
        channels = list(best_by_channel.values())

    channels.sort(key=lambda ch: ch["name"].lower())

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




if __name__ == "__main__":
    fetch_and_merge_m3u(GITHUB_M3U_URLS, OUTPUT_FILE)
