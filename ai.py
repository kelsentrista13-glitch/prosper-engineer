"""Klien Claude milik bot engineer."""
import io
import os
from pathlib import Path

import anthropic

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
client = anthropic.Anthropic()


def siapkan_gambar(path: Path):
    raw = path.read_bytes()
    try:
        from PIL import Image, ImageOps
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
        except Exception:
            pass
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
        img.thumbnail((1600, 1600))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        return "image/jpeg", buf.getvalue()
    except Exception:
        return "image/jpeg", raw


def _json_dari(teks: str) -> str:
    """Ambil objek JSON terluar dari jawaban model (boleh dibungkus ```json)."""
    a, b = teks.find("{"), teks.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("tidak ada JSON di jawaban AI")
    return teks[a:b + 1]


def tanya_json(system: str, content, model_cls, max_tokens: int = 16000, coba: int = 2):
    """Seperti messages.parse, tapi skema dikirim sebagai teks (skema laporan terlalu besar untuk structured output).
    Jawaban divalidasi dengan pydantic; bila gagal, AI diminta memperbaiki sekali."""
    import json
    skema = json.dumps(model_cls.model_json_schema(), ensure_ascii=False)
    sistem = (f"{system}\n\nFORMAT JAWABAN: balas HANYA satu objek JSON yang valid sesuai JSON Schema berikut, "
              f"tanpa teks lain dan tanpa ```:\n{skema}")
    pesan = [{"role": "user", "content": content}]
    galat = None
    for _ in range(coba):
        with client.messages.stream(model=MODEL, max_tokens=max_tokens, system=sistem, messages=pesan) as s:
            r = s.get_final_message()
        teks = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        try:
            return model_cls.model_validate_json(_json_dari(teks))
        except Exception as e:
            galat = e
            pesan = pesan + [{"role": "assistant", "content": teks or "{}"},
                             {"role": "user", "content": f"JSON tidak valid ({str(e)[:500]}). Kirim ulang JSON lengkap yang benar saja."}]
    raise RuntimeError(f"AI tidak memberi JSON yang valid: {galat}")
