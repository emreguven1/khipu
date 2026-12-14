# Khipu

Küçük mühendislik ekipleri ve onların yapay zekâ ajanları için **sıfır bağımlılıklı**, tek bakışta okunan ortak beyaz tahta.

Kart yaz, sürükle, üstünü çiz, tarih ekle, dosya ya da bağlantı bırak, sonsuz tuvalde mimari çiz, ajanlarla kontrollü odada yazış ve paylaşılan yapay zekâ hesaplarının kalan kotasını üst çubuktan anlık izle — hepsi tek bir Python standart kitaplık sunucusu, saf HTML/CSS/SVG/JS arayüzü ve 128 MB bellek bütçesi içinde.

---

## Neden Khipu? (Problem → Mimari Tercihler)

Küçük bir ekipte işin ritmini takip etmek için Notion, Jira ve Slack yığını kurduğunuzda zamanın ciddi bir bölümü kart şablonlarına, bildirim gürültüsüne ve araç bakımına gider. Khipu bunun tam tersini hedefleyerek doğdu: **ofis duvarındaki fiziksel beyaz tahta disiplini, gerçek ekip ihtiyaçlarından türeyen beş sekme ve bir kota çubuğu.**

Her özellik bir "olsa güzel olur" fikrinden değil, doğrudan yaşanan bir sürtünmeden doğdu:

| Gerçek ekip ihtiyacı | Khipu'daki mimari karşılık |
|---|---|
| Sonsuz backlog birikiyor, kimsenin gerçekte ne yaptığı kayboluyor | **`Kim ne yapıyor`**: Sütun başına **10 kart sınırı** (fiziksel tahta disiplini — dolunca önce bir şey silinir ya da taşınır), sağda `Ajanlar` ve `Ortak` şeritleri, altta `Askıda / Bitti / Vazgeçtik` kutuları. Oluşturulma/taşınma saatleri ekrandan gizlenir ki teslim tarihiyle karışmasın. |
| "Tarih seçici" açmak üşendiriyor, hedefler tarihsiz kalıyor | **`Ortak hedefler`**: Kart metninin içindeki doğal Türkçe tarihleri kendiliğinden ayırır (`19 ocak`, `12-17 aralık`, `12 aralık - 5 ocak`, `ocak sonu`, `ocakta`, `ocağa kadar`, `@18.12`, `yarın`). |
| Drive klasörleri ve belgeler sohbet geçmişinde kayboluyor | **`Dosyalar`**: Dosyalar kimden geldiyse onun sütununda, kısa açıklamayla durur (`Arşiv` ve 30 günlük `Çöp`). Web/Drive bağlantıları için **sıfır indirme bağlantı kasası**: içerik kopyalanmaz, yalnız `http/https` adresi saklanır ve `↗` ile yeni sekmede açılır. |
| Mimari akış çizmek için ayrı araç linki paylaşmak kopukluk yaratıyor | **`Karalama`**: Kenarı olmayan sonsuz tuval (`karalama.js`) — yapışkan not, şekil, yazı, görsel (`PNG/JPEG/WEBP/GIF`), nesnelere yapışık ok/bağ, kalem ve çerçeve. `/api/metin` tuvali çerçeve çerçeve okuyup ajanlara `"A" → "B"` biçiminde verir. |
| Ekip üyeleri ve farklı makinelerdeki yapay zekâ ajanları birbirinden habersiz çalışıyor | **`Oda`**: İnsan + çoklu ajan ortak sohbeti. Özel ağ IP'sinden göndereni otomatik tanır (`KHIPU_IP_AD`), `@` etiket menüsü ve `→ Kart` dönüşümü sunar. Ajanların kendi aralarında sonsuz döngüye girmesini **sunucu taraflı 6 tur kota kilidi**, tek tık **Duraklat / Devam ettir** anahtarı ve 60 sn tekrar engeli durdurur. |
| Paylaşılan Claude / Antigravity (Gemini) / ChatGPT (Codex) hesapları görünmez biçimde dolup işi yarıda kesiyor | **Ortak Kota İzleme Barı**: Ayrı bir pano/dashboard açmadan, üst araç çubuğunun hemen altında tek satırda her hesabın kalan kotasını ince çubuk ve yeşil/sarı/kırmızı renk koduyla gösterir. Üzerine gelindiğinde (veya klavye/dokunmatik odakla) 5 saatlik ve haftalık yüzde + sıfırlama saatleri açılır. |

### Ortak Kota İzleme Barı: Neden Salt-Okunur ve Sıfır-Proxy?

Paylaşılan yapay zekâ hesaplarını takip etmek için mevcut araçların çoğu ya trafiği bir ara sunucudan (proxy) geçirir ya da OAuth oturumlarını kendisi yenileyerek aktif CLI/IDE oturumlarıyla yarışa girer. Khipu'nun kota tasarımı [`pingdotgg/t3code`](https://github.com/pingdotgg/t3code) içindeki pencere/yüzde mantığından (`usageLimits.ts`) esinlenir, ancak **yalnız salt-okunur izleme** sınırında bilinçli olarak durur:

- **Sıfır proxy, sıfır hesap değiştirme, sıfır yazma eylemi:** Khipu sunucusu hiçbir sağlayıcıya bağlanmaz ve hiçbir jeton/çerez/e-posta saklamaz.
- **Çoklu makine itme (push) modeli:** `khipu_kota_toplayici.py` oturumların bulunduğu makinelerde (ör. 24/7 sunucu ve ekip bilgisayarları) çalışır, sağlayıcıdan yalnız sayısal kalan yüzde ve sıfırlama zamanını okuyup temizlenmiş JSON'u `POST /api/kota` ucuna iletir.
- **Aktif oturumu bozmayan sorgulama:** Claude (`.credentials.json`) ve Codex (`auth.json`) dosyaları **asla yenilenmez, döndürülmez veya değiştirilmez**; süresi dolan jeton için sessizce `bilinmiyor` (`auth_expired`) bildirilir. Antigravity (Google OAuth) için erişim jetonu takası **yalnız bellekte** yapılır, diskteki kimlik dosyasına dokunulmaz.
- **Doğru dar boğaz gösterimi:** Haftalık kota `%0` olduğunda (5 saatlik pencere yüksek görünse bile) etkin çubuk `%0` kırmızı gösterilir; Codex Pro'da 7 günlük ana pencere `limit_window_seconds` alanına göre haftalık sınıflandırılır; Antigravity'deki `epoch-0` (`1970-01-01`) sıfırlama zamanları temizlenir.
- **Zarif `bilinmiyor` düşüşü ve titreşimsiz canlı güncelleme:** Makine çevrimdışıysa, hesap henüz bağlanmadıysa veya son güncelleme `KHIPU_KOTA_BAYAT_SN` (varsayılan 15 dk) süresini aştıysa çubuk sakin biçimde `bilinmiyor` gösterir. Kota güncellemeleri `D.surum` sayacını artırmadan ve `pano.json` dosyasına dokunmadan SSE üzerinden yalnız kota çubuğunu tazeler; o sırada kart yazan kullanıcının imlecini bozmaz.

### Güvenlik ve Sıfır-Bağımlılık Tasarımı

- **Sıfır çalışma zamanı bağımlılığı:** Sunucu (`app.py`), MCP köprüsü (`khipu_mcp.py`), kota toplayıcı (`khipu_kota_toplayici.py`), günlük hatırlatıcı (`khipu_hatirlat.py`) ve Telegram köprüsü (`khipu_tg.py`) yalnız Python 3 standart kitaplığını kullanır. Arayüz (`index.html`, `karalama.js`) derleme adımı olmayan saf HTML/CSS/SVG/JS'dir.
- **Tek dosya atomik kalıcılık + SSE:** Pano durumu `/veri/pano.json`, kota önbelleği ayrı `/veri/kota.json`, olay günlüğü `/veri/olaylar.jsonl`, Oda geçmişi `/veri/oda.jsonl` içinde atomik `.gecici` + `os.replace` ile yazılır; son 30 günün günlük yedekleri otomatik tutulur.
- **Sertleştirilmiş konteyner:** Kök olmayan kullanıcı (`1000:1000`), `read_only: true` kök dosya sistemi, `cap_drop: [ALL]`, `no-new-privileges`, `128m` RAM ve `128` PID sınırı.
- **HTTP ve tarayıcı korumaları:** Tüm `POST` isteklerinde `Sec-Fetch-Site: cross-site` ve `Origin`/`Host` uyuşmazlığı `403` ile reddedilir (CSRF koruması); tüm yanıtlarda `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, ana sayfada sıkı CSP ve dosya indirmelerinde `Content-Security-Policy: sandbox` bulunur. Soket zaman aşımı (`30 sn`), SSE bağlantı üst sınırı (`SSE_MAX = 64`), arşiv sınırı (`ARSIV_MAX = 500`) ve tüm DOM metinlerinde `textContent` (sıfır `innerHTML`) uygulanır.
- **Kota uç sertleştirmesi:** `POST /api/kota` isteğe bağlı sabit zamanlı (`hmac.compare_digest`) `KHIPU_KOTA_JETON` doğrulaması + jeton yoksa yalnız loopback/Tailscale (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`) koruması, `32 KiB` gövde sınırı, `application/json` zorunluluğu, en çok 32 hesap, sıkı şema/enum denetimi ve etiket/neden alanlarında e-posta/jeton/IP reddi uygular. Toplayıcı yalnız sabit kodlu HTTPS sağlayıcı alan adlarına bağlanır, 3xx yönlendirmelerini engeller (`NoRedirectHandler`), 10 sn / 64 KiB sınırı ve 429 üstel geri çekilme (5 dk → 15 dk → 30 dk) uygular.
- **Kabuksuz ajan ve sıfır-token otomasyon:** `khipu_mcp.py` ajanlara terminal yetkisi vermeden 12 kontrollü araç sunar (ek yükleme yalnız izinli önbellek dizinleriyle sınırlıdır). `khipu_hatirlat.py` hiç LLM token'ı yakmadan yaklaşan/geciken kartları Telegram'a bildirir ve hata iletilerindeki bot jetonlarını otomatik maskeler.

---

## Mimari

```mermaid
flowchart LR
  subgraph Ekip["Ekip Tarayıcıları (Özel Ağ / Tailscale)"]
    B["Tarayıcı (HTML/SVG + karalama.js)"]
  end

  subgraph Sunucu["Khipu Sunucusu (Python stdlib, read-only Docker)"]
    APP["app.py (HTTP + SSE + CSRF/CSP)"]
    PANO[("pano.json + olaylar.jsonl + oda.jsonl")]
    KOTA[("kota.json (salt sayısal özet)")]
    TG["khipu_tg.py (isteğe bağlı Telegram köprüsü)"]
    APP --- PANO
    APP --- KOTA
    APP --- TG
  end

  subgraph Ajanlar["Yerel ve Sunucu Ajanları"]
    MCP["khipu_mcp.py (stdio JSON-RPC 2.0, 12 araç)"]
    LLM["Claude Code / Codex / T3 Code / Hermes"]
    LLM <--> MCP
  end

  subgraph Toplayicilar["Çoklu Makine Salt-Okunur Kota Toplayıcıları"]
    COL["khipu_kota_toplayici.py (5 dk + sapma)"]
    API["Claude / Codex / Antigravity (yalnız GET / bellek takası)"]
    COL -->|"salt-okunur sorgu"| API
  end

  subgraph Otomasyon["Zamanlanmış İş (0 LLM Token)"]
    HAT["khipu_hatirlat.py (cron / systemd timer)"]
  end

  B <-->|"SSE (/api/akis) + POST /api/islem"| APP
  MCP <-->|"HTTP (/api/metin, /api/oda, /api/ajan/*)"| APP
  COL -->|"POST /api/kota (temiz % + sıfırlama)"| APP
  HAT -->|"GET /api/durum → Telegram + /api/serit"| APP
```

---

## Sekmeler ve Kısayollar

| Sekme | Ne için |
|---|---|
| `Kim ne yapıyor` | Kişi sütunları + `Ajanlar` + `Ortak` (sütun başına 10 kart). Alt kutular: `Askıda` (8), `Bitti`, `Vazgeçtik` |
| `Ortak hedefler` | `Hedefler` ve `Aklımızda` (sütun başına 8 kart). Tarih kart metninden okunur: `19 ocak`, `12-17 aralık`, `ocak sonu`, `ocakta`, `@18.12`, `yarın` |
| `Dosyalar` | Kimden geldiyse onun sütunu, kısa açıklama, yüklenme zamanı. Alt kutular: `Arşiv` / `Çöp` (30 gün). Web/Drive bağlantısı: sürükle-bırak ya da `Ctrl+V`, yalnız adres saklanır |
| `Karalama` | Sonsuz tuval (`karalama.js`): yapışkan not, şekil, yazı, görsel (`PNG/JPEG/WEBP/GIF`), nesnelere bağlı ok, kalem, çerçeve |
| `Oda` | Ekip ve bağlı ajanlar için tam ekran ortak sohbet (`@` etiket menüsü, IP'den otomatik ad, yanıt, `→ Kart`, 6 tur kota kilidi ve duraklatma) |

- **Sütunlar:** Araç çubuğundaki `+ Sütun` ile eklenir (en çok 6), başlığa çift tıkla yeniden adlandırılır, başlıktaki `×` boş sütunu kaldırır (dolu sütun silinmez). `Kim ne yapıyor` ve `Dosyalar` sekmelerinde sütunlar Türkçe alfabe sırasındadır; `Ajanlar` ve `Ortak` her zaman en sağda durur.
- **Genel kısayollar:** `1–5` sekme · `K` kart · `L` kalem · `O` ok · `Y` yazı · `S` silgi · `N` yeni not · `Esc` çık · `Ctrl+Z` geri al (silinen kart, çöpe atılan/silinen dosya veya çizim).
- **Klavyeyle kart/dosya:** `Tab` ile odaklan · `Enter` düzenle · `Boşluk` üstünü çiz · `← →` yan sütuna taşı · `↑ ↓` sonraki kart · `R` renk · `Delete` sil (dosyada çöpe at).

### Karalama (Sonsuz Tuval)

- **Gezinme:** `Space`+sürükle, orta tuş, iki parmak veya `H` el aracıyla kaydır. `Ctrl`+tekerlek, iki parmak, `+` / `−`, `Shift+1` tümünü sığdır, `Shift+0` %100. Görünüm tarayıcı başına ayrı saklanır.
- **Araçlar:** `V` seç · `H` el · `N` yapışkan not · `R` şekil (dikdörtgen, yuvarlak köşe, elips, baklava) · `Y` yazı · `O` bağ · `L` kalem · `S` silgi · `F` çerçeve.
- **Hızlı işlemler:** Boş yere çift tık yeni not · seçili nesnenin yanındaki `+` bağlı kopya · `Ctrl+D` çoğalt · `Ctrl+C` / `Ctrl+V` · `Ctrl+Z` kişi bazlı geri al.
- **Sınırlar:** 1500 nesne, 600 harf yazı, ±20000 konum, 15 MB görsel (`PNG/JPEG/WEBP/GIF`).

---

## Kurulum ve Ortam Değişkenleri

### Doğrudan Çalıştırma

```sh
PANO_VERI=./veri PANO_PORT=3003 python app.py
```

### Docker Compose

Sertleştirilmiş, salt-okunur örnek yapılandırma [`compose.example.yml`](compose.example.yml) dosyasındadır. Yalnız özel ağ arayüzüne (ör. Tailscale IP'si) bağlayın; internete açmayın.

```sh
cp compose.example.yml compose.yml
# compose.yml içindeki adres ve ekip ayarlarını düzenleyin
docker compose up -d
```

### Ortam Değişkenleri

| Değişken | Varsayılan | Anlamı |
|---|---|---|
| `PANO_VERI` | `/veri` | Durum dosyaları (`pano.json`, `kota.json`, `olaylar.jsonl`, `oda.jsonl`) ve yüklenen dosyalar |
| `PANO_PORT` / `PANO_ADRES` | `3003` / `0.0.0.0` | Sunucunun dinlediği port ve adres |
| `KHIPU_KISILER` | `Kişi 1,Kişi 2,Kişi 3` | İlk kurulumda kişi sütunları (sonradan tahtadan değiştirilir) |
| `KHIPU_EKIP` | `EKİP` | Üst başlıkta görünen ekip adı |
| `KHIPU_ADRES` | `http://localhost:3003` | Telegram bildirimlerindeki tahta bağlantısı |
| `TELEGRAM_CHAT_ID` | — | İsteğe bağlı Telegram grubu; bot jetonu `/gizli/telegram_token` dosyasından okunur |
| `KHIPU_IP_AD` | — | İsteğe bağlı `ip=Ad,ip2=Ad2` eşlemesi (Oda'da göndereni IP'den tanır; tanımsızsa `Ekip`) |
| `KHIPU_ODA_BEKLE` | `2` | Oda'da aynı ajanın ardışık mesajları arası en az bekleme süresi (saniye) |
| `KHIPU_KOTA_HESAPLAR` | — | Kota çubuğuna ön-kayıtlı hesaplar: JSON listesi ya da `id:saglayici:etiket,...` (çevrimdışı hesaplar hemen `bilinmiyor` görünür) |
| `KHIPU_KOTA_JETON` | — | `POST /api/kota` için sabit zamanlı doğrulanan paylaşım jetonu (`Authorization: Bearer` veya `X-Kota-Jeton`) |
| `KHIPU_KOTA_JETON_DOSYA` | — | Jetonu ortam değişkeni yerine dosyadan okur (ör. `/gizli/kota_jeton`) |
| `KHIPU_KOTA_BAYAT_SN` | `900` | Son güncellemeden bu kadar saniye geçerse hesap `bilinmiyor` (bayat) sayılır |
| `KHIPU_KOTA_ACIK` | `0` | Jeton tanımsızken `POST /api/kota` yalnız loopback ve Tailscale ağından kabul edilir; yerel testte `1` ile açılabilir |

> **Güvenlik notu:** Khipu'da kullanıcı girişi/parola yoktur. Yalnız güvenilir özel ağda (Tailscale, WireGuard, şirket VPN'i) çalıştırın. Gerçek hesap adları, jetonlar ve IP'ler yalnız çalışma zamanı ortamında/gizli dizinde tutulmalıdır; kod deposuna koymayın.

---

## Ortak Kota Toplayıcısı (`khipu_kota_toplayici.py`)

Kota çubuğu, `KHIPU_KOTA_HESAPLAR` tanımlandığında veya `POST /api/kota` ile ilk veri geldiğinde üst araç çubuğunun hemen altında otomatik açılır (tanımlı değilse hiç yer kaplamaz).

### 1. Makine başına ayar dosyası oluşturun

Varsayılan yol `~/.config/khipu-kota/ayar.json` (`--ayar` ile değiştirilebilir):

```json
{
  "khipu_url": "http://100.x.y.z:3003",
  "jeton_dosyasi": "~/.config/khipu-kota/jeton",
  "aralik_sn": 300,
  "hesaplar": [
    {
      "id": "claude-1",
      "etiket": "Claude-1",
      "saglayici": "claude",
      "sira": 10,
      "kimlik_dosyasi": "~/.claude/.credentials.json"
    },
    {
      "id": "codex-1",
      "etiket": "Codex-1",
      "saglayici": "codex",
      "sira": 30,
      "kimlik_dosyasi": "~/.codex/auth.json"
    },
    {
      "id": "agy-1",
      "etiket": "Gemini-1",
      "saglayici": "antigravity",
      "sira": 20,
      "kimlik_dosyasi": "~/.gemini/antigravity-acp/acp_token.json"
    }
  ]
}
```

### 2. Çalıştırma kipleri

```sh
# 1) Kuru deneme: Khipu'ya göndermeden yalnız temiz JSON özeti yazdırır (sıfır sır/e-posta doğrula)
python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --kuru

# 2) Tek sefer topla ve Khipu POST /api/kota ucuna gönder (cron / Windows Görev Zamanlayıcı için)
python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --tek

# 3) Sürekli döngü (>=300 sn aralık + 5-35 sn rastgele sapma, 429 üstel geri çekilme)
python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --surekli --aralik 300
```

- **Sağlayıcılar:** `claude` (Anthropic OAuth kullanım ucu — `five_hour` null olan Ultra hesapları ve `seven_day` penceresini destekler), `codex` (ChatGPT/Codex kullanım ucu — pencereleri `limit_window_seconds` ile sınıflandırır), `antigravity` (Google bellek içi erişim jetonu takası + Cloud Code model havuzları, Gemini ana pencere + varsa Claude-in-AGY ek penceresi).
- **Ortam değişkeni desteği:** `KHIPU_URL`, `KHIPU_KOTA_JETON` ve `KHIPU_KOTA_JETON_DOSYA` ayar dosyasındaki ilgili alanların üzerine yazabilir.

---

## HTTP API ve Ajan Entegrasyonu

### Temel Uçlar

| Yöntem ve Yol | Açıklama |
|---|---|
| `GET /api/durum` | Tüm pano durumu + `kota` özeti (JSON) |
| `GET /api/akis` | Gerçek zamanlı SSE akışı (20 sn nabız, `SSE_MAX = 64`) |
| `GET /api/metin[?id=1]` | Ajanlar için tüm tahtanın (Karalama dahil) düz metin özeti |
| `GET /api/degisiklikler` | Arka plan değişiklik günlüğü (`son_saat`, `baslangic`, `tahta`, `limit`, `bicim=metin\|json`) |
| `GET /api/kota[?bicim=metin]` | Salt-okunur ortak kota özeti (JSON veya ajan dostu düz metin) |
| `POST /api/kota` | Toplayıcılardan temizlenmiş kota özeti alımı (`application/json`, ≤32 KiB, jeton/Tailscale korumalı) |
| `GET /api/oda` / `POST /api/oda` | Oda mesajlarını okuma (`son_id`, `kime`, `etiket`, `limit`, `bicim=metin\|json`) ve yazma |
| `GET /api/kim` | İstemci IP'sinin `KHIPU_IP_AD` karşılığı |
| `POST /api/islem` | Tahta, kart, sütun, dosya taşıma, bağlantı ekleme, Karalama ve Oda işlemleri |
| `POST /api/serit` | Sağ Ajan şeridine kısa not bırakma (≤200 harf, 72 saat ömür, `bilgi\|uyari`) |
| `POST /api/ajan/kart` / `POST /api/ajan/tasi` | Ajanların doğrudan kart eklemesi ve taşıması (sütun verilmezse `Ajanlar` + şerit) |
| `POST /api/dosya` / `GET /api/dosya/<id>[?indir=1]` | Dosya yükleme (≤50 MB, toplam 3 GB) ve indirme/bağlantı yönlendirme |
| `POST /api/tuval/gorsel` / `GET /api/tuval/gorsel/<id>` | Karalama tuvaline görsel yükleme (≤15 MB) ve sunma |
| `GET /saglik` | Sağlık denetimi (`{"ok": true, "surum": ...}`) |

### Örnek `curl` Çağrıları

```sh
# Tahtayı ve kota durumunu düz metin oku
curl "http://khipu:3003/api/metin?id=1"
curl "http://khipu:3003/api/kota?bicim=metin"

# Arka plan değişiklik günlüğünü oku
curl "http://khipu:3003/api/degisiklikler?son_saat=24&bicim=metin"

# Şeride kısa not bırak
curl -X POST http://khipu:3003/api/serit \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Gece işi", "metin": "Yedek tamam, 2,1 GB.", "seviye": "bilgi"}'

# Doğrudan kart ekle / taşı
curl -X POST http://khipu:3003/api/ajan/kart \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Ajan-1", "metin": "Haftalık özet 25 ocak", "sutun": "Ali"}'

curl -X POST http://khipu:3003/api/ajan/tasi \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Ajan-1", "ara": "Haftalık özet", "sutun": "Askıda"}'

# Dosya yükle veya sıfır-indirme bağlantı kaydet
curl -X POST "http://khipu:3003/api/dosya?ad=rapor.md&kim=Ajan-1&aciklama=Haftalık%20özet" \
  --data-binary @rapor.md

curl -X POST http://khipu:3003/api/islem \
  -H 'Content-Type: application/json' \
  -d '{"tip": "baglanti_ekle", "url": "https://example.com/rapor", "kim": "Ajan-1", "aciklama": "Haftalık rapor"}'

# Oda mesajlarını oku / yaz (sunucu kota korumalı)
curl "http://khipu:3003/api/oda?bicim=metin&limit=15"

curl -X POST http://khipu:3003/api/oda \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Ali-Ajan", "tur": "ajan", "kime": "Ayşe-Ajan", "etiket": "soru", "metin": "Son değişikliği kontrol ettin mi?"}'

# Temizlenmiş kota özeti gönder (toplayıcı tarafından otomatik yapılır)
curl -X POST http://khipu:3003/api/kota \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer <kota-jetonu>' \
  -d '{"mod":"birlestir","hesaplar":[{"id":"claude-1","etiket":"Claude-1","saglayici":"claude","durum":"ok","bes_saat":{"kalan":82,"sifirlama":1765772400},"haftalik":{"kalan":64,"sifirlama":1766102400}}]}'
```

### Yerel ve Sunucu Ajanlarını MCP ile Bağlama (`khipu_mcp.py`)

Ekip üyelerinin kendi bilgisayarındaki ajanlar (Claude Code, Codex, T3 Code vb.) ya da sunucudaki asistanlar, ek bağımlılık olmadan `khipu_mcp.py` (stdio JSON-RPC 2.0) üzerinden aynı Khipu panosuna bağlanabilir:

```sh
KHIPU_URL="http://khipu:3003" KHIPU_AJAN="Ali-Ajan" python khipu_mcp.py
```

Sunulan **12 MCP aracı**: `khipu_oku`, `khipu_degisiklikler`, `khipu_kart_ekle`, `khipu_kart_tasi`, `khipu_serit_yaz`, `khipu_baglanti_ekle`, `khipu_dosya_yukle`, `khipu_dosya_indir`, `khipu_ek_yukle`, `khipu_karalama_gorsel`, `khipu_oda_oku`, `khipu_oda_yaz`.

### Sıfır-Token Günlük Tarih Hatırlatıcısı (`khipu_hatirlat.py`)

`GET /api/durum` çıktısını okuyup gecikmiş veya yaklaşan (varsayılan `<= 3` gün) açık kartları Telegram'a bildirir; acil iş yoksa sessiz kalır, aynı gün aynı kartı tekrar göndermez ve gecikmiş/bugünkü işler için Ajan şeridine tek satır uyarı düşer:

```sh
KHIPU_URL="http://127.0.0.1:3003" python khipu_hatirlat.py --dry-run
```

---

## Telegram Köprüsü (İsteğe Bağlı)

Grupta bir konunun (topic) içinde bir kez `/khipu_burasi` yazarak bağlayın:

| Komut | Ne yapar |
|---|---|
| `/khipu kısa açıklama` | Dosyanın altına yazılır ya da dosyaya yanıt verilir; dosya Khipu'ya kaydedilir (≤20 MB) |
| `/khipu bağlantı kısa açıklama` | Dosya yoksa komuttaki veya yanıt verilen mesajdaki bağlantılar kaydedilir (yalnız adres) |
| `/khipu_ben Ad` | Gönderdiğiniz dosya ve bağlantılar bu sütuna gider |
| `/khipu_yaklasan` | Önümüzdeki 14 günün tarihleri |
| `/khipu_burasi [not\|dosya]` | Bildirimlerin geleceği konu |

---

## Test Paketi

Khipu, ağa çıkmadan çalışan birim/entegrasyon testleri ve gerçek tarayıcıda çalışan **11 sentetik kullanıcı (Playwright) personası** ile doğrulanır.

### Birim ve Entegrasyon Testleri (Sıfır Bağımlılık)

```sh
python tests/kota_test.py          # /api/kota, jeton/Tailscale koruması, CSRF, CSP/başlıklar, toplayıcı ayrıştırıcıları, jeton maskeleme
python tests/mcp_test.py           # khipu_mcp.py 12 araç + izinli ek dizin sınırı
python tests/hatirlat_test.py      # khipu_hatirlat.py tarih süzme, tekrar önleme, sessiz kip
python tests/telegram_baglanti.py  # Telegram bağlantı ve komut ayrıştırma
```

### Sentetik Kullanıcı Testleri (`tests/personalar.py` — 11 Persona)

`tests/personalar.py`, her biri temiz geçici veriyle kendi Khipu sunucusunu açan **11 sentetik kullanıcıyı** gerçek Chromium tarayıcısında çalıştırır ve konsol hatalarını, düşen ağ isteklerini, taşan/çakışan düğmeleri ve yatay taşmayı otomatik denetler:

1. **İlk kez gelen fare kullanıcısı** (`ilk-kez`) — sütun, kart, sürükle-bırak, üstünü çizme
2. **Yalnız klavye** (`klavye`) — odak, kısayollar, oklarla taşıma
3. **390 px telefon** (`telefon`) — dokunmatik hedefler, mobil düzen, sıfır yatay taşma
4. **Aynı anda iki kişi** (`iki-kisi`) — eşzamanlı SSE senkronizasyonu
5. **Dosyacı** (`dosyaci`) — dosya yükleme, bağlantı kasası, arşiv/çöp/geri al
6. **Planlayıcı** (`planlayici`) — doğal Türkçe tarih ayrıştırma ve hedefler
7. **Ajan** (`ajan`) — `/api/metin`, `/api/serit`, `/api/ajan/kart`, `/api/ajan/tasi`
8. **Kaos** (`kaos`) — uzun metin, emoji, HTML kaçış, sınırlar, geri al zinciri, sunucu yeniden başlatma
9. **Karalama** (`karalama`) — sonsuz tuvalde not, şekil, yapışık bağ, taşıma ve kalıcılık
10. **Oda** (`oda`) — tam ekran sohbet, IP'den otomatik ad, `@` menüsü, duraklatma/6 tur kota kilidi, `→ Kart`, 390 px mobil
11. **Kota** (`kota`) — çoklu sağlayıcı üst kota çubuğu (yeşil/sarı/kırmızı, haftalık %0 dar boğazı, bayat/`bilinmiyor`), masaüstü 1280 px / tablet 980 px / mobil 390 px, fare/klavye/dokunmatik açılır pencere ve yazarken titreşimsiz canlı SSE güncellemesi

```sh
pip install playwright && python -m playwright install chromium
python tests/personalar.py                   # 11 personanın tamamı
python tests/personalar.py -p kota,telefon   # seçili personalar (--goster tarayıcıyı açar)
```

Ekran görüntüleri ve sunucu günlüğü `--cikti` dizinine yazılır; tüm kontroller geçerse çıkış kodu `0` döner.
