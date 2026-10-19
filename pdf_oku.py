from pathlib import Path
from pypdf import PdfReader


def pdf_oku(dosya_yolu):
    reader = PdfReader(dosya_yolu)
    sayfalar = []

    for numara, sayfa in enumerate(reader.pages, start=1):
        metin = sayfa.extract_text() or ""
        sayfalar.append({
            "dosya": Path(dosya_yolu).name,
            "sayfa": numara,
            "metin": metin,
        })

    return sayfalar


def klasoru_oku(klasor):
    tum_sayfalar = []

    for pdf in sorted(Path(klasor).glob("*.pdf")):
        sayfalar = pdf_oku(pdf)
        print(f"{pdf.name}: {len(sayfalar)} sayfa")
        tum_sayfalar.extend(sayfalar)

    return tum_sayfalar


if __name__ == "__main__":
    sonuc = klasoru_oku("notlar")
    print("Toplam:", len(sonuc), "sayfa")