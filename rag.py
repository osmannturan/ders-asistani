"""
RAG motoru: notları indeksler, soruya en alakalı slaytları bulur ve cevabı üretir.

Akış:
  PDF -> sayfa metinleri -> temizleme
      -> yazısı az olan (resimli) slaytlar Gemini'ye resim olarak okutulur
      -> her slayt bir parça -> embedding -> indeks.json
  Soru -> hibrit arama (anlam + anahtar kelime) -> en iyi 5 slayt -> Gemini -> cevap + kaynaklar
"""

import json
import math
import re
import threading
from collections import Counter
from pathlib import Path

import numpy as np

import gemini
import slayt
from parcala import temizle
from pdf_oku import pdf_oku

KOK = Path(__file__).resolve().parent   # uvicorn hangi klasörden başlatılırsa başlatılsın
NOTLAR_KLASORU = KOK / "notlar"
INDEKS_DOSYASI = KOK / "indeks.json"
INDEKS_SURUMU = 2          # indeks yapısı değişirse artır, eski indeks baştan kurulur
EN_AZ_KARAKTER = 80        # bundan kısa sayfalar "resimli slayt" sayılır


# ---------------------------------------------------------------- anahtar kelime araması (BM25)

ETKISIZ_KELIMELER = set(
    "ve veya ile bir bu şu o da de ki mi mı mu mü ne nedir neden nasıl için gibi daha en çok "
    "olan olarak ise ya hem kadar sonra önce her ama fakat yani bana beni bunu şunu var yok".split()
)


def kelimelere_ayir(metin):
    """Türkçe'ye uygun küçük harf + basit kök bulma (ilk 5 harf).
    'sınıflar', 'sınıfın', 'sınıfı' -> 'sınıf' gibi ekleri büyük ölçüde temizler."""
    metin = metin.replace("I", "ı").replace("İ", "i").lower()
    kelimeler = re.findall(r"[a-zçğıöşüâîû0-9]+", metin)
    return [k[:5] for k in kelimeler if k not in ETKISIZ_KELIMELER and len(k) > 1]


class BM25:
    """Klasik BM25 sıralama algoritması (Elasticsearch'ün de varsayılanı)."""

    def __init__(self, belgeler, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.frekanslar = [Counter(kelimelere_ayir(metin)) for metin in belgeler]
        self.uzunluklar = np.array([sum(f.values()) for f in self.frekanslar], dtype=np.float32)
        self.ort_uzunluk = float(self.uzunluklar.mean()) if len(belgeler) else 1.0
        belge_sayisi = Counter()
        for f in self.frekanslar:
            belge_sayisi.update(f.keys())
        n = len(belgeler)
        self.idf = {k: math.log(1 + (n - s + 0.5) / (s + 0.5)) for k, s in belge_sayisi.items()}

    def skorla(self, sorgu):
        skorlar = np.zeros(len(self.frekanslar), dtype=np.float32)
        for kelime in set(kelimelere_ayir(sorgu)):
            idf = self.idf.get(kelime)
            if idf is None:
                continue
            for i, f in enumerate(self.frekanslar):
                tf = f.get(kelime, 0)
                if tf:
                    normal = 1 - self.b + self.b * self.uzunluklar[i] / self.ort_uzunluk
                    skorlar[i] += idf * tf * (self.k1 + 1) / (tf + self.k1 * normal)
        return skorlar


def siralamalar(skorlar):
    """Skor dizisini sıra numarasına çevirir (en yüksek skor = 0. sıra)."""
    sira = np.empty(len(skorlar), dtype=np.int64)
    sira[np.argsort(-skorlar, kind="stable")] = np.arange(len(skorlar))
    return sira


# ---------------------------------------------------------------- indeks

class Indeks:
    """Tüm parçaları ve vektörlerini bellekte ve indeks.json'da tutar."""

    def __init__(self):
        self.kilit = threading.RLock()                 # okuma/yazma sırasında veriyi korur
        self.guncelleme_kilidi = threading.Lock()      # aynı anda tek indeksleme çalışsın
        self.parcalar = []          # [{dosya, sayfa, metin, gorsel}]
        self.vektorler = np.zeros((0, gemini.VEKTOR_BOYUTU), dtype=np.float32)
        self.dosya_bilgisi = {}     # dosya adı -> {imza, sayfa_sayisi, parca_sayisi, gorsel_sayisi}
        self.oneriler = {}          # not grubu imzası -> soru önerileri (önbellek)
        self._bm25 = None
        self._yukle()

    # ---------- kaydet / yükle

    def _yukle(self):
        if not INDEKS_DOSYASI.exists():
            return
        try:
            veri = json.loads(INDEKS_DOSYASI.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return
        if veri.get("surum") != INDEKS_SURUMU or veri.get("model") != gemini.EMBEDDING_MODELI:
            return  # eski biçim ya da farklı model: baştan kurulacak
        self.parcalar = veri["parcalar"]
        self.dosya_bilgisi = veri["dosyalar"]
        oneriler = veri.get("oneriler", {})
        self.oneriler = oneriler if isinstance(oneriler, dict) and "imza" not in oneriler else {}
        if self.parcalar:
            self.vektorler = np.array(veri["vektorler"], dtype=np.float32)

    def kaydet(self):
        veri = {
            "surum": INDEKS_SURUMU,
            "model": gemini.EMBEDDING_MODELI,
            "dosyalar": self.dosya_bilgisi,
            "parcalar": self.parcalar,
            "vektorler": self.vektorler.round(5).tolist(),
            "oneriler": self.oneriler,
        }
        gecici = INDEKS_DOSYASI.with_suffix(".tmp")
        gecici.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
        gecici.replace(INDEKS_DOSYASI)  # yarım yazılmış dosya kalmasın

    # ---------- güncelleme

    @staticmethod
    def _imza(yol):
        bilgi = yol.stat()
        return f"{bilgi.st_size}-{int(bilgi.st_mtime)}"

    def notlarin_imzasi(self, dosyalar=None):
        """Seçili notların parmak izi: notlar değişince öneriler de yenilenir."""
        with self.kilit:
            return "|".join(f"{ad}:{b['imza']}" for ad, b in sorted(self.dosya_bilgisi.items())
                            if dosyalar is None or ad in dosyalar)

    @staticmethod
    def pdfleri_bul():
        NOTLAR_KLASORU.mkdir(exist_ok=True)
        # .pdf / .PDF ikisini de kabul et
        return {p.name: p for p in sorted(NOTLAR_KLASORU.iterdir())
                if p.is_file() and p.suffix.lower() == ".pdf"}

    def guncelle(self):
        """notlar/ klasörünü tarar; yeni/değişen PDF'leri ekler, silinenleri çıkarır.
        Uzun süren işler (PDF okuma, Gemini çağrıları) kilit DIŞINDA yapılır,
        böylece indeksleme sürerken sorular cevaplanmaya devam eder."""
        with self.guncelleme_kilidi:
            mevcut = self.pdfleri_bul()
            with self.kilit:
                degisen = [ad for ad, yol in mevcut.items()
                           if self.dosya_bilgisi.get(ad, {}).get("imza") != self._imza(yol)]
                silinen = [ad for ad in self.dosya_bilgisi if ad not in mevcut]
            if not degisen and not silinen:
                return

            yeni = {}
            for ad in degisen:
                try:
                    yeni[ad] = self._dosyayi_isle(mevcut[ad])
                except Exception as e:
                    # Bozuk ya da okunamayan dosya diğerlerini engellemesin; listede hatalı görünsün
                    print(f"[indeks] {ad} işlenemedi -> {e}")
                    yeni[ad] = ([], None, {"imza": None, "sayfa_sayisi": 0, "parca_sayisi": 0,
                                           "gorsel_sayisi": 0, "hata": "Bu PDF okunamadı."})

            with self.kilit:
                cikar = set(degisen) | set(silinen)
                tut = [i for i, p in enumerate(self.parcalar) if p["dosya"] not in cikar]
                self.parcalar = [self.parcalar[i] for i in tut]
                self.vektorler = self.vektorler[tut]
                for ad in cikar:
                    self.dosya_bilgisi.pop(ad, None)
                for ad, (parcalar, vektorler, bilgi) in yeni.items():
                    if parcalar:
                        self.parcalar.extend(parcalar)
                        self.vektorler = np.vstack([self.vektorler, vektorler])
                    self.dosya_bilgisi[ad] = bilgi
                self._bm25 = None
                self.kaydet()

    def _dosyayi_isle(self, yol):
        """Bir PDF'i okur, parçalarını ve vektörlerini döndürür (indeksi değiştirmez)."""
        print(f"[indeks] {yol.name} okunuyor...")
        imza = self._imza(yol)
        sayfalar = pdf_oku(yol)
        parcalar, resimli = [], []

        for s in sayfalar:
            metin = temizle(s["metin"])
            if len(metin) >= EN_AZ_KARAKTER:
                parcalar.append({"dosya": yol.name, "sayfa": s["sayfa"], "metin": metin, "gorsel": False})
            else:
                resimli.append(s["sayfa"])

        # Yazısı az olan slaytları resim olarak Gemini'ye okut
        okunamayan = []
        if resimli:
            print(f"[indeks] {len(resimli)} resimli slayt yapay zekaya okutuluyor...")
            resimler = [(no, slayt.sayfa_resmi(yol, no, genislik=1024)) for no in resimli]
            aciklamalar, okunamayan = gemini.gorselleri_oku(resimler)
            for no, aciklama in aciklamalar.items():
                if no in resimli:
                    parcalar.append({"dosya": yol.name, "sayfa": no, "metin": aciklama, "gorsel": True})

        parcalar.sort(key=lambda p: p["sayfa"])
        vektorler = None
        if parcalar:
            # Embedding'e dosya adını da katıyoruz, "3. hafta notlarında ne vardı" gibi sorular için
            girdiler = [f"{p['dosya']} - sayfa {p['sayfa']}\n{p['metin']}" for p in parcalar]
            vektorler = gemini.embedding_al(girdiler, "RETRIEVAL_DOCUMENT")

        bilgi = {
            # Bazı resimli slaytlar okunamadıysa (ör. kota) imza kaydedilmez: sonraki güncellemede tekrar denenir
            "imza": None if okunamayan else imza,
            "sayfa_sayisi": len(sayfalar),
            "parca_sayisi": len(parcalar),
            "gorsel_sayisi": sum(p["gorsel"] for p in parcalar),
        }
        if okunamayan:
            bilgi["uyari"] = f"{len(okunamayan)} resimli slayt okunamadı, sonra tekrar denenecek."
        print(f"[indeks] {yol.name}: {len(sayfalar)} sayfa, {len(parcalar)} parça hazır")
        return parcalar, vektorler, bilgi

    # ---------- sorgular

    def belgeler(self):
        with self.kilit:
            return [{"ad": ad, **{k: v for k, v in b.items() if k != "imza"}}
                    for ad, b in sorted(self.dosya_bilgisi.items())]

    def bm25(self):
        if self._bm25 is None:
            self._bm25 = BM25([f"{p['dosya']} {p['metin']}" for p in self.parcalar])
        return self._bm25

    def ara(self, sorgu, k=5, dosyalar=None, yontem="hibrit", soru_vektoru=None):
        """Sorguya en alakalı k parçayı döndürür.
        yontem: 'vektor' (anlam), 'bm25' (anahtar kelime) ya da 'hibrit' (ikisinin birleşimi)."""
        # Soru vektörü (API çağrısı) kilidin dışında alınır
        if soru_vektoru is None and yontem != "bm25" and self.parcalar:
            soru_vektoru = gemini.embedding_al([sorgu], "RETRIEVAL_QUERY")[0]

        with self.kilit:
            adaylar = np.array([i for i, p in enumerate(self.parcalar)
                                if dosyalar is None or p["dosya"] in dosyalar], dtype=np.int64)
            if not len(adaylar):
                return []

            benzerlik = self.vektorler[adaylar] @ soru_vektoru if soru_vektoru is not None else None
            anahtar = self.bm25().skorla(sorgu)[adaylar] if yontem != "vektor" else None

            if yontem == "vektor":
                skor = benzerlik
            elif yontem == "bm25":
                skor = anahtar
            else:
                # Reciprocal Rank Fusion: iki listedeki sıralamaları birleştirir.
                # Sadece kelime eşleşmesi olan parçalar BM25'ten puan alır.
                skor = 1 / (60 + siralamalar(benzerlik))
                skor = skor + np.where(anahtar > 0, 1 / (60 + siralamalar(anahtar)), 0)

            en_iyiler = adaylar[np.argsort(-skor, kind="stable")[:k]]
            sonuc = []
            for i in en_iyiler:
                parca = dict(self.parcalar[i])
                if soru_vektoru is not None:
                    parca["skor"] = round(float(self.vektorler[i] @ soru_vektoru), 3)
                sonuc.append(parca)
            return sonuc

    def dosyanin_parcalari(self, dosyalar=None):
        """dosyalar: None = tüm notlar; tek bir ad ya da ad listesi = sadece onlar."""
        if isinstance(dosyalar, str):
            dosyalar = {dosyalar}
        with self.kilit:
            return [dict(p) for p in self.parcalar if dosyalar is None or p["dosya"] in dosyalar]


# ---------------------------------------------------------------- cevap üretme

SISTEM_TALIMATI = """Sen bir üniversite öğrencisine kendi ders notları üzerinden yardım eden bir asistansın.
Kurallar:
- SADECE verilen kaynaklardaki bilgilere dayanarak cevap ver.
- Kullandığın her bilginin sonuna kaynağını köşeli parantezle yaz, örnek: [1] veya [2][3].
- Kaynaklarda cevap yoksa bunu açıkça söyle ("Notlarında bu konu geçmiyor") ve tahmin yürütme.
- Türkçe, sade ve öğretici yaz. Gerekirse madde işaretleri ve kod blokları kullan.
- Önce doğrudan cevap ver, sonra gerekirse kısa bir açıklama veya örnek ekle."""


def kaynaklari_bicimle(kaynaklar):
    return "\n\n".join(
        f"[{i}] ({k['dosya']}, sayfa {k['sayfa']}{', görsel slayt' if k.get('gorsel') else ''})\n{k['metin']}"
        for i, k in enumerate(kaynaklar, start=1)
    )


def cevapla(indeks, soru, gecmis=None, dosyalar=None):
    """Önce kaynakları, sonra cevabı parça parça veren bir üreteç (generator).
    dosyalar: None = tüm notlar, liste = sadece bu sohbetin notları."""
    gecmis = gecmis or []
    dosyalar = set(dosyalar) if dosyalar is not None else None

    # Takip soruları ("örnek verir misin?") için önceki soruyu da aramaya kat
    onceki = [m["icerik"] for m in gecmis if m.get("rol") == "kullanici"][-1:]
    kaynaklar = indeks.ara(" ".join(onceki + [soru]), k=5, dosyalar=dosyalar) if dosyalar != set() else []
    yield {"tur": "kaynaklar", "kaynaklar": kaynaklar}

    if not kaynaklar:
        mesaj = ("Bu sohbete henüz not eklemedin. Soldan bir PDF yükleyerek başla."
                 if not dosyalar else "Seçtiğin notlarda aranabilecek içerik bulunamadı.")
        yield {"tur": "metin", "metin": mesaj}
        return

    sohbet = "\n".join(
        f"{'Öğrenci' if m['rol'] == 'kullanici' else 'Asistan'}: {m['icerik'][:1500]}"
        for m in gecmis[-6:]
    )
    istem = (
        f"KAYNAKLAR:\n{kaynaklari_bicimle(kaynaklar)}\n\n"
        + (f"ÖNCEKİ KONUŞMA:\n{sohbet}\n\n" if sohbet else "")
        + f"SORU: {soru}"
    )
    for parca in gemini.akis(istem, system_instruction=SISTEM_TALIMATI, temperature=0.3):
        yield {"tur": "metin", "metin": parca}
