import json
import unittest

from studio import ingest, topic_batch


class TopicBatchTests(unittest.TestCase):
    def dataset(self, count=120):
        # Use deliberately unknown subjects/topics for a real bulk round trip.
        rows = ingest.parse("bulk.jsonl", "\n".join(
            json.dumps({"question_text": f"Örnek problem {i}?", "correct_answer": "1",
                        "solution": "Sentetik çözüm.", "subject": "Matematik"}, ensure_ascii=False)
            for i in range(count)
        ).encode(), "question", {})
        for row in rows:
            row.update(rights=True, source_sha="test")
        return {"id": "test-set", "revision": 3, "kind": "question", "rows": rows}

    def test_120_records_round_trip_and_review(self):
        data = self.dataset()
        exported = topic_batch.export(data)
        self.assertEqual(len(exported["records"]), 120)
        choice = next(t for t in exported["catalog"] if t["topic"] == "Geometri · Dikdörtgen")
        suggestions = [{"id": row["id"], "topic_id": choice["id"]} for row in exported["records"]]
        changes = topic_batch.validate(data, exported["catalog_version"], suggestions)
        self.assertEqual(len(changes), 120)
        self.assertTrue(all(patch == {"topic": "Geometri · Dikdörtgen"} for _, patch in changes))
        self.assertTrue(all(not row["data"]["topic"] and row["state"] == "pending" for row in data["rows"]))
        with self.assertRaises(ValueError):
            topic_batch.validate(data, "stale-version", suggestions)
        with self.assertRaises(ValueError):
            topic_batch.validate(data, topic_batch.VERSION, suggestions + suggestions[:1])

    def test_eligibility_and_explicit_values(self):
        data = self.dataset(5)
        a, b, c, d, e = data["rows"]
        a["rights"] = False
        b["data"]["topic"] = "Kendi konum"
        c["raw"] = "mail@example.org"
        d["state"] = "approved"
        exported = topic_batch.export(data)
        self.assertEqual([r["id"] for r in exported["records"]], [e["id"]])
        biology = next(t["id"] for t in topic_batch.CATALOG if t["subject"] == "Biyoloji")
        with self.assertRaises(ValueError):
            topic_batch.validate(data, topic_batch.VERSION, [{"id": e["id"], "topic_id": biology}])
        with self.assertRaises(ValueError):
            topic_batch.validate(data, topic_batch.VERSION, [{"id": a["id"], "topic_id": ""}])
        self.assertEqual(topic_batch.validate(data, topic_batch.VERSION,
                         [{"id": e["id"], "topic_id": ""}]), [])

    def test_local_classification_synthetic_benchmark(self):
        # Authored synthetic examples, not a representative or official exam corpus.
        groups = {
            "Geometri · Dikdörtgen": [
                "Dikdörtgenin kısa kenarı 5, uzun kenarı 8 ise çevresi kaçtır?",
                "Alanı 48 olan dikdörtgenin uzun kenarı 8 cm ise diğer kenar kaçtır?",
                "Dikdörtgen biçimindeki bahçenin çevresi kaç metredir?",
                "Kenarları 2 ve 9 cm olan dikdörtgenin alanını bulun.",
                "Uzun kenar kısa kenarın iki katı olan dikdörtgenin çevresi 30 cm."
            ],
            "Geometri · Üçgenler": [
                "Üçgenin iki açısı 30 ve 80 derece ise üçüncü açı kaçtır?",
                "Kenarları 3, 4, 5 olan üçgenin alanını bulun.",
                "İkizkenar üçgende taban açıları kaç derecedir?",
                "Üçgenin yüksekliği 8 cm ve tabanı 10 cm.",
                "Eşkenar üçgenin çevresi 27 cm ise bir kenarı kaçtır?"
            ],
            "Geometri · Çember ve daire": [
                "Yarıçapı 5 cm olan dairenin alanı nedir?",
                "Çemberin uzunluğu 12π ise çapı nedir?",
                "Dairenin alanı 36π cm² ise yarıçapı kaçtır?",
                "Çemberde merkez açısı 60 derece olan yayın uzunluğunu bulun.",
                "Yarıçapı iki katına çıkan dairenin alanı nasıl değişir?"
            ],
            "Olasılık": [
                "Bir zarın 6 gelme olasılığı nedir?",
                "Torbadaki kırmızı bilyenin çekilme olasılığı kaçtır?",
                "İki para atışında iki yazı gelme olasılığı nedir?",
                "Rastgele seçilen kartın kupa olma ihtimali nedir?",
                "Bir sınıftan seçilen öğrencinin gözlüklü olma olasılığı kaçtır?"
            ],
            "Aritmetik ortalama": [
                "3, 5, 7 sayılarının aritmetik ortalaması nedir?",
                "Beş sayının ortalaması 12 ise toplamı kaçtır?",
                "Notların aritmetik ortalaması nasıl hesaplanır?",
                "Aritmetik ortalaması 10 olan dört sayının toplamı nedir?",
                "İki grubun aritmetik ortalamasını karşılaştırın."
            ],
            "Fonksiyonlar": [
                "f(x) = 2x + 1 ise f(3) kaçtır?",
                "Fonksiyonun tanım kümesini bulun.",
                "f(x) = x - 4 ise f(10) nedir?",
                "Bir fonksiyon birebir ise hangi özellik geçerlidir?",
                "f(x) = 3x ise f(2) kaçtır?"
            ],
            "Yüzde problemleri": [
                "100 TL'lik ürüne %20 indirim yapılırsa fiyat nedir?",
                "Bir maaşa yüzde 10 zam uygulanırsa ne olur?",
                "120 TL'nin %25'i kaçtır?",
                "İndirim sonrası 80 TL olan ürünün eski fiyatı nedir?",
                "Bir sayının yüzde 30'u 60 ise sayı kaçtır?"
            ],
            "Oran ve orantı": [
                "Kızların erkeklere oranı 2/3 ise toplam 25 kişide kaç kız vardır?",
                "3 kalem 12 TL ise doğru orantı ile 5 kalem kaç TL olur?",
                "İki uzunluğun oranı 4/7 ise birincisi kaçtır?",
                "Ters orantı ile işçi sayısı artarsa süre nasıl değişir?",
                "Haritada 1/100 oranı ne anlama gelir?"
            ],
            "Hareket problemleri": [
                "Sabit hızla giden araç 3 saatte 180 km yol alıyor.",
                "60 km/saat ile 2 saat giden araç kaç km yol alır?",
                "Yolculuk süresi 4 saat, gidilen yol 240 km.",
                "Aynı hızla ilerleyen iki araç ne zaman karşılaşır?",
                "80 km/sa ile giden araç yarım saatte kaç km gider?"
            ],
            "Birinci dereceden denklemler": [
                "2x + 5 = 13 ise x kaçtır?",
                "4x = 32 eşitliğinde x nedir?",
                "Birinci dereceden denklem 3x - 6 = 0.",
                "7x − 1 = 20 eşitliğini çözün.",
                "5x + 8 = 18 ise x kaçtır?"
            ],
            "İkinci dereceden denklemler": [
                "x² - 5x + 6 = 0 denkleminin köklerini bulun.",
                "İkinci dereceden denklem x² - 9 = 0.",
                "Diskriminantın sıfır olması neyi gösterir?",
                "x² + 4x + 4 = 0 denklemini çözün.",
                "2. dereceden denklem x² = 16 için kökler nelerdir?"
            ],
            "Üslü ifadeler": [
                "2³ kaçtır?", "3² + 1 kaçtır?", "Üslü ifadelerde çarpma kuralı nedir?",
                "5^2 değerini hesaplayın.", "Tabanları aynı üslü sayıları çarpın."
            ],
            "Köklü ifadeler": [
                "√49 kaçtır?", "Karekök 81 kaçtır?", "√25 + √9 işlemi nedir?",
                "Köklü ifadeyi sadeleştirin.", "√16 değerini hesaplayın."
            ],
            "Kesirler": [
                "Paydaları eşit kesirler nasıl toplanır?",
                "1/4 kesrinin paydası kaçtır?",
                "Basit kesir örneği veriniz.",
                "Kesirlerde genişletme nasıl yapılır?",
                "Ortak payda kullanarak işlemi yapınız."
            ],
            "Kümeler": [
                "A kümesinin eleman sayısı 5 ise alt küme sayısı nedir?",
                "İki kümenin kesişimi nedir?", "Boş küme kaç elemanlıdır?",
                "A ve B kümelerinin birleşimini bulun.", "Kesişim işleminin özelliklerini yazın."
            ],
            "Paragraf": [
                "Bu paragrafın ana düşüncesi nedir?", "Paragrafta yazarın amacı nedir?",
                "Paragraftan çıkarılabilecek yargı hangisidir?",
                "Ana düşünceyi destekleyen cümle hangisidir?", "Paragrafın anlatım biçimi nedir?"
            ],
            "Yazım kuralları": [
                "Hangi cümlede yazım yanlışı vardır?", "Yazım kurallarına uygun sözcüğü seçiniz.",
                "Yazım hatası hangi seçenektedir?", "Bu sözcükte yazım yanlışı var mı?",
                "Yazım kuralına uygun örnek hangisidir?"
            ],
            "Kalıtım": [
                "Heterozigot bireyin genotipi nedir?", "Fenotip oranını hesaplayınız.",
                "Homozigot birey ne demektir?", "Aa genotipli bireyde baskın özellik nedir?",
                "Genotip ile fenotip arasındaki fark nedir?"
            ],
            "Fotosentez": [
                "Fotosentez için hangi gaz gereklidir?", "Fotosentez hızı ışığa göre nasıl değişir?",
                "Bitkide fotosentez nerede gerçekleşir?", "Fotosentez sonucu hangi gaz oluşur?",
                "Fotosentezin canlılara katkısı nedir?"
            ],
            "Atom ve periyodik sistem": [
                "Atom numarası 8 olan elementte kaç proton vardır?", "Periyodik tabloda aynı grup ne ifade eder?",
                "Proton sayısı 11 olan atomun numarası nedir?", "Periyodik tablo nasıl düzenlenir?",
                "Atom numarası ile proton sayısı ilişkisi nedir?"
            ],
        }
        total = correct = incorrect = abstained = 0
        for topic, questions in groups.items():
            for question in questions:
                total += 1
                result = ingest.infer_question_metadata({"question_text": question})
                if not result:
                    abstained += 1
                elif result["topic"] == topic:
                    correct += 1
                else:
                    incorrect += 1
        print(f"Synthetic benchmark: n={total}, correct={correct}, incorrect={incorrect}, abstained={abstained}")
        self.assertEqual(total, 100)
        self.assertGreaterEqual(correct, 80)
        self.assertLessEqual(incorrect, 5)
        self.assertEqual(correct + incorrect + abstained, total)


if __name__ == "__main__":
    unittest.main()
