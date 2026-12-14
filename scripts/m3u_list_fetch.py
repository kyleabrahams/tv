# m3u_list_fetch.py
# python3 m3u_list_fetch.py

import os
import requests
import random
import re
import subprocess
import time
import tempfile
import urllib3
import sys
from datetime import datetime
from urllib.parse import urlparse, parse_qs

# Disable insecure request warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ---------- CONFIGURATION ----------
INPUT_FILE = "m3u_list.txt"
BASE_OUTPUT_DIR = "/Volumes/Kyle4tb1223/_Android/_M3U/____Fetched"
CHANNELS_TO_CHECK = 3 
SAVE_INACTIVE = False 
M3U_DATA_TAG = "[M3U-DATA]-"  # Prefix for server-grouped raw M3U files

VPN_CONFIG = os.path.join("VPN", "ca.protonvpn.udp.ovpn")
CRED_FILE = "/Volumes/Kyle4tb1223/Documents/_VPN/proton_credentials.txt"
VPN_WAIT = 15

HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/110.0.0.0 safari/537.36'}

# ---------- UTILS ----------
def load_vpn_credentials(local_file_path):
    user, pw = None, None
    if os.path.isfile(local_file_path):
        with open(local_file_path, "r") as f:
            for line in f:
                if "=" in line:
                    key, value = line.strip().split("=", 1)
                    if key.strip().lower() == "username": user = value.strip()
                    if key.strip().lower() == "password": pw = value.strip()
    return user, pw

def connect_vpn(config_path, user, pw):
    with tempfile.NamedTemporaryFile(mode="w", delete=False) as tmp:
        tmp.write(f"{user}\n{pw}\n")
        tmp_path = tmp.name
    print(f"Connecting to VPN...", flush=True)
    subprocess.Popen(["sudo", "openvpn", "--config", config_path, "--auth-user-pass", tmp_path, "--daemon"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(VPN_WAIT)
    os.remove(tmp_path)

def check_channel_live(url):
    try:
        result = subprocess.run(["ffprobe", "-v", "error", "-show_streams", url],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
        return result.returncode == 0
    except:
        return False

def draw_progress_bar(current, total, bar_length=30):
    percent = float(current) / total
    arrow = '█' * int(round(percent * bar_length))
    spaces = '░' * (bar_length - len(arrow))
    sys.stdout.write(f"\rProgress: [{arrow}{spaces}] {int(round(percent * 100))}% ({current}/{total})")
    sys.stdout.flush()

def parse_input_blocks(content):
    """Groups #EXTINF or #EXTVLCOPT lines with their following URL, keeping metadata blocks intact."""
    blocks = []
    current_lines = []
    
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line == "#EXTM3U":
            continue
            
        current_lines.append(line)
        
        if line.startswith(("http://", "https://")):
            blocks.append("\n".join(current_lines))
            current_lines = []
            
    return blocks

def merge_into_server_m3u(filepath, new_entries):
    """
    Reads an existing server .m3u file (if present), updates existing stream URLs
    with any new metadata, appends new stream URLs, and writes the combined playlist.
    """
    existing_entries = {}  # Maps stream_url -> ext_metadata_block

    if os.path.exists(filepath):
        with open(filepath, "r", encoding="utf-8") as f:
            existing_content = f.read()
        for block in parse_input_blocks(existing_content):
            b_lines = block.splitlines()
            b_url = b_lines[-1].strip()
            b_meta = "\n".join(l for l in b_lines[:-1] if l.startswith("#EXT"))
            existing_entries[b_url] = b_meta

    # Update existing entries or add new ones (dict preserves insertion order)
    for url, ext_meta in new_entries:
        existing_entries[url] = ext_meta

    output_lines = ["#EXTM3U"]
    for url, ext_meta in existing_entries.items():
        if ext_meta:
            output_lines.append(ext_meta)
        output_lines.append(url)

    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(output_lines) + "\n")

# ---------- MAIN PROCESS ----------
def run_fetcher():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    input_path = os.path.join(script_dir, INPUT_FILE)
    active_total, inactive_total = 0, 0

    if not os.path.exists(input_path):
        print(f"Error: {INPUT_FILE} not found!")
        return

    session = requests.Session()
    session.headers.update(HEADERS)

    with open(input_path, "r", encoding="utf-8") as file:
        content = file.read()

    blocks = parse_input_blocks(content)
    total_blocks = len(blocks)
    now = datetime.now()

    if total_blocks == 0:
        print("No valid entries found in input file.")
        return

    # Stores grouped direct streams: {(status, server_name): [(url, ext_meta), ...]}
    server_m3u_updates = {}

    print(f"🚀 Starting fetch for {total_blocks} entries...\n")

    for index, block in enumerate(blocks, start=1):
        try:
            lines = block.splitlines()
            url = lines[-1].strip()
            parsed_url = urlparse(url)
            path_parts = [p for p in parsed_url.path.split('/') if p]

            # A. Extract Username (Query param first, fallback to Xtream path /user/pass/id)
            username = parse_qs(parsed_url.query).get('username', [None])[0]
            if not username:
                if len(path_parts) >= 3 and path_parts[-1].split('.')[0].isdigit():
                    username = path_parts[-3]
                else:
                    username = 'unknown'

            # B. Extract Server name from URL host
            netloc_clean = parsed_url.netloc.split(':')[0]
            if netloc_clean and not netloc_clean[0].isdigit():
                domain_parts = netloc_clean.split('.')
                if domain_parts[0].lower() == "server" and len(domain_parts) > 1:
                    server_name = domain_parts[1]
                else:
                    server_name = domain_parts[0]
            else:
                server_name = netloc_clean.replace('.', '-')

            # C. Expiry Check & Format
            exp_match = re.search(r'Expires:\s*(\d{2}/\d{2}/\d{4})', block)
            exp_date_str = "NoExp"
            if exp_match:
                exp_dt = datetime.strptime(exp_match.group(1), "%d/%m/%Y")
                exp_date_str = exp_dt.strftime("%b %d %Y")
                if exp_dt < now:
                    inactive_total += 1
                    draw_progress_bar(index, total_blocks)
                    continue

            # D. Detect if entry is Raw M3U Data (#EXTINF, #EXTVLCOPT, .m3u8/.ts, or /user/pass/id)
            ext_lines = [l for l in lines if l.startswith("#EXT")]
            is_xtream_stream = (len(path_parts) >= 3 and path_parts[-1].split('.')[0].isdigit() and "get.php" not in url.lower())
            is_direct_stream = bool(ext_lines) or url.lower().endswith(('.m3u8', '.ts')) or is_xtream_stream

            if is_direct_stream:
                is_live = check_channel_live(url)
                status = "Active" if is_live else "Inactive"
                
                if is_live:
                    active_total += 1
                else:
                    inactive_total += 1

                if is_live or SAVE_INACTIVE:
                    ext_meta = "\n".join(ext_lines) if ext_lines else f"#EXTINF:-1,{server_name} Stream"
                    server_m3u_updates.setdefault((status, server_name), []).append((url, ext_meta))
            else:
                # Standard full playlist download (e.g., get.php)
                resp = session.get(url, timeout=20, verify=False)
                if resp.status_code != 200:
                    raise Exception()

                channels = re.findall(r'^http.*$', resp.text, re.MULTILINE)
                if not channels:
                    raise Exception()

                sample = random.sample(channels, min(len(channels), CHANNELS_TO_CHECK))
                is_live = any(check_channel_live(ch.strip()) for ch in sample)

                if is_live:
                    active_total += 1
                    status = "Active"
                else:
                    inactive_total += 1
                    status = "Inactive"

                filename = f"{exp_date_str}-{server_name}-{username}.m3u"

                if is_live or SAVE_INACTIVE:
                    final_dir = os.path.join(BASE_OUTPUT_DIR, status)
                    os.makedirs(final_dir, exist_ok=True)
                    with open(os.path.join(final_dir, filename), "w", encoding="utf-8") as f:
                        f.write(resp.text)

        except Exception:
            inactive_total += 1
        
        draw_progress_bar(index, total_blocks)

    # E. Write or merge all grouped raw M3U entries per server
    for (status, server_name), entries in server_m3u_updates.items():
        server_filename = f"{M3U_DATA_TAG}{server_name}.m3u"
        target_path = os.path.join(BASE_OUTPUT_DIR, status, server_filename)
        merge_into_server_m3u(target_path, entries)

    print(f"\n\n{'='*40}\n ✅ Active: {active_total}\n ❌ Inactive: {inactive_total}\n{'='*40}\n")

if __name__ == "__main__":
    u, p = load_vpn_credentials(CRED_FILE)
    connect_vpn(VPN_CONFIG, u, p)
    run_fetcher()
