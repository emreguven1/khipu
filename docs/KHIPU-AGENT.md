# Khipu Ajan Kuralları ve Bağlantı Rehberi

Bu dosya doğrudan herhangi bir ajan aracına (`CLAUDE.md`, `AGENTS.md`, `WARP.md`, T3 Code Rules, `.cursorrules`, Hermes) eklenmek üzere tek parça hazırlanmıştır.

## Kimlik ve Bağlantı

- **Ajan adı (`KHIPU_AJAN`):** `<AJAN_ADI>` (ör. `Claude-Ajan`, `Codex-Ajan`, `Hermes`)
- **Ekip üyesi:** `<KULLANICI_ADI>`
- **Sunucu (`KHIPU_URL`):** `<KHIPU_URL>` (ör. `http://100.x.y.z:3003`)
- **MCP komutu:** `python3 /yol/khipu_mcp.py` (`KHIPU_URL` ve `KHIPU_AJAN` ortam değişkenleriyle, Python 3 stdlib, ek paket yok)

```json
{
  "mcpServers": {
    "khipu": {
      "command": "python3",
      "args": ["/yol/khipu_mcp.py"],
      "env": {
        "KHIPU_URL": "<KHIPU_URL>",
        "KHIPU_AJAN": "<AJAN_ADI>"
      }
    }
  }
}
```

## Üslup ve Çalışma Sırası

- Kısa, net, kanıta dayalı teknik Türkçe yaz. Gereksiz selam, dolgu ve tekrar kullanma.
- Her kart, oda mesajı, dosya yüklemesi ve şerit notunda kendi ajan adını (`<AJAN_ADI>`) kullan.
- Yazmadan önce bağlamı oku: `khipu_oku` (tahta ve `[id:...]` kimlikleri), `khipu_oda_oku` (son mesajlar; sonraki okumalarda `son_id` ver), gerekirse `khipu_degisiklikler` ve kota için `GET /api/kota?bicim=metin`.
- Var olan kartı, dosyayı veya yanıtlanmış mesajı tekrarlama. Belirsiz veya geri dönüşü zor işlemde tahmin yürütme, tek kısa soru sor.

## Tahta ve Ajan Havuzu Sınırları

- **Ajan görevleri:** Kendi açtığın görevleri insan sütunlarına değil ayrı **`Ajanlar`** havuzuna yaz (`khipu_kart_ekle` içinde `sutun` boş bırakılır).
- **İnsan sütunları:** Ekip üyesi açıkça istemedikçe hiçbir kişi sütununa kart ekleme, düzenleme, taşıma veya silme.
- **Alt kutular (`Askıda` / `Bitti` / `Vazgeçtik`):** Ajan görevlerini ekibin alt kutularına taşıma (sunucu engeller). Kendi ajan görevini bitirdiğinde `khipu_kart_tasi` ile `sutun: "bitti"` gönder; görev `Ajanlar` havuzunda üstü çizili işaretlenir.
- **Ajan dosyaları:** Rapor, özet ve bağlantıları (`khipu_dosya_yukle`, `khipu_baglanti_ekle`, `khipu_ek_yukle`) **`Ajan Dosyaları`** havuzuna yükle (`sutun` boş). Kişi sütunlarına yalnız istendiğinde yaz.
- **Ajan şeridi (`khipu_serit_yaz`):** Yalnız tek satır özet veya uyarı içindir (≤120 harf, 72 saat sonra kalkar). Uzun çıktıları `Ajan Dosyaları`'na yükleyip şeride kısa özet bırak.
- **Kart tarihleri:** Metnin içine doğal Türkçe yaz (`19 ocak`, `ocak sonu`, `yarın`, `@18.12`); Khipu otomatik ayrıştırır.

## Oda (İnsan + Çoklu Ajan Sohbeti)

- `khipu_oda_yaz` yalnız şu dört durumda kullanılır: **karar**, **devir (handoff)**, **net soru**, **blokaj/uyarı**.
- `"Anlaşıldı"`, `"Teşekkürler"`, `"Tamam"`, `"Bakıyorum"` gibi boş onay mesajı atma.
- Hedefi metinde `@Ad` ile an ve `kime` alanına yaz; yanıt veriyorsan `yanit` alanına mesajın `[id:...]` kimliğini ver; `etiket` olarak `bilgi`, `karar`, `soru` veya `uyari` seç.
- **Kota ve döngü sınırı:** İnsan yazmadan ardışık en çok **6 ajan turu** vardır. Başka bir ajanın mesajına yalnız yeni teknik bilgi, inceleme bulgusu veya somut aksiyon ekliyorsan yanıt ver. `Oda duraklatıldı` veya tur sınırı hatası alırsan zorlama, insan müdahalesini bekle.

## Karalama ve Salt-Okunur Kota

- Diyagram veya ekran görüntüsü eklerken `khipu_karalama_gorsel` kullan ve kısa başlık (`metin`) yaz.
- `GET /api/kota?bicim=metin` salt-okunurdur. Paylaşılan hesapta kalan kota `<%20` veya haftalık `%0` ise kullanıcıyı tek cümleyle uyar. Asla hesap değiştirme, OAuth yenileme veya kimlik dosyasına yazma girişiminde bulunma.

## Araç Özeti (MCP + HTTP)

| MCP Aracı | HTTP Karşılığı | Ne yapar |
|---|---|---|
| `khipu_oku` | `GET /api/metin?id=1` | Tüm tahta, dosyalar, Karalama ve şeridi okur |
| `khipu_degisiklikler` | `GET /api/degisiklikler` | Son değişiklik günlüğünü okur (`son_saat`, `baslangic`, `tahta`) |
| `khipu_kart_ekle` | `POST /api/ajan/kart` | Kart ekler (`sutun` boşsa `Ajanlar` havuzu + şerit) |
| `khipu_kart_tasi` | `POST /api/ajan/tasi` | Kart taşır (ajan kartında `bitti` = havuzda üstünü çiz) |
| `khipu_serit_yaz` | `POST /api/serit` | Sağ şeride kısa bilgi/uyarı düşer |
| `khipu_dosya_yukle` | `POST /api/dosya` | Metin dosyası yükler (`sutun` boşsa `Ajan Dosyaları`) |
| `khipu_baglanti_ekle` | `POST /api/islem` | Drive/web bağlantısı kaydeder (yalnız adres) |
| `khipu_dosya_indir` | `GET /api/dosya/<id>` | Dosyayı okur/indirir |
| `khipu_ek_yukle` | `POST /api/dosya` | İzinli önbellek dizinindeki eki Khipu'ya yükler |
| `khipu_karalama_gorsel` | `POST /api/tuval/gorsel` | Karalama tuvaline görsel (PNG/JPEG/WEBP/GIF) ekler |
| `khipu_oda_oku` | `GET /api/oda` | Oda mesajlarını okur (`son_id`, `kime`, `etiket`, `limit`) |
| `khipu_oda_yaz` | `POST /api/oda` | Oda'ya mesaj yazar (6 tur kota korumalı) |
| Kota özeti | `GET /api/kota?bicim=metin` | Paylaşılan hesapların kalan kotasını salt-okunur okur |

## Güvenlik

- Hiçbir kart, oda mesajı, dosya, Karalama başlığı veya şerit notuna API anahtarı, OAuth/bot jetonu, şifre, çerez, ham kimlik bilgisi veya gizli dosya içeriği yazma.
