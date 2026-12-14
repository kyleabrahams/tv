import json
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

HOST = "127.0.0.1"
PORT = 8765
FFMPEG = "/Users/kyleabrahams/.stacher/ffmpeg"
FFPROBE = str(Path(FFMPEG).with_name("ffprobe"))
DEFAULT_OUT_DIR = Path("/Volumes/Kyle4tb1223/_X/_June")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()


def extract_resolution(url: str) -> str:
    path = urlparse(url).path
    last_segment = path.rsplit("/", 1)[-1]
    match = re.match(r"^(\d{3,4}p)(?:[._-]|$)", last_segment, flags=re.IGNORECASE)
    if match:
        return match.group(1).lower()
    multi_matches = re.findall(r":(\d{3,4}p):", path, flags=re.IGNORECASE)
    return multi_matches[-1].lower() if multi_matches else ""


def extract_name_from_url(url: str) -> str:
    path = unquote(urlparse(url).path)
    parts = [p for p in path.split("/") if p]
    for seg in reversed(parts[:-1]):
        if seg.startswith(("multi=", "media=")) or re.fullmatch(r"\d+", seg):
            continue
        cleaned = re.sub(r"\.(m3u8|mp4|av1|h264|hls4)$", "", seg, flags=re.IGNORECASE)
        cleaned = re.sub(r"^\d{3,4}p[._-]?", "", cleaned, flags=re.IGNORECASE)
        if re.search(r"[A-Za-z]{3,}", cleaned) and not re.fullmatch(r"[A-Za-z0-9+/=_-]{16,}", cleaned):
            return cleaned
    return ""


def probe_duration_seconds(url: str, referer: str) -> float:
    probe_bin = FFPROBE if Path(FFPROBE).exists() else FFMPEG
    if probe_bin == FFPROBE:
        cmd = [
            probe_bin,
            "-v", "error",
            "-user_agent", USER_AGENT,
        ]
        if referer:
            cmd.extend(["-headers", f"Referer: {referer}\r\n"])
        cmd.extend([
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            url,
        ])
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=12, check=False)
            val = float(res.stdout.strip())
            if val > 0:
                return val
        except Exception:
            pass

    cmd_fb = [FFMPEG, "-user_agent", USER_AGENT]
    if referer:
        cmd_fb.extend(["-headers", f"Referer: {referer}\r\n"])
    cmd_fb.extend(["-i", url])
    try:
        res = subprocess.run(cmd_fb, capture_output=True, text=True, timeout=12, check=False)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
        if m:
            h, mi, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
            return h * 3600 + mi * 60 + s
    except Exception:
        pass
    return 0.0


def run_ffmpeg_job(job_id: str, url: str, referer: str, out_path: Path) -> None:
    duration_sec = probe_duration_seconds(url, referer)
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id]["duration_sec"] = duration_sec

    cmd = [
        FFMPEG,
        "-y",
        "-nostats",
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
        "-progress", "pipe:1",
        str(out_path),
    ])

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        bufsize=1,
    )

    current_sec = 0.0
    try:
        if proc.stdout:
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if "=" not in line:
                    continue
                key, val = line.split("=", 1)
                if key == "out_time_ms":
                    try:
                        current_sec = max(0.0, int(val) / 1_000_000.0)
                    except ValueError:
                        pass
                elif key == "out_time_us":
                    try:
                        current_sec = max(0.0, int(val) / 1_000_000.0)
                    except ValueError:
                        pass
                elif key == "out_time":
                    m = re.match(r"^(\d+):(\d+):(\d+(?:\.\d+)?)$", val)
                    if m:
                        current_sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))

                pct = None
                if duration_sec > 0:
                    pct = min(99, max(0, int((current_sec / duration_sec) * 100)))

                with JOBS_LOCK:
                    if job_id in JOBS:
                        JOBS[job_id]["elapsed_sec"] = round(current_sec, 1)
                        if pct is not None:
                            JOBS[job_id]["progress"] = pct

                if key == "progress" and val == "end":
                    break
    finally:
        code = proc.wait()

    with JOBS_LOCK:
        if job_id in JOBS:
            if code == 0:
                JOBS[job_id]["status"] = "done"
                JOBS[job_id]["progress"] = 100
                print(f"[DONE] {out_path.name}")
            else:
                JOBS[job_id]["status"] = "error"
                JOBS[job_id]["error"] = f"ffmpeg exited with code {code}"
                print(f"[FAIL {code}] {out_path.name}")


class GrabHandler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self._send_json(200, {"ok": True})

    def do_GET(self) -> None:
        if self.path == "/status":
            with JOBS_LOCK:
                jobs_list = list(JOBS.values())
            self._send_json(200, {"ok": True, "jobs": jobs_list[-8:]})
            return
        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        if self.path != "/grab":
            self._send_json(404, {"error": "Not found"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._send_json(400, {"error": "Invalid JSON"})
            return

        url = (payload.get("url") or "").strip()
        title = (payload.get("title") or "").strip()
        referer = (payload.get("referer") or "").strip()

        if not url.startswith(("http://", "https://")) or ".m3u8" not in url.lower():
            self._send_json(400, {"error": "Invalid .m3u8 URL"})
            return

        DEFAULT_OUT_DIR.mkdir(parents=True, exist_ok=True)
        raw_name = title or extract_name_from_url(url) or f"video_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        safe_name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", raw_name)
        safe_name = re.sub(r"\s+", " ", safe_name).strip(" .")
        if safe_name.lower().endswith(".mp4"):
            safe_name = safe_name[:-4].rstrip(" .")

        res = extract_resolution(url)
        if res:
            res_lower = res.lower()
            if not res_lower.endswith("p"):
                res_lower = f"{res_lower}p"
            suffix = f"_{res_lower}".lower()
            if not safe_name.lower().endswith(suffix):
                safe_name = f"{safe_name}_{res_lower}"

        out_path = DEFAULT_OUT_DIR / f"{safe_name}.mp4"
        job_id = uuid.uuid4().hex[:8]
        job_record = {
            "id": job_id,
            "file": out_path.name,
            "status": "downloading",
            "progress": 0,
            "elapsed_sec": 0.0,
            "duration_sec": 0.0,
            "error": "",
        }

        with JOBS_LOCK:
            JOBS[job_id] = job_record

        worker = threading.Thread(
            target=run_ffmpeg_job,
            args=(job_id, url, referer, out_path),
            daemon=True,
        )
        worker.start()

        print(f"[STARTED] {out_path.name}")
        self._send_json(200, {"ok": True, "job": job_record})

    def log_message(self, format: str, *args) -> None:
        return
    
if __name__ == "__main__":
    print(f"Listening on http://{HOST}:{PORT} -> saving to {DEFAULT_OUT_DIR}")
    ThreadingHTTPServer((HOST, PORT), GrabHandler).serve_forever()