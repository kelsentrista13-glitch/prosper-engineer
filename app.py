"""Layanan bot ENGINEER (terpisah dari bot voucher). WAHA mengirim pesan ke POST /waha/{ENGINEER_TOKEN}."""
import os

from fastapi import FastAPI, HTTPException, Request

import engineer

TOKEN = os.environ.get("ENGINEER_TOKEN", "")
app = FastAPI(title="Prosper Engineer Bot")


@app.on_event("startup")
def _mulai():
    engineer.mulai()


@app.get("/health")
def health():
    return {"ok": True, "grup": len(engineer.GRUP)}


@app.post("/waha/{token}")
async def waha(token: str, request: Request):
    if not TOKEN or token != TOKEN:
        raise HTTPException(401)
    ev = await request.json()
    if ev.get("event") not in ("message", "message.any"):
        return {"ok": True}
    p = ev.get("payload") or {}
    if p.get("fromMe"):
        return {"ok": True}
    engineer.urus(p)
    return {"ok": True}
