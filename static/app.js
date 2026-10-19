// =====================================================================
// Ders Asistanı - arayüz
// =====================================================================

const $ = (id) => document.getElementById(id);
const akis = $("akis");
const soruKutusu = $("soru");
const gonderDugme = $("gonder");

let belgeListesi = [];
let mesgul = false;

// ================== Yardımcılar ==================

function el(etiket, sinif, metin) {
  const e = document.createElement(etiket);
  if (sinif) e.className = sinif;
  if (metin !== undefined) e.textContent = metin;
  return e;
}

function svg(yol, boyut = 16) {
  const kap = document.createElement("span");
  kap.innerHTML = `<svg viewBox="0 0 24 24" width="${boyut}" height="${boyut}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${yol}</svg>`;
  return kap.firstChild;
}

const IKON = {
  kopyala: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
  tamam: '<path d="M5 12l5 5L20 7"/>',
  indir: '<path d="M12 4v12M7 11l5 5 5-5M5 20h14"/>',
  sil: '<path d="M6 6l12 12M18 6 6 18"/>',
  yenile: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
};

const dersAdi = (dosya) => (dosya || "").replace(/\.pdf$/i, "");

function bildir(mesaj, basari = false) {
  const b = $("bildirim");
  b.textContent = mesaj;
  b.classList.toggle("basari", basari);
  b.classList.add("goster");
  clearTimeout(bildir.zaman);
  bildir.zaman = setTimeout(() => b.classList.remove("goster"), 4000);
}

async function api(yol, secenekler = {}) {
  let cevap;
  try {
    cevap = await fetch(yol, secenekler);
  } catch {
    throw new Error("Sunucuya ulaşılamadı. Terminalde uvicorn çalışıyor mu?");
  }
  const veri = await cevap.json().catch(() => ({}));
  if (!cevap.ok) throw new Error(veri.detail || "Bir şeyler ters gitti.");
  return veri;
}

const jsonIstek = (veri) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(veri),
});

// Sunucudan gelen satır satır JSON akışını okur
async function* akisiOku(yol, veri) {
  let cevap;
  try {
    cevap = await fetch(yol, jsonIstek(veri));
  } catch {
    throw new Error("Sunucuya ulaşılamadı. Terminalde uvicorn çalışıyor mu?");
  }
  if (!cevap.ok) {
    const hata = await cevap.json().catch(() => ({}));
    throw new Error(hata.detail || "Bir şeyler ters gitti.");
  }
  const okuyucu = cevap.body.getReader();
  const cozucu = new TextDecoder();
  let tampon = "";
  while (true) {
    const { value, done } = await okuyucu.read();
    if (done) break;
    tampon += cozucu.decode(value, { stream: true });
    const satirlar = tampon.split("\n");
    tampon = satirlar.pop();
    for (const satir of satirlar) if (satir.trim()) yield JSON.parse(satir);
  }
  if (tampon.trim()) yield JSON.parse(tampon);
}

function asagiKaydir(zorla = false) {
  const altta = akis.scrollHeight - akis.scrollTop - akis.clientHeight < 120;
  if (zorla || altta) akis.scrollTop = akis.scrollHeight;
}

// ================== Sohbet kaydı (tarayıcıda saklanır) ==================
// Her sohbetin kendi notları var: {id, baslik, zaman, notlar: [pdf adları], ogeler: [...]}
// PDF'lerin kendisi sunucuda tek klasörde durur; aynı PDF birden çok sohbette kullanılabilir.

const DEPO_ANAHTARI = "ders-asistani:sohbetler";
const YENI_BASLIK = "Yeni sohbet";
let sohbetler = [];
let aktif = yeniSohbetNesnesi();

function yeniSohbetNesnesi() {
  return {
    id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
    baslik: YENI_BASLIK,
    zaman: Date.now(),
    notlar: [],
    ogeler: [],
  };
}

function depoOku() {
  try {
    const liste = JSON.parse(localStorage.getItem(DEPO_ANAHTARI)) || [];
    // Eski sürümden kalan sohbetlerde not listesi yok: o anki tüm notları kullanıyorlardı
    for (const s of liste) if (!Array.isArray(s.notlar)) s.notlar = "hepsi";
    return liste;
  } catch {
    return [];
  }
}

// Kaynakların slayt metinleri kayda yazılmaz (yer kaplamasın); açılınca sunucudan çekilir
function kayitIcinSadelestir(anahtar, deger) {
  if (anahtar === "metin" && this && this.dosya !== undefined && this.sayfa !== undefined) return undefined;
  return deger;
}

function depoYaz() {
  let liste = sohbetler.slice(0, 50);
  while (true) {
    try {
      localStorage.setItem(DEPO_ANAHTARI, JSON.stringify(liste, kayitIcinSadelestir));
      return;
    } catch {
      // Depolama doluysa en eski sohbeti çıkarıp tekrar dene
      if (liste.length <= 1) {
        if (!depoYaz.uyarildi) bildir("Sohbet geçmişi kaydedilemedi (tarayıcı depolaması dolu ya da kapalı).");
        depoYaz.uyarildi = true;
        return;
      }
      liste = liste.slice(0, -1);
    }
  }
}

// Sohbeti listenin en üstüne alıp kaydeder (ilk mesajda ya da ilk not eklenince listeye girer)
function sohbetiKaydet(sohbet = aktif) {
  sohbet.zaman = Date.now();
  sohbetler = [sohbet, ...sohbetler.filter((s) => s !== sohbet)];
  depoYaz();
  sohbetListesiniCiz();
}

function ogeEkle(oge, baslik, sohbet = aktif) {
  if (sohbet.baslik === YENI_BASLIK && baslik) sohbet.baslik = baslik.slice(0, 60);
  sohbet.ogeler.push(oge);
  sohbetiKaydet(sohbet);
}

function apiGecmisi() {
  return aktif.ogeler
    .filter((o) => (o.tip === "kullanici" && !o.arac) || (o.tip === "asistan" && !o.ozet))
    .slice(-6)
    .map((o) => ({ rol: o.tip, icerik: o.metin }));
}

function sohbetListesiniCiz() {
  const liste = $("sohbetler");
  liste.innerHTML = "";
  $("gecmisBaslik").hidden = !sohbetler.length;
  for (const s of sohbetler) {
    const li = el("li", s === aktif ? "aktif" : "");
    const dugme = el("button", "sohbet-ac", s.baslik);
    dugme.title = s.baslik;
    dugme.onclick = () => sohbetAc(s);
    const sil = el("button", "sohbet-sil");
    sil.title = "Sohbeti sil";
    sil.append(svg(IKON.sil, 14));
    sil.onclick = () => sohbetSil(s);
    li.append(dugme, sil);
    liste.append(li);
  }
}

function sohbetAc(s) {
  if (mesgul || yukleniyor) return bildir("İşlem bitince sohbet değiştirebilirsin.");
  aktif = s;
  if (s.ogeler.length) {
    akis.innerHTML = "";
    for (const oge of s.ogeler) ogeyiCiz(oge);
  } else {
    bosEkraniGoster();
  }
  notlariGoster();
  sohbetListesiniCiz();
  panelleriKapat();
  asagiKaydir(true);
}

async function sohbetSil(s) {
  if (s === aktif && (mesgul || yukleniyor)) return bildir("İşlem bitince bu sohbeti silebilirsin.");
  const notlar = Array.isArray(s.notlar) ? s.notlar : [];
  if (notlar.length && !confirm(`"${s.baslik}" sohbeti ve bu sohbete eklediğin notlar silinsin mi?`)) return;
  sohbetler = sohbetler.filter((x) => x !== s);
  depoYaz();
  if (s === aktif) yeniSohbet();
  else sohbetListesiniCiz();
  // Başka hiçbir sohbetin kullanmadığı notları sunucudan da sil
  for (const ad of notlar) await sahipsizseSil(ad);
}

function yeniSohbet() {
  if (mesgul || yukleniyor) return bildir("İşlem bitince yeni sohbet açabilirsin.");
  aktif = yeniSohbetNesnesi();
  bosEkraniGoster(true); // yeni sohbette öneriler de yepyeni olsun
  notlariGoster();
  sohbetListesiniCiz();
  panelleriKapat();
  soruKutusu.focus();
}

// ================== Boş ekran ve öneriler ==================

function bosEkraniGoster(taze = false) {
  akis.innerHTML = "";
  const bos = el("div", "bos");
  bos.id = "bos";
  bos.append(el("h2", null, "Notlarına ne sormak istersin?"));
  const oneriler = el("div", "oneriler");
  oneriler.id = "oneriler";
  oneriler.onclick = (e) => {
    const d = e.target.closest("button");
    if (d) soruSor(d.textContent);
  };
  const yenile = el("button", "yenile-oneri");
  yenile.id = "yenileOneri";
  yenile.hidden = true;
  yenile.append(svg(IKON.yenile, 15), document.createTextNode("Başka öneriler"));
  yenile.onclick = () => onerileriYukle(true);
  bos.append(oneriler, yenile);
  akis.append(bos);
  onerileriYukle(taze);
}

async function onerileriYukle(yenile = false) {
  const kutu = $("oneriler");
  const dugme = $("yenileOneri");
  if (!kutu) return; // sohbet başladıysa öneri alanı yok
  const sohbet = aktif;
  const notlar = aktifNotlar();
  dugme.hidden = true; // buton sadece öneriler gelince görünsün

  if (!notlar.length) {
    kutu.innerHTML = "";
    kutu.append(el("p", "ipucu", "Başlamak için bir ders notu PDF'i yükle, sana özel sorular önereyim."));
    return;
  }

  if (!kutu.children.length || yenile || kutu.querySelector(".ipucu")) {
    kutu.innerHTML = '<div class="iskelet"></div>'.repeat(4);
  }
  try {
    const sorular = await api("/api/oneriler", jsonIstek({ dosyalar: notlar, yenile }));
    if (!$("oneriler") || sohbet !== aktif) return; // bu arada sohbet değiştiyse eski cevabı gösterme
    kutu.innerHTML = "";
    for (const soru of sorular) kutu.append(el("button", null, soru));
    dugme.hidden = !sorular.length;
  } catch (e) {
    if (sohbet !== aktif) return;
    kutu.innerHTML = "";
    if (yenile) bildir(e.message);
  }
}

function bosEkraniGizle() {
  const bos = $("bos");
  if (bos) bos.remove();
}

// ================== Notlar ==================

let yukleniyor = false;

// Bu sohbete eklenmiş ve sunucuda hâlâ duran notlar
function aktifNotlar() {
  return aktif.notlar.filter((ad) => belgeListesi.some((b) => b.ad === ad));
}

function belgeleriGoster(belgeler) {
  belgeListesi = belgeler;
  // Eski sürümden kalan sohbetler o anki tüm notları kullanıyordu
  let degisti = false;
  for (const s of sohbetler) {
    if (s.notlar === "hepsi") {
      s.notlar = belgeler.map((b) => b.ad);
      degisti = true;
    }
  }
  if (degisti) depoYaz();
  notlariGoster();
}

function notlariGoster() {
  const notlar = belgeListesi.filter((b) => aktif.notlar.includes(b.ad));
  const liste = $("belgeler");
  liste.innerHTML = "";

  if (!notlar.length) liste.append(el("li", "bos-not", "Bu sohbette not yok. Yukarıdan PDF yükle."));

  for (const b of notlar) {
    const li = el("li");
    const bilgi = el("div", "belge-bilgi");
    let alt = `${b.sayfa_sayisi} sayfa`;
    if (b.gorsel_sayisi) alt += ` · ${b.gorsel_sayisi} görsel`;
    const altSatir = el("div", "belge-alt", alt);
    if (b.gorsel_sayisi) altSatir.title = `${b.gorsel_sayisi} resimli slayt yapay zekayla okundu`;
    if (b.hata || b.uyari) {
      altSatir.textContent = b.hata || `${alt} · eksik`;
      altSatir.title = b.hata || b.uyari;
      altSatir.classList.add("uyari");
    }
    bilgi.append(el("div", "belge-ad", dersAdi(b.ad)), altSatir);
    const sil = el("button", "belge-sil");
    sil.title = "Notu bu sohbetten kaldır";
    sil.append(svg(IKON.sil, 15));
    sil.onclick = () => belgeSil(b.ad);
    li.append(el("div", "belge-ikon", "PDF"), bilgi, sil);
    liste.append(li);
  }

  // Ders seçim kutuları sadece bu sohbetin notlarını gösterir
  for (const id of ["aracDosya", "kapsam"]) {
    const secim = $(id);
    const onceki = secim.value;
    secim.innerHTML = '<option value="">Tüm notlar</option>';
    for (const b of notlar) {
      const opt = el("option", null, dersAdi(b.ad));
      opt.value = b.ad;
      secim.append(opt);
    }
    secim.value = notlar.some((b) => b.ad === onceki) ? onceki : "";
  }
  kapsamGenisligi();
}

async function belgeleriYukle() {
  try {
    belgeleriGoster(await api("/api/belgeler"));
  } catch (e) {
    bildir(e.message);
  }
}

async function dosyalariGonder(dosyalar) {
  if (yukleniyor) return;
  const pdfler = [...dosyalar].filter((d) => d.name.toLowerCase().endsWith(".pdf"));
  if (!pdfler.length) return bildir("Sadece PDF dosyaları yükleyebilirsin.");

  const form = new FormData();
  pdfler.forEach((d) => form.append("dosyalar", d));
  const hedef = aktif; // notlar yüklemenin başladığı sohbete eklenir

  const birak = $("birak");
  const yazi = birak.querySelector("span");
  const eskiYazi = yazi.innerHTML;
  yukleniyor = true;
  birak.classList.add("yukleniyor");
  yazi.innerHTML = "<strong>Notlar işleniyor…</strong><br>resimli slaytlar okunuyor, biraz sürebilir";

  try {
    const belgeler = await api("/api/yukle", { method: "POST", body: form });
    for (const d of pdfler) if (!hedef.notlar.includes(d.name)) hedef.notlar.push(d.name);
    belgeleriGoster(belgeler);
    basligiGuncelle(hedef);
    bildir(`${pdfler.length} not eklendi`, true);
    onerileriYukle(true);
  } catch (e) {
    bildir(e.message);
    belgeleriYukle();
  } finally {
    yukleniyor = false;
    birak.classList.remove("yukleniyor");
    yazi.innerHTML = eskiYazi;
  }
}

// Notu sadece bu sohbetten çıkarır; başka sohbet kullanmıyorsa dosyayı da siler
async function belgeSil(ad) {
  if (!confirm(`"${dersAdi(ad)}" bu sohbetten kaldırılsın mı?`)) return;
  aktif.notlar = aktif.notlar.filter((x) => x !== ad);
  if (sohbetler.includes(aktif)) {
    if (aktifNotlar().length) basligiGuncelle(aktif);
    else sohbetiKaydet();
  }
  notlariGoster();
  onerileriYukle(true);
  await sahipsizseSil(ad);
}

// Sohbetin adını notların içeriğine göre koyar. Yapay zeka cevap verene kadar dosya adları görünür.
async function basligiGuncelle(sohbet) {
  const notlar = sohbet.notlar.filter((ad) => belgeListesi.some((b) => b.ad === ad && !b.hata));
  if (!notlar.length) return sohbetiKaydet(sohbet);

  const gecici = notlar.map(dersAdi).join(", ").slice(0, 60);
  if (sohbet.baslikKaynagi !== "not" || sohbet.baslik === YENI_BASLIK) sohbet.baslik = gecici;
  sohbet.baslikKaynagi = "not";
  sohbetiKaydet(sohbet);

  const notDurumu = sohbet.notlar.join("|");
  try {
    const { baslik } = await api("/api/baslik", jsonIstek({ dosyalar: notlar }));
    // Bu arada sohbetin notları değiştiyse eski başlığı yazma
    if (baslik && sohbet.notlar.join("|") === notDurumu) {
      sohbet.baslik = baslik;
      if (sohbetler.includes(sohbet)) {
        depoYaz();
        sohbetListesiniCiz();
      }
    }
  } catch {
    // Başlık üretilemezse dosya adları kalır, sorun değil
  }
}

async function sahipsizseSil(ad) {
  const kullanan = sohbetler.some((s) => Array.isArray(s.notlar) && s.notlar.includes(ad)) || aktif.notlar.includes(ad);
  if (kullanan || !belgeListesi.some((b) => b.ad === ad)) return;
  try {
    belgeleriGoster(await api(`/api/belgeler/${encodeURIComponent(ad)}`, { method: "DELETE" }));
  } catch (e) {
    bildir(e.message);
  }
}

// ================== Kaynaklar ==================

function kaynakAc(k) {
  $("kpDosya").textContent = dersAdi(k.dosya);
  $("kpSayfa").textContent = `Sayfa ${k.sayfa}`;
  const adres = `/api/slayt/${encodeURIComponent(k.dosya)}/${k.sayfa}`;
  const resim = $("kpResim");
  resim.parentElement.hidden = false;
  resim.onerror = () => (resim.parentElement.hidden = true); // not silindiyse resmi gizle
  resim.src = adres;
  $("kpResimBag").href = adres;
  $("kpEtiket").textContent = k.gorsel
    ? "Bu slayt görsel ağırlıklı, aşağıdaki metin yapay zekanın slayttan okuduğu içerik."
    : "Slaytın metni";
  const metinKutusu = $("kpMetin");
  metinKutusu.textContent = k.metin || "Yükleniyor…";
  if (!k.metin) {
    api(`/api/parca/${encodeURIComponent(k.dosya)}/${k.sayfa}`)
      .then((p) => {
        k.metin = p.metin;
        k.gorsel = p.gorsel;
        if ($("kpDosya").textContent === dersAdi(k.dosya) && $("kpSayfa").textContent === `Sayfa ${k.sayfa}`) {
          metinKutusu.textContent = p.metin;
        }
      })
      .catch(() => (metinKutusu.textContent = "Bu slaytın metni artık notlarında yok."));
  }
  $("kaynakPanel").classList.add("acik");
  $("perde").classList.add("acik");
}

function panelleriKapat() {
  $("kaynakPanel").classList.remove("acik");
  $("kenar").classList.remove("acik");
  $("perde").classList.remove("acik");
}

function kaynakCipi(k, numara) {
  const cip = el("button", "kaynak-cip");
  if (numara) cip.append(el("b", null, String(numara)));
  cip.append(document.createTextNode(`${dersAdi(k.dosya)} · s.${k.sayfa}`));
  cip.onclick = () => kaynakAc(k);
  return cip;
}

const atifNumaralari = (metin) => new Set([...metin.matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1])));

// Kayıtta yer kaplamasın diye metinde atıf yapılmayan kaynakları boşaltır (numaralar korunur)
function kaynaklariSadelestir(metin, kaynaklar) {
  const atiflar = atifNumaralari(metin);
  if (!atiflar.size) return kaynaklar.slice(0, 8);
  return kaynaklar.map((k, i) => (atiflar.has(i + 1) ? k : null));
}

// Metindeki [1], [2] gibi atıfları tıklanabilir rozetlere çevirir (kod bloklarına dokunmaz)
function atiflariBagla(kok, kaynaklar) {
  const yuruyucu = document.createTreeWalker(kok, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (n.parentElement.closest("code, pre") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  const dugumler = [];
  while (yuruyucu.nextNode()) dugumler.push(yuruyucu.currentNode);

  for (const dugum of dugumler) {
    const parcalar = dugum.textContent.split(/(\[\d+\])/);
    if (parcalar.length === 1) continue;
    const parca = document.createDocumentFragment();
    for (const p of parcalar) {
      const eslesme = p.match(/^\[(\d+)\]$/);
      const k = eslesme && kaynaklar[Number(eslesme[1]) - 1];
      if (k) {
        const rozet = el("button", "atif", eslesme[1]);
        rozet.title = `${dersAdi(k.dosya)} · sayfa ${k.sayfa}`;
        rozet.onclick = () => kaynakAc(k);
        parca.append(rozet);
      } else if (!eslesme) {
        parca.append(document.createTextNode(p));
      }
    }
    dugum.replaceWith(parca);
  }
}

// Kopyalama/indirme için [3] -> (Dosya adı, s.12)
function atiflariYaziyaCevir(metin, kaynaklar) {
  return metin.replace(/ ?\[(\d+)\]/g, (tam, n) => {
    const k = kaynaklar[Number(n) - 1];
    return k ? ` (${dersAdi(k.dosya)}, s.${k.sayfa})` : "";
  });
}

// ================== Mesajlar ==================

function kullaniciCiz(metin) {
  const kutu = el("div", "mesaj-kullanici");
  kutu.append(el("div", null, metin));
  akis.append(kutu);
}

function bekleniyorCiz(yazi) {
  const kutu = el("div", "mesaj-asistan");
  const bekle = el("div", "yaziyor");
  bekle.innerHTML = "<span></span><span></span><span></span>";
  kutu.append(bekle);
  if (yazi) kutu.append(el("div", "bekleme-yazi", yazi));
  akis.append(kutu);
  asagiKaydir(true);
  return kutu;
}

function eylemDugmesi(ikon, yazi, islev) {
  const d = el("button", "eylem");
  d.append(svg(ikon, 14), document.createTextNode(yazi));
  d.onclick = () => islev(d);
  return d;
}

function asistanCiz(kutu, oge, yaziliyor = false) {
  const { metin, kaynaklar = [], baslik } = oge;
  kutu.innerHTML = "";
  if (baslik) kutu.append(el("div", "mesaj-etiket", baslik));

  const icerik = el("div", "icerik" + (yaziliyor ? " yaziliyor" : ""));
  icerik.innerHTML = DOMPurify.sanitize(marked.parse(metin || ""));
  atiflariBagla(icerik, kaynaklar);
  kutu.append(icerik);
  if (yaziliyor) return;

  const gosterilecek = kaynaklar.map((k, i) => [k, i + 1]).filter(([k]) => k);
  if (gosterilecek.length) {
    const liste = el("div", "kaynaklar");
    gosterilecek.forEach(([k, n]) => liste.append(kaynakCipi(k, n)));
    kutu.append(liste);
  }

  const eylemler = el("div", "eylemler");
  eylemler.append(
    eylemDugmesi(IKON.kopyala, "Kopyala", async (d) => {
      try {
        await navigator.clipboard.writeText(atiflariYaziyaCevir(metin, kaynaklar));
        d.lastChild.textContent = "Kopyalandı";
        setTimeout(() => (d.lastChild.textContent = "Kopyala"), 1500);
      } catch {
        bildir("Kopyalanamadı.");
      }
    })
  );
  if (oge.ozet) {
    eylemler.append(
      eylemDugmesi(IKON.indir, "İndir (.md)", () => {
        const yazi = `# ${baslik}\n\n${atiflariYaziyaCevir(metin, kaynaklar)}\n`;
        const bag = el("a");
        bag.href = URL.createObjectURL(new Blob([yazi], { type: "text/markdown;charset=utf-8" }));
        bag.download = `${baslik.replace(" · ", " - ")}.md`;
        bag.click();
        URL.revokeObjectURL(bag.href);
      })
    );
  }
  kutu.append(eylemler);
}

function ogeyiCiz(oge) {
  if (oge.tip === "kullanici") return kullaniciCiz(oge.metin);
  const kutu = el("div", "mesaj-asistan");
  akis.append(kutu);
  if (oge.tip === "asistan") asistanCiz(kutu, oge);
  else if (oge.tip === "quiz") quizCiz(kutu, oge);
  else if (oge.tip === "kartlar") kartlariCiz(kutu, oge);
}

function mesgulAyarla(durum) {
  mesgul = durum;
  gonderDugme.disabled = durum || !soruKutusu.value.trim();
  document.querySelectorAll(".arac").forEach((d) => (d.disabled = durum));
}

// Akan (kelime kelime gelen) cevapları ekrana yazar: sohbet ve özet bunu kullanır
async function akanCevap(yol, veri, ogeTaslagi) {
  const kutu = bekleniyorCiz(ogeTaslagi.bekleme);
  const oge = { tip: "asistan", metin: "", kaynaklar: [], ...ogeTaslagi };
  delete oge.bekleme;
  let cizimBekliyor = false;
  let bitti = false;

  const ciz = () => {
    if (cizimBekliyor) return;
    cizimBekliyor = true;
    requestAnimationFrame(() => {
      cizimBekliyor = false;
      if (bitti) return;
      asistanCiz(kutu, oge, true);
      asagiKaydir();
    });
  };

  try {
    for await (const olay of akisiOku(yol, veri)) {
      if (olay.tur === "kaynaklar") oge.kaynaklar = olay.kaynaklar;
      else if (olay.tur === "metin") { oge.metin += olay.metin; ciz(); }
      else if (olay.tur === "hata") throw new Error(olay.mesaj);
    }
    if (!oge.metin.trim()) throw new Error("Boş cevap geldi, bir kez daha dener misin?");
    return oge;
  } catch (e) {
    if (oge.metin) oge.metin += "\n\n*(Cevap yarıda kesildi.)*";
    else kutu.remove();
    bildir(e.message);
    return oge.metin ? oge : null;
  } finally {
    bitti = true;
    if (oge.metin) {
      oge.kaynaklar = kaynaklariSadelestir(oge.metin, oge.kaynaklar);
      asistanCiz(kutu, oge);
      asagiKaydir();
    }
  }
}

async function soruSor(soru) {
  soru = soru.trim();
  if (!soru || mesgul) return;

  const gecmis = apiGecmisi();
  bosEkraniGizle();
  kullaniciCiz(soru);
  ogeEkle({ tip: "kullanici", metin: soru }, soru);
  soruKutusu.value = "";
  boyutla();
  mesgulAyarla(true);

  const secili = $("kapsam").value;
  const dosyalar = secili ? [secili] : aktifNotlar(); // seçili ders ya da bu sohbetin tüm notları
  const oge = await akanCevap("/api/sor", { soru, gecmis, dosyalar }, {});
  if (oge) ogeEkle(oge, soru);
  mesgulAyarla(false);
}

// ================== Çalışma araçları ==================

async function aracCalistir(arac) {
  if (mesgul) return;
  if (!aktifNotlar().length) return bildir("Önce bu sohbete bir PDF yükle.");
  const dosya = $("aracDosya").value || null;
  const dosyalar = dosya ? [dosya] : aktifNotlar();
  const ad = dosyalar.length === 1 ? dersAdi(dosyalar[0]) : "Tüm notlar";
  const istek = {
    ozet: `${ad} için özet çıkar`,
    quiz: `${ad} için 5 soruluk quiz hazırla`,
    kartlar: `${ad} için flash kartlar hazırla`,
  }[arac];

  panelleriKapat();
  bosEkraniGizle();
  kullaniciCiz(istek);
  ogeEkle({ tip: "kullanici", metin: istek, arac: true }, istek);
  mesgulAyarla(true);

  try {
    if (arac === "ozet") {
      const oge = await akanCevap("/api/ozet", { dosyalar }, {
        ozet: true, baslik: `${ad} · Özet`, bekleme: "Slaytlar okunuyor, özet hazırlanıyor…",
      });
      if (oge) ogeEkle(oge, istek);
    } else {
      const kutu = bekleniyorCiz(arac === "quiz" ? "Sorular hazırlanıyor…" : "Kartlar hazırlanıyor…");
      try {
        if (arac === "quiz") {
          const sorular = await api("/api/quiz", jsonIstek({ dosyalar, adet: 5 }));
          const oge = { tip: "quiz", sorular, baslik: `${ad} · Quiz` };
          quizCiz(kutu, oge);
          ogeEkle(oge, istek);
        } else {
          const kartlar = await api("/api/kartlar", jsonIstek({ dosyalar, adet: 10 }));
          const oge = { tip: "kartlar", kartlar, baslik: `${ad} · Flash kartlar` };
          kartlariCiz(kutu, oge);
          ogeEkle(oge, istek);
        }
        asagiKaydir(true);
      } catch (e) {
        kutu.remove();
        bildir(e.message);
      }
    }
  } finally {
    mesgulAyarla(false);
  }
}

// ---------- Quiz

function quizCiz(kutu, oge) {
  const { sorular, baslik = "Quiz" } = oge;
  kutu.innerHTML = "";
  const kart = el("div", "panel");
  const ust = el("div", "panel-ust");
  const skor = el("div", "panel-skor", `0 / ${sorular.length}`);
  ust.append(el("h3", null, baslik), skor);
  kart.append(ust);

  let dogruSayisi = 0;
  let cevaplanan = 0;

  sorular.forEach((s, i) => {
    const blok = el("div", "soru");
    const metin = el("div", "soru-metin");
    metin.append(el("span", null, `${i + 1}.`), document.createTextNode(s.soru));
    const secenekler = el("div", "secenekler");
    const aciklama = el("div", "aciklama");
    aciklama.hidden = true;

    const dugmeler = s.secenekler.map((secenek, j) => {
      const d = el("button", "secenek", `${"ABCDEF"[j] || j + 1}) ${secenek}`);
      d.onclick = () => {
        dugmeler.forEach((x) => (x.disabled = true));
        dugmeler[s.dogru]?.classList.add("dogru");
        if (j === s.dogru) dogruSayisi++;
        else d.classList.add("yanlis");
        cevaplanan++;
        skor.textContent = `${dogruSayisi} / ${sorular.length}`;
        if (cevaplanan === sorular.length) {
          skor.textContent += dogruSayisi === sorular.length ? " · mükemmel 🎉" : " · bitti";
        }
        aciklama.append(el("div", null, s.aciklama));
        if (s.kaynak) aciklama.append(kaynakCipi(s.kaynak));
        aciklama.hidden = false;
      };
      secenekler.append(d);
      return d;
    });

    blok.append(metin, secenekler, aciklama);
    kart.append(blok);
  });

  kutu.append(kart);
}

// ---------- Flash kartlar

function kartlariCiz(kutu, oge) {
  const { kartlar, baslik = "Flash kartlar" } = oge;
  kutu.innerHTML = "";
  const panel = el("div", "panel deste");
  const ust = el("div", "panel-ust");
  const sayac = el("div", "panel-skor");
  ust.append(el("h3", null, baslik), sayac);

  const sahne = el("div", "kart-sahne");
  // Kartın arkasında tıklanabilir kaynak etiketi olduğu için buton değil, buton gibi davranan div
  const kart = el("div", "kart");
  kart.tabIndex = 0;
  kart.setAttribute("role", "button");
  kart.setAttribute("aria-label", "Kartı çevir");
  const on = el("div", "kart-yuz kart-on");
  const arka = el("div", "kart-yuz kart-arka");
  kart.append(on, arka);
  sahne.append(kart);

  const ipucu = el("div", "kart-ipucu", "Cevabı görmek için karta tıkla");
  const alt = el("div", "kart-alt");
  const tekrarD = el("button", "kart-dugme tekrar", "Tekrar sor");
  const biliyorumD = el("button", "kart-dugme biliyorum", "Biliyorum");
  alt.append(tekrarD, biliyorumD);

  panel.append(ust, sahne, ipucu, alt);
  kutu.append(panel);

  let sira = kartlar.map((_, i) => i);
  let konum = 0;
  let bilinen = 0;
  const tekrarlanacak = [];

  function goster() {
    if (konum >= sira.length) return bitir();
    const k = kartlar[sira[konum]];
    kart.classList.remove("cevrildi");
    on.textContent = k.on;
    arka.innerHTML = "";
    arka.append(el("div", null, k.arka));
    if (k.kaynak) {
      const cip = kaynakCipi(k.kaynak);
      cip.addEventListener("click", (e) => e.stopPropagation());
      arka.append(cip);
    }
    sayac.textContent = `${konum + 1} / ${sira.length}`;
    alt.classList.add("pasif");
    ipucu.hidden = false;
  }

  function cevir() {
    if (konum >= sira.length) return;
    kart.classList.toggle("cevrildi");
    alt.classList.remove("pasif");
    ipucu.hidden = true;
  }

  function ilerle(biliyor) {
    if (alt.classList.contains("pasif")) return;
    if (biliyor) bilinen++;
    else tekrarlanacak.push(sira[konum]);
    konum++;
    goster();
  }

  function bitir() {
    sahne.hidden = ipucu.hidden = alt.hidden = true;
    sayac.textContent = "";
    const son = el("div", "kart-son");
    son.append(el("div", "kart-son-sayi", `${bilinen} / ${sira.length}`), el("div", null, "kartı biliyordun"));
    const dugmeler = el("div", "kart-alt");
    if (tekrarlanacak.length) {
      const d = el("button", "kart-dugme biliyorum", `Bilmediğin ${tekrarlanacak.length} kartı tekrar et`);
      d.onclick = () => yenidenBasla([...tekrarlanacak]);
      dugmeler.append(d);
    }
    const bastan = el("button", "kart-dugme tekrar", "Baştan başla");
    bastan.onclick = () => yenidenBasla(kartlar.map((_, i) => i));
    dugmeler.append(bastan);
    son.append(dugmeler);
    panel.append(son);

    function yenidenBasla(yeniSira) {
      son.remove();
      sira = yeniSira;
      konum = 0;
      bilinen = 0;
      tekrarlanacak.length = 0;
      sahne.hidden = alt.hidden = false;
      goster();
    }
  }

  kart.onclick = cevir;
  kart.onkeydown = (e) => {
    if (e.target !== kart) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      cevir();
    }
  };
  tekrarD.onclick = () => ilerle(false);
  biliyorumD.onclick = () => ilerle(true);
  goster();
}

// ================== Giriş kutusu ==================

function boyutla() {
  soruKutusu.style.height = "auto";
  soruKutusu.style.height = Math.min(soruKutusu.scrollHeight, 160) + "px";
  gonderDugme.disabled = mesgul || !soruKutusu.value.trim();
}

// Ders seçim kutusunu içindeki yazı kadar genişlet
function kapsamGenisligi() {
  const secim = $("kapsam");
  const olcu = el("span", "olcu", secim.options[secim.selectedIndex]?.text || "");
  document.body.append(olcu);
  secim.style.width = olcu.offsetWidth + 28 + "px";
  olcu.remove();
}

// ================== Olaylar ==================

soruKutusu.addEventListener("input", boyutla);
soruKutusu.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    soruSor(soruKutusu.value);
  }
});
$("form").addEventListener("submit", (e) => {
  e.preventDefault();
  soruSor(soruKutusu.value);
});
$("kapsam").addEventListener("change", kapsamGenisligi);

$("dosyaSec").addEventListener("change", (e) => {
  dosyalariGonder(e.target.files);
  e.target.value = "";
});
const birak = $("birak");
["dragenter", "dragover"].forEach((t) =>
  birak.addEventListener(t, (e) => { e.preventDefault(); birak.classList.add("uzerinde"); })
);
["dragleave", "drop"].forEach((t) =>
  birak.addEventListener(t, (e) => { e.preventDefault(); birak.classList.remove("uzerinde"); })
);
birak.addEventListener("drop", (e) => dosyalariGonder(e.dataTransfer.files));
// Sayfanın başka yerine bırakılan dosya tarayıcıda açılmasın
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => e.preventDefault());

document.querySelectorAll(".arac").forEach((d) => d.addEventListener("click", () => aracCalistir(d.dataset.arac)));
$("yeniSohbet").addEventListener("click", yeniSohbet);
$("ustYeni").addEventListener("click", yeniSohbet);
$("kpKapat").addEventListener("click", panelleriKapat);
$("perde").addEventListener("click", panelleriKapat);
document.addEventListener("keydown", (e) => e.key === "Escape" && panelleriKapat());
$("menuDugme").addEventListener("click", () => {
  $("kenar").classList.add("acik");
  $("perde").classList.add("acik");
});

// ================== Başlat ==================

sohbetler = depoOku();
belgeleriYukle();
bosEkraniGoster();
sohbetListesiniCiz();
boyutla();
