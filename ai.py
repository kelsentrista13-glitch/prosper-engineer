"""Klien Claude milik bot engineer."""
import io
import os
from pathlib import Path

import anthropic

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
client = anthropic.Anthropic()


BATAS_GAMBAR = 4 * 1024 * 1024      # byte; API menolak gambar > 10 MB (base64), jadi diberi jarak aman
SISI_AI = int(os.environ.get("SISI_FOTO_AI", "1024"))   # px; foto untuk AI dikompres (irit token), PDF tetap pakai foto asli


def siapkan_gambar(path: Path):
    """Foto -> JPEG <= SISI_AI px (default 1024, kira-kira 1/2 token dibanding 1600) dan <= BATAS_GAMBAR. Foto yang tidak bisa dibaca menimbulkan ValueError (dilewati
    pemanggil), TIDAK lagi dikirim mentah: file mentah bisa > 10 MB dan membuat seluruh laporan ditolak API."""
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 400_000_000          # foto panorama besar tetap boleh, asal bisa dikecilkan
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except Exception:
        pass
    try:
        img = Image.open(path)
        img.draft("RGB", (SISI_AI, SISI_AI))            # JPEG besar: dekode langsung di ukuran kecil
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception as e:
        raise ValueError(f"foto tidak bisa dibaca: {path.name}: {e}") from e
    sisi = SISI_AI
    while True:
        kecil = img.copy()
        kecil.thumbnail((sisi, sisi))
        buf = io.BytesIO()
        kecil.save(buf, "JPEG", quality=75)
        if buf.tell() <= BATAS_GAMBAR or sisi <= 400:
            return "image/jpeg", buf.getvalue()
        sisi = int(sisi * 0.7)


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
