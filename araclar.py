"""
Çalışma araçları: soru önerileri, quiz, flash kartlar ve ders özeti.
Hepsi notlardan seçilen slaytları Gemini'ye verip yapılandırılmış (JSON) çıktı ister.
"""

import random

from google.genai import types

import gemini
from rag import kaynaklari_bicimle

S = types.Schema
T = types.Type


def _ornekle(parcalar, en_fazla):
    """Slaytları derslere dengeli dağıtarak seçer, sonra sayfa sırasına dizer."""
    if len(parcalar) <= en_fazla:
        return sorted(parcalar, key=lambda p: (p["dosya"], p["sayfa"]))
    gruplar = {}
    for p in parcalar:
        gruplar.setdefault(p["dosya"], []).append(p)
    pay = max(1, en_fazla // len(gruplar))
    secilen = []
    for grup in gruplar.values():
        secilen += random.sample(grup, min(len(grup), pay))
    kalan = [p for p in parcalar if p not in secilen]
    secilen += random.sample(kalan, max(0, min(len(kalan), en_fazla - len(secilen))))
    return sorted(secilen[:en_fazla], key=lambda p: (p["dosya"], p["sayfa"]))


def _kaynak_bagla(oge, secilen):
    """Modelin verdiği kaynak numarasını gerçek slayt bilgisine çevirir."""
    n = oge.get("kaynak", 1)
    k = secilen[n - 1] if isinstance(n, int) and 1 <= n <= len(secilen) else secilen[0]
    oge["kaynak"] = {key: k[key] for key in ("dosya", "sayfa", "metin", "gorsel") if key in k}
    return oge


def _havuz(indeks, dosyalar):
    parcalar = indeks.dosyanin_parcalari(dosyalar)
    if not parcalar:
        raise ValueError("Bunun için önce bu sohbete not yüklemelisin.")
    return parcalar


def _kapsam_adi(dosyalar):
    if dosyalar is not None and len(dosyalar) == 1:
        return next(iter(dosyalar)).removesuffix(".pdf")
    return "seçili notlar"


# ---------------------------------------------------------------- soru önerileri

def oneriler_uret(indeks, dosyalar=None, yenile=False, adet=4):
    """Seçili notlara özel, onlardan cevaplanabilecek soru önerileri (önbellekli)."""
    parcalar = indeks.dosyanin_parcalari(dosyalar)
    if not parcalar:
        return []

    imza = indeks.notlarin_imzasi(dosyalar)
    if not yenile and indeks.oneriler.get(imza):
        return indeks.oneriler[imza]

    secilen = _ornekle(parcalar, 16)
    istem = (
        f"Bir öğrencinin ders notlarından alınmış slaytlar aşağıda. Bu öğrencinin asistana "
        f"sorabileceği {adet} adet soru öner.\n"
        "- Her soru bu notlardaki bilgilerle cevaplanabilir olsun.\n"
        "- Sorular farklı derslerden ve farklı konulardan olsun.\n"
        "- Kısa ve doğal olsun (en fazla 60 karakter), bir öğrencinin ağzından yazılsın.\n"
        "- Kavram açıklama, karşılaştırma ve örnek isteme gibi farklı türleri karıştır.\n"
        "- Türkçe yaz.\n\n"
        f"SLAYTLAR:\n{kaynaklari_bicimle(secilen)}"
    )
    sorular = gemini.uret_json(istem, S(type=T.ARRAY, items=S(type=T.STRING)), sicaklik=0.9)
    sorular = [s.strip() for s in sorular if isinstance(s, str) and s.strip()][:adet]

    with indeks.kilit:
        indeks.oneriler.pop(imza, None)
        indeks.oneriler[imza] = sorular
        # Önbellek şişmesin: en eski kayıtları at
        while len(indeks.oneriler) > 60:
            indeks.oneriler.pop(next(iter(indeks.oneriler)))
        indeks.kaydet()
    return sorular


# ---------------------------------------------------------------- sohbet başlığı

def baslik_uret(indeks, dosyalar):
    """Notların içeriğine göre kısa bir sohbet başlığı üretir (önbellekli)."""
    parcalar = indeks.dosyanin_parcalari(dosyalar)
    if not parcalar:
        return ""

    imza = "baslik:" + indeks.notlarin_imzasi(dosyalar)
    if indeks.oneriler.get(imza):
        return indeks.oneriler[imza][0]

    secilen = _ornekle(parcalar, 12)
    istem = (
        "Aşağıdaki ders notu slaytlarının konusunu anlatan kısa bir sohbet başlığı yaz.\n"
        "- 2 ile 6 kelime arası, en fazla 45 karakter.\n"
        "- Birden fazla konu varsa ortak konuyu ya da 'X ve Y' biçimini kullan.\n"
        "- Ders kodu, hoca adı, tarih, tırnak, emoji ve sonda nokta olmasın.\n"
        "- Türkçe yaz. SADECE başlığı yaz, başka hiçbir şey yazma.\n\n"
        f"SLAYTLAR:\n{kaynaklari_bicimle(secilen)}"
    )
    baslik = gemini.uret(istem, temperature=0.3).strip().splitlines()
    baslik = (baslik[0] if baslik else "").strip(" \"'“”‘’*#.").strip()[:60]
    if not baslik:
        raise RuntimeError("Başlık üretilemedi.")

    with indeks.kilit:
        indeks.oneriler[imza] = [baslik]
        while len(indeks.oneriler) > 60:
            indeks.oneriler.pop(next(iter(indeks.oneriler)))
        indeks.kaydet()
    return baslik


# ---------------------------------------------------------------- quiz

QUIZ_SEMASI = S(
    type=T.ARRAY,
    items=S(
        type=T.OBJECT,
        properties={
            "soru": S(type=T.STRING),
            "secenekler": S(type=T.ARRAY, items=S(type=T.STRING)),
            "dogru": S(type=T.INTEGER),
            "aciklama": S(type=T.STRING),
            "kaynak": S(type=T.INTEGER),
        },
        required=["soru", "secenekler", "dogru", "aciklama", "kaynak"],
    ),
)


def quiz_uret(indeks, dosyalar=None, adet=5):
    secilen = _ornekle(_havuz(indeks, dosyalar), 14)
    istem = (
        f"Aşağıdaki ders notu kaynaklarından {adet} adet çoktan seçmeli soru hazırla.\n"
        "- Her sorunun tam 4 seçeneği olsun, sadece biri doğru olsun.\n"
        "- Yanlış seçenekler mantıklı ama açıkça yanlış olsun.\n"
        "- 'dogru' alanı doğru seçeneğin 0'dan başlayan sırası olsun. Doğru cevabın yerini karıştır.\n"
        "- 'kaynak' alanı sorunun dayandığı kaynağın numarası olsun.\n"
        "- 'aciklama' doğru cevabın neden doğru olduğunu 1-2 cümleyle anlatsın.\n"
        "- Sorular ezber değil anlamayı ölçsün, konular farklı olsun. Türkçe yaz.\n\n"
        f"KAYNAKLAR:\n{kaynaklari_bicimle(secilen)}"
    )
    sorular = gemini.uret_json(istem, QUIZ_SEMASI, sicaklik=0.7)
    gecerli = [s for s in sorular
               if len(s.get("secenekler", [])) >= 2 and 0 <= s.get("dogru", -1) < len(s["secenekler"])]
    if not gecerli:
        raise RuntimeError("Quiz oluşturulamadı, bir kez daha dener misin?")
    return [_kaynak_bagla(s, secilen) for s in gecerli[:adet]]


# ---------------------------------------------------------------- flash kartlar

KART_SEMASI = S(
    type=T.ARRAY,
    items=S(
        type=T.OBJECT,
        properties={
            "on": S(type=T.STRING),
            "arka": S(type=T.STRING),
            "kaynak": S(type=T.INTEGER),
        },
        required=["on", "arka", "kaynak"],
    ),
)


def kartlar_uret(indeks, dosyalar=None, adet=10):
    secilen = _ornekle(_havuz(indeks, dosyalar), 18)
    istem = (
        f"Aşağıdaki ders notlarından ezber ve tekrar için {adet} adet flash kart hazırla.\n"
        "- 'on': kısa bir kavram adı ya da kısa bir soru (en fazla 70 karakter).\n"
        "- 'arka': net ve kısa cevap ya da tanım (en fazla 2 cümle).\n"
        "- 'kaynak': kartın dayandığı kaynağın numarası.\n"
        "- En önemli kavramları seç, tekrar etme. Türkçe yaz.\n\n"
        f"KAYNAKLAR:\n{kaynaklari_bicimle(secilen)}"
    )
    kartlar = gemini.uret_json(istem, KART_SEMASI, sicaklik=0.5)
    kartlar = [k for k in kartlar if k.get("on", "").strip() and k.get("arka", "").strip()]
    if not kartlar:
        raise RuntimeError("Kartlar oluşturulamadı, bir kez daha dener misin?")
    return [_kaynak_bagla(k, secilen) for k in kartlar[:adet]]


# ---------------------------------------------------------------- ders özeti

OZET_TALIMATI = """Sen bir üniversite öğrencisi için ders özeti hazırlayan bir asistansın.
Sadece verilen slaytlara dayan, dışarıdan bilgi ekleme. Her bilginin sonuna kaynağını [n] biçiminde yaz.
Şu başlıklarla Markdown yaz:
## Ana fikir
(2-3 cümle)
## Temel kavramlar
(her kavram için **kavram:** kısa tanım)
## Önemli noktalar
(madde madde)
## Sınavda çıkabilecek sorular
(3-5 soru, sadece sorular)
Türkçe, sade ve derli toplu yaz."""


def ozet_akisi(indeks, dosyalar=None):
    parcalar = _havuz(indeks, dosyalar)
    secilen = _ornekle(parcalar, 45)
    yield {"tur": "kaynaklar", "kaynaklar": secilen}
    ad = _kapsam_adi(dosyalar)
    istem = f"'{ad}' için ders özeti hazırla.\n\nSLAYTLAR:\n{kaynaklari_bicimle(secilen)}"
    for parca in gemini.akis(istem, system_instruction=OZET_TALIMATI, temperature=0.3):
        yield {"tur": "metin", "metin": parca}
