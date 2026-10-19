"""
Ders Asistanı web sunucusu.
Çalıştırmak için:  uvicorn app:app --reload
Sonra tarayıcıda:   http://127.0.0.1:8000
"""

import json
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

import araclar
import rag
import slayt

EN_BUYUK_PDF = 50 * 1024 * 1024  # 50 MB
STATIK = rag.KOK / "static"

app = FastAPI(title="Ders Asistanı")
indeks = rag.Indeks()


# ---------------------------------------------------------------- istek modelleri

class Mesaj(BaseModel):
    rol: str
    icerik: str


# dosyalar: None = tüm notlar, liste = sadece bu sohbetin (ya da seçilen dersin) notları

class SoruIstegi(BaseModel):
    soru: str = Field(max_length=4000)
    gecmis: list[Mesaj] = []
    dosyalar: list[str] | None = None


class AracIstegi(BaseModel):
    dosyalar: list[str] | None = None
    adet: int = 5


class OneriIstegi(BaseModel):
    dosyalar: list[str] | None = None
    yenile: bool = False


def kapsam(dosyalar):
    return None if dosyalar is None else {Path(d).name for d in dosyalar}


# ---------------------------------------------------------------- hata yönetimi

def hata_mesaji(e):
    """Gemini/anahtar hatalarını kullanıcının anlayacağı Türkçe mesaja çevirir."""
    mesaj = str(e)
    if isinstance(e, (RuntimeError, ValueError)):
        return mesaj
    if "429" in mesaj or "RESOURCE_EXHAUSTED" in mesaj:
        return "Gemini kullanım sınırına takıldın. Biraz bekleyip tekrar dene."
    if "API_KEY" in mesaj or "API key" in mesaj or "PERMISSION_DENIED" in mesaj:
        return "Gemini API anahtarın geçersiz görünüyor. .env dosyasını kontrol et."
    if "503" in mesaj or "UNAVAILABLE" in mesaj:
        return "Gemini şu an çok yoğun. Birkaç saniye sonra tekrar dene."
    print("Beklenmeyen hata:", repr(e))
    return f"Bir hata oldu: {mesaj[:300]}"


def hata_yakala(fonksiyon, *args):
    try:
        return fonksiyon(*args)
    except Exception as e:
        kod = 400 if isinstance(e, (RuntimeError, ValueError)) else 502
        raise HTTPException(kod, hata_mesaji(e))


def akis_yaniti(uretec):
    """Üretecin olaylarını satır satır JSON (NDJSON) olarak tarayıcıya akıtır."""
    def satirlar():
        try:
            for olay in uretec:
                yield json.dumps(olay, ensure_ascii=False) + "\n"
        except Exception as e:
            yield json.dumps({"tur": "hata", "mesaj": hata_mesaji(e)}, ensure_ascii=False) + "\n"

    return StreamingResponse(satirlar(), media_type="application/x-ndjson")


def guvenli_pdf_yolu(ad):
    """Kullanıcıdan gelen dosya adının notlar/ klasörünün dışına çıkmasını engeller."""
    yol = rag.NOTLAR_KLASORU / Path(ad).name
    if not yol.is_file() or yol.suffix.lower() != ".pdf":
        raise HTTPException(404, "Böyle bir not bulunamadı.")
    return yol


# Sunucu açılırken notlar/ klasöründeki PDF'leri indeksle
try:
    indeks.guncelle()
except Exception as e:
    print("Uyarı: notlar indekslenemedi ->", hata_mesaji(e))


# ---------------------------------------------------------------- notlar

@app.get("/api/belgeler")
def belgeler():
    return indeks.belgeler()


@app.post("/api/yukle")
async def yukle(dosyalar: list[UploadFile] = File(...)):
    rag.NOTLAR_KLASORU.mkdir(exist_ok=True)
    # Önce hepsini kontrol et, sonra kaydet: biri hatalıysa hiçbiri yarım kalmasın
    gecerli = []
    for dosya in dosyalar:
        ad = Path(dosya.filename or "").name
        icerik = await dosya.read()
        if not ad.lower().endswith(".pdf") or not icerik.startswith(b"%PDF"):
            raise HTTPException(400, f"{ad or 'Dosya'} geçerli bir PDF değil.")
        if len(icerik) > EN_BUYUK_PDF:
            raise HTTPException(400, f"{ad} 50 MB'tan büyük.")
        gecerli.append((ad, icerik))
    for ad, icerik in gecerli:
        (rag.NOTLAR_KLASORU / ad).write_bytes(icerik)

    # İndeksleme uzun sürebilir (Gemini çağrıları); ayrı iş parçacığında çalıştır ki
    # bu sırada sunucu diğer isteklere (ör. sorulara) cevap vermeye devam etsin
    await run_in_threadpool(hata_yakala, indeks.guncelle)
    return indeks.belgeler()


@app.delete("/api/belgeler/{ad}")
def sil(ad: str):
    guvenli_pdf_yolu(ad).unlink()
    hata_yakala(indeks.guncelle)
    return indeks.belgeler()


@app.get("/api/slayt/{ad}/{sayfa}")
def slayt_resmi(ad: str, sayfa: int):
    yol = guvenli_pdf_yolu(ad)
    if not 1 <= sayfa <= slayt.sayfa_sayisi(yol):
        raise HTTPException(404, "Sayfa bulunamadı.")
    return FileResponse(slayt.onbellekli_sayfa_resmi(yol, sayfa), media_type="image/jpeg",
                        headers={"Cache-Control": "max-age=86400"})


@app.get("/api/parca/{ad}/{sayfa}")
def parca(ad: str, sayfa: int):
    """Bir slaytın indekslenmiş metni (sohbet geçmişinden açılan kaynaklar için)."""
    for p in indeks.dosyanin_parcalari(Path(ad).name):
        if p["sayfa"] == sayfa:
            return p
    raise HTTPException(404, "Bu slaytın metni bulunamadı.")


# ---------------------------------------------------------------- sohbet ve araçlar

@app.post("/api/sor")
def sor(istek: SoruIstegi):
    if not istek.soru.strip():
        raise HTTPException(400, "Soru boş olamaz.")
    gecmis = [m.model_dump() for m in istek.gecmis]
    return akis_yaniti(rag.cevapla(indeks, istek.soru, gecmis, kapsam(istek.dosyalar)))


@app.post("/api/oneriler")
def oneriler(istek: OneriIstegi):
    return hata_yakala(araclar.oneriler_uret, indeks, kapsam(istek.dosyalar), istek.yenile)


@app.post("/api/baslik")
def baslik(istek: AracIstegi):
    return {"baslik": hata_yakala(araclar.baslik_uret, indeks, kapsam(istek.dosyalar))}


@app.post("/api/quiz")
def quiz(istek: AracIstegi):
    return hata_yakala(araclar.quiz_uret, indeks, kapsam(istek.dosyalar), max(1, min(istek.adet, 10)))


@app.post("/api/kartlar")
def kartlar(istek: AracIstegi):
    return hata_yakala(araclar.kartlar_uret, indeks, kapsam(istek.dosyalar), max(1, min(istek.adet, 20)))


@app.post("/api/ozet")
def ozet(istek: AracIstegi):
    return akis_yaniti(araclar.ozet_akisi(indeks, kapsam(istek.dosyalar)))


# ---------------------------------------------------------------- arayüz

@app.get("/")
def anasayfa():
    return FileResponse(STATIK / "index.html")


app.mount("/static", StaticFiles(directory=STATIK), name="static")
