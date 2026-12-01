// AoE2 Yardımcı ekranı
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const dk = v => v == null ? "—" : `${Math.floor(v)}:${String(Math.round((v % 1) * 60)).padStart(2, "0")}`;
const RENKLER = ["#e0b94f","#7cb6ff","#ef6a5b","#5fcf7d","#c792ea","#ffa94d","#4dd0e1","#f48fb1"];

let api, durum = {maclar: [], filtre: "hepsi", ara: "", mac: null, sekme: "genel"};

window.addEventListener("pywebviewready", async () => {
  api = window.pywebview.api;
  durum.bilgi = await api.baslangic();
  document.querySelectorAll("nav a").forEach(a => a.onclick = e => { e.preventDefault(); git(a.dataset.sayfa); });
  $("#yardimci-btn").onclick = yardimciDegistir;
  setInterval(yardimciDurumu, 2000);
  yardimciDurumu(); harcamaGoster();
  const h = new URLSearchParams(location.hash.slice(1));
  if (h.get("mac")) {
    durum.sekme = h.get("sekme") || "genel"; await api.maclar(); await macSayfasi(h.get("mac"));
    if (h.get("kaydir")) $("#icerik").scrollTop = +h.get("kaydir");
  }
  else git("maclar");
});

function git(sayfa) {
  document.querySelectorAll("nav a").forEach(a => a.classList.toggle("aktif", a.dataset.sayfa === sayfa));
  if (sayfa === "maclar") maclarSayfasi();
  if (sayfa === "ayarlar") ayarlarSayfasi();
}

async function harcamaGoster() {
  const h = await api.harcama();
  $("#harcama").textContent = h > 0 ? `Yapay zekâ harcaması: $${h.toFixed(4)}` : "";
}

// ---------------------------------------------------------------- yardımcı paneli
async function yardimciDurumu() {
  const d = await api.yardimci_durumu();
  const el = $("#yardimci-durum"), btn = $("#yardimci-btn");
  el.classList.toggle("acik", d.acik);
  el.lastChild.textContent = d.acik ? "Oyun içi panel açık" : "Kapalı";
  btn.textContent = d.acik ? "■ Yardımcıyı Kapat" : "▶ Yardımcıyı Başlat";
  btn.classList.toggle("kapat", d.acik);
}
async function yardimciDegistir() {
  const d = await api.yardimci_durumu();
  if (d.acik) await api.yardimci_kapat(); else await api.yardimci_baslat();
  setTimeout(yardimciDurumu, 600);
}

// ---------------------------------------------------------------- maç listesi
function amblem(p, cls = "") {
  return p.amblem ? `<img src="amblem/${esc(p.amblem)}" class="${cls}" title="${esc(p.irk)}">`
                  : `<span class="amblem-yok ${cls}" title="${esc(p.irk)}"></span>`;
}
function mod(m) {
  const t = {};
  m.oyuncular.forEach(p => { const k = p.takim === 1 ? `t${p.numara}` : p.takim; t[k] = (t[k] || 0) + 1; });
  return Object.values(t).join("v");
}

async function maclarSayfasi() {
  $("#icerik").innerHTML = `<div class="yukleniyor">Maçlar okunuyor…</div>`;
  durum.maclar = await api.maclar();
  listeCiz();
  // arka planda analiz bittikçe sonuçları güncelle
  clearInterval(durum.yenile);
  durum.yenile = setInterval(async () => {
    if (!$("#mac-listesi")) return clearInterval(durum.yenile);
    const yeni = await api.maclar();
    if (JSON.stringify(yeni.map(x => x.sure_dk)) !== JSON.stringify(durum.maclar.map(x => x.sure_dk))) {
      durum.maclar = yeni; listeCiz(false);
    }
  }, 4000);
}

function listeCiz(tam = true) {
  const filtreler = [["hepsi","Hepsi"],["dereceli","Dereceli"],["ozel","Dereceli olmayan"],["kazandi","Galibiyet"],["kaybetti","Mağlubiyet"]];
  let liste = durum.maclar.filter(m => {
    const ben = m.oyuncular.find(p => p.ben);
    if (durum.filtre === "dereceli" && !m.dereceli) return false;
    if (durum.filtre === "ozel" && m.dereceli) return false;
    if (durum.filtre === "kazandi" && !(ben && ben.kazandi === true)) return false;
    if (durum.filtre === "kaybetti" && !(ben && ben.kazandi === false)) return false;
    if (durum.ara && !m.oyuncular.some(p => (p.isim + " " + p.irk).toLowerCase().includes(durum.ara.toLowerCase()))
        && !m.harita.toLowerCase().includes(durum.ara.toLowerCase())) return false;
    return true;
  });
  const benimMaclar = durum.maclar.map(m => m.oyuncular.find(p => p.ben)).filter(b => b && b.kazandi != null);
  const galibiyet = benimMaclar.filter(b => b.kazandi).length;
  const html = `
    <h1>Maçlarım</h1>
    <div class="alt-baslik">${durum.maclar.length} kayıtlı maç${benimMaclar.length ? ` · ${galibiyet} galibiyet, ${benimMaclar.length - galibiyet} mağlubiyet (%${Math.round(100 * galibiyet / benimMaclar.length)})` : ""}</div>
    <div class="filtreler">
      ${filtreler.map(([k, l]) => `<button class="filtre ${durum.filtre === k ? "aktif" : ""}" data-f="${k}">${l}</button>`).join("")}
      <input class="ara" placeholder="Oyuncu, ırk ya da harita ara" value="${esc(durum.ara)}">
    </div>
    <div id="mac-listesi">${liste.map(macSatiri).join("") || `<div class="yukleniyor">Bu filtrede maç yok.</div>`}</div>`;
  if (tam || !$("#mac-listesi")) {
    $("#icerik").innerHTML = html;
  } else {
    $("#mac-listesi").outerHTML = `<div id="mac-listesi">${liste.map(macSatiri).join("")}</div>`;
  }
  document.querySelectorAll(".filtre").forEach(b => b.onclick = () => { durum.filtre = b.dataset.f; listeCiz(); });
  const ara = $(".ara");
  if (ara) ara.oninput = e => { durum.ara = e.target.value; listeCiz(false); };
  document.querySelectorAll(".mac").forEach(el => el.onclick = () => macSayfasi(el.dataset.id));
}

function macSatiri(m) {
  const ben = m.oyuncular.find(p => p.ben) || m.oyuncular[0];
  const sonuc = ben.kazandi === true ? "kazandi" : ben.kazandi === false ? "kaybetti" : "";
  const sonucYazi = ben.kazandi === true ? "Galibiyet" : ben.kazandi === false ? "Mağlubiyet" : "—";
  const takimlar = {};
  m.oyuncular.forEach(p => { const k = p.takim === 1 ? `t${p.numara}` : p.takim; (takimlar[k] = takimlar[k] || []).push(p); });
  const tk = Object.values(takimlar).map(t => `<div class="takim-kucuk">${t.map(p => amblem(p, p.ben ? "ben" : "")).join("")}</div>`).join(`<span class="vs">vs</span>`);
  return `<div class="mac ${sonuc}" data-id="${m.id}">
    <div class="sonuc">${sonucYazi}<small>${esc(m.tarih)}</small></div>
    <div class="benim">${amblem(ben)}<div><b>${esc(ben.irk)}</b><small>${esc(m.harita)} · ${m.sure_dk ? Math.round(m.sure_dk) + " dk" : "…"}</small></div></div>
    <div class="takimlar">${tk}</div>
    <div>${mod(m)}${m.dereceli ? `<span class="rozet dereceli">Dereceli</span>` : ""}${m.yorum_var ? `<span class="rozet yorum">Yorum hazır</span>` : ""}</div>
  </div>`;
}

// ---------------------------------------------------------------- maç sayfası
async function macSayfasi(id) {
  clearInterval(durum.yenile);
  $("#icerik").innerHTML = `<div class="yukleniyor">Maç analiz ediliyor…</div>`;
  const m = await api.mac(id);
  if (m.hata) { $("#icerik").innerHTML = `<div class="hata">${esc(m.hata)}</div>`; return; }
  durum.mac = m; durum.sekme = durum.sekme || "genel";
  macCiz();
}

function takimGruplari(m) {
  const g = {};
  m.oyuncular.forEach(p => { const k = p.takim === 1 ? `Oyuncu ${p.numara}` : `Takım ${p.takim}`; (g[k] = g[k] || []).push(p); });
  return g;
}

function macCiz() {
  const m = durum.mac;
  const ben = m.oyuncular.find(p => p.ben);
  const sonuc = ben && ben.kazandi != null ? (ben.kazandi ? "kazandi" : "kaybetti") : "";
  const sekmeler = [["genel","Genel Bakış"],["oyuncular","Oyuncular"],["koc","Yapay Zekâ Koçu"],["soru","Soru Sor"]];
  $("#icerik").innerHTML = `
    <a href="#" class="geri">← Maçlarım</a>
    <div class="mac-baslik"><h1>${esc(m.harita)}</h1>
      ${sonuc ? `<span class="buyuk-sonuc ${sonuc}">${sonuc === "kazandi" ? "GALİBİYET" : "MAĞLUBİYET"}</span>` : ""}
      ${m.dereceli ? `<span class="rozet dereceli">Dereceli</span>` : ""}</div>
    <div class="alt-baslik">${esc(m.tarih)} · ${Math.round(m.sure_dk)} dakika · ${m.oyuncu_sayisi} oyuncu</div>
    <div class="sekmeler">${sekmeler.map(([k, l]) => `<div class="sekme ${durum.sekme === k ? "aktif" : ""}" data-s="${k}">${l}</div>`).join("")}</div>
    <div id="sekme-icerik"></div>`;
  $(".geri").onclick = e => { e.preventDefault(); git("maclar"); };
  document.querySelectorAll(".sekme").forEach(s => s.onclick = () => { durum.sekme = s.dataset.s; macCiz(); });
  ({genel: genelSekme, oyuncular: oyuncularSekme, koc: kocSekme, soru: soruSekme})[durum.sekme]();
}

function cagDk(p, ad) { return p.cag && p.cag[ad] ? p.cag[ad].gecis_dk : null; }
function renkSinifi(v, iyi, kotu, kucukIyi = true) {
  if (v == null) return "";
  return kucukIyi ? (v <= iyi ? "iyi" : v >= kotu ? "kotu" : "orta") : (v >= iyi ? "iyi" : v <= kotu ? "kotu" : "orta");
}

function genelSekme() {
  const m = durum.mac;
  const gruplar = takimGruplari(m);
  let html = "";
  for (const [ad, oyuncular] of Object.entries(gruplar)) {
    const kazandi = oyuncular[0].kazandi;
    html += `<div class="takim-basligi">${esc(ad)} ${kazandi === true ? `<span class="iyi">● Kazandı</span>` : kazandi === false ? `<span class="kotu">● Kaybetti</span>` : ""}</div>
    <table><tr><th>Oyuncu</th><th>Feodal</th><th>Kale</th><th>İmparatorluk</th><th>Köylü 10/20/30 dk</th><th>Ş. Merkezi boşta</th><th>Komut/dk</th><th>Üretilen ordu</th></tr>
    ${oyuncular.map(p => {
      const ordu = Object.entries(p.ordu).slice(0, 3).map(([k, v]) => `${v} ${esc(k)}`).join(", ") || "—";
      const f = cagDk(p, "Feodal Çağ"), k = cagDk(p, "Kale Çağı");
      return `<tr class="${p.ben ? "ben" : ""}">
        <td><div class="oyuncu-hucre">${amblem(p)}<div>${esc(p.isim)}${p.yapay_zeka ? ` <span class="rozet">YZ</span>` : ""}<small>${esc(p.irk)}</small></div></div></td>
        <td class="${renkSinifi(f, 11, 13.5)}">${dk(f)}</td>
        <td class="${renkSinifi(k, 19, 23)}">${dk(k)}</td>
        <td>${dk(cagDk(p, "İmparatorluk Çağı"))}</td>
        <td>${p.koylu["10"]} / ${p.koylu["20"]} / ${p.koylu["30"]}</td>
        <td class="${renkSinifi(p.sehir_merkezi_bosta_sn, 60, 180)}">${Math.floor(p.sehir_merkezi_bosta_sn / 60)} dk ${p.sehir_merkezi_bosta_sn % 60} sn</td>
        <td>${p.apm}</td><td>${ordu}</td></tr>`;
    }).join("")}</table>`;
  }
  html += `<h2>Köylü sayısı</h2>${koyluGrafigi(m)}<h2>Çağ atlamaları</h2>${cagGrafigi(m)}`;
  if (m.oyuncu_sayisi > 2) html += `<h2>Üslere gelen baskı (rakip komutları, dakika dakika)</h2>${baskiGrafigi(m)}`;
  $("#sekme-icerik").innerHTML = html;
}

function koyluGrafigi(m) {
  const W = 900, H = 260, P = 34, dakikalar = [0, 5, 10, 15, 20, 25, 30];
  const maxV = Math.max(10, ...m.oyuncular.flatMap(p => Object.values(p.koylu)));
  const x = d => P + (W - 2 * P) * d / 30, y = v => H - P - (H - 2 * P) * v / maxV;
  let s = `<svg viewBox="0 0 ${W} ${H}">`;
  for (let v = 0; v <= maxV; v += 20) s += `<line x1="${P}" x2="${W - P}" y1="${y(v)}" y2="${y(v)}" stroke="#3a2f22"/><text x="4" y="${y(v) + 4}" fill="#9b8f7c" font-size="11">${v}</text>`;
  dakikalar.forEach(d => s += `<text x="${x(d) - 8}" y="${H - 10}" fill="#9b8f7c" font-size="11">${d} dk</text>`);
  m.oyuncular.forEach((p, i) => {
    const pts = dakikalar.map(d => `${x(d)},${y(d === 0 ? 3 : p.koylu[String(d)])}`).join(" ");
    s += `<polyline points="${pts}" fill="none" stroke="${RENKLER[i % 8]}" stroke-width="${p.ben ? 4 : 2}" opacity="${p.ben ? 1 : .75}"/>`;
  });
  s += `</svg><div class="lejant">${m.oyuncular.map((p, i) => `<span><i style="background:${RENKLER[i % 8]}"></i>${esc(p.isim)}${p.ben ? " (sen)" : ""}</span>`).join("")}</div>`;
  return `<div class="grafik">${s}</div>`;
}

function cagGrafigi(m) {
  const W = 900, satir = 26, P = 150, H = m.oyuncular.length * satir + 30;
  const son = Math.max(m.sure_dk, 1);
  const x = v => P + (W - P - 10) * Math.min(v, son) / son;
  const renk = {"Karanlık": "#4a3f30", "Feodal Çağ": "#8a6d33", "Kale Çağı": "#b8902e", "İmparatorluk Çağı": "#e0b94f"};
  let s = `<svg viewBox="0 0 ${W} ${H}">`;
  m.oyuncular.forEach((p, i) => {
    const yy = 10 + i * satir;
    s += `<text x="0" y="${yy + 14}" fill="${p.ben ? "#e0b94f" : "#ece3d2"}" font-size="12">${esc(p.isim.slice(0, 20))}</text>`;
    const asamalar = [["Karanlık", 0]].concat(["Feodal Çağ", "Kale Çağı", "İmparatorluk Çağı"].filter(a => cagDk(p, a) != null).map(a => [a, cagDk(p, a)]));
    const bitis = p.cekildi_dk || son;
    asamalar.forEach(([ad, bas], j) => {
      const bit = j + 1 < asamalar.length ? asamalar[j + 1][1] : bitis;
      s += `<rect x="${x(bas)}" y="${yy}" width="${Math.max(1, x(bit) - x(bas))}" height="18" rx="3" fill="${renk[ad]}"><title>${ad}: ${dk(bas)}</title></rect>`;
      if (j > 0) s += `<text x="${x(bas) + 4}" y="${yy + 13}" fill="#120f0b" font-size="11" font-weight="700">${dk(bas)}</text>`;
    });
  });
  for (let d = 0; d <= son; d += 5) s += `<text x="${x(d) - 6}" y="${H - 4}" fill="#9b8f7c" font-size="10">${d}</text>`;
  return `<div class="grafik">${s}</svg><div class="lejant"><span><i style="background:#8a6d33"></i>Feodal Çağ</span><span><i style="background:#b8902e"></i>Kale Çağı</span><span><i style="background:#e0b94f"></i>İmparatorluk Çağı</span></div></div>`;
}

function baskiGrafigi(m) {
  const son = Math.ceil(m.sure_dk), W = 900, satir = 22, P = 150, H = m.oyuncular.length * satir + 26;
  const hw = (W - P - 10) / son;
  let s = `<svg viewBox="0 0 ${W} ${H}">`;
  m.oyuncular.forEach((p, i) => {
    const yy = 6 + i * satir;
    s += `<text x="0" y="${yy + 13}" fill="${p.ben ? "#e0b94f" : "#ece3d2"}" font-size="12">${esc(p.isim.slice(0, 20))}</text>`;
    const baski = Object.fromEntries((p.usse_gelen_baski || []).map(b => [b.dakika, b.rakip_komut]));
    for (let d = 0; d < son; d++) {
      const v = baski[d] || 0;
      const a = Math.min(1, v / 80);
      s += `<rect x="${P + d * hw}" y="${yy}" width="${hw - 1}" height="16" fill="${v ? `rgba(239,106,91,${0.15 + a * 0.85})` : "#231c15"}"><title>${d}. dk: ${v} rakip komutu</title></rect>`;
    }
  });
  for (let d = 0; d <= son; d += 5) s += `<text x="${P + d * hw - 4}" y="${H - 4}" fill="#9b8f7c" font-size="10">${d}</text>`;
  return `<div class="grafik">${s}</svg><div class="lejant"><span>Kırmızı ne kadar koyuysa o dakikada rakipler o üsse o kadar çok komut verdi (saldırı).</span></div></div>`;
}

function cubuk(ad, deger, max, yazi) {
  const w = Math.max(2, 100 * deger / Math.max(max, 1));
  return `<div class="cubuk"><span>${esc(ad)}</span><div class="bos"><div class="dolu" style="width:${w}%"></div></div><span>${esc(yazi ?? deger)}</span></div>`;
}

function oyuncularSekme() {
  const m = durum.mac;
  const html = m.oyuncular.map(p => {
    const maxOrdu = Math.max(1, ...Object.values(p.ordu));
    const destek = (p.arkadasa_destek || []).filter(d => d.rakip_komut >= 15);
    return `<div class="kart ${p.ben ? "ben" : ""}">
      <div class="kart-baslik">${amblem(p)}<div><b>${esc(p.isim)}</b>${p.ben ? ` <span class="rozet">sen</span>` : ""}<small>${esc(p.irk)} · ${esc(p.irk_tipi)}</small></div></div>
      <div class="etiket">Komut/dk ${p.apm}</div><div class="etiket">İlk asker ${dk(p.ilk_asker_dk)}</div>
      <div class="etiket">İlk saldırı ${p.ilk_saldiri_dk != null ? p.ilk_saldiri_dk + ". dk" : "—"}</div>
      ${p.cekildi_dk ? `<div class="etiket">Çekildi ${dk(p.cekildi_dk)}</div>` : ""}
      <h4>Üretilen ordu</h4>${Object.entries(p.ordu).slice(0, 6).map(([k, v]) => cubuk(k, v, maxOrdu)).join("") || "<small>Asker üretmedi.</small>"}
      <h4>Binalar</h4>${Object.entries(p.binalar).map(([k, v]) => `<span class="etiket">${v} ${esc(k)}</span>`).join("")}
      <h4>Ekonomi geliştirmeleri</h4>${p.ekonomi_gelistirmeleri.map(t => `<span class="etiket">${esc(t.isim)} ${dk(t.dk)}</span>`).join("") || "<small>Yok</small>"}
      <h4>Demirci</h4>${p.demirci_gelistirmeleri.map(t => `<span class="etiket">${esc(t.isim)} ${dk(t.dk)}</span>`).join("") || "<small>Yok</small>"}
      ${m.oyuncu_sayisi > 2 ? `<h4>Arkadaşına destek</h4>${destek.length ? `<ul>${destek.slice(0, 5).map(d => `<li>${d.dakika}. dk ${esc(d.arkadas)} baskı altındaydı (${d.rakip_komut} rakip komutu): ${d.senin_komutun >= 5 ? `<span class="iyi">${d.senin_komutun} komutla yardıma gitti</span>` : d.senin_komutun ? `<span class="orta">neredeyse hiç gitmedi (${d.senin_komutun} komut)</span>` : `<span class="kotu">yardıma gitmedi</span>`}</li>`).join("")}</ul>` : "<small>Arkadaşlarına ciddi baskı olmadı.</small>"}` : ""}
    </div>`;
  }).join("");
  $("#sekme-icerik").innerHTML = `<div class="kartlar">${html}</div>`;
}

// ---------------------------------------------------------------- yapay zekâ koçu
function kocSekme() {
  const m = durum.mac, y = m.yorum && m.yorum.yorum;
  if (!y) {
    const tahmin = m.oyuncu_sayisi > 2 ? "~$0,005" : "~$0,002";
    $("#sekme-icerik").innerHTML = `<div class="cta"><h2>Yapay zekâ koçu</h2>
      <p>Bu maçı Claude Haiku ile analiz et: her oyuncu için güçlü yanlar, eksikler, geliştirmesi gerekenler${m.oyuncu_sayisi > 2 ? ", takım içi destek ve savunma" : ""}.<br>Tahmini maliyet: <b>${tahmin}</b>. Sonuç kaydedilir, tekrar açınca ücret yok.</p>
      <button class="altin-btn" id="yorumla">Maçı analiz et</button><div id="koc-hata"></div></div>`;
    $("#yorumla").onclick = async () => {
      $("#yorumla").disabled = true; $("#yorumla").textContent = "Analiz ediliyor… (10-30 sn)";
      const r = await api.yorumla(m.id);
      if (r.hata) { $("#koc-hata").innerHTML = `<div class="hata">${esc(r.hata)}</div>`; $("#yorumla").disabled = false; $("#yorumla").textContent = "Tekrar dene"; return; }
      m.yorum = r; harcamaGoster(); kocSekme();
    };
    return;
  }
  const mal = m.yorum.maliyet;
  const sirali = [...y.oyuncular].sort((a, b) => (durum.mac.oyuncular.find(p => p.isim === b.isim)?.ben ? 1 : 0) - (durum.mac.oyuncular.find(p => p.isim === a.isim)?.ben ? 1 : 0));
  $("#sekme-icerik").innerHTML = `
    <div class="ozet-kutu"><b>Maçın hikâyesi.</b> ${esc(y.mac_ozeti)}</div>
    <div class="ozet-kutu"><b>Sonucun nedeni.</b> ${esc(y.sonuc_nedeni)}</div>
    ${y.takim_tavsiyeleri && y.takim_tavsiyeleri.length ? `<h2>Takım tavsiyeleri</h2><div class="kart"><ul>${y.takim_tavsiyeleri.map(t => `<li>${esc(t)}</li>`).join("")}</ul></div>` : ""}
    <h2>Oyuncular</h2>
    <div class="kartlar">${sirali.map(o => {
      const p = durum.mac.oyuncular.find(x => x.isim === o.isim) || {};
      const puan = (ad, v) => cubuk(ad, v, 10, `${v}/10`);
      return `<div class="kart ${p.ben ? "ben" : ""}">
        <div class="kart-baslik">${amblem(p)}<div><b>${esc(o.isim)}</b>${p.ben ? ` <span class="rozet">sen</span>` : ""}<small>${esc(p.irk || "")}</small></div></div>
        <p>${esc(o.ozet)}</p>
        <div class="puanlar">${puan("Ekonomi", o.puan_ekonomi)}${puan("Askeri", o.puan_askeri)}${puan("Zamanlama", o.puan_zamanlama)}${durum.mac.oyuncu_sayisi > 2 ? puan("Takım oyunu", o.puan_takim) : ""}</div>
        <h4 class="iyi">Güçlü yanlar</h4><ul>${o.guclu_yonler.map(x => `<li>${esc(x)}</li>`).join("")}</ul>
        <h4 class="kotu">Eksikler</h4><ul>${o.eksikler.map(x => `<li>${esc(x)}</li>`).join("")}</ul>
        <h4 class="orta">Geliştirmesi gerekenler</h4><ul>${o.gelistirmeli.map(x => `<li>${esc(x)}</li>`).join("")}</ul>
        ${o.takim_oyunu ? `<h4>Takım oyunu</h4><p>${esc(o.takim_oyunu)}</p>` : ""}
      </div>`;
    }).join("")}</div>
    <div class="maliyet">Bu analiz: ${mal.girdi_token.toLocaleString("tr")} girdi + ${mal.cikti_token.toLocaleString("tr")} çıktı token · $${mal.dolar.toFixed(4)} · ${esc(m.yorum.model)}</div>`;
}

// ---------------------------------------------------------------- soru sor
function soruSekme() {
  const m = durum.mac, sorular = (m.yorum && m.yorum.sorular) || [];
  const oneriler = m.oyuncu_sayisi > 2
    ? ["Bu maçı neden kaybettik/kazandık?", "Arkadaşıma ne zaman destek vermeliydim?", "Savunmamı nasıl kurmalıydım?", "Ekonomimde en büyük hata neydi?"]
    : ["Bu maçı neden kaybettim/kazandım?", "Çağ atlamamı nasıl hızlandırırım?", "Rakibe karşı hangi birimleri basmalıydım?", "Ekonomimde en büyük hata neydi?"];
  $("#sekme-icerik").innerHTML = `
    <div class="sohbet">${sorular.map(s => `<div class="balon soru">${esc(s.soru)}</div><div class="balon cevap">${esc(s.cevap)}</div>`).join("") || `<div class="alt-baslik">Bu maç hakkında istediğini sor. Her soru yaklaşık $0,002.</div>`}</div>
    <div class="oneriler">${oneriler.map(o => `<button class="oneri">${esc(o)}</button>`).join("")}</div>
    <div class="soru-satir"><input id="soru-metni" placeholder="Örn: 25. dakikada neden ordum eridi?"><button class="altin-btn" style="width:auto;padding:0 22px" id="sor">Sor</button></div>
    <div id="soru-hata"></div>`;
  const sor = async metin => {
    metin = (metin || $("#soru-metni").value).trim(); if (!metin) return;
    $("#sor").disabled = true; $("#sor").textContent = "…";
    const r = await api.soru(m.id, metin);
    $("#sor").disabled = false; $("#sor").textContent = "Sor";
    if (r.hata) { $("#soru-hata").innerHTML = `<div class="hata">${esc(r.hata)}</div>`; return; }
    m.yorum = m.yorum || {sorular: []}; m.yorum.sorular = m.yorum.sorular || [];
    m.yorum.sorular.push({soru: metin, cevap: r.cevap}); harcamaGoster(); soruSekme();
  };
  $("#sor").onclick = () => sor();
  $("#soru-metni").onkeydown = e => { if (e.key === "Enter") sor(); };
  document.querySelectorAll(".oneri").forEach(b => b.onclick = () => sor(b.textContent));
}

// ---------------------------------------------------------------- ayarlar
async function ayarlarSayfasi() {
  clearInterval(durum.yenile);
  const b = await api.baslangic();
  $("#icerik").innerHTML = `<h1>Ayarlar</h1><div class="alt-baslik">Bu ayarlar sadece bu bilgisayarda saklanır.</div>
    <div class="ayar"><label>Oyuncu adın</label><p>Maç listesinde senin oyuncunu bulmak için. Kayıtlardan otomatik bulunur.</p>
      <input id="adim" value="${esc(b.benim_adim)}"><button class="ikincil" id="adim-kaydet">Kaydet</button> <span id="adim-ok"></span></div>
    <div class="ayar"><label>Anthropic API anahtarı</label>
      <p>Yapay zekâ koçu için gerekli. <b>console.anthropic.com</b> → API Keys bölümünden al ve birkaç dolar kredi yükle.
      Model: ${esc(b.model)}. Bir maçın analizi yarım sentin altında.</p>
      <p>Durum: ${b.anahtar_var ? `<span class="iyi">● Anahtar kayıtlı</span>` : `<span class="kotu">● Anahtar yok</span>`}</p>
      <input id="anahtar" type="password" placeholder="sk-ant-..."><button class="ikincil" id="anahtar-kaydet">Kaydet</button> <span id="anahtar-ok"></span>
      <p>Toplam yapay zekâ harcaman: <b>$${b.harcama.toFixed(4)}</b></p></div>`;
  $("#adim-kaydet").onclick = async () => { await api.adim_kaydet($("#adim").value); $("#adim-ok").innerHTML = `<span class="iyi">Kaydedildi</span>`; };
  $("#anahtar-kaydet").onclick = async () => {
    const r = await api.anahtar_kaydet($("#anahtar").value);
    $("#anahtar-ok").innerHTML = r.hata ? `<span class="kotu">${esc(r.hata)}</span>` : `<span class="iyi">Kaydedildi</span>`;
    if (!r.hata) setTimeout(ayarlarSayfasi, 700);
  };
}
