import re
from pdf_oku import klasoru_oku


def temizle(metin):
    metin = re.sub(r"Copyright ©.*", "", metin)
    metin = re.sub(r"^\s*\d+\s*$", "", metin, flags=re.MULTILINE)
    metin = re.sub(r"[ \t]+", " ", metin)
    metin = re.sub(r"\n\s*\n+", "\n", metin)
    return metin.strip()


def parcala(sayfalar, en_az_karakter=80):
    parcalar = []

    for sayfa in sayfalar:
        metin = temizle(sayfa["metin"])

        if len(metin) < en_az_karakter:
            continue

        parcalar.append({
            "dosya": sayfa["dosya"],
            "sayfa": sayfa["sayfa"],
            "metin": metin,
        })

    return parcalar


if __name__ == "__main__":
    sayfalar = klasoru_oku("notlar")
    parcalar = parcala(sayfalar)

    print(f"\n{len(sayfalar)} sayfadan {len(parcalar)} parça çıktı\n")

    print("=== ATILAN SAYFALAR ===")
    for sayfa in sayfalar:
        metin = temizle(sayfa["metin"])
        if len(metin) < 80:
            tek_satir = metin.replace("\n", " | ")
            print(f"{sayfa['dosya']} s.{sayfa['sayfa']}: {tek_satir}")
