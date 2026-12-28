import importlib.util
import pathlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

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


class PontosVoiceRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = ROOT / "config"
        cls.keywords = collector.load_yaml(config / "keywords.yaml")
        for path in ("pontos_turkey_keywords.yaml", "pontos_greek_keywords.yaml"):
            cls.keywords["pontos_voice"] = collector.merge_rules(
                cls.keywords["pontos_voice"], collector.load_yaml(config / path)
            )
        cls.modes = collector.load_yaml(config / "modes.yaml")["modes"]
        cls.greek_sources = collector.load_yaml(config / "pontos_greek_sources.yaml")["sources"]
        cls.trabzon_source = next(
            source for source in collector.load_yaml(config / "sources.yaml")["sources"]
            if source["name"] == "Haber61 Trabzon"
        )

    def collect(self, source, title, summary=""):
        entry = {"title": title, "summary": summary, "link": "https://example.org/news/1"}
        with patch.object(collector.feedparser, "parse", return_value=SimpleNamespace(entries=[entry])), \
             patch.object(collector, "SOURCE_HEALTH", []):
            return collector.collect_source(source, self.keywords, self.modes)

    def test_all_requested_sources_exclusive_to_pontos_voice(self):
        expected_domains = {
            "epontos.blogspot.com", "poe.org.gr", "pops.gr", "efxinos.gr", "epm.gr",
            "panagiasoumela.gr", "emakedonia.gr", "voria.gr", "thesstoday.gr", "kozan.gr",
            "eordaia.org", "proinos-typos.gr", "xronikadramas.gr", "maxitis.gr",
            "xronos.gr", "thrakitoday.com", "neoskosmos.com", "ekirikas.com",
            "makedonikanea.gr", "thestival.gr", "rthess.gr", "typosthes.gr",
            "parallaximag.gr", "odigos-pierias.gr", "olympiobima.gr", "kozani.tv",
            "xronos-kozanis.gr", "e-ptolemeos.gr", "prlogos.gr", "veriotis.gr",
            "faretra.info", "alpha-news.gr", "kavalapost.gr", "paratiritis-news.gr",
            "alexpolisonline.com", "orthodoxostypos.gr", "orthodoxia.info",
            "orthodoxianewsagency.gr", "dogma.gr", "edromos.gr", "efsyn.gr",
            "huffingtonpost.gr",
        }
        found_domains = set()
        for source in self.greek_sources:
            self.assertEqual(source["modes"], ["pontos_voice"])
            parsed = urlparse(source["url"])
            hostname = (parsed.hostname or "").removeprefix("www.")
            if hostname == "news.google.com":
                query = parse_qs(parsed.query)["q"][0]
                found_domains.update(domain for domain in expected_domains if f"site:{domain}" in query)
            else:
                found_domains.add(hostname)
        self.assertEqual(found_domains, expected_domains)
        self.assertEqual(len({s["name"] for s in self.greek_sources}), len(self.greek_sources))

    def test_trabzonspor_transfer_is_rejected_after_previously_passing_score(self):
        title = "Trabzonspor'da transfer açıklaması: Karadeniz ekibi yeni oyuncuyu duyurdu"
        score, _ = collector.score_text(title, self.keywords["pontos_voice"])
        self.assertGreaterEqual(round(score * self.trabzon_source["source_weight"]), 30)
        self.assertEqual(self.collect(self.trabzon_source, title), [])

    def test_trabzonspor_heritage_story_in_snippet_still_passes(self):
        items = self.collect(self.trabzon_source, "Trabzonspor'dan ziyaret",
                             "Sümela Manastırı ve Rum Ortodoks kültürel mirası hakkında etkinlik.")
        self.assertEqual(len(items), 1)
        self.assertIn("pontos_voice", items[0]["scores"])

    def test_trabzon_heritage_without_club_still_passes(self):
        items = self.collect(self.trabzon_source, "Trabzon'da tarihi Rum kilisesi restore edildi")
        self.assertEqual(len(items), 1)

    def test_routine_football_not_removed_from_sportdog(self):
        source = dict(self.trabzon_source, modes=["pontos_voice", "sportdog"])
        items = self.collect(source, "Trabzonspor - AEK transfer agreement: Karadeniz ekibinden açıklama")
        self.assertEqual(len(items), 1)
        self.assertIn("sportdog", items[0]["scores"])
        self.assertNotIn("pontos_voice", items[0]["scores"])

    def test_greek_regional_story_matches_inflected_keywords(self):
        source = next(s for s in self.greek_sources if s["name"] == "Kozan.gr Pontic Watch")
        for title in ("Γιορτή των Ποντίων στην Κοζάνη", "Ποντιακά κάλαντα στην Πτολεμαΐδα",
                      "Μωμογέρια στην Εορδαία"):
            with self.subTest(title=title):
                items = self.collect(source, title)
                self.assertEqual(len(items), 1)
                self.assertIn("pontos_voice", items[0]["scores"])

    def test_configured_pontos_fallback_handles_empty_or_malformed_feed(self):
        source = next(s for s in self.greek_sources if s["name"] == "Εύξεινος Λέσχη Θεσσαλονίκης Watch")
        entry = {"title": "Εύξεινος Λέσχη: εκδήλωση για τον Πόντο", "link": "https://example.org/news/2"}
        for bozo in (False, True):
            with self.subTest(bozo=bozo), patch.object(collector, "SOURCE_HEALTH", []), \
                 patch.object(collector.feedparser, "parse", side_effect=[
                     SimpleNamespace(entries=[], bozo=bozo), SimpleNamespace(entries=[entry])
                 ]) as parse:
                items = collector.collect_source(source, self.keywords, self.modes)
                self.assertEqual(len(items), 1)
                self.assertEqual([call.args[0] for call in parse.call_args_list],
                                 [source["url"], source["fallback_url"]])
                self.assertEqual(collector.SOURCE_HEALTH[-1]["status"], "ok")

    def test_greek_club_spelling_is_also_filtered(self):
        self.assertTrue(collector.pontos_football_only("Τραμπζονσπόρ: Νέα μεταγραφή"))
        self.assertFalse(collector.pontos_football_only("Τραμπζονσπόρ: Επίσκεψη στην Παναγία Σουμελά"))

    def test_new_regional_source_keeps_pontic_story_and_drops_sports_points(self):
        source = next(s for s in self.greek_sources if s["name"] == "Thestival Pontic Watch")
        kept = self.collect(source, "Οι Μωμόγεροι ζωντάνεψαν την ποντιακή παράδοση στη Θεσσαλονίκη")
        self.assertEqual(len(kept), 1)
        self.assertIn("pontos_voice", kept[0]["scores"])
        dropped = self.collect(source, "ΠΑΟΚ: Νίκη στον πόντο κόντρα στον Παναθηναϊκό")
        self.assertEqual(dropped, [])
        street = self.collect(source, "Καλαμαριά: Ανοίγει ο δρόμος για τη διάνοιξη της οδού Πόντου")
        self.assertEqual(street, [])
        self.assertFalse(collector.keyword_matches("το ποντίκι στο τυρί", "ποντιακ"))

    def test_poe_rss_keeps_federation_posts_without_topic_keywords(self):
        source = next(s for s in self.greek_sources if s["name"] == "Παμποντιακή Ομοσπονδία Ελλάδος RSS")
        items = self.collect(
            source,
            "Ευχές για τα Χριστούγεννα",
            "Το άρθρο εμφανίστηκε πρώτα στο Παμποντιακή Ομοσπονδία Ελλάδος.",
        )
        self.assertEqual(len(items), 1)
        self.assertIn("pontos_voice", items[0]["scores"])

    def test_efsyn_pontos_tag_feed_is_configured(self):
        source = next(s for s in self.greek_sources if s["name"] == "Εφημερίδα των Συντακτών Pontos Tag")
        self.assertEqual(source["url"], "https://www.efsyn.gr/tag/pontos/feed/")
        self.assertIn("site%3Aefsyn.gr", source["fallback_url"])
        items = self.collect(source, "Ημέρα Μνήμης για τη Γενοκτονία των Ελλήνων του Πόντου")
        self.assertEqual(len(items), 1)


if __name__ == "__main__":
    unittest.main()
