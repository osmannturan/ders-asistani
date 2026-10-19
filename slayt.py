"""
PDF sayfalarını resme (JPEG) çevirir.
- Yapay zekanın resimli slaytları "görebilmesi" için
- Arayüzde kaynağın gerçek slaytını gösterebilmek için
"""

import io
import threading
from pathlib import Path

import pypdfium2 as pdfium

ONBELLEK = Path(__file__).resolve().parent / ".onbellek" / "slaytlar"
_kilit = threading.Lock()  # PDFium aynı anda tek iş parçacığından kullanılmalı


def sayfa_resmi(pdf_yolu, sayfa_no, genislik=1280, kalite=82):
    """PDF'in istenen sayfasını JPEG bayt olarak döndürür (sayfa_no 1'den başlar)."""
    with _kilit:
        pdf = pdfium.PdfDocument(str(pdf_yolu))
        try:
            sayfa = pdf[sayfa_no - 1]
            olcek = genislik / sayfa.get_width()
            resim = sayfa.render(scale=olcek).to_pil().convert("RGB")
        finally:
            pdf.close()

    tampon = io.BytesIO()
    resim.save(tampon, format="JPEG", quality=kalite, optimize=True)
    return tampon.getvalue()


def onbellekli_sayfa_resmi(pdf_yolu, sayfa_no):
    """Aynı slayt tekrar istenirse yeniden çizmeden diskten verir."""
    pdf_yolu = Path(pdf_yolu)
    imza = int(pdf_yolu.stat().st_mtime)
    dosya = ONBELLEK / f"{pdf_yolu.stem}-{imza}-{sayfa_no}.jpg"
    if not dosya.exists():
        ONBELLEK.mkdir(parents=True, exist_ok=True)
        dosya.write_bytes(sayfa_resmi(pdf_yolu, sayfa_no))
    return dosya


def sayfa_sayisi(pdf_yolu):
    with _kilit:
        pdf = pdfium.PdfDocument(str(pdf_yolu))
        try:
            return len(pdf)
        finally:
            pdf.close()
