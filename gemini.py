"""
Gemini API ile konuşan tüm kod burada: embedding, metin üretme, akış ve görsel okuma.
Geçici hatalarda (429 hız sınırı, 503 yoğunluk) otomatik olarak bekleyip tekrar dener.
"""

import json
import os
import re
import time

from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv(Path(__file__).resolve().parent / ".env")

CEVAP_MODELI = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
EMBEDDING_MODELI = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
VEKTOR_BOYUTU = 768

_istemci = None


def istemci():
    """Gemini istemcisini ilk ihtiyaç anında bir kez oluşturur."""
    global _istemci
    if _istemci is None:
        anahtar = os.getenv("GEMINI_API_KEY", "").strip()
        if not anahtar or anahtar.startswith("buraya"):
            raise RuntimeError(
                "GEMINI_API_KEY bulunamadı. Proje klasöründeki .env dosyasına anahtarını yaz."
            )
        _istemci = genai.Client(api_key=anahtar)
    return _istemci


# ---------------------------------------------------------------- hata yönetimi

def gecici_hata_mi(e):
    mesaj = str(e)
    return any(k in mesaj for k in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE", "overloaded"))


def _bekleme_suresi(e, varsayilan):
    """Hata mesajında 'şu kadar saniye sonra dene' yazıyorsa onu kullanır."""
    m = re.search(r"retry in ([\d.]+)s", str(e)) or re.search(r"retryDelay['\"]?:\s*['\"](\d+)", str(e))
    return float(m.group(1)) if m else varsayilan


def tekrar_dene(fonksiyon, *args, deneme=4, **kwargs):
    """Geçici hatalarda üstel bekleme ile (2s, 4s, 8s) yeniden dener."""
    bekle = 2
    for i in range(deneme):
        try:
            return fonksiyon(*args, **kwargs)
        except Exception as e:
            sure = _bekleme_suresi(e, bekle)
            # Kalıcı hata, son deneme ya da çok uzun bekleme (günlük kota) ise vazgeç
            if not gecici_hata_mi(e) or i == deneme - 1 or sure > 40:
                raise
            print(f"Gemini meşgul, {sure:.0f} sn sonra tekrar denenecek...")
            time.sleep(sure)
            bekle *= 2


def _dusunme_hatasi(e):
    mesaj = str(e).lower()
    return "thinking" in mesaj or "budget" in mesaj


def _ayarlar(dusunme_kapali, **ayar):
    """Hız için modelin 'düşünme' adımını kapatır (destekleyen modellerde)."""
    if dusunme_kapali:
        ayar["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
    return types.GenerateContentConfig(**ayar)


# ---------------------------------------------------------------- embedding

def embedding_al(metinler, gorev):
    """Metin listesini birim uzunlukta vektörlere çevirir (50'şerli gruplar halinde)."""
    vektorler = []
    for i in range(0, len(metinler), 50):
        cevap = tekrar_dene(
            istemci().models.embed_content,
            model=EMBEDDING_MODELI,
            contents=metinler[i:i + 50],
            config=types.EmbedContentConfig(task_type=gorev, output_dimensionality=VEKTOR_BOYUTU),
        )
        vektorler.extend(e.values for e in cevap.embeddings)

    dizi = np.array(vektorler, dtype=np.float32).reshape(-1, VEKTOR_BOYUTU)
    # Boyu 1 olacak şekilde normalize et: böylece iç çarpım = kosinüs benzerliği
    dizi /= np.linalg.norm(dizi, axis=1, keepdims=True) + 1e-10
    return dizi


# ---------------------------------------------------------------- metin üretme

def uret(icerik, **ayar):
    """Cevabı tek seferde üretir (JSON çıktılar için)."""
    try:
        cevap = tekrar_dene(
            istemci().models.generate_content,
            model=CEVAP_MODELI, contents=icerik, config=_ayarlar(True, **ayar),
        )
    except Exception as e:
        if not _dusunme_hatasi(e):
            raise
        cevap = tekrar_dene(
            istemci().models.generate_content,
            model=CEVAP_MODELI, contents=icerik, config=_ayarlar(False, **ayar),
        )
    return cevap.text or ""


def uret_json(icerik, sema, sicaklik=0.7):
    metin = uret(icerik, response_mime_type="application/json", response_schema=sema, temperature=sicaklik)
    try:
        return json.loads(metin)
    except json.JSONDecodeError:
        # Boş ya da yarım cevap (ör. güvenlik filtresi) gelirse anlaşılır bir hata ver
        raise RuntimeError("Yapay zeka geçerli bir cevap üretemedi, bir kez daha dener misin?")


def akis(icerik, **ayar):
    """Cevabı parça parça (kelime kelime) üretir; modelin bitirmesini beklemeyiz."""
    for dusunme_kapali in (True, False):
        for deneme in range(3):
            uretildi = False
            try:
                parcalar = istemci().models.generate_content_stream(
                    model=CEVAP_MODELI, contents=icerik, config=_ayarlar(dusunme_kapali, **ayar)
                )
                for parca in parcalar:
                    if parca.text:
                        uretildi = True
                        yield parca.text
                return
            except Exception as e:
                if uretildi:
                    raise
                if dusunme_kapali and _dusunme_hatasi(e):
                    break  # düşünmeyi kapatmayı desteklemiyor: normal ayarla dene
                sure = _bekleme_suresi(e, 2 * 2 ** deneme)
                if gecici_hata_mi(e) and deneme < 2 and sure <= 40:
                    time.sleep(sure)
                    continue
                raise


# ---------------------------------------------------------------- görsel okuma

GORSEL_SEMASI = types.Schema(
    type=types.Type.ARRAY,
    items=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "sayfa": types.Schema(type=types.Type.INTEGER),
            "aciklama": types.Schema(type=types.Type.STRING),
        },
        required=["sayfa", "aciklama"],
    ),
)

GORSEL_TALIMATI = """Aşağıda bir üniversite dersinin slayt görüntüleri var. Her slaytı, öğrencinin
ders çalışırken arayabileceği düz bir metne dönüştür:
- Slayttaki başlığı ve tüm yazıları eksiksiz aktar.
- Şema, diyagram, grafik, tablo ya da görsel bir şey anlatıyorsa ne anlattığını Türkçe açıkla.
- Yorum katma, slaytta olmayan bilgi ekleme.
- Slayt sadece kapak, bölüm başlığı, teşekkür ya da süs görseliyse "aciklama" alanını boş bırak.
Her slayt için verilen sayfa numarasını aynen kullan."""


def gorselleri_oku(sayfalar):
    """sayfalar: [(sayfa_no, jpeg_bayt)] -> ({sayfa_no: açıklama}, [okunamayan sayfa_no'lar]).
    5'erli gruplar halinde gönderir."""
    sonuc, okunamayan = {}, []
    for i in range(0, len(sayfalar), 5):
        grup = sayfalar[i:i + 5]
        icerik = [GORSEL_TALIMATI]
        for no, resim in grup:
            icerik += [f"--- Sayfa {no} ---", types.Part.from_bytes(data=resim, mime_type="image/jpeg")]
        try:
            for oge in uret_json(icerik, GORSEL_SEMASI, sicaklik=0.2):
                if oge.get("aciklama", "").strip():
                    sonuc[int(oge["sayfa"])] = oge["aciklama"].strip()
        except Exception as e:
            # Bir grup başarısız olursa tüm indekslemeyi durdurmayalım
            okunamayan += [no for no, _ in grup]
            print(f"Uyarı: {[no for no, _ in grup]} numaralı slaytlar okunamadı -> {e}")
    return sonuc, okunamayan
