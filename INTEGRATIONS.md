# Entegrasyonlar

Temel uygulama yerel çalışır. Bu rehberdeki işlemler için sanal ortamı etkinleştir. Windows PowerShell'de `.\.venv\Scripts\Activate.ps1`, komut isteminde `.venv\Scripts\activate.bat` kullanılabilir. Ek paketleri `python -m pip install -r requirements-extras.txt` ile kur.

## Paketin içeriği

**Sürümler → SHA-256 ve paket içeriği** alanından seçilen sürümün özetini al. ZIP'i indirdikten sonra aşağıdaki komutla karşılaştır. Yerel doğrulama için Kaggle hesabı gerekmez.

```powershell
python kaggle_publish.py "C:\veri\surum.zip" --sha256 "SURUMLER_EKRANINDAKI_64_KARAKTER"
```

Her ZIP'te `manifest.json`, `records.csv`, `load_release.py`, `canonical` klasörü ve seçilen türe özgü eğitim dosyaları vardır. Manifest sürüm, revizyon, kayıt sayıları, formatlar, her dosyanın uzunluğu ve SHA-256 değerini tutar. ZIP'in kendi özeti uygulamada ayrıca saklanır. Kaynak görseller, orijinal belgeler, kullanıcı adları ve inceleme notları pakete eklenmez. Serbest metinlere yazdığın bilgiler yine de içeriğe girer.

| Klasör | Bir satırdaki alanlar |
| --- | --- |
| `canonical` | Düzenlenmiş veri, kaynak özeti, konum, kayıt kimliği ve varsa AI bilgisi |
| `sft` | `prompt` ve `completion` |
| `grpo` | `prompt` ve `answer` |
| `dpo` | `prompt`, `chosen`, `rejected` |
| `rag` | `id`, `text` ve `metadata` |
| `cpt` | `text` |

Her klasörde `train.jsonl`, `validation.jsonl` ve `test.jsonl` bulunur. Parquet seçilirse boş olmayan standart bölümlere ayrıca yazılır. CSV insan incelemesine yöneliktir. Formül işaretiyle başlayan değerler için tek tırnak eklenebilir. Model girdisini JSONL'den al. Sohbet şablonu, tokenizasyon ve GRPO ödül fonksiyonu eğitim kodunda seçilir.

## Kaggle

1. Kaggle CLI'ı kendi hesabınla kurup yetkilendir. Kimlik bilgilerini proje klasörüne koyma.
2. Yukarıdaki çevrimdışı doğrulamayı yap. Kurumun dış aktarıma izin verdiğini kontrol et. Her sürüm için yeni bir özel veri seti adı ve kaynağa uygun lisans kodunu kullan.
3. Aşağıdaki komutta yer tutucuları değiştir. `--publish-private` bulunmadığında araç sadece doğrular. Yayın komutu yalnızca yeni veri seti oluşturur. Mevcut veri setini veya notebook'u değiştirmez.

```powershell
python kaggle_publish.py "C:\veri\surum.zip" --sha256 "ZIP_OZETI" --dataset "hesabim/matematik-tyt-v1" --license "LISANS_KODU" --publish-private
```

4. Kaggle'da işleme durumunu ve erişimin özel olduğunu kontrol et. Veri setini notebook'a ekle. Paketi `release.zip` ya da çıkarılmış içerik olarak bulabilirsin. Çalışma dizininde yalnızca doğrulanmış sürümü kullan.

[Kaggle CLI](https://github.com/Kaggle/kaggle-cli) · [Veri seti üst bilgileri](https://github.com/Kaggle/kaggle-cli/blob/main/docs/datasets_metadata.md)

## Colab, Kaggle, Jupyter ve Azure Machine Learning

Colab veya Jupyter'de doğrulanmış ZIP'i özel oturuma yükleyip yeni bir dizine çıkar. Azure Machine Learning'de bu dizini sürümlü bir `uri_folder` veri varlığı olarak kaydet ve eğitim işine bağla. Doğrudan Azure hesabına bağlantı veya hesap açma işlemi yapılmaz. [Azure ML veri varlıkları](https://learn.microsoft.com/en-us/azure/machine-learning/how-to-create-data-assets)

Aşağıdaki örnekte `root`, içinde `manifest.json` bulunan doğrulanmış dizindir. Yalnızca kendi denetlediğin kaynaktan gelen betiği çalıştır.

```python
from pathlib import Path
import json
import runpy

root = Path("/content/tyt-v1")
manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
print(manifest["formats"], manifest["counts"])
load = runpy.run_path(str(root / "load_release.py"))["load_dataset"]
train = load(root, "sft", "train")
valid = load(root, "sft", "validation")
print(len(train), len(valid))
```

Müfredat sürümünde `"sft"` yerine `"rag"` seç. Test verisini eğitim ve parametre seçimi dışında tut. Deneyler ekranına kullandığın sürümü, modeli, yöntemi, ortamı, checkpoint referansını ve değerlendirme sonucunu kaydet. Bilge ve Qwen için ayrı deneyler tut. Uygulama eğitim başlatmaz ve ağırlıkları birleştirmez.

## Supabase ve eğitim ortamları

[Supabase Auth ve özel Storage kurulumu](SUPABASE.md) ayrı bir uygulama modudur. Aşağıdaki klasik PostgreSQL kurulumunu Supabase ekip modunda çalıştırma.

Kaggle, Colab, Azure ML ve yerel eğitim için aynı ZIP ve SHA-256 değerini kullan. Çalışma ortamında proje kökündeki `training_input.py` dosyasının erişilebilir olması yeterlidir.

```python
from training_input import Release
data = Release("release.zip", "SURUMUN_SHA256_DEGERI")
train = data.read("sft", "train")
valid = data.read("sft", "validation")
# İsteğe bağlı, python -m pip install -r requirements-hf.txt
hf = data.huggingface("sft")
```

Hugging Face DatasetDict bellekte oluşturulur. Hub'a yükleme yapılmaz. Model eğitimini başlatmak ayrı bir işlemdir.

## Klasik PostgreSQL ve yerel kimlik doğrulaması

Bu sürüm bir ekip için tek güven sınırı kullanır. Küçük, güvendiğin bir ekiple pilot için tasarlandı. PostgreSQL bağlantısı yalnızca Python sunucusundadır. Ham dosyalar ve ZIP'ler veritabanında `BYTEA` olarak tutulur. Üyelik ve davetleri uygulama yönetir.

1. Yalnızca bu uygulamaya ayrılmış, boş bir Supabase projesinde, bütçe ve yetki kontrolünden sonra ilerle. Uygulama proje açmaz. `python deploy/bootstrap.py` sadece SQL üretir. Çıktıyı inceleyip ilgili projenin SQL editöründe çalıştır. Genel PostgreSQL kurulumunda `anon` ve `authenticated` rolleri yoksa bu adları REVOKE satırlarından çıkar.
2. SQL, `dataset_studio` şemasını oluşturur. RLS etkinleştirilir, genel rollerden erişim kaldırılır. Şemayı Data API'ye açma. Bağlantı rolü bu şemadaki tabloların sahibi olmalı. Kurumlar arası ayrı yetki politikaları henüz yok. Tablo sahibi için rol kontrolleri uygulama tarafında uygulanır.
3. Yetkileri bu şemayla sınırlı bir sunucu rolünün bağlantı dizesini `STUDIO_DATABASE_URL` olarak sunucunun sır yönetimine ekle. Doğrudan bağlantı veya oturum havuzu kullan. SSL varsayılanı `require`. Sertifika doğrulaması için CA'yı ve `STUDIO_SSLMODE=verify-full` değerini yapılandır. Bağlantı dizesi ayarlandığında sunucu şemayı kontrol eder. Yerel kayıtlar otomatik taşınmaz.
4. İlk hesabı korumak için rastgele `STUDIO_SETUP_CODE` belirle. `python -c "import secrets; print(secrets.token_urlsafe(32))"` ile üretebilirsin. Uzak ekip için `STUDIO_ORIGIN=https://studio.example.org` biçiminde gerçek adresi kullan. Bu mod HTTPS ve en az 20 karakterlik kurulum kodu gerektirir.
5. Aynı makinede HTTPS sağlayan özel ağ geçidini `127.0.0.1:8765` adresindeki `python run.py --no-browser` işlemine bağla, gerçek `Host` başlığını koru. Dosya boyutu, zaman aşımı ve istek hızını sınırla. Genel internete açmadan önce dosya işlemeyi yalıt, kötü amaçlı içerik taraması, erişim denetimi, kurtarma ve yedekleme süreçlerini ayrıca tamamla.

[Supabase veritabanına bağlanma](https://supabase.com/docs/guides/database/connecting-to-postgres) · [LM Studio yerel sunucu](https://lmstudio.ai/docs/developer)
