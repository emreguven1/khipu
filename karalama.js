/* Khipu · Karalama: sonsuz tuval.
   Yapışkan not, şekil, yazı, bağ (nesnelere bağlı ok), kalem çizgisi, çerçeve.
   index.html'deki ciz() her durum değişince Tuval.goster(ad) çağırır (ad yoksa tuval gizlenir).
   index.html'in global adlarıyla çakışmasın diye her şey bu IIFE'nin içinde; oradan yalnız
   D (durum), bildir() ve olcekle() kullanılır, o da çağrı anında. */
(function () {
"use strict";

/* ---------- sabitler ---------- */
// renk: [koyu (çizgi, yazı), açık (dolgu), kenar]
const RENK = {
  siyah: ["#141413", "#FFFFFF", "#CFCBC0"],
  kirmizi: ["#C84B31", "#F5DDD5", "#E2B4A6"],
  sari: ["#C9972B", "#F4E7C5", "#DFC98E"],
  yesil: ["#5F7A52", "#DFE7D9", "#B6C7AB"],
  mavi: ["#3F5E78", "#DCE4EB", "#AFC0CF"],
  gri: ["#9C998F", "#EFEDE7", "#CFCBC0"],
};
const RENK_AD = {siyah: "Siyah", kirmizi: "Kırmızı", sari: "Sarı", yesil: "Yeşil", mavi: "Mavi", gri: "Gri"};
const SEKIL = [["dikdortgen", "Dikdörtgen"], ["yuvarlak", "Yuvarlak köşe"], ["elips", "Elips"], ["baklava", "Baklava"]];
const IKON = {
  sec: "M5 3l10.5 6.6-4.8 1.3-2.4 4.6z",
  el: "M10 2.5v15M2.5 10h15M10 2.5L8 4.5M10 2.5l2 2M10 17.5l-2-2M10 17.5l2-2M2.5 10l2-2M2.5 10l2 2M17.5 10l-2-2M17.5 10l-2 2",
  not: "M3.5 3.5h13v8.5l-4.5 4.5H3.5zM16.5 12H12v4.5",
  sekil: "M2.5 8.5h8v8h-8zM8.6 7.5a4.4 4.4 0 1 1 8.8 0a4.4 4.4 0 1 1-8.8 0",
  yazi: "M4.5 4.5h11M10 4.5v11.5M7.5 16h5",
  bag: "M3 15.5h4.5V4.5H12M12 2l3 2.5-3 2.5M15 4.5h2.5M2.5 13v5h5v-5z",
  kalem: "M4 16l.8-3.6L13 4.2l2.8 2.8-8.2 8.2zM11.6 5.6l2.8 2.8",
  silgi: "M8 16.5h8.5M3.5 12.3L10.6 5.2l4.6 4.6-6.6 6.7H7.7zM7.2 8.6l4.6 4.6",
  cerceve: "M5.5 2.5v15M14.5 2.5v15M2.5 5.5h15M2.5 14.5h15",
  dikdortgen: "M3.5 5.5h13v9h-13z",
  yuvarlak: "M6.5 5.5h7a3 3 0 0 1 3 3v3a3 3 0 0 1-3 3h-7a3 3 0 0 1-3-3v-3a3 3 0 0 1 3-3z",
  elips: "M3 10a7 4.8 0 1 0 14 0a7 4.8 0 1 0-14 0",
  baklava: "M10 3.5l7 6.5-7 6.5-7-6.5z",
  duz: "M3.5 16.5l13-13M16.5 3.5h-5M16.5 3.5v5",
  dirsek: "M3.5 16.5v-6.5h13V3.5M14 6l2.5-2.5L19 6",
  uc: "M3 10h13M12 6l4 4-4 4",
  sil: "M4.5 6h11M8 6V4h4v2M6 6l.8 10.5h6.4L14 6",
  yaz: "M4 16l.8-3.6L13 4.2l2.8 2.8-8.2 8.2z",
  kucuk: "M5 15l4-10 4 10M6.5 11.5h5M14 9h4",
  buyuk: "M3 15l4-10 4 10M4.5 11.5h5M13.5 9h5M16 6.5v5",
  one: "M4.5 7.5h8v8h-8zM7.5 4.5h8v8",
};
// araç: anahtar, ad, kısayol
const ARACLAR = [["sec", "Seç", "V"], ["el", "El (kaydır)", "H"], ["not", "Yapışkan not", "N"], ["sekil", "Şekil", "R"],
  ["yazi", "Yazı", "Y"], ["bag", "Bağ (ok)", "O"], ["kalem", "Kalem", "L"], ["silgi", "Silgi: kalem çizgisini siler", "S"],
  ["cerceve", "Çerçeve", "F"]];
const TUS = {v: "sec", h: "el", n: "not", r: "sekil", y: "yazi", o: "bag", l: "kalem", s: "silgi", f: "cerceve"};
const KUTU = new Set(["not", "sekil", "yazi", "cerceve", "gorsel"]);     // bağ bağlanabilen, boyutlanabilen
const METINLI = new Set(["not", "sekil", "yazi", "cerceve", "bag"]);
const HARF = {not: 600, sekil: 600, yazi: 600, cerceve: 60, bag: 80};
const ZUM_EN_AZ = 0.1, ZUM_EN_COK = 4;
const SVGNS = "http://www.w3.org/2000/svg";

/* ---------- küçük yardımcılar ---------- */
function h(etiket, oz, ...cocuk) {
  const e = document.createElement(etiket);
  for (const k in oz || {}) {
    const v = oz[k];
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v; else if (k === "text") e.textContent = v;
    else if (k === "style") e.style.cssText = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const c of cocuk) if (c !== null && c !== undefined && c !== false) e.append(c);
  return e;
}
function s(etiket, oz) { const e = document.createElementNS(SVGNS, etiket); for (const k in oz || {}) e.setAttribute(k, oz[k]); return e; }
function ikon(ad) { const v = s("svg", {viewBox: "0 0 20 20", class: "tv-ikon"}); v.append(s("path", {d: IKON[ad]})); return v; }
function hafiza(k, v) { try { const x = localStorage.getItem(k); return x === null ? v : JSON.parse(x); } catch (e) { return v; } }
function hafizaYaz(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
function yeniId() { let x = ""; while (x.length < 10) x += Math.random().toString(36).slice(2); return x.slice(0, 10); }
const sinirla = (v, a, b) => Math.max(a, Math.min(b, v));
function uyar(m) { if (typeof bildir === "function") bildir(m); }

const OTURUM = (() => { let o = hafiza("pano.oturum", null); if (!/^[0-9a-z]{4,20}$/.test(o || "")) { o = yeniId(); hafizaYaz("pano.oturum", o); } return o; })();

/* ---------- görünüm: DOM ---------- */
const CSS = `
#tuval{position:absolute;inset:0;overflow:hidden;display:none;background-color:#FAF9F6;touch-action:none;user-select:none;
  -webkit-user-select:none;outline:none;font-family:var(--sans)}
#tuval.on{display:block}
#tuval.k-el,#tuval.k-bosluk{cursor:grab}#tuval.k-kaydir{cursor:grabbing}
#tuval.k-ciz{cursor:crosshair}#tuval.k-silgi{cursor:cell}
.tv-dunya{position:absolute;left:0;top:0;transform-origin:0 0}
.tv-katman,.tv-duzen{position:absolute;left:0;top:0}
.tv-gecici{position:absolute;left:0;top:0;width:1px;height:1px;overflow:visible;pointer-events:none}
.tv-n{position:absolute;box-sizing:border-box}
.tv-m{text-align:center;line-height:1.25;white-space:pre-wrap;overflow-wrap:anywhere;color:#141413;max-height:100%;overflow:hidden}
.tv-not{border:1px solid;border-radius:2px;display:flex;align-items:center;justify-content:center;cursor:move}
.tv-sekil{display:flex;align-items:center;justify-content:center;cursor:move}
.tv-sekil svg{position:absolute;left:0;top:0;width:100%;height:100%;overflow:visible}
.tv-sekil .tv-m{position:relative}
.tv-yazi{line-height:1.25;font-weight:500;white-space:pre-wrap;overflow-wrap:anywhere;cursor:move;min-width:8px;min-height:1em}
.tv-yazi.oto{white-space:pre;width:auto}
.tv-yazi.bos{outline:1px dashed #CFCBC0}
.tv-cerceve{border:1px solid #CFCBC0;background:#FDFCFA;border-radius:2px;pointer-events:none}
.tv-cb{position:absolute;left:-1px;bottom:100%;margin-bottom:calc(6px * var(--iz,1));font:500 calc(12px * var(--iz,1))/1.2 var(--mono);
  letter-spacing:.06em;text-transform:uppercase;color:#141413;pointer-events:auto;cursor:move;white-space:nowrap;max-width:100%;
  overflow:hidden;text-overflow:ellipsis}
.tv-cb i{display:inline-block;width:.6em;height:.6em;margin-right:.6em;vertical-align:.05em}
.tv-cb.bos{color:#9C998F}
.tv-kalem,.tv-bag{pointer-events:none}
.tv-kalem svg,.tv-bag svg{position:absolute;left:0;top:0;width:100%;height:100%;overflow:visible}
.tv-vur{fill:none;stroke:transparent;stroke-linecap:round;stroke-linejoin:round;pointer-events:stroke;cursor:move}
.tv-be{position:absolute;transform:translate(-50%,-50%);background:#FAF9F6;padding:1px 6px;font-size:14px;line-height:1.3;
  white-space:pre;pointer-events:auto;cursor:move;border-radius:2px}
.tv-katman .tv-not:hover,.tv-katman .tv-sekil:hover,.tv-katman .tv-yazi:hover,.tv-katman .tv-gorsel:hover{outline:1px solid rgba(200,75,49,.45);outline-offset:1px}
.tv-gorsel{border:1px solid #CFCBC0;border-radius:2px;background:#FFFFFF;cursor:move;display:flex;flex-direction:column;overflow:hidden}
.tv-gorsel img{flex:1;min-height:0;width:100%;height:100%;object-fit:contain;display:block;pointer-events:none;user-select:none}
.tv-gorsel .tv-gm{flex:none;padding:4px 8px;border-top:1px solid #E5E3DC;background:#FDFCFA;font-size:12px;line-height:1.3;color:#141413;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-align:center}
.tv-duzende .tv-m,.tv-duzende.tv-yazi,.tv-duzende .tv-cb,.tv-duzende .tv-be{visibility:hidden}
.tv-ekap{position:absolute;display:flex;align-items:center;justify-content:center}
.tv-ed{outline:none;color:#141413;line-height:1.25;white-space:pre-wrap;overflow-wrap:anywhere;cursor:text;user-select:text;
  -webkit-user-select:text;caret-color:#C84B31;min-width:4px}
.tv-ek-not .tv-ed,.tv-ek-sekil .tv-ed{text-align:center}
.tv-ek-yazi{align-items:flex-start;justify-content:flex-start}
.tv-ek-yazi .tv-ed{font-weight:500}
.tv-ek-yazi.oto .tv-ed{white-space:pre}
.tv-ek-cerceve .tv-ed{font-family:var(--mono);font-weight:500;letter-spacing:.06em;text-transform:uppercase;white-space:pre;
  background:#FAF9F6;border-bottom:1px solid #C84B31;min-width:80px}
.tv-ek-bag .tv-ed{font-size:14px;background:#FAF9F6;border:1px solid #C84B31;border-radius:2px;padding:1px 5px;white-space:pre;min-width:40px;text-align:center}
.tv-ed:empty::before{content:attr(data-bos);color:#9C998F}
.tv-ed::selection{background:rgba(200,75,49,.22)}
.tv-ust{position:absolute;inset:0;pointer-events:none}
.tv-sec{position:absolute;border:1px solid #C84B31;pointer-events:none}
.tv-sec.ince{border-color:rgba(200,75,49,.55)}
.tv-sec.grup{border-style:dashed}
.tv-hedef{position:absolute;border:2px solid #C84B31;background:rgba(200,75,49,.06);pointer-events:none}
.tv-kement{position:absolute;border:1px solid #C84B31;background:rgba(200,75,49,.06)}
.tv-onizle{position:absolute;border:1px dashed #141413}
.tv-tut{position:absolute;width:9px;height:9px;margin:-4.5px 0 0 -4.5px;background:#FFFFFF;border:1px solid #C84B31;border-radius:1px;pointer-events:auto}
.tv-tut.uc{width:11px;height:11px;margin:-5.5px 0 0 -5.5px;background:#C84B31;cursor:grab}
.tv-arti{position:absolute;width:20px;height:20px;margin:-10px 0 0 -10px;border:1px solid #CFCBC0;background:#FAF9F6;border-radius:2px;
  pointer-events:auto;cursor:pointer;display:flex;align-items:center;justify-content:center;font:500 14px/1 var(--mono);color:#6E6C66}
.tv-arti:hover{border-color:#C84B31;color:#C84B31}
.tv-cubuk,.tv-arac,.tv-altarac,.tv-zum{position:absolute;display:flex;align-items:center;gap:2px;padding:3px;background:#FAF9F6;
  border:1px solid #CFCBC0;border-radius:2px;z-index:3}
.tv-cubuk{display:none;white-space:nowrap}
.tv-cubuk.on{display:flex}
.tv-arac{left:12px;top:12px;flex-direction:column;max-height:calc(100% - 24px);overflow-y:auto}
.tv-altarac{display:none;left:60px;top:12px}
.tv-altarac.on{display:flex}
.tv-zum{right:12px;bottom:12px}
.tv-d{position:relative;border:1px solid transparent;background:none;color:#141413;border-radius:2px;cursor:pointer;
  display:flex;align-items:center;justify-content:center;font:500 11.5px/1 var(--mono);letter-spacing:.04em;padding:0}
.tv-arac .tv-d{width:38px;height:38px}
.tv-arac .tv-d b{position:absolute;right:3px;bottom:2px;font:400 9px/1 var(--mono);opacity:.5}
.tv-d:hover{border-color:#141413}
.tv-d.on{background:#141413;color:#FAF9F6;border-color:#141413}
.tv-cubuk .tv-d,.tv-altarac .tv-d,.tv-zum .tv-d{height:28px;min-width:28px;padding:0 6px}
.tv-zum .tv-yuzde{min-width:54px}
.tv-d.sil:hover{color:#C84B31;border-color:#C84B31}
.tv-ikon{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.4;stroke-linecap:round;stroke-linejoin:round}
.tv-boya{width:18px;height:18px;margin:0 2px;border-radius:1px;cursor:pointer;border:1px solid rgba(0,0,0,.2);padding:0}
.tv-boya.on{outline:1px solid #141413;outline-offset:2px}
.tv-ayrac{width:1px;height:18px;background:#E5E3DC;margin:0 4px}
.tv-arac .tv-ayrac{width:22px;height:1px;margin:3px 0}
.tv-bos{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);text-align:center;pointer-events:none;color:#9C998F;
  font:400 12px/1.8 var(--mono);letter-spacing:.05em;text-transform:uppercase;display:none}
.tv-bos.on{display:block}
.tv-bos b{color:#141413;font-weight:500}
.tv-olcer{position:absolute;left:-99999px;top:0;visibility:hidden;line-height:1.25;white-space:pre-wrap;overflow-wrap:normal;font-family:var(--sans)}
body:not(.tuval-acik) .tv-ipucu,body.tuval-acik .ipucu dl:not(.tv-ipucu){display:none}
@media (max-width:760px){
  .tv-arac{flex-direction:row;left:8px;right:8px;top:8px;max-height:none;overflow-x:auto;overflow-y:hidden}
  .tv-arac .tv-d{width:36px;height:36px;flex:none}
  .tv-arac .tv-ayrac{width:1px;height:22px;margin:0 3px}
  .tv-altarac{left:8px;top:58px}
  .tv-zum{right:8px;bottom:8px}
}`;
document.head.append(h("style", {text: CSS}));

const sahne = document.getElementById("sahne");
const kok = h("div", {id: "tuval", tabindex: "-1"});
const dunya = h("div", {class: "tv-dunya"});
const katman = h("div", {class: "tv-katman"});
const gecici = s("svg", {class: "tv-gecici"});
const duzenKatman = h("div", {class: "tv-duzen"});
dunya.append(katman, gecici, duzenKatman);
const ust = h("div", {class: "tv-ust"});
const cubuk = h("div", {class: "tv-cubuk"});
const aracCubugu = h("div", {class: "tv-arac"});
const altArac = h("div", {class: "tv-altarac"});
const zum = h("div", {class: "tv-zum"});
const bosIpucu = h("div", {class: "tv-bos"});
bosIpucu.innerHTML = "Boş tuval<br><b>çift tık</b> yeni not · <b>N</b> not · <b>R</b> şekil · <b>O</b> bağ<br>" +
  "<b>Space</b>+sürükle kaydır · <b>Ctrl</b>+tekerlek yakınlaş";
kok.append(dunya, ust, cubuk, aracCubugu, altArac, zum, bosIpucu);
sahne.append(kok);
const olcer = h("div", {class: "tv-olcer"});
document.body.append(olcer);

// sağ paneldeki kısayol listesine tuval satırları
(function () {
  const dl = document.querySelector(".ipucu dl");
  if (!dl) return;
  const satir = (dt, dd) => [h("dt", {text: dt}), (() => { const x = h("dd"); x.innerHTML = dd; return x; })()];
  dl.after(h("dl", {class: "tv-ipucu"}, ...[
    ["Araç", "<b>V</b> seç · <b>H</b> el · <b>N</b> not · <b>R</b> şekil · <b>Y</b> yazı · <b>O</b> bağ · <b>L</b> kalem · <b>S</b> silgi · <b>F</b> çerçeve"],
    ["Tuval", "boş yere <b>çift tık</b> yeni not · <b>Space</b>+sürükle ya da orta tuş kaydır · <b>Ctrl</b>+tekerlek yakınlaş"],
    ["Seçim", "<b>Shift</b>+tık ekle · boşta sürükle: alan seç · <b>çift tık</b> / <b>Enter</b> yaz · <b>Delete</b> sil · oklar it"],
    ["Bağ", "seçili notun yanındaki <b>+</b> bağlı kopya · <b>O</b> ile nesneden nesneye çek"],
    ["Kopya", "<b>Ctrl+C / V</b> · <b>Ctrl+D</b> çoğalt · <b>Ctrl+Z</b> geri al"],
  ].flatMap(([a, b]) => satir(a, b))));
})();

/* ---------- durum ---------- */
let acik = false, tahtaAdi = null, T = null;
let gorunum = {x: 0, y: 0, z: 1};          // ekran = dünya * z + (x, y)
let arac = "sec";
const vars = Object.assign({not: "sari", sekil: "siyah", yazi: "siyah", kalem: "siyah", bag: "siyah", cerceve: "gri",
  sekilTur: "dikdortgen", bagStil: "duz"}, hafiza("pano.tuval.vars", {}));
let secim = new Set();
const yerel = new Map();    // id -> {d: alanlar, yeni, sil, surum}: sunucu onayı gelene dek yerel hâl
let liste = [], harita = new Map(), sunucuda = new Map();
const dugum = new Map();    // id -> {el, imza}
const olcu = new Map();     // yazı nesnesi id -> {w, h} (çizilen boyut)
let is = null;              // sürmekte olan işaretçi hareketi
let duzen = null;           // açık yazı düzenleyici
let bosluk = false;         // Space basılı: kaydırma
let fare = null;            // farenin dünya konumu (yapıştırma için)
let pano = hafiza("pano.tuval.pano", null);
let fontSurum = 0;
const dokunus = new Map();
let sonTik = {t: 0, x: 0, y: 0};

/* ---------- geometri ---------- */
function kalemSinir(n) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const p of n.n) { if (p[0] < x0) x0 = p[0]; if (p[0] > x1) x1 = p[0]; if (p[1] < y0) y0 = p[1]; if (p[1] > y1) y1 = p[1]; }
  return {x: x0, y: y0, w: x1 - x0, h: y1 - y0};
}
function kutu(n) {
  if (n.tur === "kalem") { const b = kalemSinir(n); return {x: n.x + b.x, y: n.y + b.y, w: b.w, h: b.h}; }
  if (n.tur === "bag") {
    const y = bagYol(n); if (!y) return null;
    const xs = y.p.map(q => q[0]), ys = y.p.map(q => q[1]);
    const x0 = Math.min(...xs), y0 = Math.min(...ys);
    return {x: x0, y: y0, w: Math.max(...xs) - x0, h: Math.max(...ys) - y0};
  }
  if (n.tur === "yazi") { const o = olcu.get(n.id); if (o) return {x: n.x, y: n.y, w: o.w, h: o.h}; }
  return {x: n.x, y: n.y, w: n.w, h: n.h};
}
function ucBilgi(u) {
  if (u && u.id) {
    const n = harita.get(u.id);
    if (!n || !KUTU.has(n.tur)) return null;
    const k = kutu(n);
    return {k, sekil: n.tur === "sekil" ? n.sekil : "kutu", m: {x: k.x + k.w / 2, y: k.y + k.h / 2}};
  }
  return u ? {k: null, m: {x: u.x, y: u.y}} : null;
}
function sinirNokta(b, hedef) {
  const {k, m} = b;
  if (!k) return m;
  const dx = hedef.x - m.x, dy = hedef.y - m.y;
  if (!dx && !dy) return m;
  const rx = k.w / 2, ry = k.h / 2;
  let t;
  if (b.sekil === "elips") t = 1 / Math.hypot(dx / rx, dy / ry);
  else if (b.sekil === "baklava") t = 1 / (Math.abs(dx) / rx + Math.abs(dy) / ry);
  else t = Math.min(rx / (Math.abs(dx) || 1e-9), ry / (Math.abs(dy) || 1e-9));
  return t >= 1 ? m : {x: m.x + dx * t, y: m.y + dy * t};
}
function bagYol(n) {
  const A = ucBilgi(n.a), B = ucBilgi(n.b);
  if (!A || !B) return null;
  let p;
  if (n.stil === "dirsek") {
    const dx = B.m.x - A.m.x, dy = B.m.y - A.m.y, yatay = Math.abs(dx) >= Math.abs(dy);
    const yan = (X, isaret) => !X.k ? X.m : yatay
      ? {x: isaret > 0 ? X.k.x + X.k.w : X.k.x, y: X.m.y} : {x: X.m.x, y: isaret > 0 ? X.k.y + X.k.h : X.k.y};
    const pa = yan(A, yatay ? Math.sign(dx) || 1 : Math.sign(dy) || 1), pb = yan(B, yatay ? -(Math.sign(dx) || 1) : -(Math.sign(dy) || 1));
    if (yatay) { const mx = (pa.x + pb.x) / 2; p = [pa, {x: mx, y: pa.y}, {x: mx, y: pb.y}, pb]; }
    else { const my = (pa.y + pb.y) / 2; p = [pa, {x: pa.x, y: my}, {x: pb.x, y: my}, pb]; }
    p = p.filter((q, i) => i === 0 || Math.hypot(q.x - p[i - 1].x, q.y - p[i - 1].y) > 0.5);
  } else {
    p = [sinirNokta(A, B.m), sinirNokta(B, A.m)];
  }
  return {p: p.map(q => [q.x, q.y])};
}
function yolOrtasi(p) {
  let top = 0;
  for (let i = 1; i < p.length; i++) top += Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]);
  let kalan = top / 2;
  for (let i = 1; i < p.length; i++) {
    const l = Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]);
    if (l >= kalan && l > 0) { const t = kalan / l; return [p[i - 1][0] + (p[i][0] - p[i - 1][0]) * t, p[i - 1][1] + (p[i][1] - p[i - 1][1]) * t]; }
    kalan -= l;
  }
  return p[0];
}
function icinde(b, c) { return b.x >= c.x && b.y >= c.y && b.x + b.w <= c.x + c.w && b.y + b.h <= c.y + c.h; }
function ekran(x, y) { return {x: x * gorunum.z + gorunum.x, y: y * gorunum.z + gorunum.y}; }
function dunyaNokta(e) {
  const r = kok.getBoundingClientRect();
  return {x: (e.clientX - r.left - gorunum.x) / gorunum.z, y: (e.clientY - r.top - gorunum.y) / gorunum.z};
}
function icKutu(n) {   // yazının sığacağı iç alan
  const w = n.w, hh = n.h;
  if (n.tur === "sekil" && n.sekil === "elips") return {w: w * 0.72, h: hh * 0.72};
  if (n.tur === "sekil" && n.sekil === "baklava") return {w: w * 0.52, h: hh * 0.52};
  return {w: Math.max(4, w - 28), h: Math.max(4, hh - 24)};
}
function enBuyukYazi(n) {   // notta yazı kutuyla büyür; şekilde biraz daha ölçülü
  return Math.round(n.tur === "not" ? sinirla(Math.min(n.w, n.h) / 6.5, 12, 64) : sinirla(Math.min(n.w, n.h) / 4.5, 12, 48));
}
const sigCache = new Map();
function sigdir(metin, w, hh, enCok) {   // en büyük yazı boyu: notun ve şeklin yazısı kutuya sığsın
  if (!metin) return enCok;
  const k = `${w | 0}|${hh | 0}|${enCok}|${metin}`;
  if (sigCache.has(k)) return sigCache.get(k);
  olcer.style.width = w + "px";
  olcer.textContent = metin;
  let a = 6, b = enCok;
  while (a < b) {
    const m = Math.ceil((a + b) / 2);
    olcer.style.fontSize = m + "px";
    if (olcer.scrollHeight <= hh + 0.5 && olcer.scrollWidth <= w + 0.5) a = m; else b = m - 1;
  }
  if (sigCache.size > 3000) sigCache.clear();
  sigCache.set(k, a);
  return a;
}

/* ---------- birleşik liste: sunucu durumu + yerel (henüz onaylanmamış) değişiklikler ---------- */
function temizle() {
  const surum = (typeof D !== "undefined" && D) ? D.surum : 0;
  for (const [id, y] of yerel) if (y.surum !== null && y.surum !== undefined && surum >= y.surum) yerel.delete(id);
}
function yenile() {
  const ns = (T && T.nesneler) || [];
  sunucuda = new Map(ns.map(n => [n.id, n]));
  liste = []; harita = new Map();
  for (const n of ns) {
    const y = yerel.get(n.id);
    if (y && y.sil) continue;
    const m = y && y.d ? Object.assign({}, n, y.d) : n;
    liste.push(m); harita.set(n.id, m);
  }
  for (const [id, y] of yerel) if (y.yeni && !y.sil && !sunucuda.has(id)) { liste.push(y.d); harita.set(id, y.d); }
  for (const id of [...secim]) if (!harita.has(id)) secim.delete(id);
}
function yerelYaz(id, alanlar) {
  const eski = yerel.get(id);
  const yeni = !!(eski && eski.yeni && !sunucuda.has(id));
  const g = {d: Object.assign({}, eski && !eski.sil ? eski.d : {}, alanlar), yeni, sil: false, surum: null};
  if (yeni) g.d = Object.assign({}, eski.d, alanlar);
  yerel.set(id, g);
  return g;
}

/* ---------- sunucu ---------- */
let sira = Promise.resolve();
function istek(o) {   // işlemler sırayla gider: ekle onaylanmadan taşı gitmesin
  o.tahta = tahtaAdi; o.oturum = OTURUM;
  const p = sira.then(async () => {
    try {
      const r = await fetch("api/islem", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(o)});
      const j = await r.json().catch(() => ({}));
      if (!r.ok) { uyar(j.hata || "Olmadı"); return null; }
      return j.surum || 0;
    } catch (e) { uyar("Sunucuya ulaşılamadı"); return null; }
  });
  sira = p.catch(() => null);
  return p;
}
function onayla(girdiler, surum) {
  for (const [id, g] of girdiler) if (yerel.get(id) === g) { if (surum === null) yerel.delete(id); else g.surum = surum; }
  temizle(); ciz();
}
function degistir(degisim) {   // [{id, ...alanlar}] → yerelde hemen, sunucuya tek istek
  degisim = degisim.filter(d => harita.has(d.id));
  if (!degisim.length) return;
  const girdiler = degisim.map(d => { const {id, ...a} = d; return [id, yerelYaz(id, a)]; });
  ciz();
  istek({tip: "nesne_guncelle", degisim}).then(s => onayla(girdiler, s));
}
function ekle(nesneler, {sec = true} = {}) {
  const girdiler = nesneler.map(n => { const g = {d: n, yeni: true, sil: false, surum: null}; yerel.set(n.id, g); return [n.id, g]; });
  if (sec) secim = new Set(nesneler.filter(n => n.tur !== "bag" || nesneler.length === 1).map(n => n.id));
  ciz();
  istek({tip: "nesne_ekle", nesneler}).then(s => onayla(girdiler, s));
}
function sil(idler) {
  const kume = new Set(idler);
  for (const n of liste) if (n.tur === "bag" && ((n.a.id && kume.has(n.a.id)) || (n.b.id && kume.has(n.b.id)))) kume.add(n.id);
  const giden = [], girdiler = [];
  for (const id of kume) {
    const y = yerel.get(id);
    if (y && y.yeni && !sunucuda.has(id) && y.surum === null && y.bekle) { yerel.delete(id); continue; }   // hiç gönderilmemiş
    const g = {d: null, yeni: false, sil: true, surum: null};
    yerel.set(id, g); girdiler.push([id, g]); giden.push(id);
    secim.delete(id);
  }
  for (const id of kume) secim.delete(id);
  ciz();
  if (giden.length) istek({tip: "nesne_sil", idler: giden}).then(s => onayla(girdiler, s));
}
function geriAl() {
  if (duzen) bitirDuzen(true);
  istek({tip: "geri_al"}).then(() => ciz());
}

/* ---------- çizim ---------- */
let cizBekliyor = false;
function ciz() {
  if (!acik || cizBekliyor) return;
  cizBekliyor = true;
  requestAnimationFrame(() => { cizBekliyor = false; if (acik) cizHemen(); });
}
function cizHemen() {
  temizle(); yenile();
  if (duzen && !harita.has(duzen.id)) { duzen.kap.remove(); duzen = null; uyar("Düzenlediğin nesne silindi"); }
  dugumleriCiz();
  gorunumUygula();
  if (duzen) duzenKonum();
  aracCiz();
  bosIpucu.classList.toggle("on", !liste.length && !is);
  const geri = document.getElementById("geri");
  if (geri) {
    const n = (T.geri_oturum || []).filter(o => o === OTURUM || o === null).length;
    geri.disabled = !n;
    geri.title = n ? `Karalamada son yaptığını geri al (${n})` : "Karalamada geri alınacak bir şey yok";
  }
}

function nesneEl(n, yol) {
  const [koyu, acikR, kenar] = RENK[n.renk] || RENK.siyah;
  const duzende = duzen && duzen.id === n.id ? " tv-duzende" : "";
  if (n.tur === "not" || n.tur === "sekil") {
    const d = h("div", {class: `tv-n tv-${n.tur}${duzende}`, "data-nid": n.id,
      style: `left:${n.x}px;top:${n.y}px;width:${n.w}px;height:${n.h}px`});
    if (n.tur === "not") { d.style.background = acikR; d.style.borderColor = kenar; }
    else {
      const v = s("svg", {viewBox: `0 0 ${n.w} ${n.h}`, preserveAspectRatio: "none"});
      const st = {fill: acikR, stroke: koyu, "stroke-width": 1.5};
      const w = n.w, hh = n.h, i = 0.75;
      if (n.sekil === "elips") v.append(s("ellipse", {cx: w / 2, cy: hh / 2, rx: w / 2 - i, ry: hh / 2 - i, ...st}));
      else if (n.sekil === "baklava") v.append(s("polygon", {points: `${w / 2},${i} ${w - i},${hh / 2} ${w / 2},${hh - i} ${i},${hh / 2}`, ...st}));
      else v.append(s("rect", {x: i, y: i, width: w - 2 * i, height: hh - 2 * i, rx: n.sekil === "yuvarlak" ? Math.min(24, Math.min(w, hh) * 0.18) : 0, ...st}));
      d.append(v);
    }
    if (n.metin) {
      const ic = icKutu(n);
      d.append(h("div", {class: "tv-m", text: n.metin, style: `width:${ic.w}px;max-height:${ic.h}px;font-size:${sigdir(n.metin, ic.w, ic.h, enBuyukYazi(n))}px`}));
    }
    return d;
  }
  if (n.tur === "yazi") {
    return h("div", {class: `tv-n tv-yazi${n.oto !== false ? " oto" : ""}${n.metin ? "" : " bos"}${duzende}`, "data-nid": n.id, text: n.metin,
      style: `left:${n.x}px;top:${n.y}px;font-size:${n.boyut || 24}px;color:${koyu}` + (n.oto !== false ? "" : `;width:${n.w}px`)});
  }
  if (n.tur === "gorsel") {
    return h("div", {class: "tv-n tv-gorsel", "data-nid": n.id, style: `left:${n.x}px;top:${n.y}px;width:${n.w}px;height:${n.h}px`},
      h("img", {src: "api/tuval/gorsel/" + n.gorsel_id, alt: n.metin || n.ad || "Görsel", draggable: "false"}),
      n.metin ? h("div", {class: "tv-gm", text: n.metin}) : null);
  }
  if (n.tur === "cerceve") {
    return h("div", {class: `tv-n tv-cerceve${duzende}`, "data-nid": n.id, style: `left:${n.x}px;top:${n.y}px;width:${n.w}px;height:${n.h}px`},
      h("div", {class: "tv-cb" + (n.metin ? "" : " bos")}, h("i", {style: `background:${koyu}`}), document.createTextNode(n.metin || "Çerçeve")));
  }
  if (n.tur === "kalem") {
    const b = kalemSinir(n), P = 8;
    const d = h("div", {class: "tv-n tv-kalem", "data-nid": n.id,
      style: `left:${n.x + b.x - P}px;top:${n.y + b.y - P}px;width:${b.w + 2 * P}px;height:${b.h + 2 * P}px`});
    const v = s("svg", {viewBox: `${b.x - P} ${b.y - P} ${b.w + 2 * P} ${b.h + 2 * P}`});
    const yolD = puruzsuz(n.n);
    v.append(s("path", {d: yolD, fill: "none", stroke: koyu, "stroke-width": 2.5, "stroke-linecap": "round", "stroke-linejoin": "round"}),
      s("path", {d: yolD, class: "tv-vur", "stroke-width": 14}));
    d.append(v);
    return d;
  }
  // bağ
  const p = yol.p, P = 24;
  const xs = p.map(q => q[0]), ys = p.map(q => q[1]);
  const x0 = Math.min(...xs) - P, y0 = Math.min(...ys) - P, w = Math.max(...xs) - x0 + P, hh = Math.max(...ys) - y0 + P;
  const d = h("div", {class: "tv-n tv-bag", "data-nid": n.id, style: `left:${x0}px;top:${y0}px;width:${w}px;height:${hh}px`});
  const v = s("svg", {viewBox: `${x0} ${y0} ${w} ${hh}`});
  const cizgi = p.map(q => q.slice());
  const ok = (uc, onceki) => {   // ok ucu: üçgen; çizgi ucun içine taşmasın diye biraz kısalır
    const dx = uc[0] - onceki[0], dy = uc[1] - onceki[1], l = Math.hypot(dx, dy);
    if (l < 1) return null;
    const ux = dx / l, uy = dy / l, L = 11, W = 5;
    return {d: `M${uc[0]} ${uc[1]}L${uc[0] - ux * L - uy * W} ${uc[1] - uy * L + ux * W}L${uc[0] - ux * L + uy * W} ${uc[1] - uy * L - ux * W}z`,
      kisa: [uc[0] - ux * Math.min(8, l), uc[1] - uy * Math.min(8, l)]};
  };
  const uclar = [];
  if (n.uc) { const o = ok(p[p.length - 1], p[p.length - 2]); if (o) { uclar.push(o.d); cizgi[cizgi.length - 1] = o.kisa; } }
  if (n.bas) { const o = ok(p[0], p[1]); if (o) { uclar.push(o.d); cizgi[0] = o.kisa; } }
  const yolD = "M" + cizgi.map(q => q[0] + " " + q[1]).join("L");
  if (secim.has(n.id)) v.append(s("path", {d: "M" + p.map(q => q[0] + " " + q[1]).join("L"), fill: "none", stroke: "#C84B31", "stroke-opacity": 0.18, "stroke-width": 6, "stroke-linejoin": "round"}));
  v.append(s("path", {d: yolD, fill: "none", stroke: koyu, "stroke-width": 1.6, "stroke-linejoin": "round"}));
  for (const u of uclar) v.append(s("path", {d: u, fill: koyu}));
  v.append(s("path", {d: "M" + p.map(q => q[0] + " " + q[1]).join("L"), class: "tv-vur", "stroke-width": 14}));
  d.append(v);
  if (n.metin || duzende) {
    const [mx, my] = yolOrtasi(p);
    d.append(h("div", {class: "tv-be", text: n.metin || " ", style: `left:${mx - x0}px;top:${my - y0}px;color:${koyu}`}));
  }
  if (duzende) d.classList.add("tv-duzende");
  return d;
}
function puruzsuz(p) {
  if (p.length < 3) return "M" + p.map(q => q[0] + " " + q[1]).join("L");
  let d = `M${p[0][0]} ${p[0][1]}`;
  for (let i = 1; i < p.length - 1; i++) d += `Q${p[i][0]} ${p[i][1]} ${(p[i][0] + p[i + 1][0]) / 2} ${(p[i][1] + p[i + 1][1]) / 2}`;
  const s2 = p[p.length - 1];
  return d + `L${s2[0]} ${s2[1]}`;
}

function dugumleriCiz() {
  const kalan = new Set(dugum.keys());
  const imzaAl = (n, yol) => (n.tur === "kalem" ? `${n.id}|${n.x}|${n.y}|${n.renk}|${n.n.length}|${n.n[0]}|${n.n[n.n.length - 1]}` : JSON.stringify(n)) +
    (yol ? JSON.stringify(yol.p) + (secim.has(n.id) ? "s" : "") : "") + "|" + (duzen && duzen.id === n.id ? 1 : 0) + "|" + fontSurum;
  // yazı boyu ölçümleri DOM'a dokunmadan önce: araya ekleme girerse her ölçüm tüm sayfayı yeniden dizer
  for (const n of liste) if ((n.tur === "not" || n.tur === "sekil") && n.metin) {
    const g = dugum.get(n.id);
    if (!g || g.imza !== imzaAl(n, null)) { const ic = icKutu(n); sigdir(n.metin, ic.w, ic.h, enBuyukYazi(n)); }
  }
  let i = 0;
  const yerlestir = (n, yol) => {
    const imza = imzaAl(n, yol);
    let g = dugum.get(n.id);
    if (!g || g.imza !== imza) {
      const el = nesneEl(n, yol);
      if (g) g.el.replaceWith(el);
      g = {el, imza}; dugum.set(n.id, g);
      if (n.tur === "yazi") olcu.delete(n.id);
    }
    kalan.delete(n.id);
    if (katman.children[i] !== g.el) katman.insertBefore(g.el, katman.children[i] || null);
    i++;
  };
  for (const n of liste) if (n.tur === "cerceve") yerlestir(n, null);
  for (const n of liste) if (n.tur !== "cerceve" && n.tur !== "bag") yerlestir(n, null);
  for (const n of liste) if (n.tur === "yazi" && !olcu.has(n.id)) {
    const el = dugum.get(n.id).el;
    olcu.set(n.id, {w: Math.max(8, el.offsetWidth), h: Math.max(8, el.offsetHeight)});
  }
  for (const n of liste) if (n.tur === "bag") { const y = bagYol(n); if (y) yerlestir(n, y); }
  for (const id of kalan) { dugum.get(id).el.remove(); dugum.delete(id); olcu.delete(id); }
}

/* ---------- görünüm: kaydır, yakınlaş ---------- */
let gorunumZaman = null;
function gorunumUygula() {
  const {x, y, z} = gorunum;
  dunya.style.transform = `translate(${x}px,${y}px) scale(${z})`;
  dunya.style.setProperty("--iz", String(Math.min(3, 1 / z)));   // çerçeve adı ekranda hep okunur boyda (çok uzakta küçülür)
  let a = 20 * z;
  while (a < 14) a *= 2;
  while (a >= 28) a /= 2;
  kok.style.backgroundSize = `${a}px ${a}px`;
  kok.style.backgroundPosition = `${x - 1}px ${y - 1}px`;
  isaretCiz();
  zumCiz();
  if (duzen) duzenKonum();
  clearTimeout(gorunumZaman);
  gorunumZaman = setTimeout(() => hafizaYaz("pano.tuval.gorunum." + tahtaAdi, gorunum), 300);
}
kok.style.backgroundImage = "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16'%3E%3Ccircle cx='1' cy='1' r='1' fill='%23D3CFC4'/%3E%3C/svg%3E\")";
function yakinlas(z, cx, cy) {   // (cx, cy): tuvale göre ekran noktası, yerinde kalır
  const r = kok.getBoundingClientRect();
  if (cx === undefined) { cx = r.width / 2; cy = r.height / 2; }
  z = sinirla(z, ZUM_EN_AZ, ZUM_EN_COK);
  const wx = (cx - gorunum.x) / gorunum.z, wy = (cy - gorunum.y) / gorunum.z;
  gorunum = {x: cx - wx * z, y: cy - wy * z, z};
  gorunumUygula();
}
function sigdirGorunum() {
  const r = kok.getBoundingClientRect();
  const kk = liste.map(kutu).filter(Boolean);
  if (!kk.length) { gorunum = {x: r.width / 2 - 640, y: r.height / 2 - 360, z: 1}; return gorunumUygula(); }
  const x0 = Math.min(...kk.map(b => b.x)), y0 = Math.min(...kk.map(b => b.y));
  const x1 = Math.max(...kk.map(b => b.x + b.w)), y1 = Math.max(...kk.map(b => b.y + b.h));
  const sol = r.width > 760 ? 64 : 16, ustP = r.width > 760 ? 24 : 60;
  const W = Math.max(50, r.width - sol - 40), H = Math.max(50, r.height - ustP - 60);
  const z = sinirla(Math.min(W / Math.max(1, x1 - x0), H / Math.max(1, y1 - y0), 1.5), ZUM_EN_AZ, ZUM_EN_COK);
  gorunum = {z, x: sol + (W - (x1 - x0) * z) / 2 - x0 * z + 20, y: ustP + (H - (y1 - y0) * z) / 2 - y0 * z + 20};
  gorunumUygula();
}
function zumCiz() {
  const yuzde = Math.round(gorunum.z * 100) + "%";
  if (zum.dataset.y === yuzde) return;
  zum.dataset.y = yuzde;
  zum.replaceChildren(
    dugme("−", "Uzaklaş (−)", () => yakinlas(gorunum.z / 1.25)),
    dugme(yuzde, "100% (Shift+0)", () => yakinlas(1), "tv-yuzde"),
    dugme("+", "Yakınlaş (+)", () => yakinlas(gorunum.z * 1.25)),
    h("span", {class: "tv-ayrac"}),
    dugme("Sığdır", "Hepsini göster (Shift+1)", sigdirGorunum));
}
function dugme(icerik, baslik, tik, sinif) {
  const b = h("button", {class: "tv-d" + (sinif ? " " + sinif : ""), title: baslik, tabindex: "-1", type: "button"},
    typeof icerik === "string" ? document.createTextNode(icerik) : icerik);
  b.addEventListener("pointerdown", e => { e.preventDefault(); e.stopPropagation(); });
  b.addEventListener("click", e => { e.stopPropagation(); tik(e); });
  return b;
}

/* ---------- araç çubuğu ---------- */
function aracSec(a, duzenKalsin) {
  if (duzen && !duzenKalsin) bitirDuzen(true);
  arac = a;
  kok.className = "on" + (arac === "el" ? " k-el" : ["not", "sekil", "yazi", "bag", "kalem", "cerceve"].includes(arac) ? " k-ciz" : arac === "silgi" ? " k-silgi" : "");
  if (bosluk) kok.classList.add("k-bosluk");
  ciz();
}
function aracCiz() {
  const imza = arac + JSON.stringify(vars);
  if (aracCubugu.dataset.i === imza) return;
  aracCubugu.dataset.i = imza;
  aracCubugu.replaceChildren(...ARACLAR.flatMap(([k, ad, tus], i) => {
    const b = dugme(ikon(k), `${ad} (${tus})`, () => aracSec(k), k === arac ? "on" : "");
    b.append(h("b", {text: tus}));
    return i === 2 || i === 8 ? [h("span", {class: "tv-ayrac"}), b] : [b];
  }));
  const parca = [];
  if (arac === "sekil") {
    for (const [k, ad] of SEKIL) parca.push(dugme(ikon(k), ad, () => { vars.sekilTur = k; varsYaz(); }, vars.sekilTur === k ? "on" : ""));
    parca.push(h("span", {class: "tv-ayrac"}));
  }
  if (arac === "bag") {
    parca.push(dugme(ikon("duz"), "Düz bağ", () => { vars.bagStil = "duz"; varsYaz(); }, vars.bagStil === "duz" ? "on" : ""),
      dugme(ikon("dirsek"), "Dirsekli bağ", () => { vars.bagStil = "dirsek"; varsYaz(); }, vars.bagStil === "dirsek" ? "on" : ""),
      h("span", {class: "tv-ayrac"}));
  }
  if (vars[arac] !== undefined) for (const r of Object.keys(RENK)) parca.push(boya(r, vars[arac] === r, () => { vars[arac] = r; varsYaz(); }, arac));
  altArac.replaceChildren(...parca);
  altArac.classList.toggle("on", parca.length > 0);
}
function boya(r, on, tik, tur) {
  const [koyu, acikR] = RENK[r];
  const renkli = tur === "not" ? acikR : koyu;
  const b = h("button", {class: "tv-boya" + (on ? " on" : ""), title: RENK_AD[r], tabindex: "-1", type: "button", style: `background:${renkli}`});
  b.addEventListener("pointerdown", e => { e.preventDefault(); e.stopPropagation(); });
  b.addEventListener("click", e => { e.stopPropagation(); tik(); });
  return b;
}
function varsYaz() { hafizaYaz("pano.tuval.vars", vars); aracCubugu.dataset.i = ""; ciz(); }

/* ---------- seçim işaretleri (ekran katmanı) ---------- */
function ekranKutu(b) { const a = ekran(b.x, b.y); return {x: a.x, y: a.y, w: b.w * gorunum.z, h: b.h * gorunum.z}; }
function kutuEl(b, sinif) { return h("div", {class: sinif, style: `left:${b.x}px;top:${b.y}px;width:${b.w}px;height:${b.h}px`}); }
function secimKutusu() {
  const kk = [...secim].map(id => harita.get(id)).filter(Boolean).map(kutu).filter(Boolean);
  if (!kk.length) return null;
  const x0 = Math.min(...kk.map(b => b.x)), y0 = Math.min(...kk.map(b => b.y));
  return {x: x0, y: y0, w: Math.max(...kk.map(b => b.x + b.w)) - x0, h: Math.max(...kk.map(b => b.y + b.h)) - y0};
}
function isaretCiz() {
  const p = [];
  const hareket = is && is.tur !== "kaydir" && is.tur !== "pinch" && (is.oynadi || ["kement", "olustur", "bag", "kalem", "silgi"].includes(is.tur));
  const secili = [...secim].map(id => harita.get(id)).filter(Boolean);
  if (secili.length === 1 && secili[0].tur === "bag") {
    const y = bagYol(secili[0]);
    if (y) for (const [u, q] of [["a", y.p[0]], ["b", y.p[y.p.length - 1]]]) {
      const e = ekran(q[0], q[1]);
      p.push(h("div", {class: "tv-tut uc", "data-tutamac": u, "data-nid": secili[0].id, style: `left:${e.x}px;top:${e.y}px`,
        title: "Sürükle: başka nesneye bağla"}));
    }
  } else if (secili.length) {
    const sb = secimKutusu();
    if (secili.length > 1) for (const n of secili) if (n.tur !== "bag") { const b = kutu(n); if (b) p.push(kutuEl(ekranKutu(b), "tv-sec ince")); }
    if (sb) {
      const e = ekranKutu(sb);
      if (secili.length === 1) {
        const n = secili[0];
        const pad = n.tur === "kalem" || n.tur === "yazi" ? 4 : 0;
        const r = {x: e.x - pad, y: e.y - pad, w: e.w + 2 * pad, h: e.h + 2 * pad};
        p.push(kutuEl(r, "tv-sec"));
        if (!hareket && !duzen && KUTU.has(n.tur)) {
          const yonler = n.tur === "yazi" ? ["nw", "ne", "se", "sw", "e", "w"] : ["nw", "n", "ne", "e", "se", "s", "sw", "w"];
          for (const yon of yonler) {
            const x = r.x + (yon.includes("w") ? 0 : yon.includes("e") ? r.w : r.w / 2);
            const y = r.y + (yon.includes("n") ? 0 : yon.includes("s") ? r.h : r.h / 2);
            p.push(h("div", {class: "tv-tut", "data-tutamac": yon, "data-nid": n.id,
              style: `left:${x}px;top:${y}px;cursor:${{n: "ns", s: "ns", e: "ew", w: "ew", nw: "nwse", se: "nwse", ne: "nesw", sw: "nesw"}[yon]}-resize`}));
          }
        }
        if (!hareket && !duzen && (n.tur === "not" || n.tur === "sekil")) {
          const d = 22;
          for (const [yon, x, y] of [["sag", r.x + r.w + d, r.y + r.h / 2], ["sol", r.x - d, r.y + r.h / 2], ["alt", r.x + r.w / 2, r.y + r.h + d], ["ust", r.x + r.w / 2, r.y - d]])
            p.push(h("div", {class: "tv-arti", "data-arti": yon, "data-nid": n.id, style: `left:${x}px;top:${y}px`, text: "+",
              title: "Tıkla: bağlı kopya · sürükle: bağ çek"}));
        }
      } else p.push(kutuEl({x: e.x - 4, y: e.y - 4, w: e.w + 8, h: e.h + 8}, "tv-sec grup"));
    }
  }
  if (is && (is.tur === "bag" || is.tur === "uc") && is.hedef) {
    const n = harita.get(is.hedef);
    if (n) p.push(kutuEl(ekranKutu(kutu(n)), "tv-hedef"));
  }
  if (is && is.tur === "kement" && is.son) {
    const a = ekran(Math.min(is.bas.x, is.son.x), Math.min(is.bas.y, is.son.y));
    p.push(kutuEl({x: a.x, y: a.y, w: Math.abs(is.son.x - is.bas.x) * gorunum.z, h: Math.abs(is.son.y - is.bas.y) * gorunum.z}, "tv-kement"));
  }
  if (is && is.tur === "olustur" && is.oynadi) {
    const a = ekran(Math.min(is.bas.x, is.son.x), Math.min(is.bas.y, is.son.y));
    p.push(kutuEl({x: a.x, y: a.y, w: Math.abs(is.son.x - is.bas.x) * gorunum.z, h: Math.abs(is.son.y - is.bas.y) * gorunum.z}, "tv-onizle"));
  }
  ust.replaceChildren(...p);
  cubukCiz(hareket);
}

/* ---------- seçim için yüzen çubuk ---------- */
function cubukCiz(hareket) {
  const secili = [...secim].map(id => harita.get(id)).filter(Boolean);
  if (!secili.length || hareket || duzen) { cubuk.classList.remove("on"); cubuk.dataset.i = ""; return; }
  const imza = JSON.stringify(secili.map(n => [n.id, n.renk, n.sekil, n.stil, n.uc, n.boyut]));
  if (cubuk.dataset.i !== imza) {
    cubuk.dataset.i = imza;
    const turler = new Set(secili.map(n => n.tur));
    const tek = t => turler.size === 1 && turler.has(t);
    const p = [];
    const ortakRenk = secili.every(n => n.renk === secili[0].renk) ? secili[0].renk : null;
    for (const r of Object.keys(RENK)) p.push(boya(r, ortakRenk === r, () => {
      degistir(secili.map(n => ({id: n.id, renk: r})));
      if (turler.size === 1 && vars[secili[0].tur] !== undefined) { vars[secili[0].tur] = r; hafizaYaz("pano.tuval.vars", vars); aracCubugu.dataset.i = ""; }
    }, tek("not") ? "not" : ""));
    if (tek("sekil")) {
      p.push(h("span", {class: "tv-ayrac"}));
      for (const [k, ad] of SEKIL) p.push(dugme(ikon(k), ad, () => degistir(secili.map(n => ({id: n.id, sekil: k}))),
        secili.every(n => n.sekil === k) ? "on" : ""));
    }
    if (tek("bag")) {
      p.push(h("span", {class: "tv-ayrac"}),
        dugme(ikon("duz"), "Düz", () => degistir(secili.map(n => ({id: n.id, stil: "duz"}))), secili.every(n => n.stil !== "dirsek") ? "on" : ""),
        dugme(ikon("dirsek"), "Dirsekli", () => degistir(secili.map(n => ({id: n.id, stil: "dirsek"}))), secili.every(n => n.stil === "dirsek") ? "on" : ""),
        dugme(ikon("uc"), "Ok ucu aç/kapa", () => { const v = !secili.every(n => n.uc); degistir(secili.map(n => ({id: n.id, uc: v}))); },
          secili.every(n => n.uc) ? "on" : ""));
    }
    if (tek("yazi")) {
      p.push(h("span", {class: "tv-ayrac"}),
        dugme(ikon("kucuk"), "Küçült", () => degistir(secili.map(n => ({id: n.id, boyut: Math.max(8, Math.round((n.boyut || 24) / 1.25))})))),
        dugme(ikon("buyuk"), "Büyüt", () => degistir(secili.map(n => ({id: n.id, boyut: Math.min(240, Math.round((n.boyut || 24) * 1.25))})))));
    }
    p.push(h("span", {class: "tv-ayrac"}));
    if (secili.length === 1 && METINLI.has(secili[0].tur)) p.push(dugme(ikon("yaz"), "Yaz (Enter, çift tık)", () => duzenle(secili[0].id)));
    p.push(dugme(ikon("one"), "Öne getir", () => oneGetir(secili.map(n => n.id))));
    p.push(dugme(ikon("sil"), "Sil (Delete)", () => sil([...secim]), "sil"));
    cubuk.replaceChildren(...p);
  }
  cubuk.classList.add("on");
  const sb = secimKutusu(); if (!sb) return;
  const e = ekranKutu(sb), r = kok.getBoundingClientRect();
  const w = cubuk.offsetWidth, hh = cubuk.offsetHeight;
  let y = e.y - hh - 40;
  if (y < 8) y = e.y + e.h + 40;
  if (y + hh > r.height - 8) y = Math.max(8, Math.min(e.y + 8, r.height - hh - 8));
  const x = sinirla(e.x + e.w / 2 - w / 2, 8, Math.max(8, r.width - w - 8));
  cubuk.style.left = x + "px"; cubuk.style.top = y + "px";
}
function oneGetir(idler) {   // çizim sırasında en üste (sunucuda listenin sonuna)
  idler = idler.filter(id => sunucuda.has(id));
  if (idler.length) istek({tip: "nesne_one", idler}).then(() => ciz());
}

/* ---------- yazı düzenleme ---------- */
function duzenle(id, yeniler) {
  const n = harita.get(id);
  if (!n || !METINLI.has(n.tur)) return;
  if (duzen) bitirDuzen(true);
  const ed = h("div", {class: "tv-ed", spellcheck: "false", "data-bos": {not: "Yaz…", sekil: "Yaz…", yazi: "Yazı", cerceve: "Çerçeve adı", bag: "Etiket"}[n.tur]});
  ed.contentEditable = "plaintext-only";
  if (ed.contentEditable !== "plaintext-only") ed.contentEditable = "true";
  ed.textContent = n.metin || "";
  const kap = h("div", {class: "tv-ekap tv-ek-" + n.tur + (n.tur === "yazi" && n.oto !== false ? " oto" : "")}, ed);
  duzenKatman.append(kap);
  duzen = {id, ed, kap, eski: n.metin || "", yeniler: yeniler || null};
  secim = new Set([id]);
  duzenKonum();
  ed.focus({preventScroll: true});
  const r = document.createRange(); r.selectNodeContents(ed);
  r.collapse(false);   // imleç sona: yanlış tuşla yazı silinmesin
  const sec = getSelection(); sec.removeAllRanges(); sec.addRange(r);
  ed.addEventListener("input", () => {
    const sinir = HARF[n.tur];
    if (ed.innerText.length > sinir) { ed.textContent = ed.innerText.slice(0, sinir); uyar(`En çok ${sinir} harf`); }
    duzenKonum();
  });
  ed.addEventListener("keydown", e => {
    e.stopPropagation();
    if (e.isComposing) return;
    if ((e.key === "Enter" && !e.shiftKey) || e.key === "Escape") { e.preventDefault(); bitirDuzen(true); }
  });
  ed.addEventListener("paste", e => {
    e.preventDefault();
    const t = (e.clipboardData && e.clipboardData.getData("text/plain")) || "";
    document.execCommand("insertText", false, t);
  });
  ed.addEventListener("blur", () => setTimeout(() => { if (duzen && duzen.ed === ed && document.activeElement !== ed) bitirDuzen(true); }, 0));
  ciz();
}
function duzenMetni(d = duzen) {
  return (d.ed.innerText || "").replace(/ /g, " ").replace(/\n+$/, "").slice(0, 600);
}
function duzenKonum() {
  const n = harita.get(duzen.id);
  if (!n) return;
  const {kap, ed} = duzen, st = kap.style;
  const [koyu] = RENK[n.renk] || RENK.siyah;
  if (n.tur === "not" || n.tur === "sekil") {
    const ic = icKutu(n);
    Object.assign(st, {left: n.x + "px", top: n.y + "px", width: n.w + "px", height: n.h + "px"});
    ed.style.width = ic.w + "px";
    ed.style.fontSize = sigdir(duzenMetni() || "M", ic.w, ic.h, enBuyukYazi(n)) + "px";
  } else if (n.tur === "yazi") {
    Object.assign(st, {left: n.x + "px", top: n.y + "px", width: n.oto !== false ? "auto" : n.w + "px", height: "auto"});
    Object.assign(ed.style, {fontSize: (n.boyut || 24) + "px", color: koyu, width: n.oto !== false ? "auto" : "100%"});
  } else if (n.tur === "cerceve") {
    const iz = Math.min(3, 1 / gorunum.z);
    Object.assign(st, {left: n.x + "px", top: (n.y - 28 * iz) + "px", width: "auto", height: 22 * iz + "px"});
    ed.style.fontSize = 12 * iz + "px";
  } else if (n.tur === "bag") {
    const y = bagYol(n); if (!y) return;
    const [mx, my] = yolOrtasi(y.p);
    Object.assign(st, {left: mx + "px", top: my + "px", width: "auto", height: "auto", transform: "translate(-50%,-50%)"});
    ed.style.color = koyu;
  }
}
function bitirDuzen(kaydet) {
  if (!duzen) return;
  const d = duzen; duzen = null;
  const v = duzenMetni(d);
  const n = harita.get(d.id);
  const olc = {w: Math.ceil(d.kap.offsetWidth), h: Math.ceil(d.kap.offsetHeight)};
  d.kap.remove();
  if (!n) return ciz();
  if (d.yeniler) {   // henüz sunucuya gitmemiş yeni nesne(ler): yazısıyla birlikte tek seferde
    const ns = d.yeniler.map(id => { const y = yerel.get(id); return y && y.d; }).filter(Boolean);
    for (const id of d.yeniler) yerel.delete(id);
    if (!kaydet || (n.tur === "yazi" && !v.trim())) { secim.clear(); return ciz(); }
    const ana = ns.find(x => x.id === d.id);
    ana.metin = v;
    if (n.tur === "yazi") { ana.w = Math.max(8, olc.w); ana.h = Math.max(8, olc.h); }
    return ekle(ns, {sec: false});
  }
  if (!kaydet || v === d.eski) return ciz();
  if (n.tur === "yazi" && !v.trim()) { sil([n.id]); return; }
  const deg = {id: n.id, metin: v};
  if (n.tur === "yazi") { deg.h = Math.max(8, olc.h); if (n.oto !== false) deg.w = Math.max(8, olc.w); }
  degistir([deg]);
}

/* ---------- yeni nesneler ---------- */
function yeniKutu(tur, x, y, w, hh, ek) {
  const n = Object.assign({id: yeniId(), tur, renk: vars[tur] || "siyah", x: Math.round(x), y: Math.round(y), w: Math.round(w), h: Math.round(hh), metin: ""}, ek || {});
  if (tur === "sekil" && !n.sekil) n.sekil = vars.sekilTur;
  return n;
}
function bekleyenEkle(ns, duzenlenecek) {   // yazısı yazılınca gönderilir
  for (const n of ns) yerel.set(n.id, {d: n, yeni: true, sil: false, surum: null, bekle: true});
  yenile();
  duzenle(duzenlenecek, ns.map(n => n.id));
}
function yeniNot(p) {
  const n = yeniKutu("not", p.x - 80, p.y - 80, 160, 160);
  bekleyenEkle([n], n.id);
}
function yeniYazi(p) {
  const n = yeniKutu("yazi", p.x, p.y - 16, 40, 30, {boyut: 24, oto: true});
  bekleyenEkle([n], n.id);
}
function hizliKopya(kid, yon, nokta) {
  const k = harita.get(kid); if (!k) return;
  const b = kutu(k), bosluk_ = 80;
  let x, y;
  if (nokta) { x = nokta.x - b.w / 2; y = nokta.y - b.h / 2; }
  else {
    x = b.x + {sag: b.w + bosluk_, sol: -b.w - bosluk_, alt: 0, ust: 0}[yon];
    y = b.y + {alt: b.h + bosluk_, ust: -b.h - bosluk_, sag: 0, sol: 0}[yon];
    const dikey = yon === "sag" || yon === "sol";
    for (let i = 0; i < 8; i++) {   // yer doluysa yana kay
      const c = {x, y, w: b.w, h: b.h};
      if (!liste.some(n => KUTU.has(n.tur) && n.tur !== "cerceve" && kesisir(kutu(n), c))) break;
      if (dikey) y += b.h + 40; else x += b.w + 40;
    }
  }
  const n = yeniKutu(k.tur, x, y, b.w, b.h, {renk: k.renk, sekil: k.sekil});
  const bag = {id: yeniId(), tur: "bag", renk: vars.bag, a: {id: kid}, b: {id: n.id}, stil: vars.bagStil, uc: true, bas: false, metin: ""};
  bekleyenEkle([n, bag], n.id);
}
function kesisir(a, b) { return a && b && a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h; }
function kutuAt(p, haric) {   // bağ ucu için noktanın altındaki nesne (çerçeve hariç)
  for (let i = liste.length - 1; i >= 0; i--) {
    const n = liste[i];
    if (!KUTU.has(n.tur) || n.tur === "cerceve" || n.id === haric) continue;
    const b = kutu(n);
    if (b && p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h) return n.id;
  }
  return null;
}

/* ---------- kopyala, yapıştır, çoğalt ---------- */
function kopyaVerisi() {
  const ids = new Set(secim);
  for (const n of liste) if (n.tur === "bag" && n.a.id && n.b.id && ids.has(n.a.id) && ids.has(n.b.id)) ids.add(n.id);
  const ns = liste.filter(n => ids.has(n.id)).map(n => {
    const k = JSON.parse(JSON.stringify(n));
    delete k.eklendi; delete k.degisti;
    if (k.tur === "bag") {   // kopyalanmayan nesneye bağlı uç serbest kalır
      const y = bagYol(n);
      if (k.a.id && !ids.has(k.a.id)) k.a = {x: Math.round(y.p[0][0]), y: Math.round(y.p[0][1])};
      if (k.b.id && !ids.has(k.b.id)) k.b = {x: Math.round(y.p[y.p.length - 1][0]), y: Math.round(y.p[y.p.length - 1][1])};
    }
    return k;
  });
  return ns.length ? ns : null;
}
function yapistir(ns, dx, dy) {
  if (!ns || !ns.length) return;
  const es = new Map(ns.map(n => [n.id, yeniId()]));
  const yeni = ns.map(n => {
    const k = JSON.parse(JSON.stringify(n));
    k.id = es.get(n.id);
    if (k.tur === "bag") {
      for (const u of ["a", "b"]) k[u] = k[u].id ? (es.has(k[u].id) ? {id: es.get(k[u].id)} : null) : {x: k[u].x + dx, y: k[u].y + dy};
      return k.a && k.b ? k : null;
    }
    k.x += dx; k.y += dy;
    return k;
  }).filter(Boolean);
  ekle(yeni);
  secim = new Set(yeni.map(n => n.id));
  ciz();
}
function kutuMerkezi(ns) {
  const kk = ns.map(n => n.tur === "bag" ? null : kutu(n)).filter(Boolean);
  if (!kk.length) return null;
  const x0 = Math.min(...kk.map(b => b.x)), y0 = Math.min(...kk.map(b => b.y));
  return {x: (x0 + Math.max(...kk.map(b => b.x + b.w))) / 2, y: (y0 + Math.max(...kk.map(b => b.y + b.h))) / 2};
}

/* ---------- taşıma ---------- */
function tasinacaklar(idler) {   // çerçeve taşınınca içindekiler de gelir
  const kume = new Set(idler);
  for (const id of idler) {
    const c = harita.get(id);
    if (!c || c.tur !== "cerceve") continue;
    for (const n of liste) {
      if (kume.has(n.id) || n.tur === "cerceve" && n.id === id) continue;
      if (n.tur === "bag") { if (!n.a.id && !n.b.id) { const b = kutu(n); if (b && icinde(b, c)) kume.add(n.id); } continue; }
      const b = kutu(n);
      if (b && icinde(b, c)) kume.add(n.id);
    }
  }
  return [...kume];
}
function kaydirilmis(o, dx, dy) {
  if (o.tur === "bag") {
    if (o.a.id && o.b.id) return null;
    return {a: o.a.id ? o.a : {x: Math.round(o.a.x + dx), y: Math.round(o.a.y + dy)}, b: o.b.id ? o.b : {x: Math.round(o.b.x + dx), y: Math.round(o.b.y + dy)}};
  }
  return {x: Math.round(o.x + dx), y: Math.round(o.y + dy)};
}
let itme = null;
function it(dx, dy) {   // ok tuşları: biriktirip tek istekle
  if (!secim.size) return;
  yenile();   // aynı karede art arda basılırsa önceki itmeyi görsün
  const ids = tasinacaklar([...secim]);
  if (!itme) itme = {ids: new Set()};
  for (const id of ids) { const o = harita.get(id); const a = o && kaydirilmis(o, dx, dy); if (a) { yerelYaz(id, a); itme.ids.add(id); } }
  ciz();
  clearTimeout(itme.z);
  itme.z = setTimeout(() => {
    const ids2 = [...itme.ids]; itme = null;
    yenile();
    const degisim = ids2.map(id => { const o = harita.get(id); if (!o) return null; const a = kaydirilmis(o, 0, 0); return a && Object.assign({id}, a); }).filter(Boolean);
    if (degisim.length) degistir(degisim);
  }, 450);
}

/* ---------- işaretçi ---------- */
function yedekAl(ids) { return new Map(ids.map(id => [id, yerel.get(id)])); }
function yedekDon(y) { for (const [id, g] of y) { if (g) yerel.set(id, g); else yerel.delete(id); } }
function iptal() {
  if (!is) return;
  if (is.yedek) yedekDon(is.yedek);
  gecici.replaceChildren();
  is = null;
  kok.classList.remove("k-kaydir");
  ciz();
}
function nesneAltta(e) {
  const t = e.target.closest && e.target.closest(".tv-katman [data-nid]");
  return t ? t.dataset.nid : null;
}

kok.addEventListener("pointerdown", e => {
  if (e.target.closest(".tv-cubuk,.tv-arac,.tv-altarac,.tv-zum,.tv-ed")) return;
  if (duzen) bitirDuzen(true);
  if (document.activeElement && document.activeElement !== document.body && !kok.contains(document.activeElement)) document.activeElement.blur();
  if (e.pointerType === "touch") {
    dokunus.set(e.pointerId, {x: e.clientX, y: e.clientY});
    if (dokunus.size === 2) {   // iki parmak: yakınlaş + kaydır
      iptal();
      const [a, b] = [...dokunus.values()], r = kok.getBoundingClientRect();
      is = {tur: "pinch", d0: Math.hypot(a.x - b.x, a.y - b.y) || 1, c0: {x: (a.x + b.x) / 2 - r.left, y: (a.y + b.y) / 2 - r.top}, g0: {...gorunum}};
      return;
    }
    if (dokunus.size > 2) return;
  }
  if (is) return;
  e.preventDefault();
  try { kok.setPointerCapture(e.pointerId); } catch (_) {}
  const p = dunyaNokta(e);
  const simdi = performance.now();
  const cift = simdi - sonTik.t < 420 && Math.hypot(e.clientX - sonTik.x, e.clientY - sonTik.y) < 10;
  sonTik = {t: cift ? 0 : simdi, x: e.clientX, y: e.clientY};
  if (e.button === 1 || (e.button === 0 && (bosluk || arac === "el"))) return kaydirBasla(e);
  if (e.button !== 0) return;

  const tut = e.target.closest("[data-tutamac]");
  if (tut) {
    const id = tut.dataset.nid, yon = tut.dataset.tutamac, n = harita.get(id);
    if (!n) return;
    if (yon === "a" || yon === "b") is = {tur: "uc", id, uc: yon, yedek: yedekAl([id]), hedef: null};
    else is = {tur: "boyut", id, yon, bas: p, o: {...n}, k: kutu(n), yedek: yedekAl([id])};
    return ciz();
  }
  const arti = e.target.closest("[data-arti]");
  if (arti) { is = {tur: "arti", kaynak: arti.dataset.nid, yon: arti.dataset.arti, x: e.clientX, y: e.clientY}; return; }

  const nid = nesneAltta(e);
  if (cift && (arac === "sec" || arac === "el")) {
    if (nid && METINLI.has((harita.get(nid) || {}).tur)) return duzenle(nid);
    if (!nid) return yeniNot(p);
  }
  if (arac === "sec") {
    if (nid) {
      const vardi = secim.has(nid);
      if (e.shiftKey) { if (!vardi) secim.add(nid); }
      else if (!vardi) secim = new Set([nid]);
      const ids = tasinacaklar([...secim]);
      is = {tur: "tasi", bas: p, x: e.clientX, y: e.clientY, ids, o: new Map(ids.map(id => [id, harita.get(id)])), yedek: yedekAl(ids),
        kaldir: e.shiftKey && vardi ? nid : null, tek: !e.shiftKey && vardi && secim.size > 1 ? nid : null};
      return ciz();
    }
    if (e.pointerType === "touch") return kaydirBasla(e);
    if (!e.shiftKey) secim.clear();
    is = {tur: "kement", bas: p, son: null, onceki: new Set(secim)};
    return ciz();
  }
  if (arac === "not") { aracSec("sec"); return yeniNot(p); }
  if (arac === "yazi") { aracSec("sec"); return yeniYazi(p); }
  if (arac === "sekil" || arac === "cerceve") { is = {tur: "olustur", nt: arac, bas: p, son: p, x: e.clientX, y: e.clientY}; return; }
  if (arac === "bag") {
    const n = nid && harita.get(nid);
    is = {tur: "bag", a: n && KUTU.has(n.tur) && n.tur !== "cerceve" ? {id: nid} : {x: Math.round(p.x), y: Math.round(p.y)}, son: p, hedef: null};
    return bagOnizle();
  }
  if (arac === "kalem") { is = {tur: "kalem", n: [[p.x, p.y]]}; return kalemOnizle(); }
  if (arac === "silgi") { is = {tur: "silgi", silinen: []}; return silgiDene(e); }
});

function kaydirBasla(e) {
  is = {tur: "kaydir", x: e.clientX, y: e.clientY, g: {...gorunum}};
  kok.classList.add("k-kaydir");
}

kok.addEventListener("pointermove", e => {
  if (e.pointerType === "touch" && dokunus.has(e.pointerId)) dokunus.set(e.pointerId, {x: e.clientX, y: e.clientY});
  const p = dunyaNokta(e);
  fare = p;
  if (!is) return;
  if (is.tur === "pinch") {
    if (dokunus.size < 2) return;
    const [a, b] = [...dokunus.values()], r = kok.getBoundingClientRect();
    const d = Math.hypot(a.x - b.x, a.y - b.y), c = {x: (a.x + b.x) / 2 - r.left, y: (a.y + b.y) / 2 - r.top};
    const z = sinirla(is.g0.z * d / is.d0, ZUM_EN_AZ, ZUM_EN_COK);
    const wx = (is.c0.x - is.g0.x) / is.g0.z, wy = (is.c0.y - is.g0.y) / is.g0.z;
    gorunum = {z, x: c.x - wx * z, y: c.y - wy * z};
    return gorunumUygula();
  }
  if (is.tur === "kaydir") {
    gorunum = {z: is.g.z, x: is.g.x + e.clientX - is.x, y: is.g.y + e.clientY - is.y};
    return gorunumUygula();
  }
  if (is.tur === "tasi") {
    if (!is.oynadi && Math.hypot(e.clientX - is.x, e.clientY - is.y) < 4) return;
    is.oynadi = true;
    let dx = p.x - is.bas.x, dy = p.y - is.bas.y;
    if (e.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }
    is.dx = dx; is.dy = dy;
    for (const id of is.ids) { const o = is.o.get(id); const a = o && kaydirilmis(o, dx, dy); if (a) yerelYaz(id, a); }
    return ciz();
  }
  if (is.tur === "boyut") return boyutla(p, e.shiftKey);
  if (is.tur === "uc") {
    const n = harita.get(is.id); if (!n) return;
    const diger = n[is.uc === "a" ? "b" : "a"].id;
    is.hedef = kutuAt(p, diger);
    yerelYaz(is.id, {[is.uc]: is.hedef ? {id: is.hedef} : {x: Math.round(p.x), y: Math.round(p.y)}});
    is.oynadi = true;
    return ciz();
  }
  if (is.tur === "arti") {
    if (Math.hypot(e.clientX - is.x, e.clientY - is.y) < 6) return;
    is = {tur: "bag", a: {id: is.kaynak}, son: p, hedef: null, arti: true};
  }
  if (is.tur === "bag") {
    is.son = p;
    is.hedef = kutuAt(p, is.a.id);
    bagOnizle();
    return isaretCiz();
  }
  if (is.tur === "kement") {
    is.son = p;
    const c = {x: Math.min(is.bas.x, p.x), y: Math.min(is.bas.y, p.y), w: Math.abs(p.x - is.bas.x), h: Math.abs(p.y - is.bas.y)};
    secim = new Set(is.onceki);
    for (const n of liste) { const b = kutu(n); if (b && icinde(b, c)) secim.add(n.id); }
    return ciz();
  }
  if (is.tur === "olustur") {
    is.son = p;
    if (Math.hypot(e.clientX - is.x, e.clientY - is.y) > 6) is.oynadi = true;
    return isaretCiz();
  }
  if (is.tur === "kalem") {
    const s0 = is.n[is.n.length - 1];
    if (Math.hypot(p.x - s0[0], p.y - s0[1]) * gorunum.z < 1.5) return;
    is.n.push([p.x, p.y]);
    return kalemOnizle();
  }
  if (is.tur === "silgi") return silgiDene(e);
});

function bitir(e) {
  if (e.pointerType === "touch") dokunus.delete(e.pointerId);
  if (!is) return;
  const x = is;
  if (x.tur === "pinch") { if (dokunus.size < 2) is = null; return; }
  is = null;
  kok.classList.remove("k-kaydir");
  gecici.replaceChildren();
  if (e.type === "pointercancel" && x.yedek) { yedekDon(x.yedek); return ciz(); }
  if (x.tur === "kaydir" && e.pointerType === "touch" && Math.hypot(e.clientX - x.x, e.clientY - x.y) < 6) secim.clear();
  if (x.tur === "tasi") {
    if (x.oynadi) {
      const degisim = [];
      for (const id of x.ids) { const o = x.o.get(id); const a = o && kaydirilmis(o, x.dx, x.dy); if (a) degisim.push(Object.assign({id}, a)); }
      if (degisim.length) degistir(degisim);
    } else if (x.kaldir) secim.delete(x.kaldir);
    else if (x.tek) secim = new Set([x.tek]);
  } else if (x.tur === "boyut" || x.tur === "uc") {
    const g = yerel.get(x.id);
    if (x.oynadi && g && g !== x.yedek.get(x.id)) {
      const alan = x.tur === "uc" ? [x.uc] : ["x", "y", "w", "h", "boyut", "oto"];
      const d = {id: x.id};
      for (const k of alan) if (g.d[k] !== undefined) d[k] = g.d[k];
      yedekDon(x.yedek);
      degistir([d]);
    }
  } else if (x.tur === "arti") {
    hizliKopya(x.kaynak, x.yon);
  } else if (x.tur === "bag") {
    const p = x.son, a = x.a;
    const ab = ucBilgi(a);
    const uzun = ab && Math.hypot(p.x - ab.m.x, p.y - ab.m.y) * gorunum.z > 14;
    if (x.arti && !x.hedef) { if (uzun) hizliKopya(a.id, null, p); }
    else if (x.hedef || uzun) {
      ekle([{id: yeniId(), tur: "bag", renk: vars.bag, a, b: x.hedef ? {id: x.hedef} : {x: Math.round(p.x), y: Math.round(p.y)},
        stil: vars.bagStil, uc: true, bas: false, metin: ""}]);
    }
  } else if (x.tur === "olustur") {
    let b;
    if (x.oynadi) b = {x: Math.min(x.bas.x, x.son.x), y: Math.min(x.bas.y, x.son.y), w: Math.max(20, Math.abs(x.son.x - x.bas.x)), h: Math.max(20, Math.abs(x.son.y - x.bas.y))};
    else if (x.nt === "cerceve") b = {x: x.bas.x - 320, y: x.bas.y - 200, w: 640, h: 400};
    else { const [w, hh] = {elips: [160, 110], baklava: [170, 120]}[vars.sekilTur] || [170, 100]; b = {x: x.bas.x - w / 2, y: x.bas.y - hh / 2, w, h: hh}; }
    const n = yeniKutu(x.nt, b.x, b.y, b.w, b.h);
    aracSec("sec");
    bekleyenEkle([n], n.id);
    return;
  } else if (x.tur === "kalem") {
    let n = x.n;
    if (n.length === 1) n = [n[0], [n[0][0] + 0.5, n[0][1] + 0.5]];
    n = sadelestir(n, 0.7 / gorunum.z);
    if (n.length > 1500) n = n.filter((_, i) => i % Math.ceil(n.length / 1500) === 0);
    const x0 = Math.round(Math.min(...n.map(q => q[0]))), y0 = Math.round(Math.min(...n.map(q => q[1])));
    ekle([{id: yeniId(), tur: "kalem", renk: vars.kalem, x: x0, y: y0, n: n.map(q => [Math.round(q[0] - x0), Math.round(q[1] - y0)])}], {sec: false});
  } else if (x.tur === "silgi") {
    if (x.silinen.length) {
      for (const [id, g] of x.silinen) if (yerel.get(id) === g) yerel.delete(id);
      sil(x.silinen.map(([id]) => id));
    }
  }
  ciz();
}
kok.addEventListener("pointerup", bitir);
kok.addEventListener("pointercancel", bitir);
kok.addEventListener("pointerleave", () => { fare = null; });

function boyutla(p, oranli) {
  const {k, o, yon} = is;
  let x = k.x, y = k.y, w = k.w, hh = k.h;
  const dx = p.x - is.bas.x, dy = p.y - is.bas.y, EN_AZ = 20;
  if (yon.includes("e")) w = k.w + dx;
  if (yon.includes("w")) { w = k.w - dx; }
  if (yon.includes("s")) hh = k.h + dy;
  if (yon.includes("n")) { hh = k.h - dy; }
  const kose = yon.length === 2;
  if (o.tur === "yazi" && kose || oranli && kose) {   // köşe: oranı koru (yazıda yazı boyu da büyür)
    const t = Math.max(w / k.w, hh / k.h, EN_AZ / Math.min(k.w, k.h));
    w = k.w * t; hh = k.h * t;
  }
  w = Math.max(EN_AZ, w); hh = Math.max(EN_AZ, hh);
  if (yon.includes("w")) x = k.x + k.w - w;
  if (yon.includes("n")) y = k.y + k.h - hh;
  const a = {x: Math.round(x), y: Math.round(y), w: Math.round(w), h: Math.round(hh)};
  if (o.tur === "yazi") {
    if (kose) a.boyut = Math.max(8, Math.round((o.boyut || 24) * w / k.w));
    else { a.oto = false; delete a.h; }
    if (!kose) { a.y = o.y; }
  }
  yerelYaz(is.id, a);
  is.oynadi = true;
  ciz();
}
function bagOnizle() {
  const x = is, A = ucBilgi(x.a);
  gecici.replaceChildren();
  if (!A) return;
  const yol = bagYol({a: x.a, b: x.hedef ? {id: x.hedef} : {x: x.son.x, y: x.son.y}, stil: vars.bagStil});
  if (!yol) return;
  gecici.append(s("path", {d: "M" + yol.p.map(q => q[0] + " " + q[1]).join("L"), fill: "none", stroke: RENK[vars.bag][0],
    "stroke-width": 1.6, "stroke-dasharray": "6 4"}));
}
function kalemOnizle() {
  gecici.replaceChildren(s("path", {d: puruzsuz(is.n), fill: "none", stroke: RENK[vars.kalem][0], "stroke-width": 2.5,
    "stroke-linecap": "round", "stroke-linejoin": "round"}));
}
function silgiDene(e) {
  const el = document.elementFromPoint(e.clientX, e.clientY);
  const t = el && el.closest && el.closest(".tv-katman .tv-kalem[data-nid]");
  if (!t) return;
  const id = t.dataset.nid;
  if (is.silinen.some(([x]) => x === id)) return;
  const g = {d: null, yeni: false, sil: true, surum: null};
  yerel.set(id, g); is.silinen.push([id, g]);
  ciz();
}
function sadelestir(p, eps) {   // Ramer–Douglas–Peucker
  if (p.length < 3) return p;
  const tut = new Uint8Array(p.length); tut[0] = tut[p.length - 1] = 1;
  const yigin = [[0, p.length - 1]];
  while (yigin.length) {
    const [a, b] = yigin.pop();
    let enUzak = 0, j = -1;
    const [ax, ay] = p[a], [bx, by] = p[b], L = Math.hypot(bx - ax, by - ay) || 1e-9;
    for (let i = a + 1; i < b; i++) {
      const d = Math.abs((bx - ax) * (ay - p[i][1]) - (ax - p[i][0]) * (by - ay)) / L;
      if (d > enUzak) { enUzak = d; j = i; }
    }
    if (enUzak > eps) { tut[j] = 1; yigin.push([a, j], [j, b]); }
  }
  return p.filter((_, i) => tut[i]);
}

kok.addEventListener("wheel", e => {
  e.preventDefault();
  const r = kok.getBoundingClientRect();
  const kat = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? r.height : 1;
  if (e.ctrlKey || e.metaKey) {
    const d = sinirla(e.deltaY * kat, -60, 60);
    return yakinlas(gorunum.z * Math.exp(-d * 0.006), e.clientX - r.left, e.clientY - r.top);
  }
  let dx = e.deltaX * kat, dy = e.deltaY * kat;
  if (e.shiftKey && !dx) { dx = dy; dy = 0; }
  gorunum = {...gorunum, x: gorunum.x - dx, y: gorunum.y - dy};
  gorunumUygula();
}, {passive: false});

/* ---------- klavye ---------- */
addEventListener("keydown", e => {
  if (!acik) return;
  const t = e.target;
  if (t && t.closest && t.closest("input,textarea,select,[contenteditable]")) return;
  const ctrl = e.ctrlKey || e.metaKey;
  const k = (e.key || "").toLocaleLowerCase("tr");
  let ok = true;
  if (e.key === " ") { if (!bosluk) { bosluk = true; kok.classList.add("k-bosluk"); } }
  else if (ctrl) {
    if (k === "z" && !e.shiftKey) geriAl();
    else if (k === "c" || k === "x") {   // tuvalde seçim yoksa tarayıcının kendi kopyalaması çalışsın
      const v = kopyaVerisi();
      if (v) { pano = v; hafizaYaz("pano.tuval.pano", JSON.stringify(v).length < 400000 ? v : null); if (k === "x") sil([...secim]); }
      else ok = false;
    } else if (k === "v") {
      const v = hafiza("pano.tuval.pano", null) || pano;
      const m = v && kutuMerkezi(v);
      if (!v) ok = false;
      else if (m && fare) yapistir(v, Math.round(fare.x - m.x), Math.round(fare.y - m.y)); else yapistir(v, 24, 24);
    } else if (k === "d") yapistir(kopyaVerisi(), 24, 24);
    else if (k === "a") { secim = new Set(liste.map(n => n.id)); ciz(); }
    else if (k === "+" || k === "=") yakinlas(gorunum.z * 1.25);
    else if (k === "-") yakinlas(gorunum.z / 1.25);
    else if (k === "0") yakinlas(1);
    else ok = false;
  } else if (e.altKey) ok = false;
  else if (e.key === "Delete" || e.key === "Backspace") { if (secim.size) sil([...secim]); }
  else if (e.key === "Escape") { if (is) iptal(); else if (secim.size) { secim.clear(); ciz(); } else aracSec("sec"); }
  else if (e.key === "Enter") { const id = [...secim][0]; if (secim.size === 1 && METINLI.has((harita.get(id) || {}).tur)) duzenle(id); else ok = false; }
  else if (e.key.startsWith("Arrow")) {
    const a = e.shiftKey ? 10 : 1;
    it({ArrowLeft: -a, ArrowRight: a}[e.key] || 0, {ArrowUp: -a, ArrowDown: a}[e.key] || 0);
  }
  else if (e.shiftKey && e.code === "Digit1") sigdirGorunum();
  else if (e.shiftKey && e.code === "Digit0") yakinlas(1);
  else if (k === "+" || k === "=") yakinlas(gorunum.z * 1.25);
  else if (k === "-") yakinlas(gorunum.z / 1.25);
  else if (TUS[k] && !e.shiftKey) aracSec(TUS[k]);
  else ok = false;
  if (ok) { e.preventDefault(); e.stopPropagation(); }
}, true);
addEventListener("keyup", e => { if (e.key === " " && bosluk) { bosluk = false; kok.classList.remove("k-bosluk"); } }, true);
addEventListener("blur", () => { bosluk = false; kok.classList.remove("k-bosluk"); });
// üstteki "Geri al" düğmesi karalamadayken tuvalin geri alını çalıştırır
document.addEventListener("click", e => {
  if (acik && e.target.closest && e.target.closest("#geri")) { e.preventDefault(); e.stopPropagation(); geriAl(); }
}, true);
addEventListener("resize", () => setTimeout(() => { if (acik) { boyutAyarla(); gorunumUygula(); } }, 0));
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { sigCache.clear(); fontSurum++; olcu.clear(); ciz(); });

function boyutAyarla() {
  if (innerWidth <= 760) sahne.style.height = Math.round(Math.max(440, innerHeight * 0.74)) + "px";
}

/* ---------- dışarıya açılan ---------- */
window.Tuval = {
  goster(ad) {
    const tahtaEl = document.getElementById("tahta");
    if (!ad) {
      if (!acik) return;
      if (duzen) bitirDuzen(true);
      iptal();
      acik = false;
      kok.classList.remove("on");
      tahtaEl.style.display = "";
      document.body.classList.remove("tuval-acik");
      const geri = document.getElementById("geri");
      if (geri) geri.title = "Son silineni geri getir";
      if (typeof olcekle === "function") olcekle();
      return;
    }
    T = D.tahtalar[ad];
    const araclar = document.getElementById("cizim-araclari");
    if (araclar) araclar.style.display = "none";
    if (!acik || tahtaAdi !== ad) {
      acik = true; tahtaAdi = ad;
      tahtaEl.style.display = "none";
      document.body.classList.add("tuval-acik");
      aracSec(arac);
      boyutAyarla();
      const g = hafiza("pano.tuval.gorunum." + ad, null);
      temizle(); yenile();
      if (g && isFinite(g.x) && isFinite(g.y) && isFinite(g.z) && g.z > 0) { gorunum = {x: g.x, y: g.y, z: sinirla(g.z, ZUM_EN_AZ, ZUM_EN_COK)}; }
      else { dugumleriCiz(); sigdirGorunum(); }
    }
    ciz();
  },
};
})();
