import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

# ==========================================
# LOCAL FILE & REMOTE EPG CONFIGURATION
# ==========================================
INPUT_SOURCE = Path("/Volumes/Kyle4tb1223/Documents/Github/tv/list/no_header.m3u")
OUTPUT_FILE = Path("/Volumes/Kyle4tb1223/Documents/Github/tv/list/with_header.m3u")
EPG_URL = "https://raw.githubusercontent.com/kyleabrahams/tv/main/scripts/www/epg.xml"

DEFAULT_GROUP = ""          # Blank group-title by default
SUPPORTED_EXTS = {".txt", ".m3u", ".m3u8"}

# Metadata toggles
POPULATE_TVG_ID = False     # False = always leave tvg-id="" blank
INCLUDE_TVG_NAME = False    # False = omit tvg-name="..." from #EXTINF lines

# Clean display name formatting for known slugs
DISPLAY_OVERRIDES = {
    "bbcnews": "BBC News",
    "bbc4": "BBC Four",
    "bbc2": "BBC Two",
    "bbc1": "BBC One",
    "cnbc": "CNBC",
    "cnn": "CNN",
    "itv2": "ITV 2",
    "pbs": "PBS",
    "nrk1": "NRK 1",
    "mtv3": "MTV 3",
    "euronews": "Euronews",
    "keshet_12": "Keshet 12",
    "kan11_subs": "Kan 11",
}


def format_channel_name(slug: str) -> str:
    """Turns a raw URL slug like 'keshet_12' or 'NRK1' into a clean channel name."""
    key = slug.lower().strip()
    if key in DISPLAY_OVERRIDES:
        return DISPLAY_OVERRIDES[key]

    # Strip trailing stream suffixes like _subs or _hd
    cleaned = re.sub(r"_(subs|sub|hd|fhd|uhd|4k)$", "", slug, flags=re.IGNORECASE)
    # Replace underscores and hyphens with spaces
    cleaned = cleaned.replace("_", " ").replace("-", " ")
    # Split CamelCase (e.g., 'EuroNews' -> 'Euro News')
    cleaned = re.sub(r"([a-z])([A-Z])", r"\1 \2", cleaned)
    # Split letters from trailing numbers (e.g., 'NRK1' -> 'NRK 1', 'kan11' -> 'kan 11')
    cleaned = re.sub(r"([A-Za-z])(\d+)", r"\1 \2", cleaned)
    # Collapse multiple spaces and Title-Case lowercase words while keeping ALL-CAPS acronyms (BBC, CNN, NRK)
    words = [w if w.isupper() else w.capitalize() for w in cleaned.split()]
    return " ".join(words).strip()


def normalize_strict(text: str) -> str:
    """Strict normalization that keeps numbers and words intact so MTV != MTV3 and NRK1 != RIK1."""
    text = text.lower()
    text = re.sub(r"\b(hd|fhd|uhd|4k|sd)\b", "", text)
    text = re.sub(r"[^a-z0-9]", "", text)
    return text


def extract_slug_from_url(url: str) -> str:
    """Walks backward through URL path segments to skip generic stream containers like live.livx."""
    parsed = urllib.parse.urlparse(url.strip())
    parts = [urllib.parse.unquote(p) for p in parsed.path.split("/") if p]
    if not parts:
        return "Unknown"

    generic_tokens = {
        "index.m3u8", "playlist.m3u8", "mono.m3u8", "chunklist.m3u8", "master.m3u8",
        "live", "hls", "stream", "streams", "iptv", "tv", "channel", "channels", "oil", "freetv", "livehls"
    }

    for segment in reversed(parts):
        clean_seg = re.sub(r"\.(m3u8|ts|mp4)$", "", segment, flags=re.IGNORECASE)
        low_seg = clean_seg.lower()

        if (
            segment.lower() in generic_tokens
            or low_seg in generic_tokens
            or low_seg.endswith(".livx")
            or low_seg.startswith("tracks-")
            or low_seg.isdigit()
        ):
            continue

        return clean_seg

    return parts[-1]


def collect_input_files(source: Path) -> list[Path]:
    """Returns a list of .txt/.m3u/.m3u8 files whether source is a file or a directory."""
    if not source.exists():
        raise FileNotFoundError(f"Input path does not exist: {source}")

    if source.is_file():
        return [source]

    return sorted(
        f for f in source.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTS and not f.name.startswith(".")
    )


def load_epg_exact_map(epg_url: str) -> dict[str, dict]:
    """Builds a strict exact-match dictionary from your GitHub epg.xml."""
    print(f"Downloading EPG from:\n  {epg_url}")
    req = urllib.request.Request(epg_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        xml_data = resp.read()

    root = ET.fromstring(xml_data)
    exact_map = {}

    for ch in root.findall("channel"):
        ch_id = ch.get("id", "").strip()
        if not ch_id:
            continue

        names = [dn.text.strip() for dn in ch.findall("display-name") if dn.text]
        icon_el = ch.find("icon")
        logo = icon_el.get("src", "").strip() if icon_el is not None else ""

        entry = {"id": ch_id, "logo": logo}
        for n in names:
            key = normalize_strict(n)
            if key and key not in exact_map:
                exact_map[key] = entry

    print(f"Loaded {len(exact_map)} exact EPG keys.\n")
    return exact_map


def main():
    try:
        input_files = collect_input_files(INPUT_SOURCE)
    except FileNotFoundError as e:
        print(f"Error: {e}")
        return

    if not input_files:
        print(f"No .txt, .m3u, or .m3u8 files found in: {INPUT_SOURCE}")
        return

    epg_map = {}
    if POPULATE_TVG_ID:
        try:
            epg_map = load_epg_exact_map(EPG_URL)
        except Exception as e:
            print(f"Warning: Could not load EPG ({e}). Leaving tvg-id blank.")

    m3u_lines = [f'#EXTM3U url-tvg="{EPG_URL}"']
    seen_urls = set()
    count = 0

    for file_path in input_files:
        print(f"Processing: {file_path.name}")
        lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        pending_title = ""
        pending_group = DEFAULT_GROUP
        pending_logo = ""

        for raw_line in lines:
            line = raw_line.strip()
            if not line:
                continue

            if line.startswith("#EXTINF:"):
                title_match = re.search(r",(.*)$", line)
                pending_title = title_match.group(1).strip() if title_match else ""

                group_match = re.search(r'group-title="([^"]*)"', line)
                if group_match and group_match.group(1).strip():
                    pending_group = group_match.group(1).strip()

                logo_match = re.search(r'tvg-logo="([^"]*)"', line)
                if logo_match and logo_match.group(1).strip():
                    pending_logo = logo_match.group(1).strip()
                continue

            if line.startswith("#"):
                continue

            if line in seen_urls:
                pending_title = ""
                pending_group = DEFAULT_GROUP
                pending_logo = ""
                continue

            seen_urls.add(line)
            slug = extract_slug_from_url(line)
            display_name = pending_title if pending_title else format_channel_name(slug)

            tvg_id = ""
            epg_logo = ""
            if POPULATE_TVG_ID and epg_map:
                match = epg_map.get(normalize_strict(display_name))
                if match:
                    tvg_id = match["id"]
                    epg_logo = match["logo"]

            final_logo = pending_logo or epg_logo

            attrs = [f'tvg-id="{tvg_id}"']
            if INCLUDE_TVG_NAME:
                attrs.append(f'tvg-name="{display_name}"')
            attrs.append(f'tvg-logo="{final_logo}"')
            attrs.append(f'group-title="{pending_group}"')

            extinf = f'#EXTINF:-1 {" ".join(attrs)},{display_name}'
            m3u_lines.append(extinf)
            m3u_lines.append(line)
            count += 1

            print(f"  [{count}] {slug} -> {display_name}")

            pending_title = ""
            pending_group = DEFAULT_GROUP
            pending_logo = ""

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text("\n".join(m3u_lines) + "\n", encoding="utf-8")
    print(f"\nDone! Wrote {count} unique channels to:\n  {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
