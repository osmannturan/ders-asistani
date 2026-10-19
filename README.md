# 📚 Ders Asistanı

> **EN:** A RAG-based study assistant. Upload your lecture-note PDFs and chat with them: answers are
> grounded only in your notes, every claim links to the exact slide, and image-only slides are read
> with a vision model. Also generates summaries, quizzes and flashcards. Built with FastAPI, Gemini,
> hybrid search (embeddings + BM25) and vanilla JS.

Ders notlarını (PDF) yüklediğin, onlara ChatGPT tarzı soru sorduğun bir web uygulaması.
Cevaplar **sadece senin notlarından** üretilir ve her bilginin hangi PDF'in hangi slaytından geldiği gösterilir.
Kaynağa tıklayınca slaytın kendisi açılır.

## Özellikler

- **Notlarından cevap:** Cevap kelime kelime akar, içindeki her bilgi tıklanabilir bir kaynak numarasıyla işaretlenir.
- **Resimli slaytları da okur:** Yazısı az olan, şema ya da görselden oluşan slaytlar Gemini'ye resim olarak okutulup metne dökülür.
- **Hibrit arama:** Anlam araması (embedding) ile anahtar kelime araması (BM25) birleştirilir.
- **Ders filtresi:** Sadece seçtiğin dersin notlarında arama yapabilirsin.
- **Çalışma araçları:**
  - **Özet:** Ana fikir, kavramlar, önemli noktalar ve olası sınav soruları. Markdown olarak indirilebilir.
  - **Quiz:** Çoktan seçmeli sorular, açıklama ve kaynak slaytla birlikte.
  - **Flash kartlar:** Çevrilebilir kartlar, "biliyorum / tekrar sor" ile tekrar sistemi.
- **Kişiye özel soru önerileri:** Notlar analiz edilip onlarla cevaplanabilecek sorular önerilir.
- **Sohbet geçmişi:** Sohbetler tarayıcıda saklanır, soldan eskilere dönebilirsin.
- **Ölçülebilir kalite:** `degerlendir.py` ile arama doğruluğu rakamla ölçülür.

## Nasıl çalışıyor? (RAG)

```
İNDEKSLEME
PDF ─► sayfa metni ─► temizleme ─┬─► yazılı slayt ───────────────────┐
                                 └─► resimli slayt ─► Gemini (görüntü) ┴─► embedding ─► indeks.json

SORU
Soru ─► vektör araması ─┐
     └► BM25 araması ───┴─► RRF ile birleştir ─► en iyi 5 slayt ─► Gemini ─► cevap + kaynaklar
```

| Dosya | Görevi |
|---|---|
| `pdf_oku.py` | PDF'leri sayfa sayfa okur |
| `parcala.py` | Metni temizler (copyright satırları, sayfa numaraları, boşluklar) |
| `slayt.py` | PDF sayfalarını resme çevirir (yapay zekaya göstermek ve arayüzde önizleme için) |
| `gemini.py` | Gemini API: embedding, metin üretme, akış, görsel okuma, hata durumunda yeniden deneme |
| `rag.py` | İndeks, BM25, hibrit arama, cevap üretme |
| `araclar.py` | Soru önerileri, quiz, flash kart, özet |
| `app.py` | FastAPI sunucusu (API uçları) |
| `degerlendir.py` | Arama kalitesi ölçümü |
| `static/` | Arayüz (HTML / CSS / JavaScript) |

## Kurulum

Python 3.10 veya üstü gerekir.

```bash
git clone https://github.com/oseturan/ders-asistani.git
cd ders-asistani
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # içine Gemini API anahtarını yaz
uvicorn app:app --reload
```

Tarayıcıda: http://127.0.0.1:8000

Gemini API anahtarını ücretsiz olarak https://aistudio.google.com adresinden alabilirsin.

### Hızlıca dene

Elinde ders notu yoksa `ornek/veri-yapilari-yigin-ve-kuyruk.pdf` dosyasını yükleyebilirsin.
Bu örnek not proje için sıfırdan hazırlandı (yığın ve kuyruk veri yapıları). İçinde yazılı slaytların
yanında sadece şemadan oluşan slaytlar da var, böylece resimli slayt okuma özelliğini de görebilirsin.

## Değerlendirme

```bash
python degerlendir.py              # 30 soruluk test seti üretir ve ölçer
python degerlendir.py --yeni       # test setini baştan üretir
```

Notlardan rastgele slaytlar seçilir ve Gemini her biri için bir soru yazar. Sonra her soru
üç yöntemle aranır ve sorunun üretildiği slaytın kaçıncı sırada bulunduğuna bakılır.

- **Hit@k:** Doğru slayt ilk k sonuç içinde mi?
- **MRR:** Doğru slaytın sırasının tersinin ortalaması (1. sıra = 1, 2. sıra = 0.5 ...)

Sonuçlar `degerlendirme/sonuclar.md` dosyasına yazılır. Bu klasör senin notlarından üretilen
soruları içerdiği için `.gitignore` içindedir; README'ye sadece sonuç tablosunu koyman yeterli.

## Gizlilik ve telif hakları

- **Ders notları:** Slaytların telif hakkı hocana veya yayıncıya aittir. `notlar/` klasörü ve
  notlardan üretilen dosyalar (`indeks.json`, `.onbellek/`) `.gitignore` içindedir, GitHub'a yüklenmez.
  Başkasının slaytlarını herkese açık bir yerde paylaşma.
- **Gemini API:** Yüklediğin notların içeriği işlenmek üzere Google'a gönderilir. Ücretsiz kullanımda
  Google bu içerikleri ürünlerini geliştirmek için kullanabilir ve insan değerlendiriciler okuyabilir.
  Gizli ya da kişisel bilgi içeren belgeler yükleme. Gemini API'yi kullanmak için 18 yaşını doldurmuş
  olmak gerekir. Ayrıntılar: [Gemini API Ek Hizmet Şartları](https://ai.google.dev/gemini-api/terms)
- **API anahtarı:** `.env` dosyasında durur ve `.gitignore` içindedir. Anahtarını kimseyle paylaşma.
  Sızdığını düşünürsen AI Studio'dan silip yenisini oluştur.
- **Sohbet geçmişi:** Sadece senin tarayıcında saklanır (localStorage), sunucuya kaydedilmez.

## Kullanılan açık kaynak yazılımlar

Tüm bağımlılıklar ticari kullanıma da izin veren serbest lisanslara sahiptir.

| Yazılım | Lisans |
|---|---|
| FastAPI, python-multipart | MIT, Apache-2.0 |
| Uvicorn, pypdf, python-dotenv, NumPy | BSD-3-Clause |
| pypdfium2 (PDFium) | Apache-2.0 / BSD-3-Clause |
| Pillow | MIT-CMU (HPND) |
| google-genai | Apache-2.0 |
| marked | MIT |
| DOMPurify | Apache-2.0 / MPL-2.0 |
| Fraunces, Inter, JetBrains Mono yazı tipleri | SIL Open Font License 1.1 |

PDF'leri resme çevirmek için PyMuPDF yerine bilerek **pypdfium2** seçildi: PyMuPDF'in AGPL lisansı,
projeyi paylaşırken tüm kodun AGPL ile açılmasını gerektirebilir.

## Lisans

[MIT](LICENSE)

## Bilinen sınırlamalar

- Her slayt tek parça olarak indekslenir. Uzun metin sayfaları (kitap gibi PDF'ler) için ileride
  sayfa içi bölme eklenebilir.
- Taranmış (tamamen resim olan) uzun PDF'lerde resim okuma, sayfa sayısı kadar API kullanır.
- BM25 için Türkçe kök bulma basit tutuldu (kelimenin ilk 5 harfi).
