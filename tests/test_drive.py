"""Tes upload Drive: server tiruan Apps Script (redirect 302 seperti aslinya), link + tanpa upload dobel."""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
masuk = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        masuk.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(302)
        self.send_header("Location", "/hasil")
        self.end_headers()

    def do_GET(self):
        d = masuk[-1]
        ok = d["token"] == "rahasia"
        body = json.dumps({"ok": ok, "url": f"https://drive/{d['bulan']}/{d['nama']}"} if ok else {"ok": False, "error": "token salah"})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body.encode())


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ.update(DRIVE_URL=f"http://127.0.0.1:{srv.server_port}/exec", DRIVE_TOKEN="rahasia")
import drive  # noqa: E402

tmp = Path(tempfile.mkdtemp())
drive.CATATAN = tmp / "drive.json"
pdf = tmp / "Daily Report 2026-12-22.pdf"
pdf.write_bytes(b"%PDF-1.4 tes")
link = drive.upload(pdf)
assert link == "https://drive/2026-12/Daily Report 2026-12-22.pdf", link
assert drive.upload(pdf) == link and len(masuk) == 1, "kirim ulang tidak boleh upload dobel"
drive.DRIVE_TOKEN = "salah"
pdf2 = tmp / "Daily Report 2026-12-23.pdf"
pdf2.write_bytes(b"%PDF-1.4 dua")
assert drive.upload(pdf2) == "", "token salah = tanpa link, tidak error"
drive.DRIVE_URL = ""
assert drive.upload(pdf2) == ""
print("SEMUA OK (drive)")
