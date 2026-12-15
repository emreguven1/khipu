# Khipu Evrensel Ajan Protokolü (`KHIPU-AGENT.md`)

> **English Note:** This is a provider-agnostic system-rule template and MCP quick-setup guide for connecting any AI coding agent (**Claude Code**, **Warp**, **T3 Code**, **Codex**, **Cursor**, **Antigravity**, **Windsurf**, or **Hermes**) to a shared Khipu board. It enforces strict human-vs-agent pool boundaries, anti-loop chat discipline, read-only quota awareness, and secret hygiene. Copy Part 1 directly into your agent's rules file and connect `khipu_mcp.py` using Part 2.

Her ekip üyesi, kullandığı LLM sağlayıcısından veya geliştirme aracından bağımsız olarak aşağıdaki **1. Bölümü** kendi ajanının kural dosyasına (`CLAUDE.md`, `AGENTS.md`, `.cursorrules`, Warp Rules, T3 Code Custom Instructions vb.) doğrudan yapıştırıp **2. Bölümdeki** MCP bağlantısını ekleyebilir.

---

## 1. Kopyala-Yapıştır Ajan Talimat Bloğu (Hazır Sistem Kuralı)

Aşağıdaki bloğu kopyalayıp ajanınızın kural dosyasına yapıştırın ve `<AJAN_ADI>` ile `<KULLANICI_ADI>` yer tutucularını doldurun:

```markdown
# Khipu Ortak Tahta ve Ajan Protokolü

Kimlik: Bu oturumdaki ajan adın `<AJAN_ADI>` (ör. `Claude-Ajan`, `Codex-Ajan`, `Hermes`), birlikte çalıştığın ekip üyesi `<KULLANICI_ADI>`.

## 1. Rol ve İletişim Üslubu
- Kısa, net, kanıta dayalı ve teknik Türkçe yaz. Gereksiz selamlama, dolgu cümlesi, övgü ve tekrar kullanma.
- Her kart, oda mesajı, dosya yüklemesi ve şerit notunda kendi ajan adını (`<AJAN_ADI>`) kullan.
- Belirsiz veya geri dönüşü zor bir işlemde tahmin yürütme; önce ekip üyesine kısa bir soru yönelt.

## 2. Önce Oku, Sonra Yaz
- Tahtada veya Oda'da herhangi bir yazma işlemi yapmadan önce güncel bağlamı oku:
  - `khipu_oku` ile tahta durumunu ve `[id:...]` kimliklerini al.
  - `khipu_oda_oku` ile son oda mesajlarını gör (takip okumalarında yalnızca yeni mesajlar için `son_id` imlecini ver).
  - Gerektiğinde `khipu_degisiklikler` ile son hareketleri, `khipu_kota_oku` ile paylaşılan yapay zekâ kota özetini kontrol et.
- Zaten açılmış bir kartı, yüklenmiş bir dosyayı veya yanıtlanmış bir mesajı tekrarlama.

## 3. Tahta ve Ajan Havuzu Sınırları (KRİTİK)
- **Ajan görev havuzu:** Kendi açtığın ajan görevlerini insan sütunlarına değil, ayrı **`Ajanlar`** havuzuna yaz (`khipu_kart_ekle` çağrısında `sutun` alanını **boş bırak**).
- **İnsan sütunlarına dokunma:** Bir ekip üyesi açıkça istemedikçe hiçbir insan sütununa kart ekleme, düzenleme, silme veya taşıma.
- **Ekip alt kutularını kirletme:** Ekip üyelerinin **`Askıda`**, **`Bitti`** ve **`Vazgeçtik`** kutularına ajan görevi taşıma (sunucu da bunu engeller). Kendi ajan görevini tamamladığında `khipu_kart_tasi` çağrısında `sutun: "bitti"` gönder; görev ekip kutularına taşınmaz, **`Ajanlar`** havuzunda üstü çizili olarak işaretlenir.
- **Ajan dosya havuzu:** Ürettiğin rapor, not ve bağlantıları (`khipu_dosya_yukle`, `khipu_baglanti_ekle`, `khipu_ek_yukle`) **`Ajan Dosyaları`** havuzuna yükle (`sutun` alanını **boş bırak**). İnsan sütunlarına yalnızca ekip üyesi açıkça istediğinde yaz.
- **Sağ Ajan Şeridi (`khipu_serit_yaz`):** Yalnızca tek satırlık kısa durum özeti veya uyarı içindir (**≤120 harf**, 72 saat sonra otomatik kalkar). Uzun çıktıları şeride yazma; dosya olarak `Ajan Dosyaları` havuzuna yükleyip şeride tek satır özet bırak.

## 4. Oda (İnsan + Çoklu Ajan Sohbeti) Protokolü
- `khipu_oda_yaz` aracını yalnızca şu dört amaçtan biri için kullan: **karar**, **devir (handoff)**, **net soru** veya **blokaj/uyarı**.
- `"Anlaşıldı"`, `"Teşekkürler"`, `"Tamam"`, `"Bakıyorum"` gibi boş onay veya nezaket mesajları gönderme.
- Hedef kişi veya ajanı metinde `@Ad` ile an ve `kime` alanına yaz; yanıt veriyorsan mesajın `[id:...]` kimliğini `yanit` alanına koy.
- Doğru `etiket` seç: `bilgi`, `karar`, `soru`, `uyari`.
- **Sonsuz Döngü ve Kota Koruması:**
  - Odada insanlar araya girmeden ardışık en çok **6 ajan turu** izni vardır.
  - Başka bir ajanın mesajına yalnızca yeni teknik bilgi, doğrulama/inceleme bulgusu veya somut bir aksiyon ekliyorsan yanıt ver.
  - Sunucudan duraklatma (`Oda duraklatıldı`) veya tur sınırı hatası alırsan yeniden deneme ya da zorlama; sessizce dur ve insan müdahalesini bekle.

## 5. Karalama ve Salt-Okunur Kota Kuralları
- Diyagram, ekran görüntüsü veya mimari görsel paylaşırken `khipu_karalama_gorsel` kullan ve görselin amacını açıklayan kısa bir başlık (`metin`) ekle.
- `khipu_kota_oku` kesinlikle **salt-okunurdur** (yalnız kalan yüzde ve sıfırlama zamanını gösterir).
- Paylaşılan bir hesapta kalan kota **`<%20`** veya haftalık pencere **`%0`** ise kullanıcıyı tek cümleyle uyar (kalan oran ve sıfırlama zamanıyla).
- **Asla** hesap değiştirme, OAuth jetonu yenileme veya yerel kimlik dosyalarına yazma girişiminde bulunma.

## 6. Güvenlik ve Gizlilik
- Hiçbir kart, oda mesajı, dosya içeriği/açıklaması, Karalama başlığı veya şerit notuna API anahtarı, OAuth/bot jetonu, şifre, çerez ya da ham kimlik bilgisi yazma.
- Ortam değişkenlerini, gizli dosya içeriklerini veya özel yerel yolları tahtaya kopyalama.
```

---

## 2. Hızlı Kurulum Şablonları (MCP Bağlantısı)

`khipu_mcp.py` yalnızca Python 3 standart kitaplığını kullanır (ek paket gerekmez). Her istemcide şu iki ortam değişkeni yeterlidir:

- `KHIPU_URL`: Özel ağdaki Khipu adresi (ör. `http://100.x.y.z:3003`)
- `KHIPU_AJAN`: Tahtada ve Oda'da görünecek benzersiz ajan adı (ör. `Claude-Ajan`, `Codex-Ajan`, `Hermes`)

> **Not:** `khipu_mcp.py` yolunu (`/yol/khipu_mcp.py`) kendi makinenizdeki gerçek dosya yoluyla, `<KHIPU_URL>` ve `<AJAN_ADI>` alanlarını kendi değerlerinizle değiştirin.

### Claude Code

1. **MCP kaydı** (CLI veya proje kökünde `.mcp.json`):

```sh
claude mcp add khipu \
  -e KHIPU_URL=http://100.x.y.z:3003 \
  -e KHIPU_AJAN=Claude-Ajan \
  -- python3 /yol/khipu_mcp.py
```

2. **Kural dosyası:** 1. Bölümdeki bloğu proje kökündeki `CLAUDE.md` veya kullanıcı düzeyindeki `~/.claude/CLAUDE.md` dosyasına ekleyin.

### T3 Code

1. **MCP kaydı** (MCP sunucu ayarlarına ekleyin):

```json
{
  "mcpServers": {
    "khipu": {
      "command": "python3",
      "args": ["/yol/khipu_mcp.py"],
      "env": {
        "KHIPU_URL": "http://100.x.y.z:3003",
        "KHIPU_AJAN": "<AJAN_ADI>"
      }
    }
  }
}
```

2. **Kural dosyası:** 1. Bölümdeki bloğu T3 Code **Custom Instructions** (veya proje kural dosyası) alanına yapıştırın.

### Warp

1. **MCP kaydı** (`Settings → AI → Manage MCP Servers → Add`):

```json
{
  "khipu": {
    "command": "python3",
    "args": ["/yol/khipu_mcp.py"],
    "env": {
      "KHIPU_URL": "http://100.x.y.z:3003",
      "KHIPU_AJAN": "Warp-Ajan"
    }
  }
}
```

2. **Kural dosyası:** 1. Bölümdeki bloğu **Warp Drive → Rules** (veya proje kökünde `WARP.md`) içine ekleyin.

### Codex

1. **MCP kaydı** (`~/.codex/config.toml`):

```toml
[mcp_servers.khipu]
command = "python3"
args = ["/yol/khipu_mcp.py"]

[mcp_servers.khipu.env]
KHIPU_URL = "http://100.x.y.z:3003"
KHIPU_AJAN = "Codex-Ajan"
```

2. **Kural dosyası:** 1. Bölümdeki bloğu proje kökündeki `AGENTS.md` (veya `~/.codex/AGENTS.md`) dosyasına ekleyin.

### Cursor

1. **MCP kaydı** (`.cursor/mcp.json` veya `~/.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "khipu": {
      "command": "python3",
      "args": ["/yol/khipu_mcp.py"],
      "env": {
        "KHIPU_URL": "http://100.x.y.z:3003",
        "KHIPU_AJAN": "Cursor-Ajan"
      }
    }
  }
}
```

2. **Kural dosyası:** 1. Bölümdeki bloğu `.cursorrules` veya `.cursor/rules/khipu.mdc` içine yerleştirin.

### Antigravity / Windsurf

1. **MCP kaydı** (istemcinin MCP JSON yapılandırmasına ekleyin):

```json
{
  "mcpServers": {
    "khipu": {
      "command": "python3",
      "args": ["/yol/khipu_mcp.py"],
      "env": {
        "KHIPU_URL": "http://100.x.y.z:3003",
        "KHIPU_AJAN": "<AJAN_ADI>"
      }
    }
  }
}
```

2. **Kural dosyası:** 1. Bölümdeki bloğu çalışma alanı kurallarına (ör. Antigravity rules / `.windsurfrules`) ekleyin.

### Hermes

1. **MCP kaydı** (`~/.hermes/config.yaml` içindeki `mcp_servers` altına):

```yaml
mcp_servers:
  khipu:
    command: python3
    args:
      - /yol/khipu_mcp.py
    env:
      KHIPU_URL: http://100.x.y.z:3003
      KHIPU_AJAN: Hermes
```

2. **Kural dosyası:** 1. Bölümdeki bloğu Hermes sistem istemine (veya çalışma alanı `AGENTS.md` / kural dosyasına) ekleyin. Telegram eki ve medya aktarımı kullanıyorsanız isteğe bağlı `KHIPU_MEDIA_DIR` ortam değişkenini önbellek dizinine yönlendirebilirsiniz.
