"""
Arama kalitesini ölçer: "Doğru slaytı bulabiliyor muyuz?"

Nasıl çalışır?
1. Notlardan rastgele slaytlar seçilir, Gemini her biri için o slaytla cevaplanabilecek
   bir soru yazar (slayttaki kelimeleri birebir kopyalamadan). Sorular dosyaya kaydedilir,
   böylece her çalıştırmada aynı test seti kullanılır ve sonuçlar karşılaştırılabilir.
2. Her soru üç yöntemle aranır: vektör (anlam), BM25 (anahtar kelime), hibrit (ikisi birden).
3. Sorunun üretildiği slayt sonuçlarda kaçıncı sırada çıktı, ona bakılır.

Ölçütler:
  Hit@k : Doğru slayt ilk k sonuç içinde mi? (yüzde)
  MRR   : Doğru slaytın sırasının tersinin ortalaması (1. sıra = 1, 2. sıra = 0.5 ...)

Kullanım:
  python degerlendir.py              # 30 soruluk test seti
  python degerlendir.py --soru 50    # daha büyük test seti
  python degerlendir.py --yeni       # test setini baştan üret
"""

import argparse
import json
import random
from datetime import datetime
from pathlib import Path

from google.genai import types

import gemini
import rag

KLASOR = Path(__file__).resolve().parent / "degerlendirme"
SORU_DOSYASI = KLASOR / "test_sorulari.json"
RAPOR_DOSYASI = KLASOR / "sonuclar.md"
YONTEMLER = {"vektor": "Vektör (anlam)", "bm25": "BM25 (anahtar kelime)", "hibrit": "Hibrit (RRF)"}

SORU_SEMASI = types.Schema(
    type=types.Type.ARRAY,
    items=types.Schema(
        type=types.Type.OBJECT,
        properties={"no": types.Schema(type=types.Type.INTEGER), "soru": types.Schema(type=types.Type.STRING)},
        required=["no", "soru"],
    ),
)


def sorulari_uret(indeks, adet):
    adaylar = [p for p in indeks.parcalar if len(p["metin"]) >= 120]
    random.seed(42)
    secilen = random.sample(adaylar, min(adet, len(adaylar)))
    sorular = []
    for i in range(0, len(secilen), 10):
        grup = secilen[i:i + 10]
        istem = (
            "Aşağıdaki her slayt için, bir öğrencinin bu slayttaki bilgiyi öğrenmek için "
            "sorabileceği TEK bir soru yaz.\n"
            "- Soru sadece o slayta bakarak cevaplanabilsin.\n"
            "- Slayttaki cümleleri birebir kopyalama, kendi kelimelerinle sor.\n"
            "- Soru kısa ve doğal olsun. 'no' alanına slayt numarasını yaz.\n\n"
            + "\n\n".join(f"[{n}] {p['metin']}" for n, p in enumerate(grup, start=1))
        )
        for oge in gemini.uret_json(istem, SORU_SEMASI, sicaklik=0.4):
            n = oge.get("no")
            if isinstance(n, int) and 1 <= n <= len(grup) and oge.get("soru", "").strip():
                p = grup[n - 1]
                sorular.append({"soru": oge["soru"].strip(), "dosya": p["dosya"], "sayfa": p["sayfa"]})
    return sorular


def sira_bul(sonuclar, hedef):
    for sira, s in enumerate(sonuclar, start=1):
        if s["dosya"] == hedef["dosya"] and s["sayfa"] == hedef["sayfa"]:
            return sira
    return None


def degerlendir(indeks, sorular, k=10):
    # Tüm soruların vektörlerini tek seferde al (API çağrısı tasarrufu)
    vektorler = gemini.embedding_al([s["soru"] for s in sorular], "RETRIEVAL_QUERY")
    sonuc = {}
    for yontem in YONTEMLER:
        siralar = []
        for s, v in zip(sorular, vektorler):
            bulunan = indeks.ara(s["soru"], k=k, yontem=yontem, soru_vektoru=v)
            siralar.append(sira_bul(bulunan, s))
        n = len(siralar)
        sonuc[yontem] = {
            "Hit@1": sum(1 for r in siralar if r and r <= 1) / n,
            "Hit@3": sum(1 for r in siralar if r and r <= 3) / n,
            "Hit@5": sum(1 for r in siralar if r and r <= 5) / n,
            "MRR": sum(1 / r for r in siralar if r) / n,
            "siralar": siralar,
        }
    return sonuc


def rapor_yaz(indeks, sorular, sonuc):
    satirlar = [
        "# Arama Değerlendirmesi",
        "",
        f"- Tarih: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Not sayısı: {len(indeks.dosya_bilgisi)} PDF, {len(indeks.parcalar)} parça "
        f"({sum(p.get('gorsel', False) for p in indeks.parcalar)} tanesi görselden okundu)",
        f"- Test sorusu: {len(sorular)}",
        "",
        "| Yöntem | Hit@1 | Hit@3 | Hit@5 | MRR |",
        "|---|---|---|---|---|",
    ]
    for yontem, ad in YONTEMLER.items():
        r = sonuc[yontem]
        satirlar.append(f"| {ad} | {r['Hit@1']:.0%} | {r['Hit@3']:.0%} | {r['Hit@5']:.0%} | {r['MRR']:.3f} |")

    kacan = [s for s, r in zip(sorular, sonuc["hibrit"]["siralar"]) if not r or r > 5]
    satirlar += ["", f"## Hibrit aramanın ilk 5'te bulamadığı sorular ({len(kacan)})", ""]
    satirlar += [f"- {s['soru']} *(beklenen: {s['dosya']}, s.{s['sayfa']})*" for s in kacan] or ["- Yok 🎉"]
    RAPOR_DOSYASI.write_text("\n".join(satirlar) + "\n", encoding="utf-8")


def main():
    ayrac = argparse.ArgumentParser(description="Ders Asistanı arama değerlendirmesi")
    ayrac.add_argument("--soru", type=int, default=30, help="test sorusu sayısı")
    ayrac.add_argument("--yeni", action="store_true", help="test sorularını baştan üret")
    secenek = ayrac.parse_args()

    indeks = rag.Indeks()
    indeks.guncelle()
    if not indeks.parcalar:
        print("Önce notlar/ klasörüne PDF ekle.")
        return

    KLASOR.mkdir(exist_ok=True)
    if SORU_DOSYASI.exists() and not secenek.yeni:
        sorular = json.loads(SORU_DOSYASI.read_text(encoding="utf-8"))
        print(f"Kayıtlı {len(sorular)} test sorusu kullanılıyor (yenilemek için --yeni).")
    else:
        print(f"{secenek.soru} test sorusu üretiliyor...")
        sorular = sorulari_uret(indeks, secenek.soru)
        SORU_DOSYASI.write_text(json.dumps(sorular, ensure_ascii=False, indent=2), encoding="utf-8")

    if not sorular:
        print("Test sorusu üretilemedi (notlarda yeterince uzun slayt yok ya da Gemini cevap vermedi).")
        return

    sonuc = degerlendir(indeks, sorular)
    print(f"\n{'Yöntem':<24}{'Hit@1':>7}{'Hit@3':>7}{'Hit@5':>7}{'MRR':>8}")
    for yontem, ad in YONTEMLER.items():
        r = sonuc[yontem]
        print(f"{ad:<24}{r['Hit@1']:>7.0%}{r['Hit@3']:>7.0%}{r['Hit@5']:>7.0%}{r['MRR']:>8.3f}")

    rapor_yaz(indeks, sorular, sonuc)
    print(f"\nAyrıntılı rapor: {RAPOR_DOSYASI}")


if __name__ == "__main__":
    main()
