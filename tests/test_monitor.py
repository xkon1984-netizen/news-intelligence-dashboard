import base64
import importlib.util
import pathlib
import time
import unittest
from email.utils import formatdate

import feedparser

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("collector", ROOT / "scripts" / "collect.py")
collector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)

CFG = {
    "aliases": [
        "Χρήστος Κωνσταντινίδης", "Χρηστος Κωνσταντινιδης",
        "Christos Konstantinidis", "Hristos Konstantinidis",
        "Khristos Konstantinidis", "Christos Constantinidis", "Hristo Konstantinidis",
    ],
    "surname_aliases": ["Konstantinidis", "Constantinidis", "Κωνσταντινίδης"],
    "identity_context": ["Geopolitico", "gazeteci", "journalist", "δημοσιογράφος", "yayın yönetmeni", "podcast"],
    "authored_markers": ["By Christos Konstantinidis", "Γράφει ο Χρήστος Κωνσταντινίδης"],
}


class MonitorRegressionTests(unittest.TestCase):
    def test_milliyet_real_sample(self):
        text = "Geopolitico.gr yayın yönetmeni Christos Konstantinidis Türkiye-Yunanistan ilişkilerini ele aldığı podcastte konuştu."
        kind, hits = collector.classify_mention(text, CFG)
        self.assertEqual(kind, "personal_reference")
        self.assertIn("Christos Konstantinidis", hits)

    def test_cnn_turk_real_transliteration(self):
        text = "Haber portalının genel yayın yönetmeni Hristos Konstantinidis yayımladığı bir podcast'te değerlendirdi."
        kind, _ = collector.classify_mention(text, CFG)
        self.assertEqual(kind, "personal_reference")

    def test_hristo_variant_documented_in_turkish_republication(self):
        text = "Hristo Konstantinidis Türk Medyasına Seslendi; Geopolitico podcasti tartışıldı."
        kind, _ = collector.classify_mention(text, CFG)
        self.assertEqual(kind, "personal_reference")

    def test_contextual_surname_from_mezopotamya_title(self):
        kind, _ = collector.classify_mention("Gazeteci Konstantinidis: AB destekli proje Türkiye-Yunanistan ilişkilerini sınayacak", CFG)
        self.assertEqual(kind, "personal_reference")

    def test_surname_alone_is_not_promoted(self):
        kind, _ = collector.classify_mention("Konstantinidis scored in the match.", CFG)
        self.assertIsNone(kind)

    def test_authored_article_is_not_personal_reference(self):
        kind, _ = collector.classify_mention("By Christos Konstantinidis | Middle East Forum", CFG)
        self.assertEqual(kind, "authored_byline")

    def test_same_surname_without_context_not_promoted(self):
        kind, _ = collector.classify_mention("Nikos Konstantinidis won the local match.", CFG)
        self.assertIsNone(kind)

    def test_exact_name_without_identity_context_is_candidate(self):
        kind, _ = collector.classify_mention("Christos Konstantinidis attended the event.", CFG)
        self.assertEqual(kind, "name_candidate")

    def test_greece_can_match_outside_title(self):
        rules = {"high": {"Yunanistan": 30, "Doğu Akdeniz": 30}, "medium": {"savunma": 10}}
        score, hits = collector.score_text("Başlık farklı. Haberin gövdesinde Yunanistan ve Doğu Akdeniz savunma konusu var.", rules)
        self.assertGreaterEqual(score, 70)
        self.assertIn("Yunanistan", hits)

    def test_cnn_turk_gsi_case_passes_from_title_and_snippet(self):
        title = "Türkiye korkusu geri adım mı attırdı? Elektrik hattı neden krize dönüştü?"
        snippet = "Güney Kıbrıs ile Yunanistan arasındaki Great Sea Interconnector projesinde Fransa, Nexans ve Meridiam gündemde. Ankara kıta sahanlığı iddiasını sürdürüyor."
        required_any = ["Yunanistan", "Atina", "Güney Kıbrıs", "Doğu Akdeniz", "kıta sahanlığı", "elektrik hattı", "elektrik bağlantısı", "kablo", "Great Sea Interconnector", "GSI", "Nexans", "Meridiam", "Fransa", "araştırma gemisi", "NAVTEX"]
        text = f"{title} {snippet}"
        self.assertTrue(any(collector.keyword_matches(text, kw) for kw in required_any))

        rules = {
            "high": {
                "Yunanistan": 30, "Güney Kıbrıs": 30, "kıta sahanlığı": 30,
                "elektrik hattı": 25, "Nexans": 20, "Meridiam": 20,
            },
            "medium": {
                "Fransa": 10, "kriz": 15, "Great Sea Interconnector": 20,
                "GSI": 15, "kablo": 10, "elektrik bağlantısı": 12,
            },
        }
        score, hits = collector.score_text(text, rules)
        weighted = min(100, round(score * 1.10))
        self.assertGreaterEqual(weighted, 35)
        self.assertIn("elektrik hattı", hits)
        self.assertIn("Yunanistan", hits)

    def test_acronym_boundary_still_prevents_false_positive(self):
        self.assertFalse(collector.keyword_matches("crocodilettpstory", "TTP"))
        self.assertTrue(collector.keyword_matches("TTP saldırısı", "TTP"))


def _filters():
    return collector.load_noise_filters()


def _geopolitico_keywords():
    keywords = collector.load_yaml(ROOT / "config" / "keywords.yaml")
    keywords["geopolitico"] = collector.merge_rules(
        keywords.get("geopolitico", {}),
        collector.load_yaml(ROOT / "config" / "geopolitico_turkey_keywords.yaml"),
    )
    return keywords


def _modes():
    return collector.load_yaml(ROOT / "config" / "modes.yaml")["modes"]


def _feed(items):
    published = formatdate(time.time() - 3600, usegmt=True)
    body = ["<?xml version='1.0' encoding='utf-8'?><rss version='2.0'><channel>"]
    for title, link in items:
        safe = (
            title.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        body.append(f"<item><title>{safe}</title><link>{link}</link><pubDate>{published}</pubDate></item>")
    body.append("</channel></rss>")
    return feedparser.parse("".join(body))


class NoiseAndYieldTests(unittest.TestCase):
    def test_pontos_local_noise_drops_municipal_and_keeps_heritage(self):
        profile = _filters()["profiles"]["pontos_local"]
        exclude = profile["exclude_any"]
        keep = profile["exclude_unless_any"]
        dropped = [
            "Trabzon’da dev beton blokları dalgıçlar yerleştirecek!",
            "Yazar Saliha Demir Trabzon’da çocukların kitaplara olan ilgisini anlattı",
            "Muratpaşa Belediye Başkanı Ümit Uysal Trabzon'da konuştu! Türkiye'nin geleceği için göreve hazır olalım",
            "Trabzon’da Maçka Tüneli tepkisi! Uraloğlu’na memleketinden soru - Haber61",
            "Bakan Yumaklı, Trabzon’a geliyor! Söz alındı - Haber61",
        ]
        for title in dropped:
            self.assertTrue(
                collector.excluded_by_rules(title, exclude, keep),
                title,
            )
        kept = [
            "Sümela Manastırı'nda ayin ve restorasyon",
            "Belediye başkanı Sümela Manastırı'nı ziyaret etti",
            "Trabzon'da Rumca üzerine yeni bir kayıt",
            "Vazelon Manastırı freskleri koruma altında",
        ]
        for title in kept:
            self.assertFalse(
                collector.excluded_by_rules(title, exclude, keep),
                title,
            )

    def test_sportdog_drops_betting_tips_and_keeps_transfers(self):
        exclude = _filters()["profiles"]["sportdog"]["exclude_any"]
        self.assertTrue(collector.excluded_by_rules(
            "AEK Athens vs Galatasaray Betting Tips: Prediction & Lineups - Squawka",
            exclude,
        ))
        self.assertTrue(collector.excluded_by_rules(
            "Olympiakos vs Panathinaikos Tips & Live Stream – Both Sides to Score in the Greek Cup - FreeTips",
            exclude,
        ))
        self.assertTrue(collector.excluded_by_rules(
            "AEK Athens vs Galatasaray Prediction, Stats & Lineups - Squawka",
            exclude,
        ))
        self.assertTrue(collector.excluded_by_rules(
            "Ολυμπιακός: τα προγνωστικά και οι αποδόσεις του στοιχήματος",
            exclude,
        ))
        self.assertFalse(collector.excluded_by_rules(
            "Jeremy Petris Transfer from Aris to AEK Athens - TransferFeed",
            exclude,
        ))

    def test_turkey_greece_relevance_keeps_topic_and_drops_sports_and_trivia(self):
        rules = _filters()["turkey_greece"]
        kept = [
            "Ege’de barış ve refah moratoryumu",
            "Kıbrıs: İki devletli çözüm",
            "Bakan Çiftçi'den Yunanistan'a siyah maskeliler uyarısı",
            "Yunanistan'da 'Türkiye' paniği: Apar topar Suudi Arabistan'ı aradılar",
            "Yunan asıllı Kongre üyesi: Türkiye'ye hiçbir koşulda F-35 vermeyin",
            "Türkiye’nin ABD’den F-35 tedarikine ilişkin gelişmeler Atina'da endişe yarattı",
            "KKTC'de erken seçim: 227 bin seçmen oy kullanacak",
            "Bakan Fidan'dan NATO toplantısında kritik mesaj",
            "Yunanistan hava sahasını ihlal etti",
        ]
        for title in kept:
            relevant, hits = collector.turkey_greece_relevance(title, rules)
            self.assertTrue(relevant, title)
            self.assertTrue(hits, title)
        dropped = [
            "Yunanistan derbisinde taraftarlar sahaya girdi",
            "Yunanistan Kupası Puan Durumu",
            "Yunanistan'da enflasyon rekor kırdı",
            "Trump açıkladı: yeni karar",
            "Uzman yorumu: durum değerlendirmesi",
            "Beşiktaş, Avrupa Ligi'nde Panathinaikos'u konuk edecek",
            "Polonya'dan NATO'ya Rusya çağrısı",
            "NATO dışişleri bakanları Brüksel'deki karargahta bir araya geldi",
            "MEB 450 sözleşmeli eğitim personeli alacak",
            "KKTC'nin Girne kentinde aşırı yağışlar ve su baskınları",
            "Kıbrıs mutfağının enfes lezzeti: Şeftali kebabı tarifi",
            "Güney Kıbrıs 1. Ligi",
            "AFAD duyurdu: Ege Denizi'nde deprem",
            "Doğu Akdeniz ve İstanbul için kuvvetli sağanak uyarısı",
            "NATO: Ukrayna hava sahasında Rus dronlarının vurulması konusunda oy birliği bulunmuyor",
            "KKTC'deki gemi faciasında hayatını kaybetti",
        ]
        for title in dropped:
            relevant, _ = collector.turkey_greece_relevance(title, rules)
            self.assertFalse(relevant, title)

    def test_single_core_term_is_floored_to_the_geopolitico_threshold(self):
        self.assertEqual(collector.floor_weighted_score(26, 35, True), 35)
        self.assertEqual(collector.floor_weighted_score(34, 35, True), 35)
        self.assertEqual(collector.floor_weighted_score(60, 35, True), 60)
        self.assertEqual(collector.floor_weighted_score(10, 35, False), 10)

    def test_collect_source_accepts_aegean_story_and_rejects_derby(self):
        items = [
            ("Ege’de barış ve refah moratoryumu", "https://www.cumhuriyet.com.tr/yazar/ege-baris"),
            ("Kıbrıs: İki devletli çözüm", "https://www.cumhuriyet.com.tr/yazar/kibris"),
            ("Bakan Çiftçi'den Yunanistan'a siyah maskeliler uyarısı", "https://www.aa.com.tr/tr/guncel/uyari"),
            ("Yunanistan derbisinde taraftarlar sahaya girdi", "https://www.yenisafak.com/spor/derbi"),
            ("Yunanistan'da enflasyon rekor kırdı", "https://www.aa.com.tr/tr/ekonomi/enflasyon"),
            ("100 uzman felaket senaryosunu canlandırdı", "https://www.cumhuriyet.com.tr/dunya/felaket"),
        ]
        feed = _feed(items)
        original = collector.fetch_feed
        collector.fetch_feed = lambda url, timeout=15: feed
        try:
            source = {
                "name": "Cumhuriyet Greece Watch",
                "url": "https://example.test/feed",
                "modes": ["geopolitico"],
                "source_weight": 1.05,
                "max_age_days": 4,
                "content_type": "turkey_greece",
                "fetch_full_text": False,
            }
            accepted = collector.collect_source(source, _geopolitico_keywords(), _modes(), _filters())
        finally:
            collector.fetch_feed = original
        titles = [item["title"] for item in accepted]
        self.assertIn("Ege’de barış ve refah moratoryumu", titles)
        self.assertIn("Kıbrıs: İki devletli çözüm", titles)
        self.assertIn("Bakan Çiftçi'den Yunanistan'a siyah maskeliler uyarısı", titles)
        self.assertNotIn("Yunanistan derbisinde taraftarlar sahaya girdi", titles)
        self.assertNotIn("Yunanistan'da enflasyon rekor kırdı", titles)
        self.assertNotIn("100 uzman felaket senaryosunu canlandırdı", titles)
        ege = next(item for item in accepted if item["title"].startswith("Ege"))
        self.assertGreaterEqual(ege["scores"]["geopolitico"], 35)

    def test_collect_source_applies_sportdog_and_pontos_profiles(self):
        published_items = [
            ("AEK Athens vs Galatasaray Betting Tips: Prediction & Lineups", "https://example.test/bet"),
            ("Jeremy Petris Transfer from Aris to AEK Athens", "https://example.test/transfer"),
        ]
        feed = _feed(published_items)
        original = collector.fetch_feed
        collector.fetch_feed = lambda url, timeout=15: feed
        try:
            keywords = collector.load_yaml(ROOT / "config" / "keywords.yaml")
            accepted = collector.collect_source(
                {
                    "name": "Sportdog Greek Transfer Scenarios",
                    "url": "https://example.test/sport",
                    "modes": ["sportdog"],
                    "source_weight": 1.3,
                    "max_age_days": 4,
                    "fetch_full_text": False,
                },
                keywords,
                _modes(),
                _filters(),
            )
        finally:
            collector.fetch_feed = original
        self.assertEqual([item["title"] for item in accepted], ["Jeremy Petris Transfer from Aris to AEK Athens"])

        pontos_feed = _feed([
            ("Trabzon’da dev beton blokları dalgıçlar yerleştirecek!", "https://www.61saat.com/beton"),
            ("Sümela Manastırı'nda restorasyon başlıyor", "https://www.61saat.com/sumela"),
        ])
        collector.fetch_feed = lambda url, timeout=15: pontos_feed
        try:
            keywords = collector.load_yaml(ROOT / "config" / "keywords.yaml")
            extra = collector.load_yaml(ROOT / "config" / "pontos_turkey_keywords.yaml")
            keywords["pontos_voice"] = collector.merge_rules(keywords.get("pontos_voice", {}), extra)
            accepted = collector.collect_source(
                {
                    "name": "61Saat Trabzon",
                    "url": "https://www.61saat.com/rss",
                    "modes": ["pontos_voice"],
                    "source_weight": 1.15,
                    "noise_profile": "pontos_local",
                    "fetch_full_text": False,
                },
                keywords,
                _modes(),
                _filters(),
            )
        finally:
            collector.fetch_feed = original
        self.assertEqual([item["title"] for item in accepted], ["Sümela Manastırı'nda restorasyon başlıyor"])

    def test_current_google_news_token_has_no_publisher_url(self):
        url = (
            "https://news.google.com/rss/articles/"
            "CBMigwFBVV95cUxQSVphQjBUbUJvLUJ1T3ltUmN4X2lsc0RYSGF2VjBWMkR3Q1M3T2czckE1"
            "SXpjd1c3bzQ5ZGpTSC10Ri0wVmVSZ2Q2OFFmQTNKUDB4S0xMdjhqZVdCXzZhUDBybnFSWWF5"
            "eTVoM3RkZk5jZnNuTmZjZnFGX1BsVFRvQlVMcw?oc=5"
        )
        self.assertIsNone(collector.resolve_public_article_url(url))
        called = []
        original = collector.requests.get
        collector.requests.get = lambda *args, **kwargs: called.append(args)
        try:
            text, final, access = collector.fetch_article_text(url)
        finally:
            collector.requests.get = original
        self.assertEqual(text, "")
        self.assertEqual(access, "summary_only")
        self.assertEqual(final, url)
        self.assertEqual(called, [])

    def test_legacy_google_news_payload_decodes_without_network(self):
        publisher = "https://www.aa.com.tr/tr/dunya/ornek-haber/123"
        payload = b"\x08\x13" + publisher.encode("ascii")
        token = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
        url = f"https://news.google.com/rss/articles/{token}"
        self.assertEqual(collector.resolve_public_article_url(url), publisher)
        self.assertEqual(collector.resolve_public_article_url(publisher), publisher)

    def test_sanitize_xml_repairs_bare_ampersand(self):
        raw = "<rss><channel><title>NATO & partners</title></channel></rss>"
        feed = feedparser.parse(collector.sanitize_xml(raw))
        self.assertFalse(feed.bozo)
        self.assertIn("NATO", feed.feed.title)
        self.assertIn("partners", feed.feed.title)

    def test_fetch_feed_rejects_html_error_pages(self):
        class Response:
            status_code = 404
            content = b"<!DOCTYPE html><html><head><title>404</title></head><body>missing</body></html>"
            headers = {"content-type": "text/html"}

            def raise_for_status(self):
                return None

        original = collector.requests.get
        collector.requests.get = lambda *args, **kwargs: Response()
        try:
            with self.assertRaises(RuntimeError) as caught:
                collector.fetch_feed("https://www.nato.int/cps/en/natohq/news_rss.htm")
        finally:
            collector.requests.get = original
        self.assertIn("HTML", str(caught.exception))

    def test_configured_broken_feeds_and_outlet_queries(self):
        sources = collector.load_yaml(ROOT / "config" / "sources.yaml")["sources"]
        nato = next(source for source in sources if source["name"] == "NATO News")
        self.assertNotIn("news_rss.htm", nato["url"])
        self.assertIn("site%3Anato.int", nato["url"])
        local = [source for source in sources if source.get("noise_profile") == "pontos_local"]
        self.assertGreaterEqual(len(local), 5)

        turkey = collector.load_yaml(ROOT / "config" / "geopolitico_turkey_sources.yaml")["sources"]
        by_name = {source["name"]: source for source in turkey}
        self.assertIn("haberglobal.com", by_name["Haber Global Greece Watch"]["url"])
        self.assertNotIn("haberglobal.com.tr", by_name["Haber Global Greece Watch"]["url"])
        self.assertNotIn("Yunanistan+when", by_name["Anadolu Greece Watch"]["url"])
        self.assertIn("F-35", by_name["CNN Turk Greece Watch"]["url"])
        for name in (
            "Anadolu World RSS",
            "CNN Turk World RSS",
            "NTV World RSS",
            "Yeni Safak World RSS",
            "Sozcu World RSS",
            "Cumhuriyet World RSS",
            "Haber Global World RSS",
        ):
            self.assertIn(name, by_name)
            self.assertNotIn("news.google.com", by_name[name]["url"])

        analysis = collector.load_yaml(ROOT / "config" / "geopolitico_analysis_sources.yaml")["sources"]
        ynet = next(source for source in analysis if source["name"].startswith("Ynet"))
        self.assertIn("ynetnews.com", ynet["url"])
        self.assertNotIn("ynet.co.il", ynet["url"])
        self.assertNotIn("%22", ynet["url"])

    def test_news_monitor_schedule_is_sparse_and_does_not_cancel_itself(self):
        text = (ROOT / ".github" / "workflows" / "news-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("cron: '23 */3 * * *'", text)
        self.assertNotIn("7,22,37,52", text.split("schedule:", 1)[1].split("push:", 1)[0])
        self.assertIn("cancel-in-progress: false", text)
        self.assertIn("timeout-minutes: 25", text)


if __name__ == "__main__":
    unittest.main()
