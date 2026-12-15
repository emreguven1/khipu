# Khipu

> **English TL;DR:** Khipu is a single-server, zero-dependency shared whiteboard for small engineering teams and their AI agents — built with Python 3 stdlib, vanilla HTML/CSS/SVG/JS, single-JSON persistence, and SSE real-time sync inside a 128 MB read-only Docker container. It combines a 10-card-per-column Kanban board, Turkish natural-language deadline parsing, a file & link vault, an infinite diagram canvas, a quota-capped human+agent chat room, a 12-tool stdio MCP server, and a strictly read-only multi-host AI quota bar for shared Claude / Antigravity (Gemini) / Codex accounts. Everything runs on a private network (e.g. Tailscale) with no database, no build step, and no runtime dependencies.

Küçük mühendislik ekipleri ve onların yapay zekâ ajanları için, dış bağımlılığı olmayan ortak beyaz tahta. Adını And uygarlığının düğümlü ip kayıt sistemi *khipu*'dan alır: tüm ekip durumunu ağır arayüzler yerine tek bakışta okunan sade düğümlerde toplamak için tasarlandı.

![Khipu ortak tahta ve kota izleme barı](docs/khipu-kota.png)

---

## Neden Khipu? (Evrim ve Mimari Tercihler)

Küçük bir ekipte Notion, Jira ve Slack yığını kurduğunuzda zamanın ciddi bölümü şablonlara, bildirim gürültüsüne ve araç bakımına gider. Khipu tek bir ilkeden başladı — ofis duvarındaki beyaz tahta disiplini — ve her katmanı gerçek bir ekip sürtünmesine yanıt olarak sırayla eklendi:

1. **Beyaz tahta disiplini (`Kim ne yapıyor`, `Ortak hedefler`, `Dosyalar`):** Sonsuz backlog birikmesini önlemek için kişi sütunlarına **10 kart sınırı** kondu (dolunca önce bir şey silinir ya da taşınır); tarih seçici açma üşengeçliği için kart metninden doğal Türkçe tarih ayrıştırma (`19 ocak`, `ocak sonu`, `yarın`, `@18.12`) yazıldı; sohbet geçmişinde kaybolan belgeler ve Drive klasörleri için içerik kopyalamayan bağlantı kasalı `Dosyalar` sekmesi eklendi.
2. **İnsan + çoklu ajan ortak sohbeti (`Oda`):** Farklı makinelerdeki ekip üyeleri ve ajanlar birbirinden kopuk çalışınca beşinci sekme olarak `Oda` eklendi; özel ağ IP'sinden göndereni tanıma (`KHIPU_IP_AD`), `@` etiket menüsü, tek tık `→ Kart` dönüşümü ve ajanların kendi aralarında sonsuz döngüye girmesini kesen **sunucu taraflı 6 tur kota kilidi** + tek tık **Duraklat** anahtarı kuruldu.
3. **Sonsuz şema tuvali (`Karalama`):** Mimari akış çizmek için dış beyaz tahta linkleri paylaşmak kopukluk yaratınca `karalama.js` ile kenarsız SVG tuvali eklendi; nesnelere yapışık oklar, çerçeveler ve görseller `/api/metin` çıktısında ajanların okuyabileceği `"A" → "B"` metnine dönüştürülür.
4. **Kabuksuz ajan köprüsü (`khipu_mcp.py`), yalıtılmış ajan havuzları ve `khipu_hatirlat.py`:** Ajanlara terminal yetkisi vermeden tahtayı okuyup güncelleyebilmeleri için stdio MCP sunucusu yazıldı; ajan görevleri ve dosyaları insan sütunlarını kirletmemesi için ayrı **Ajanlar** ve **Ajan Dosyaları** panellerine alındı, tüm sağlayıcılar için ortak kural şablonu [`docs/KHIPU-AGENT.md`](docs/KHIPU-AGENT.md) eklendi. Günlük tarih hatırlatmaları için hiç LLM çağrısı yapmayan bağımsız hatırlatıcı eklendi.
5. **Salt-okunur ortak kota özeti (`khipu_kota_toplayici.py`):** Paylaşılan Claude / Antigravity (Gemini) / ChatGPT (Codex) hesapları görünmez biçimde dolup işi yarıda kesince, ayrı bir pano ya da fazladan üst satır açmadan araç çubuğunun soluna tek satırlık kota kapsülü ve çoklu hesap detay paneli eklendi.
6. **Güvenlik sertleştirmesi:** Tek ağdaki araç büyüyünce CSRF (`Sec-Fetch-Site` / `Origin`), isteğe bağlı `Host` beyaz listesi (`KHIPU_IZINLI_HOSTLAR`), taban CSP, güvenlik başlıkları, SSE bağlantı/arşiv üst sınırları ve hata günlüklerinde bot jetonu maskeleme eklendi.

### Ortak Kota İzleme Barı: Neden Salt-Okunur ve Proxy'siz?

Paylaşılan yapay zekâ hesaplarını izleyen pek çok araç trafiği bir ara sunucudan (proxy) geçirir ya da OAuth oturumlarını kendisi yenileyerek aktif CLI/IDE oturumlarıyla yarışa girer. Khipu'nun kota modeli [`pingdotgg/t3code`](https://github.com/pingdotgg/t3code) içindeki pencere ve yüzde hesaplarından (`packages/shared/src/usageLimits.ts`) esinlenir, ancak bilinçli olarak **yalnız salt-okunur izleme** sınırında durur:

- **Proxy yok, hesap değiştirme yok, yazma eylemi yok:** Khipu sunucusu hiçbir sağlayıcıya çıkmaz ve hiçbir jeton, çerez ya da e-posta saklamaz.
- **Çoklu makine itme (push) modeli:** `khipu_kota_toplayici.py` oturumların bulunduğu makinelerde çalışır, yalnız sayısal kalan yüzde ve sıfırlama zamanını okuyup temizlenmiş JSON'u `POST /api/kota` ucuna gönderir.
- **Oturumlara dokunmayan sorgulama:**
  - **Claude** (`.credentials.json`) ve **Codex** (`auth.json`): Yalnız mevcut erişim jetonuyla `GET` sorgusu yapar; **OAuth yenilemesi yapmaz ve kimlik dosyasına yazmaz**. Jeton süresi dolduysa `auth_expired` → `bilinmiyor` bildirir.
  - **Antigravity / Gemini** (`acp_token.json` veya `antigravity-oauth-token`): Cloud Code `POST loadCodeAssist` + `POST fetchAvailableModels` uçlarını çağırır; erişim jetonu eskidiyse Google `refresh_token` takasını **yalnız bellekte** yapar, diskteki kimlik dosyasını asla değiştirmez.
- **Doğru dar boğaz gösterimi:** Haftalık kota `%0` olduğunda (5 saatlik pencere yüksek olsa bile) çubuk `%0` kırmızı gösterilir; ek model havuzlarından biri `%0`'a düşerse çip üzerinde küçük uyarı noktası belirir; Codex Pro'daki 7 günlük ana pencere `limit_window_seconds` alanına göre haftalık sınıflandırılır; Antigravity'nin `epoch-0` (`1970-01-01`) sıfırlama değerleri elenir ve ana pencere açılır kutuda sağlayıcıya uygun biçimde `Havuz kotası` olarak etiketlenir.
- **Geçici hata toleransı ve sade canlı güncelleme:** Geçici `rate_limited` / `probe_failed` / `offline` hatalarında sunucu son geçerli pencereleri koruyup yalnız nedeni günceller ve karar için `KHIPU_KOTA_BAYAT_SN` (varsayılan 15 dk) süresini bekler; `auth_expired` ise anında `bilinmiyor` olur. `guncellendi` zaman damgası toplayıcı saatine güvenmeden sunucu alım anında basılır. Kota güncellemeleri `D.surum` sayacını artırmadan ve `pano.json` dosyasına dokunmadan SSE üzerinden yalnız kota çubuğunu tazeler; o sırada kart yazan kullanıcının odağını bozmaz.

> **Açık şeffaflık (belgelenmemiş sağlayıcı uçları):** Toplayıcı, Anthropic (`/api/oauth/usage`), ChatGPT/Codex (`/backend-api/wham/usage`) ve Cloud Code (`v1internal:fetchAvailableModels`) tarafındaki belgelenmemiş dahili uçlara bağlanır; Claude ve Codex çağrıları ilgili istemci başlıklarını (`User-Agent: claude-code/2.1.273`, `Originator: Codex Desktop`) gönderir. Sağlayıcı değişiklikleri bu sorguları kırabilir ve kullanım koşulları açısından gri alan oluşturabilir; bu nedenle sorgulama en az 5 dk aralık + rastgele sapma + HTTP 429 üstel geri çekilme (5 dk → 15 dk → 30 dk) ile ve kesinlikle salt-okunur tutulur.

### Güvenlik ve Bağımlılıksız Tasarım

- **Yalnız standart kitaplık:** `app.py`, `khipu_mcp.py`, `khipu_kota_toplayici.py`, `khipu_hatirlat.py` ve `khipu_tg.py` yalnız Python 3 standart kitaplığını kullanır. Arayüz (`index.html`, `karalama.js`) derleme adımı olmayan saf HTML/CSS/SVG/JS'dir (yazı tipleri Google Fonts'tan yüklenir, çevrimdışı ortamda sistem yazı tiplerine düşer).
- **Atomik JSON kalıcılık + SSE:** Pano durumu `/veri/pano.json`, kota önbelleği ayrı `/veri/kota.json`, olay günlüğü `/veri/olaylar.jsonl` ve Oda geçmişi `/veri/oda.jsonl` dosyalarına `.gecici` + `os.replace` ile atomik yazılır; son 30 günün günlük yedekleri otomatik saklanır.
- **Sertleştirilmiş konteyner:** Kök olmayan kullanıcı (`1000:1000`), `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`, `128m` RAM ve `128` PID sınırı.
- **HTTP ve tarayıcı korumaları:**
  - Tüm `POST` isteklerinde `Sec-Fetch-Site: cross-site` ve `Origin`/`Host` uyuşmazlığı `403` ile reddedilir; isteğe bağlı `KHIPU_IZINLI_HOSTLAR` ile DNS rebinding saldırılarına karşı `Host` beyaz listesi uygulanabilir.
  - JSON/HTML ve SSE yanıtları `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` ve `Referrer-Policy: no-referrer` taşır. Ana sayfa (`/`) tek-dosya HTML mimarisi gereği `script-src`/`style-src` için `'unsafe-inline'` içeren, ancak `default-src 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`, `base-uri 'self'` ve `object-src 'none'` kurallı taban CSP gönderir; indirilen dosyalar `Content-Security-Policy: sandbox` ile sunulur.
  - Tüm kullanıcı ve sunucu verileri DOM'a `textContent` ile yazılır (`innerHTML` yalnız `karalama.js` içindeki sabit arayüz ipucu/yardım şablonlarında kullanılır).
  - Soket zaman aşımı (`30 sn`), SSE bağlantı üst sınırı (`SSE_MAX = 64`, dolunca `503`) ve arşiv sınırı (`ARSIV_MAX = 500`) uygulanır.
- **Kota uç ve toplayıcı sertleştirmesi:** `POST /api/kota` için sabit zamanlı (`hmac.compare_digest`) `KHIPU_KOTA_JETON` doğrulaması önerilir (jeton tanımsızsa yalnız loopback ve Tailscale `100.64.0.0/10`, `fd7a:115c:a1e0::/48` adreslerine izin verilir); gövde `32 KiB`, `application/json`, en çok 32 hesap, sıkı alan/enum beyaz listesi ve etiket/neden alanlarında e-posta/jeton/IP reddi uygulanır. Toplayıcı yalnız sabit kodlu HTTPS sağlayıcı alan adlarına bağlanır, 3xx yönlendirmelerini engeller (`NoRedirectHandler`) ve yanıtları `10 sn` / `64 KiB` ile sınırlar.
- **Kabuksuz ajan ve maskeli hatırlatıcı:** `khipu_mcp.py` terminal erişimi olmadan 12 kontrollü araç sunar (ek yükleme yalnız izinli önbellek dizinleriyle sınırlıdır). `khipu_hatirlat.py` hata iletilerindeki `/bot<token>/` parçalarını otomatik maskeler.

### Bilinçli Sınırlar (Non-Goals)

Khipu her problemi çözmeye çalışmaz; küçük ve güvenilir bir ekip için kasıtlı olarak dışarıda bırakılanlar:

- **Kullanıcı hesabı / oturum / rol yetkisi yok:** Giriş ekranı yerine özel ağ güven modeline (Tailscale, WireGuard, VPN) dayanır; doğrudan internete açılmamalıdır.
- **Tek süreç, tek JSON dosyası:** Veritabanı ve yatay ölçekleme yoktur; 2–10 kişilik ekiplerin hız ve bakım sadeliği hedeflenir.
- **Kota barı en iyi çaba (best-effort) salt-okunur izleyicidir:** Trafik yönlendirme, merkezi anahtar yönetimi veya otomatik hesap geçişi yapmaz; belgelenmemiş sağlayıcı uçları değişirse `bilinmiyor` durumuna zarifçe düşer.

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
    API["Claude / Codex (GET) · Antigravity (POST + bellek içi Google token)"]
    COL -->|"salt-okunur sorgu"| API
  end

  subgraph Otomasyon["Zamanlanmış İş (LLM Çağrısı Yok)"]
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
| `Kim ne yapıyor` | Kişi sütunları + `Ortak` (sütun başına 10 kart). Alt kutular: `Askıda` (8), `Bitti`, `Vazgeçtik` — bu kutulara taşınan kartlarda kaynak kişi `· Kişi` etiketiyle görünür. Ajan görevleri ayrı **Ajanlar** düğmesi/panelinde tutulur ve ekibin `Askıda / Bitti / Vazgeçtik` kutularına karışmaz |
| `Ortak hedefler` | `Hedefler` ve `Aklımızda` (sütun başına 8 kart). Tarih kart metninden okunur: `19 ocak`, `12-17 aralık`, `ocak sonu`, `ocakta`, `@18.12`, `yarın` |
| `Dosyalar` | Kimden geldiyse onun sütunu, kısa açıklama, yüklenme zamanı; ajanların yüklediği dosya ve bağlantılar ayrı **Ajan Dosyaları** düğmesi/panelinde tutulur. Alt kutular: `Arşiv` / `Çöp` (30 gün). Web/Drive bağlantısı: sürükle-bırak ya da `Ctrl+V`, yalnız adres saklanır |
| `Karalama` | Sonsuz tuval (`karalama.js`): yapışkan not, şekil, yazı, görsel (`PNG/JPEG/WEBP/GIF`), nesnelere bağlı ok, kalem, çerçeve |
| `Oda` | Ekip ve bağlı ajanlar için tam ekran ortak sohbet (`@` etiket menüsü, IP'den otomatik ad, yanıt, `→ Kart`, 6 tur kota kilidi ve duraklatma) |

- **Sütunlar ve yalıtılmış ajan havuzları:** Sütunlar araç çubuğundaki `+ Sütun` ile eklenir (en çok 6), başlığa çift tıkla yeniden adlandırılır, başlıktaki `×` boş sütunu kaldırır (dolu sütun silinmez). `Kim ne yapıyor` ve `Dosyalar` sekmelerinde kişi sütunları Türkçe alfabe sırasındadır; `Ortak` her zaman en sağda durur. Ajan görevleri tahta sütunu yerine araç çubuğundaki **Ajanlar** düğmesi/panelinde, ajan dosya ve bağlantıları ise `Dosyalar` sekmesindeki **Ajan Dosyaları** düğmesi/panelinde yalıtılır (ajan kartları ekibin `Askıda / Bitti / Vazgeçtik` kutularına taşınmaz; tamamlandığında `Ajanlar` havuzunda üstü çizilir). Ekip üyelerinin `Askıda / Bitti / Vazgeçtik` kutularına taşıdığı kartlar hangi kişiden geldiğini kaybetmemesi için `· Kişi` kaynak etiketi taşır. Kartların oluşturulma ve taşınma saatleri teslim tarihiyle karışmasın diye ekranda gizlenir.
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
# compose.yml içindeki adres, ekip ve kota jetonu ayarlarını düzenleyin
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
| `KHIPU_IZINLI_HOSTLAR` | — | İsteğe bağlı virgülle ayrılmış `Host` beyaz listesi (DNS rebinding koruması); yerel ajan, hatırlatıcı, toplayıcı veya sağlık denetimi `localhost` kullanıyorsa `127.0.0.1:3003,localhost:3003` de eklenmelidir |
| `TELEGRAM_CHAT_ID` | — | İsteğe bağlı Telegram grubu; bot jetonu `/gizli/telegram_token` dosyasından okunur |
| `KHIPU_IP_AD` | — | İsteğe bağlı `ip=Ad,ip2=Ad2` eşlemesi (Oda'da göndereni IP'den tanır; tanımsızsa `Ekip`) |
| `KHIPU_ODA_BEKLE` | `2` | Oda'da aynı ajanın ardışık mesajları arası en az bekleme süresi (saniye) |
| `KHIPU_KOTA_HESAPLAR` | — | Kota çubuğuna ön-kayıtlı hesaplar: JSON listesi ya da `id:saglayici:etiket,...` (çevrimdışı hesaplar hemen `bilinmiyor` görünür) |
| `KHIPU_KOTA_JETON` | — | **Önerilen:** `POST /api/kota` için sabit zamanlı doğrulanan paylaşım jetonu (`Authorization: Bearer` veya `X-Kota-Jeton`) |
| `KHIPU_KOTA_JETON_DOSYA` | — | Jetonu ortam değişkeni yerine salt-okunur dosyadan okur (ör. `/gizli/kota_jeton`) |
| `KHIPU_KOTA_BAYAT_SN` | `900` | Son geçerli güncellemeden bu kadar saniye geçerse hesap `bilinmiyor` (bayat) sayılır |
| `KHIPU_KOTA_ACIK` | `0` | Jeton tanımsızken `POST /api/kota` yalnız loopback/Tailscale adreslerinden kabul edilir; yerel testte `1` ile açılabilir |

> **Docker kurulumu notu:** Yayınlanmış port (`ports:`) ile çalışan bir Docker konteynerine aynı makineden bağlanan toplayıcı, konteynere Docker köprü IP'si (`172.x`) üzerinden gelir; bu adres loopback ya da Tailscale sayılmaz ve jetonsuz istek `403` alır. Bu nedenle Docker kurulumlarında `KHIPU_KOTA_JETON_DOSYA` (veya `KHIPU_KOTA_JETON`) kullanılması varsayılan öneridir; IP kapısı yalnız ikincil korumadır.

---

## Ortak Kota Toplayıcısı (`khipu_kota_toplayici.py`)

Kota kapsülü, `KHIPU_KOTA_HESAPLAR` tanımlandığında veya `POST /api/kota` ile ilk veri geldiğinde araç çubuğunun solunda açılır (tanımlı değilse hiç yer kaplamaz); üzerine gelindiğinde ya da tıklandığında tüm hesapları sağlayıcıya göre gruplayan detay panelini gösterir.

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
# 1) Kuru deneme: Khipu'ya göndermeden yalnız temiz JSON özeti yazdırır (sır/e-posta olmadığını doğrula)
python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --kuru

# 2) Tek sefer topla ve Khipu POST /api/kota ucuna gönder (cron / systemd timer / Görev Zamanlayıcı için)
python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --tek

# 3) Sürekli döngü (>=300 sn aralık + 5-35 sn rastgele sapma, 429 üstel geri çekilme)
python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --surekli --aralik 300
```

- **Ortam değişkeni geçersiz kılma:** `KHIPU_URL`, `KHIPU_KOTA_JETON` ve `KHIPU_KOTA_JETON_DOSYA` ayar dosyasındaki ilgili alanların üzerine yazabilir.
- **Eski hesap temizliği (`mod: "degistir"`):** Toplayıcı varsayılan olarak `"mod": "birlestir"` gönderir; böylece farklı makineler birbirinin hesabını ezmez. Bir hesabı kalıcı olarak kaldırmak isterseniz yalnız güncel hesap listesiyle `"mod": "degistir"` gönderebilirsiniz (`KHIPU_KOTA_HESAPLAR` içindeki ön-kayıtlı yuvalar korunur).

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
| `POST /api/ajan/kart` / `POST /api/ajan/tasi` | Ajanların doğrudan kart eklemesi ve taşıması (sütun verilmezse ayrı **Ajanlar** havuzu + şerit; ajan kartları ekibin `Askıda/Bitti/Vazgeçtik` kutularına taşınmaz, bittiğinde havuzda üstü çizilir) |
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

# Dosya yükle veya içerik indirmeden bağlantı kaydet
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

# Temizlenmiş kota özeti gönder (toplayıcı tarafından otomatik yapılır; silinen hesabı temizlemek için mod: "degistir")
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

### Evrensel Ajan Protokolü ve Kural Şablonu ([`docs/KHIPU-AGENT.md`](docs/KHIPU-AGENT.md))

Khipu'yu **Claude Code (`CLAUDE.md`)**, **Warp (Rules/Drive)**, **T3 Code (Custom Instructions)**, **Codex (`AGENTS.md`)**, **Cursor (`.cursorrules`)**, **Antigravity**, **Windsurf** veya **Hermes** ile kullanan ekipler, sağlayıcıdan bağımsız ortak ajan kurallarını ve hazır MCP yapılandırma şablonlarını doğrudan [`docs/KHIPU-AGENT.md`](docs/KHIPU-AGENT.md) dosyasından kopyalayıp kullanabilir:

- **İnsan vs. Ajan havuz sınırları:** Ajan görevleri ayrı **Ajanlar** havuzuna, dosya/bağlantıları **Ajan Dosyaları** havuzuna gider; ekip üyelerinin sütunlarına ve `Askıda / Bitti / Vazgeçtik` kutularına dokunulmaz.
- **Oda ve döngü disiplini:** Boş onay mesajları yasaktır; yalnız karar, devir, net soru veya uyarı için yazılır ve sunucu taraflı 6 tur kota kilidine uyulur.
- **Salt-okunur kota ve sır hijyeni:** Kota yalnızca okunur (`<%20` veya haftalık `%0` uyarısı verilir, hesap/kimlik dosyasına asla dokunulmaz) ve hiçbir alana anahtar/jeton yazılmaz.

### Günlük Tarih Hatırlatıcısı (`khipu_hatirlat.py`)

LLM çağrısı yapmadan `GET /api/durum` çıktısını okuyup gecikmiş veya yaklaşan (varsayılan `<= 3` gün) açık kartları Telegram'a bildirir; acil iş yoksa sessiz kalır, aynı gün aynı kartı tekrar göndermez ve gecikmiş/bugünkü işler için Ajan şeridine tek satır uyarı düşer:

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

### Birim ve Entegrasyon Testleri (Standart Kitaplık)

```sh
python tests/kota_test.py          # /api/kota, jeton/Tailscale/Host koruması, CSRF, CSP/başlıklar, geçici hata toleransı, toplayıcı ayrıştırıcıları, jeton maskeleme
python tests/mcp_test.py           # khipu_mcp.py 12 araç + izinli ek dizin sınırı
python tests/hatirlat_test.py      # khipu_hatirlat.py tarih süzme, tekrar önleme, sessiz kip
python tests/telegram_baglanti.py  # Telegram bağlantı ve komut ayrıştırma
```

### Sentetik Kullanıcı Testleri (`tests/personalar.py` — 11 Persona)

`tests/personalar.py`, her biri temiz geçici veriyle kendi Khipu sunucusunu açan **11 sentetik kullanıcıyı** gerçek Chromium tarayıcısında çalıştırır ve konsol hatalarını, düşen ağ isteklerini, taşan/çakışan düğmeleri ve yatay taşmayı otomatik denetler:

1. **İlk kez gelen fare kullanıcısı** (`ilk-kez`) — sütun, kart, sürükle-bırak, üstünü çizme
2. **Yalnız klavye** (`klavye`) — odak, kısayollar, oklarla taşıma
3. **390 px telefon** (`telefon`) — dokunmatik hedefler, mobil düzen, yatay taşma denetimi
4. **Aynı anda iki kişi** (`iki-kisi`) — eşzamanlı SSE senkronizasyonu
5. **Dosyacı** (`dosyaci`) — dosya yükleme, bağlantı kasası, arşiv/çöp/geri al
6. **Planlayıcı** (`planlayici`) — doğal Türkçe tarih ayrıştırma ve hedefler
7. **Ajan** (`ajan`) — `/api/metin`, `/api/serit`, `/api/ajan/kart`, `/api/ajan/tasi`
8. **Kaos** (`kaos`) — uzun metin, emoji, HTML kaçış, sınırlar, geri al zinciri, sunucu yeniden başlatma
9. **Karalama** (`karalama`) — sonsuz tuvalde not, şekil, yapışık bağ, taşıma ve kalıcılık
10. **Oda** (`oda`) — tam ekran sohbet, IP'den otomatik ad, `@` menüsü, duraklatma/6 tur kota kilidi, `→ Kart`, 390 px mobil
11. **Kota** (`kota`) — çoklu sağlayıcı üst kota çubuğu (yeşil/sarı/kırmızı, haftalık %0 dar boğazı, ek havuz uyarı noktası, bayat/`bilinmiyor`), masaüstü 1280 px / tablet 980 px / mobil 390 px, fare/klavye/dokunmatik açılır pencere ve yazarken odağı bozmayan canlı SSE güncellemesi

```sh
pip install playwright && python -m playwright install chromium
python tests/personalar.py                   # 11 personanın tamamı
python tests/personalar.py -p kota,telefon   # seçili personalar (--goster tarayıcıyı açar)
```

Ekran görüntüleri ve sunucu günlüğü `--cikti` dizinine yazılır; tüm kontroller geçerse çıkış kodu `0` döner.
