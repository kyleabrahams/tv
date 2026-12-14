import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

FFMPEG = "/Users/kyleabrahams/.stacher/ffmpeg"
DEFAULT_OUT_DIR = Path("/Volumes/Kyle4tb1223/_X/_June")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def get_clipboard_text() -> str:
    try:
        res = subprocess.run(["pbpaste"], capture_output=True, text=True, check=False)
        return res.stdout if res.returncode == 0 else ""
    except OSError:
        return ""


def extract_resolution(url: str) -> str:
    path = urlparse(url).path
    last_segment = path.rsplit("/", 1)[-1]

    match = re.match(r"^(\d{3,4}p)(?:[._-]|$)", last_segment, flags=re.IGNORECASE)
    if match:
        return match.group(1).lower()

    multi_matches = re.findall(r":(\d{3,4}p):", path, flags=re.IGNORECASE)
    if multi_matches:
        return multi_matches[-1].lower()

    return ""


def extract_name_from_url(url: str) -> str:
    path = unquote(urlparse(url).path)
    parts = [p for p in path.split("/") if p]
    if not parts:
        return ""

    for seg in reversed(parts[:-1]):
        if seg.startswith(("multi=", "media=")) or re.fullmatch(r"\d+", seg):
            continue
        cleaned = re.sub(r"\.(m3u8|mp4|av1|h264|hls4)$", "", seg, flags=re.IGNORECASE)
        cleaned = re.sub(r"^\d{3,4}p[._-]?", "", cleaned, flags=re.IGNORECASE)
        if re.search(r"[A-Za-z]{3,}", cleaned) and not re.fullmatch(r"[A-Za-z0-9+/=_-]{16,}", cleaned):
            return cleaned
    return ""


def parse_payload(raw_input: str) -> tuple[str, str, str]:
    cleaned = raw_input.strip()
    http_idx = cleaned.find("http://")
    https_idx = cleaned.find("https://")
    candidates = [i for i in (http_idx, https_idx) if i != -1]
    if candidates:
        cleaned = cleaned[min(candidates) :].strip()

    parts = [p.strip() for p in cleaned.split("|")]
    url = parts[0] if len(parts) >= 1 else ""
    page_title = parts[1] if len(parts) >= 2 else ""
    referer = parts[2] if len(parts) >= 3 and parts[2].startswith(("http://", "https://")) else ""
    return url, page_title, referer


def looks_like_stream_payload(text: str) -> bool:
    url, _, _ = parse_payload(text)
    if not url.startswith(("http://", "https://")):
        return False
    if "xhamster.com/videos/" in url or "xhspot.com/" in url:
        return False
    return ".m3u8" in url.lower()


def reap_finished_jobs(
    lock: threading.Lock,
    jobs: list[tuple[subprocess.Popen, Path]],
) -> list[tuple[subprocess.Popen, Path]]:
    with lock:
        active: list[tuple[subprocess.Popen, Path]] = []
        for proc, out_path in jobs:
            code = proc.poll()
            if code is None:
                active.append((proc, out_path))
            elif code == 0:
                print(f"\n[DONE] {out_path.name}")
            else:
                print(f"\n[FAIL {code}] {out_path.name}")
        jobs[:] = active
        return list(jobs)


def start_background_download(
    raw_input: str,
    out_dir: Path,
    lock: threading.Lock,
    jobs: list[tuple[subprocess.Popen, Path]],
) -> None:
    if not Path(FFMPEG).exists():
        print(f"\nffmpeg not found at: {FFMPEG}")
        return

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"\nCannot access output folder {out_dir}: {exc}")
        return

    url, page_title, referer = parse_payload(raw_input)

    if not url.startswith(("http://", "https://")):
        print("\nInvalid URL. Must start with http:// or https://")
        return

    if "xhamster.com/videos/" in url or "xhspot.com/" in url:
        print("\nThat is a webpage URL, not a direct .m3u8 stream URL.")
        print("Click Copy M3U8 in Chrome first.")
        return

    raw_name = page_title or extract_name_from_url(url) or f"video_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", raw_name).strip("-")
    if safe_name.lower().endswith(".mp4"):
        safe_name = safe_name[:-4]

    res = extract_resolution(url)
    if res and not safe_name.lower().endswith(f"-{res}"):
        safe_name = f"{safe_name}-{res}"

    out_path = out_dir / f"{safe_name}.mp4"
    cmd = [
        FFMPEG,
        "-y",
        "-loglevel", "error",
        "-user_agent", USER_AGENT,
    ]
    if referer:
        cmd.extend(["-headers", f"Referer: {referer}\r\n"])
    cmd.extend([
        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_delay_max", "5",
        "-i", url,
        "-c", "copy",
        "-bsf:a", "aac_adtstoasc",
        str(out_path),
    ])

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with lock:
        jobs.append((proc, out_path))
        job_num = len(jobs)
    print(f"\n[STARTED #{job_num}] {out_path.name} -> {out_dir}")


def clipboard_watcher(
    stop_event: threading.Event,
    out_dir: Path,
    lock: threading.Lock,
    jobs: list[tuple[subprocess.Popen, Path]],
    seen_payloads: set[str],
) -> None:
    while not stop_event.is_set():
        reap_finished_jobs(lock, jobs)
        clip = get_clipboard_text().strip()
        if clip and clip not in seen_payloads and looks_like_stream_payload(clip):
            seen_payloads.add(clip)
            start_background_download(clip, out_dir, lock, jobs)
        stop_event.wait(0.6)


def main() -> None:
    out_dir = DEFAULT_OUT_DIR
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"Cannot create/access output folder {out_dir}: {exc}")
        return

    print(f"Output folder: {out_dir}")
    print("Watching clipboard for new .m3u8 links (or paste manually below). Type q + Enter to quit.")

    lock = threading.Lock()
    jobs: list[tuple[subprocess.Popen, Path]] = []
    seen_payloads: set[str] = set()
    stop_event = threading.Event()

    initial_clip = get_clipboard_text().strip()
    if initial_clip:
        seen_payloads.add(initial_clip)

    watcher = threading.Thread(
        target=clipboard_watcher,
        args=(stop_event, out_dir, lock, jobs, seen_payloads),
        daemon=True,
    )
    watcher.start()

    first_input = sys.argv[1].strip() if len(sys.argv) > 1 else ""
    if first_input:
        seen_payloads.add(first_input)
        start_background_download(first_input, out_dir, lock, jobs)

    try:
        while True:
            raw_input = input("Paste URL (optional) or type q to quit: ").strip()
            if raw_input.lower() in {"q", "quit", "exit"}:
                break
            if raw_input:
                seen_payloads.add(raw_input)
                start_background_download(raw_input, out_dir, lock, jobs)
    except KeyboardInterrupt:
        print()
    finally:
        stop_event.set()
        watcher.join(timeout=1.5)
        with lock:
            active_jobs = list(jobs)
        if active_jobs:
            print(f"Waiting for {len(active_jobs)} active download(s) to finish...")
            for proc, out_path in active_jobs:
                code = proc.wait()
                status = "DONE" if code == 0 else f"FAIL {code}"
                print(f"[{status}] {out_path.name}")
        print("Exiting.")


if __name__ == "__main__":
    main()