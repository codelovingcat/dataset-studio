# Dataset Studio

Ham eğitim belgelerini düzenlenebilir kayıtlara dönüştüren, Türkçe arayüzlü Python uygulaması. Soruları, müfredat kazanımlarını, talimatları, yanıt tercihlerini ve bilgi metinlerini aynı çalışma alanında hazırlayabilirsin.

## Çalışma modu

Yeni indirmede SQLite varsayılandır. Supabase Auth, özel Storage ve ortak ekip erişimi için [Supabase kurulum rehberini](SUPABASE.md) izle. Bulut ayarları bulunan bir makinede de `python run.py --local` ile SQLite kullanabilirsin. İki ortam arasında otomatik aktarım yapılmaz.

## Ekip yayını

[Dataset Studio](https://dataset-studio.turkishtechcommunity.com/) arayüzü Cloudflare üzerinden açılır. Render Python API arka ucudur; kullanıcıların yayın adresi Cloudflare özel alan adıdır. Render'ın doğrudan URL'si kullanıcı arayüzünün yayın hedefi değildir. İlk istekte ücretsiz sunucunun açılması zaman alabilir.

**Workers Builds ayarları:** Worker `dataset-studio`, repo `codelovingcat/dataset-studio`, üretim dalı `main`, Root directory depo kökü (boş veya panelde kök için `/`), Build command boş, Deploy command `npx wrangler deploy --config wrangler.jsonc`. Render deploy hook'u Cloudflare deploy komutu değildir. `wrangler.jsonc` kökteki tek kaynak konfigürasyonudur. Özel alan adını veya DNS'i bu sorunu çözmek için değiştirme.

Yayın sonrası aynı commit'i checkout edip `node scripts/verify-cloudflare.mjs` çalıştır. Özel alan adındaki HTML/JS/CSS içerik özetlerini ve anonim JSON oturum API'sini kontrol eder; eski yayın, yönlendirme ve ağ hatalarında başarısız çıkar. HTML/JS/CSS üzerinde Cloudflare dönüşümü açıksa özet farklılığı ayrıca incelenmelidir. Test: `node --test tests/verify_cloudflare.mjs`. Canlı giriş sonrası Promptlar menüsü ayrı kullanıcı kontrolüdür.

- Cloudflare Pages için yayın klasörü `web`. Derleme gerekmiyor. `_worker.js` yalnızca belirlenmiş ekip alanındaki `/api/` isteklerini Python sunucusuna iletir. Önizleme alanlarında ekip erişimi kapalıdır.
- Workers kullanıyorsan giriş dosyası `web/_worker.js`, statik dosya dizini `web`, statik dosya bağlantısı `ASSETS` olmalı. Oturum API’si HTML veya 404 döndürürse uygulama mevcut alan adında bağlantı hatası gösterir; kullanıcı arka uç adresine yönlendirilmez.
- Render'da `STUDIO_ORIGIN` sunucunun kendi HTTPS adresidir. Supabase ayarları yalnızca Python sunucusuna aittir. Repo kökünü, ortam dosyalarını veya ham verileri statik dosya olarak yayımlama.
- Yerel kontroller için `python -m unittest discover`, `node --test tests/cloudflare.mjs` (Node 22.12+) ve Playwright Chromium ile `python -m tests.browser_status` çalıştır.

## İlk çalıştırma

Windows 11 için 64 bit Python 3.12 önerilir. Proje klasörünü ZIP'ten çıkar, **Baslat.bat** dosyasına çift tıkla. İlk açılış internet bağlantısıyla sanal ortamı ve temel paketleri kurar. Tarayıcı otomatik açılmazsa [yerel uygulamaya git](http://127.0.0.1:8765). Komut penceresini açık tut. Kapatmak için Ctrl+C kullan.

Alternatif olarak Python 3.11 veya üstüyle terminalden başlatabilirsin.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

Linux ve macOS'ta aynı komutlar için `.venv/bin/python` kullan. Port doluysa `python run.py --port 8780` ile değiştir. Tarayıcı açılmadan başlatmak için `--no-browser` ekle.

## Ham veri yükleme ve kalite kontrolü

- Veri türü, belgedeki içeriğin yapısını belirtir (soru çözümü, müfredat, talimat/yanıt, tercih veya bilgi metni); dosya uzantısından bağımsızdır.
- Soru setlerinde ortak konuyu boş bırakırsan sistem yerel kurallarla her soruya ayrı ders/konu önerisi yapar. Açıkça verilen alanlar korunur. Bu ilk sınıflandırıcı tam bir müfredat kataloğu değildir; belirsiz kayıtlar incelemede kalır. Eski taslaklarda **Konuları otomatik tamamla** kullanılabilir. Yapılandırılmış AI bağlantısı varsa mevcut **AI ile tamamla** iş akışı kullanılabilir; harici modele otomatik veri gönderilmez.
- Kaynak referansı varsayılan olarak dosya adıdır; tek başına kullanım izni değildir. Kullanım hakkı beyanını dosya yüklerken veya **Toplu kaynak izni** ile seçili dosyanın taslaklarında kaydet. Sentetik etiket, otomatik bir izin doğrulaması değildir.
- Hatalı kayıtlar **Hatalı** sekmesinde; hatasız ama onaylanmamış kayıtlar **Onay bekleyen** sekmesinde görünür. Uyarılar diğer durumlarla birlikte bulunabilir.
- **Onay bekleyen** sayacı hatasız taslakları sayar. Sayaca tıklayıp bir set seçtiğinde yalnızca bu kayıtlar açılır. **Konu eksik** ve **İzin eksik** sekmeleri düzeltme gereken kayıtları ayırır.
- Yönetici, içeriği ve kaynağı kontrol ettikten sonra kendi hatasız kayıtlarını **Yönetici olarak onayla** ile onaylayabilir. Başka bir inceleyen de kendi hazırlamadığı kayıtları onaylayabilir. Ön kontrol, onay yerine geçmez. Düzenleme önceki onayı kaldırır.
- Kendi çalışmasını onaylayan yönetici işlem geçmişinde belirtilir. Bu tür karar içeren paketin manifestinde `gate=owner_review` ve `owner_approvals` sayısı bulunur. Diğer paketler `independent_review` olarak kalır. Yeni paketler için depodaki güncel `training_input.py` kullanılır.
- **Taslağı sil** yöneticiye açıktır. Listeden **Sil** ile de aynı işlem yapılır. Onaylı kayıt ya da yayımlanmış sürüm içeren setler korunur. Arşivlenen setler **Arşiv** üzerinden geri yüklenebilir. Ham dosyalar ve işlem geçmişi saklanır.
- **Örnekle dene** veya aynı içerik türünde birebir aynı dosya ve varsa aynı cevap anahtarını tekrar yükleme, en son güncellenmiş etkin seti açar. İkinci denemedeki başlık, izin ve alanlar mevcut düzenlemeleri değiştirmez. Sette değişiklik için kaydı aç. Aynı dosyayı açık sete tekrar ekleme engellenir.

## SQLite ile ilk veri setini dene

1. İlk hesap yöneticidir. Ad, kullanıcı adı ve en az 10 karakterli parola belirle. Parola sıfırlama ekranı henüz yok.
2. **Örnekle dene** ile hazırlanmış altı matematik kaydını aç. **Hatalı** filtresinde iki kayıt görmelisin.
3. Beşinci kayıtta `18 + 9` işleminin cevabını `27` olarak düzelt, çözümü kontrol et. Altıncı kayıtta `3x = 21` için eksik çözümü tamamla. Her kaydı ayrı ayrı kaydet.
4. Bağımsız inceleme istiyorsan **Ekip → Davet kodu oluştur → İnceleyen** yoluyla tek kullanımlık kod oluştur. Davet 24 saat geçerli. İnceleyen aynı sunucuda ayrı bir tarayıcı profilinden **Davet koduyla katıl** ile hesap açar.
5. Kayıtları tek tek incele. Kaynağı, çözümleri ve izinleri kontrol edip onay kutusunu işaretle. Yönetici kendi kayıtlarını da onaylayabilir. Hatalı kaydı gerekçeyle reddedebilirsin.
6. Yönetici ekranını yenile. **Sürüm oluştur → Sürümü paketle** adımlarını izle. **Sürümler → ZIP indir** ile paketi al. Örnek set yalnızca iş akışını denemek içindir.

İnceleme CSV'si taslak ve retleri de içerir. Sadece onaylı sürüm ZIP'ini eğitime ver. Her düzenleme kaydı tekrar incelemeye açar. Başkası veri setini değiştirdiyse eski ekranın kaydı ezmesi engellenir. Eski sürümlere ait ZIP'ler sabit kalır.

## Kendi kaynakların

**Yeni veri seti** ile dosya seç, sürükleyip bırak veya metin yapıştır. Desteklenen uzantılar PDF, DOCX, XLSX, CSV, TSV, JSON, JSONL, TXT, MD, JPG, JPEG, PNG ve WEBP. Metinler UTF-8 olmalı. JSON için nesne, dizi veya `records` listesi kullanılabilir. Şablonları ve veri türüne özel hazır promptları **Promptlar** menüsünden, set içindeki **Hazır prompt** bağlantısından veya **Yeni veri seti** bölümünden alabilirsin.

### Harici yapay zekâ ile ortak veri standardı

1. İçerik türünü seç ve CSV (boş başlık) veya JSONL (sentetik örnek) şablonunu indir. Dolu CSV örneği de bulunur.
2. Ham kaynak belgeni ve şablonu tercih ettiğin AI aracına ekle. **Hazır promptu göster → Promptu kopyala** ile sürümlü kuralları yapıştır. Harici servise yalnızca paylaşım izni olan, kişisel veri içermeyen kaynak gönder.
3. Modelin oluşturduğu dosyayı indir, aynı türdeki veri setine yükle. Sentetik örnek satırları gerçek veri olarak yükleme; asıl belgeyi ve modelin inceleme notunu inceleyenin erişebileceği yerde sakla.
4. Kalite kontrollerinden ve akademik onaydan sonra yönetici sürüm oluşturur. Eğitim yalnızca onaylı paketle yapılır. Prompt kuralları tek başına model çıktısının doğruluğunu garanti etmez; inceleme zorunludur.

Bu akış ücretli bir AI API entegrasyonu gerektirmez. Ham belgeyi doğrudan yükleme seçeneği de korunur.

| İçerik | Temel alanlar | Çıktı |
| --- | --- | --- |
| Soru çözümü | `question_text`, `correct_answer`, `solution` ve varsa `options` | SFT, GRPO |
| Müfredat | `grade`, `curriculum_version`, `learning_outcome` ve varsa `outcome_code` | RAG |
| Talimat ve yanıt | `prompt`, isteğe bağlı `input`, `completion` | SFT |
| Tercih | `prompt`, `chosen`, `rejected` | DPO |
| Bilgi metni | `text` | CPT, RAG |

Ders, konu, dil, kaynak ve kullanım izni onay için zorunlu. Varsayılan dil `tr`, kaynak ise dosya adıdır. Belge adından daha açıklayıcı bir referans girmen önerilir. Yükleme ekranındaki ders ve konu, dosyada boş bırakılan alanları tamamlar. Dosyadaki onay ve izin sütunlarına güvenilmez. Kod, konu, ünite, sınıf, müfredat sürümü, sınav yılı, zorluk ve kaynak kayıt kodu gibi alanlar düzenlenebilir.

Soru setinde sınıf, program, sınav yılı, zorluk, kazanım kodu ve müfredat sürümü isteğe bağlıdır. Kaynak kayıt kodu yalnızca ayrı cevap anahtarı eşleştirmesinde zorunludur. Varyant grubu, aynı sorunun türevlerini birlikte tutar. Bilinmeyen bilgileri boş bırak.

**Ayrı cevap anahtarı** için örnek soru tablosu aşağıdadır.

```csv
question_id;ders;konu;soru;year
T1;Matematik;Toplama;13 + 8 kaçtır?;2025
T2;Matematik;Çarpma;4 × 5 kaçtır?;2025
```

**Ayrı cevap anahtarı ekle** bölümünde ikinci dosyayı seç. CSV, TSV, JSON, JSONL ve XLSX kullanılabilir. Satır sırası serbesttir. İki tabloda her `question_id` yalnızca bir kez bulunmalıdır. Çelişen yanıtlar içeri alınmaz.

```csv
question_id;correct_answer;solution
T2;20;5 + 5 + 5 + 5 = 20
T1;21;13 + 7 = 20, bir daha eklersek 21 olur.
```

Serbest metin için her soruyu ayrı bir `Soru:` satırıyla başlat. `Cevap:` ve `Çözüm:` alanlarını altına yaz. Müfredat belgesinde `MAT.9.1.1.` benzeri satır başları tanınır. Kod düzenini ve program sürümünü kaynaktan doğrula. Metin bölme kuralları biçime bağlıdır. Çok sütunlu sayfalar, çizimler, eğri taramalar veya sayfa sonuna taşan sorular bölünebilir. Gerekirse belgeyi düzelterek yeniden yükle. Eksik bilgi varsa kayıt onay alamaz.

Bir yüklemede 15 MB ve ana dosyada 2 milyon karakter, bir sette 3.000 kayıt, PDF'te 120 sayfa, görselde 20 megapiksel sınırı var. İşleme istek sırasında yürür. Büyük taramaları küçük gruplarla yükle. **Dosya ekle** aynı türdeki kaynakları mevcut sete ekler.

## Kalite ve kaynak kontrolü

- Tekrar kontrolü ve bölüm kilitleri aynı veri seti kapsamındadır. Tam eşleşmeler engellenir. Yakın benzerlik uyarıları sözcük tabanlı ve sınırlıdır. Aynı sorunun varyantlarına ortak bir `family` ver.
- `split` boşsa eğitim, doğrulama ve test bölümleri yaklaşık %80, %10, %10 grup oranıyla oluşturulur. Üçten az grup varsa otomatik ayırma yalnızca eğitimi doldurur. `train`, `validation` ve `test` değerleriyle açık seçim yapılabilir. Yayımlanmış bir kaydın metni değişse de kayıt kimliği, eski içerikler, grup ve kaynak kimliği bölüm kilidini korur. Yeniden yüklemede aynı kaynak kimliğini veya varyant grubunu kullan.
- Eski setlerin ilk yeni yayınında yönetici hesabıyla önceki paketlerin dosya özetleri ve `canonical` kayıtları doğrulanır. Supabase modunda bu işlem önceki paketlerin indirilmesini gerektirir. Eksik arşiv veya çelişkili kilit yayını durdurur. Önceki paketler değişmez.
- Çok satırlı kod için JSONL veya tırnaklı CSV alanlarını tercih et. Serbest metinde boş satırlar ve alan başlıkları kayıt ayırabilir. Yapılandırılmış içerikte girintiler, satır sonları ve matematik sembolleri korunur. Tekrar araması ayrıca normalleştirilmiş bir kopya kullanır.
- E-posta, Türkiye cep telefonu, kimlik numarası ve IBAN benzeri örüntüler taranır. Bu tarama isim, adres ve tüm kişisel verileri tanıyamaz. Ham dosya da saklandığı için yüklemeden önce kimlik bilgilerini ayıkla. Yalnızca izinli kaynakları kullan.
- Basit iki sayılı işlem uyuşmazlıkları, boş zorunlu alanlar, seçenek sorunları ve bozuk karakterler kontrol edilir. Karmaşık matematiğin doğruluğu ve müfredat uyumu uzman incelemesi gerektirir.
- Taranmış içerik için kaynak önizlemesini ve metni karşılaştır. OCR onayında ayrıca görsel kontrolü gerekir. Fotoğraflar eğitim girdisine otomatik eklenmez.

## Saklama ve ekip erişimi

Varsayılan SQLite dosyası `~/.dataset-studio/studio.sqlite3` altında. Kullanıcılar, dosyalar, hazırlanan kayıtlar, kararlar, işlem geçmişi, deney ve sürümler bu dosyadadır. Uygulamayı durdurduktan sonra dosyayı korumalı bir konuma yedekle. Disk şifrelemesi, erişim yönetimi, saklama ve silme politikası kurulum sahibine aittir. Ret işlemi kaynağı silmez. Her kurulum tek çalışma alanıdır.

| Rol | Yetkiler |
| --- | --- |
| Yönetici | Ekip, kayıtlar, kendi ve diğer üyelerin çalışmalarını onaylama, sürüm, indirme ve deney |
| Hazırlayan | Kaynak yükleme, düzenleme, AI önerilerini seçme |
| İnceleyen | Kaynakları görme, onaylama, gerekçeli ret ve yeniden açma |
| AI mühendisi | Onaylı sürüm indirme ve deney kaydı |

Yerel başlatıcı sadece bilgisayarın kendi adresini dinler. Ayrı bilgisayarlara kurulan SQLite kopyaları eşitlenmez. Uzaktan ekip çalışması için tek bir uygulama sunucusu, HTTPS ve ortak veritabanı gerekir. Örnek ortam değişkenleri [.env.example](.env.example) içinde. Yalnızca gerekli satırları özel `.env` dosyasına kopyala.

## İsteğe bağlı özellikler

- **Tarama** için Tesseract ve `tur` ile `eng` dil paketlerini ayrıca kur. `tesseract --list-langs` ile doğrula. Gerekiyorsa `TESSERACT_CMD` ve `OCR_LANG` ayarlarını yap. Metin içeren PDF sayfalarında önce metin katmanı okunur.
- **AI önerileri** için yerel LM Studio veya uyumlu bir model sunucusunun `STUDIO_AI_URL` adresini `/v1` ile bitir, `STUDIO_AI_MODEL` belirle ve uygulamayı yeniden başlat. Gerekirse `STUDIO_AI_KEY` ekle. Metin gönderimi kullanıcı onayından sonra olur. Uzak servis kullanıyorsan verinin o sağlayıcıya gideceğini ve maliyet doğabileceğini hesaba kat. Tek kayıtta alanları seç. **AI ile tamamla** seçeneğinde en fazla 10 kayıtta boş ders, konu ve varsa cevap ile çözüm önerilerini seçebilirsin. Sürümde model ve istem sürümü bilgisi saklanır. Model eğitimi bu uygulamanın dışında yürütülür.
- **Parquet, PostgreSQL ve Kaggle** için sanal ortamda `python -m pip install -r requirements-extras.txt` çalıştır. Kurulum ve aktarım ayrıntıları [entegrasyon rehberinde](INTEGRATIONS.md).

## Geliştirme

```powershell
python -m unittest -v
```

Testler geçici veritabanı ve sentetik içerik kullanır. Eski `validator.py` komut satırı aracı bağımsız çalışmaya devam eder. Bu araç CSV/JSONL dosyalarındaki beyan edilmiş alanları denetler. Uygulamanın oturumlu ekip onayı yalnızca web sürümlerinde vardır.

```powershell
python validator.py data/questions.jsonl --kind question --output exports/v0.1
```

[İş planı](WORKPLAN.md) · [Yol haritası](ROADMAP.md) · [Entegrasyonlar](INTEGRATIONS.md)

Kaynak deposu herkese açıktır. Ham belgeleri, özel çıktı ve model ağırlıklarını, parolaları veya anahtarları Git'e ekleme.
