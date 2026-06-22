"""
NewsNow Crawler — uses crawl4ai-style patterns with Playwright + BeautifulSoup.
Crawls newsnow.co.uk country pages and extracts headlines.
Taxonomy matches NewsNow's actual site structure exactly.
"""

import asyncio
import json
import logging
import os
import re
from datetime import datetime
from typing import Optional
from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

log = logging.getLogger("crawler")


# ── NewsNow exact taxonomy ─────────────────────────────────────────────────
COUNTRIES = {
    # ═══ EUROPE — Northern ═══
    "United Kingdom":   "/h/World+News/Europe/Northern+Europe/United+Kingdom",
    "Ireland":          "/h/World+News/Europe/Northern+Europe/Ireland",
    "Sweden":           "/h/World+News/Europe/Northern+Europe/Sweden",
    "Norway":           "/h/World+News/Europe/Northern+Europe/Norway",
    "Denmark":          "/h/World+News/Europe/Northern+Europe/Denmark",
    "Finland":          "/h/World+News/Europe/Northern+Europe/Finland",
    "Iceland":          "/h/World+News/Europe/Northern+Europe/Iceland",
    "Greenland":        "/h/World+News/Europe/Northern+Europe/Greenland",
    "Lithuania":        "/h/World+News/Europe/Northern+Europe/Lithuania",
    "Latvia":           "/h/World+News/Europe/Northern+Europe/Latvia",
    "Estonia":          "/h/World+News/Europe/Northern+Europe/Estonia",
    # ═══ EUROPE — Western ═══
    "France":           "/h/World+News/Europe/Western+Europe/France",
    "Germany":          "/h/World+News/Europe/Western+Europe/Germany",
    "Netherlands":      "/h/World+News/Europe/Western+Europe/Netherlands",
    "Belgium":          "/h/World+News/Europe/Western+Europe/Belgium",
    "Switzerland":      "/h/World+News/Europe/Western+Europe/Switzerland",
    "Austria":          "/h/World+News/Europe/Western+Europe/Austria",
    "Luxembourg":       "/h/World+News/Europe/Western+Europe/Luxembourg",
    # ═══ EUROPE — Southern ═══
    "Italy":            "/h/World+News/Europe/Southern+Europe/Italy",
    "Spain":            "/h/World+News/Europe/Southern+Europe/Spain",
    "Portugal":         "/h/World+News/Europe/Southern+Europe/Portugal",
    "Greece":           "/h/World+News/Europe/Southern+Europe/Greece",
    "Croatia":          "/h/World+News/Europe/Southern+Europe/Croatia",
    "Serbia":           "/h/World+News/Europe/Southern+Europe/Serbia",
    "Slovenia":         "/h/World+News/Europe/Southern+Europe/Slovenia",
    "Bosnia and Herzegovina": "/h/World+News/Europe/Southern+Europe/Bosnia+and+Herzegovina",
    "Montenegro":       "/h/World+News/Europe/Southern+Europe/Montenegro",
    "North Macedonia":  "/h/World+News/Europe/Southern+Europe/North+Macedonia",
    "Albania":          "/h/World+News/Europe/Southern+Europe/Albania",
    "Kosovo":           "/h/World+News/Europe/Southern+Europe/Kosovo",
    "Malta":            "/h/World+News/Europe/Southern+Europe/Malta",
    "Cyprus":           "/h/World+News/Europe/Southern+Europe/Cyprus",
    # ═══ EUROPE — Eastern ═══
    "Ukraine":          "/h/World+News/Europe/Eastern+Europe/Ukraine",
    "Poland":           "/h/World+News/Europe/Eastern+Europe/Poland",
    "Romania":          "/h/World+News/Europe/Eastern+Europe/Romania",
    "Czech Republic":   "/h/World+News/Europe/Eastern+Europe/Czech+Republic",
    "Hungary":          "/h/World+News/Europe/Eastern+Europe/Hungary",
    "Slovakia":         "/h/World+News/Europe/Eastern+Europe/Slovakia",
    "Bulgaria":         "/h/World+News/Europe/Eastern+Europe/Bulgaria",
    "Belarus":          "/h/World+News/Europe/Eastern+Europe/Belarus",
    "Moldova":          "/h/World+News/Europe/Eastern+Europe/Moldova",

    # ═══ NORTH AMERICA ═══
    "Canada":           "/h/World+News/North+America/Canada",
    "Mexico":           "/h/World+News/North+America/Mexico",
    "United States":    "/h/World+News/US",

    # ═══ SOUTH AMERICA ═══
    "Argentina":        "/h/World+News/Latin+America/South+America/Argentina",
    "Bolivia":          "/h/World+News/Latin+America/South+America/Bolivia",
    "Brazil":           "/h/World+News/Latin+America/South+America/Brazil",
    "Chile":            "/h/World+News/Latin+America/South+America/Chile",
    "Colombia":         "/h/World+News/Latin+America/South+America/Colombia",
    "Ecuador":          "/h/World+News/Latin+America/South+America/Ecuador",
    "Falkland Islands": "/h/World+News/Latin+America/South+America/Falkland+Islands",
    "Guyana":           "/h/World+News/Latin+America/South+America/Guyana",
    "Paraguay":         "/h/World+News/Latin+America/South+America/Paraguay",
    "Peru":             "/h/World+News/Latin+America/South+America/Peru",
    "Suriname":         "/h/World+News/Latin+America/South+America/Suriname",
    "Uruguay":          "/h/World+News/Latin+America/South+America/Uruguay",
    "Venezuela":        "/h/World+News/Latin+America/South+America/Venezuela",

    # ═══ CENTRAL AMERICA ═══
    "Belize":           "/h/World+News/Latin+America/Central+America/Belize",
    "Costa Rica":       "/h/World+News/Latin+America/Central+America/Costa+Rica",
    "El Salvador":      "/h/World+News/Latin+America/Central+America/El+Salvador",
    "Guatemala":        "/h/World+News/Latin+America/Central+America/Guatemala",
    "Honduras":         "/h/World+News/Latin+America/Central+America/Honduras",
    "Nicaragua":        "/h/World+News/Latin+America/Central+America/Nicaragua",
    "Panama":           "/h/World+News/Latin+America/Central+America/Panama",

    # ═══ CARIBBEAN ═══
    "Antigua and Barbuda": "/h/World+News/Caribbean/Antigua+and+Barbuda",
    "Bahamas":          "/h/World+News/Caribbean/Bahamas",
    "Barbados":         "/h/World+News/Caribbean/Barbados",
    "British Virgin Islands": "/h/World+News/Caribbean/British+Virgin+Islands",
    "Cuba":             "/h/World+News/Caribbean/Cuba",
    "Dominica":         "/h/World+News/Caribbean/Dominica",
    "Dominican Republic": "/h/World+News/Caribbean/Dominican+Republic",
    "Grenada":          "/h/World+News/Caribbean/Grenada",
    "Haiti":            "/h/World+News/Caribbean/Haiti",
    "Jamaica":          "/h/World+News/Caribbean/Jamaica",
    "Puerto Rico":      "/h/World+News/Caribbean/Puerto+Rico",
    "St Kitts and Nevis": "/h/World+News/Caribbean/St+Kitts+and+Nevis",
    "St Lucia":         "/h/World+News/Caribbean/St+Lucia",
    "St Vincent":       "/h/World+News/Caribbean/St+Vincent",
    "Trinidad and Tobago": "/h/World+News/Caribbean/Trinidad+and+Tobago",

    # ═══ ASIA ═══
    "Afghanistan":      "/h/World+News/Asia/Afghanistan",
    "Armenia":          "/h/World+News/Asia/Armenia",
    "Azerbaijan":       "/h/World+News/Asia/Azerbaijan",
    "Bangladesh":       "/h/World+News/Asia/Bangladesh",
    "Bhutan":           "/h/World+News/Asia/Bhutan",
    "Brunei":           "/h/World+News/Asia/Brunei",
    "Cambodia":         "/h/World+News/Asia/Cambodia",
    "Central Asia":     "/h/World+News/Asia/Central+Asia",
    "China":            "/h/World+News/Asia/China",
    "East Timor":       "/h/World+News/Asia/East+Timor",
    "Georgia":          "/h/World+News/Asia/Georgia",
    "Hong Kong":        "/h/World+News/Asia/Hong+Kong",
    "India":            "/h/World+News/Asia/India",
    "Indonesia":        "/h/World+News/Asia/Indonesia",
    "Japan":            "/h/World+News/Asia/Japan",
    "Kashmir":          "/h/World+News/Asia/Kashmir",
    "Kazakhstan":       "/h/World+News/Asia/Kazakhstan",
    "Kurdistan":        "/h/World+News/Asia/Kurdistan",
    "Kyrgyzstan":       "/h/World+News/Asia/Kyrgyzstan",
    "Laos":             "/h/World+News/Asia/Laos",
    "Malaysia":         "/h/World+News/Asia/Malaysia",
    "Maldives":         "/h/World+News/Asia/Maldives",
    "Mongolia":         "/h/World+News/Asia/Mongolia",
    "Myanmar":          "/h/World+News/Asia/Myanmar",
    "Nepal":            "/h/World+News/Asia/Nepal",
    "North Korea":      "/h/World+News/Asia/North+Korea",
    "Pakistan":         "/h/World+News/Asia/Pakistan",
    "Philippines":      "/h/World+News/Asia/Philippines",
    "Russia":           "/h/World+News/Asia/Russia",
    "Singapore":        "/h/World+News/Asia/Singapore",
    "South Korea":      "/h/World+News/Asia/South+Korea",
    "Sri Lanka":        "/h/World+News/Asia/Sri+Lanka",
    "Tajikistan":       "/h/World+News/Asia/Tajikistan",
    "Taiwan":           "/h/World+News/Asia/Taiwan",
    "Thailand":         "/h/World+News/Asia/Thailand",
    "Tibet":            "/h/World+News/Asia/Tibet",
    "Turkmenistan":     "/h/World+News/Asia/Turkmenistan",
    "Uzbekistan":       "/h/World+News/Asia/Uzbekistan",
    "Vietnam":          "/h/World+News/Asia/Vietnam",

    # ═══ AFRICA ═══
    "Algeria":          "/h/World+News/Africa/Algeria",
    "Angola":           "/h/World+News/Africa/Angola",
    "Benin":            "/h/World+News/Africa/Benin",
    "Botswana":         "/h/World+News/Africa/Botswana",
    "Burkina Faso":     "/h/World+News/Africa/Burkina+Faso",
    "Burundi":          "/h/World+News/Africa/Burundi",
    "Cameroon":         "/h/World+News/Africa/Cameroon",
    "Central African Republic": "/h/World+News/Africa/Central+African+Republic",
    "Chad":             "/h/World+News/Africa/Chad",
    "Djibouti":         "/h/World+News/Africa/Djibouti",
    "DR Congo":         "/h/World+News/Africa/DR+Congo",
    "Republic of the Congo": "/h/World+News/Africa/Congo",
    "Egypt":            "/h/World+News/Africa/Egypt",
    "Eritrea":          "/h/World+News/Africa/Eritrea",
    "Equatorial Guinea":"/h/World+News/Africa/Equatorial+Guinea",
    "Eswatini":         "/h/World+News/Africa/Eswatini",
    "Ethiopia":         "/h/World+News/Africa/Ethiopia",
    "Gabon":            "/h/World+News/Africa/Gabon",
    "Gambia":           "/h/World+News/Africa/Gambia",
    "Ghana":            "/h/World+News/Africa/Ghana",
    "Guinea":           "/h/World+News/Africa/Guinea",
    "Guinea-Bissau":    "/h/World+News/Africa/Guinea-Bissau",
    "Ivory Coast":      "/h/World+News/Africa/Ivory+Coast",
    "Kenya":            "/h/World+News/Africa/Kenya",
    "Lesotho":          "/h/World+News/Africa/Lesotho",
    "Liberia":          "/h/World+News/Africa/Liberia",
    "Libya":            "/h/World+News/Africa/Libya",
    "Madagascar":       "/h/World+News/Africa/Madagascar",
    "Malawi":           "/h/World+News/Africa/Malawi",
    "Mali":             "/h/World+News/Africa/Mali",
    "Mauritania":       "/h/World+News/Africa/Mauritania",
    "Mauritius":        "/h/World+News/Africa/Mauritius",
    "Morocco":          "/h/World+News/Africa/Morocco",
    "Mozambique":       "/h/World+News/Africa/Mozambique",
    "Namibia":          "/h/World+News/Africa/Namibia",
    "Niger":            "/h/World+News/Africa/Niger",
    "Nigeria":          "/h/World+News/Africa/Nigeria",
    "Rwanda":           "/h/World+News/Africa/Rwanda",
    "Senegal":          "/h/World+News/Africa/Senegal",
    "Seychelles":       "/h/World+News/Africa/Seychelles",
    "Sierra Leone":     "/h/World+News/Africa/Sierra+Leone",
    "Somalia":          "/h/World+News/Africa/Somalia",
    "South Africa":     "/h/World+News/Africa/South+Africa",
    "South Sudan":      "/h/World+News/Africa/South+Sudan",
    "Sudan":            "/h/World+News/Africa/Sudan",
    "Tanzania":         "/h/World+News/Africa/Tanzania",
    "Togo":             "/h/World+News/Africa/Togo",
    "Tunisia":          "/h/World+News/Africa/Tunisia",
    "Uganda":           "/h/World+News/Africa/Uganda",
    "Western Sahara":   "/h/World+News/Africa/Western+Sahara",
    "Zambia":           "/h/World+News/Africa/Zambia",
    "Zimbabwe":         "/h/World+News/Africa/Zimbabwe",

    # ═══ MIDDLE EAST ═══
    "Bahrain":          "/h/World+News/Middle+East/Bahrain",
    "Iran":             "/h/World+News/Middle+East/Iran",
    "Iraq":             "/h/World+News/Middle+East/Iraq",
    "Israel":           "/h/World+News/Middle+East/Israel",
    "Jordan":           "/h/World+News/Middle+East/Jordan",
    "Kuwait":           "/h/World+News/Middle+East/Kuwait",
    "Lebanon":          "/h/World+News/Middle+East/Lebanon",
    "Oman":             "/h/World+News/Middle+East/Oman",
    "Palestine":        "/h/World+News/Middle+East/Palestine",
    "Persian Gulf":     "/h/World+News/Middle+East/Persian+Gulf",
    "Qatar":            "/h/World+News/Middle+East/Qatar",
    "Saudi Arabia":     "/h/World+News/Middle+East/Saudi+Arabia",
    "Syria":            "/h/World+News/Middle+East/Syria",
    "Turkey":           "/h/World+News/Middle+East/Turkey",
    "United Arab Emirates": "/h/World+News/Middle+East/UAE",
    "Yemen":            "/h/World+News/Middle+East/Yemen",

    # ═══ SOUTH PACIFIC / OCEANIA ═══
    "Australia":        "/h/World+News/South+Pacific/Australia",
    "Fiji":             "/h/World+News/South+Pacific/Fiji",
    "Kiribati":         "/h/World+News/South+Pacific/Kiribati",
    "Marshall Islands": "/h/World+News/South+Pacific/Marshall+Islands",
    "Micronesia":       "/h/World+News/South+Pacific/Micronesia",
    "Nauru":            "/h/World+News/South+Pacific/Nauru",
    "New Caledonia":    "/h/World+News/South+Pacific/New+Caledonia",
    "New Zealand":      "/h/World+News/South+Pacific/New+Zealand",
    "Palau":            "/h/World+News/South+Pacific/Palau",
    "Papua New Guinea": "/h/World+News/South+Pacific/Papua+New+Guinea",
    "Samoa":            "/h/World+News/South+Pacific/Samoa",
    "Solomon Islands":  "/h/World+News/South+Pacific/Solomon+Islands",
    "Tonga":            "/h/World+News/South+Pacific/Tonga",
    "Tuvalu":           "/h/World+News/South+Pacific/Tuvalu",
    "Vanuatu":          "/h/World+News/South+Pacific/Vanuatu",

    # ═══ POLAR ═══
    "Antarctica":       "/h/World+News/Antarctica",
    "Arctic":           "/h/World+News/Arctic",
}

# ── Region groupings for sidebar ───────────────────────────────────────────
REGIONS = {
    "Europe": [
        "United Kingdom", "Ireland",
        "France", "Germany", "Netherlands", "Belgium", "Switzerland", "Austria", "Luxembourg",
        "Italy", "Spain", "Portugal", "Greece", "Croatia", "Serbia", "Slovenia",
        "Bosnia and Herzegovina", "Montenegro", "North Macedonia", "Albania", "Kosovo", "Malta", "Cyprus",
        "Sweden", "Norway", "Denmark", "Finland", "Iceland", "Lithuania", "Latvia", "Estonia",
        "Ukraine", "Poland", "Romania", "Czech Republic", "Hungary", "Slovakia", "Bulgaria", "Belarus", "Moldova",
    ],
    "North America": [
        "United States", "Canada", "Mexico",
    ],
    "Latin America": [
        "Argentina", "Bolivia", "Brazil", "Chile", "Colombia", "Ecuador",
        "Falkland Islands", "Guyana", "Paraguay", "Peru", "Suriname", "Uruguay", "Venezuela",
        "Belize", "Costa Rica", "El Salvador", "Guatemala", "Honduras", "Nicaragua", "Panama",
    ],
    "Caribbean": [
        "Antigua and Barbuda", "Bahamas", "Barbados", "British Virgin Islands", "Cuba",
        "Dominica", "Dominican Republic", "Grenada", "Haiti", "Jamaica", "Puerto Rico",
        "St Kitts and Nevis", "St Lucia", "St Vincent", "Trinidad and Tobago",
    ],
    "Asia": [
        "Afghanistan", "Armenia", "Azerbaijan", "Bangladesh", "Bhutan", "Brunei", "Cambodia",
        "Central Asia", "China", "East Timor", "Georgia", "Hong Kong", "India", "Indonesia",
        "Japan", "Kashmir", "Kazakhstan", "Kurdistan", "Kyrgyzstan", "Laos", "Malaysia",
        "Maldives", "Mongolia", "Myanmar", "Nepal", "North Korea", "Pakistan", "Philippines",
        "Russia", "Singapore", "South Korea", "Sri Lanka", "Tajikistan", "Taiwan", "Thailand",
        "Tibet", "Turkmenistan", "Uzbekistan", "Vietnam",
    ],
    "Africa": [
        "Algeria", "Angola", "Benin", "Botswana", "Burkina Faso", "Burundi", "Cameroon",
        "Central African Republic", "Chad", "Djibouti", "DR Congo", "Republic of the Congo", "Egypt", "Eritrea",
        "Equatorial Guinea", "Eswatini", "Ethiopia", "Gabon", "Gambia", "Ghana", "Guinea",
        "Guinea-Bissau", "Ivory Coast", "Kenya", "Lesotho", "Liberia", "Libya", "Madagascar",
        "Malawi", "Mali", "Mauritania", "Mauritius", "Morocco", "Mozambique", "Namibia",
        "Niger", "Nigeria", "Rwanda", "Senegal", "Seychelles", "Sierra Leone", "Somalia",
        "South Africa", "South Sudan", "Sudan", "Tanzania", "Togo", "Tunisia", "Uganda",
        "Western Sahara", "Zambia", "Zimbabwe",
    ],
    "Middle East": [
        "Bahrain", "Iran", "Iraq", "Israel", "Jordan", "Kuwait", "Lebanon", "Oman",
        "Palestine", "Persian Gulf", "Qatar", "Saudi Arabia", "Syria", "Turkey",
        "United Arab Emirates", "Yemen",
    ],
    "South Pacific": [
        "Australia", "Fiji", "Kiribati", "Marshall Islands", "Micronesia", "Nauru",
        "New Caledonia", "New Zealand", "Palau", "Papua New Guinea", "Samoa",
        "Solomon Islands", "Tonga", "Tuvalu", "Vanuatu",
    ],
    "Polar": [
        "Antarctica", "Arctic", "Greenland",
    ],
}

BASE_URL = "https://www.newsnow.co.uk"

# ── TradingEconomics commodities (server-rendered, scrapes like NewsNow) ─────────
COMMODITIES_URL = "https://tradingeconomics.com/commodities"
CURRENCIES_URL  = "https://tradingeconomics.com/currencies?base=usd"
BONDS_URL       = "https://tradingeconomics.com/bonds"
WGB_CDS_URL     = "https://www.worldgovernmentbonds.com/sovereign-cds/"
CALENDAR_URL    = "https://tradingeconomics.com/calendar"


def _com_clean(s):
    if not s:
        return ""
    return s.replace("\xa0", " ").replace("\u200b", "").strip()


class NewsNowCrawler:
    """Async crawler for NewsNow headlines, inspired by crawl4ai patterns."""

    def __init__(self, headless: bool = True):
        self.headless = headless
        self._playwright = None
        self._browser = None

    async def start(self):
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=self.headless)

    async def close(self):
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, *args):
        await self.close()

    async def crawl_country(self, country: str, max_headlines: int = 25) -> dict:
        """Crawl a single country's headlines from NewsNow."""
        path = COUNTRIES.get(country)
        if not path:
            return {"country": country, "error": f"Unknown country: {country}", "headlines": []}

        url = BASE_URL + path + "?type=ln"
        try:
            page = await self._browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_selector("a[href*='newsnow.co.uk/A/']", timeout=8000)

            html = await page.content()
            await page.close()

            headlines = self._parse_headlines(html, max_headlines)
            return {
                "country": country,
                "url": url,
                "headlines": headlines,
                "crawled_at": datetime.utcnow().isoformat() + "Z",
                "count": len(headlines),
            }
        except Exception as e:
            return {"country": country, "url": url, "error": str(e), "headlines": []}

    # ── TradingEconomics commodities ────────────────────────────────────────────
    async def crawl_commodities(self) -> dict:
        """
        Scrape the TradingEconomics commodities board. Same simple pattern as
        crawl_country (the page is server-rendered, so no JS/stealth needed):
        load, wait for the table, read the DOM, parse.
        """
        url = COMMODITIES_URL
        try:
            page = await self._browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_selector("a[href*='/commodity/']", timeout=10000)

            html = await page.content()
            await page.close()

            parsed = self._parse_te_market(html)
            return {
                "url": url,
                "groups": parsed["groups"],
                "updated": parsed["updated"],
                "crawled_at": datetime.utcnow().isoformat() + "Z",
                "count": sum(len(g["items"]) for g in parsed["groups"]),
            }
        except Exception as e:
            return {"url": url, "error": str(e), "groups": [], "updated": ""}

    async def crawl_currencies(self) -> dict:
        """Scrape the TradingEconomics USD currency board (base=usd). Same simple
        pattern as crawl_commodities — identical table structure, reused parser."""
        url = CURRENCIES_URL
        try:
            page = await self._browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_selector("table td a[href*='/currency']", timeout=10000)

            html = await page.content()
            await page.close()

            parsed = self._parse_te_market(html)
            return {
                "url": url,
                "groups": parsed["groups"],
                "updated": parsed["updated"],
                "crawled_at": datetime.utcnow().isoformat() + "Z",
                "count": sum(len(g["items"]) for g in parsed["groups"]),
            }
        except Exception as e:
            return {"url": url, "error": str(e), "groups": [], "updated": ""}

    async def crawl_cds(self) -> dict:
        """Scrape World Government Bonds' sovereign CDS board. This page renders its
        table via JS (static HTML is just 'Loading data…'), so we wait for the rows
        to populate, then parse. Dumps the rendered HTML if the parse looks short."""
        url = WGB_CDS_URL
        page = None
        try:
            page = await self._browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            try:
                await page.wait_for_function(
                    "() => { for (const t of document.querySelectorAll('table')) {"
                    " if (t.querySelectorAll('tbody tr, tr').length > 12) return true; } return false; }",
                    timeout=25000,
                )
            except Exception:
                pass
            # Rows stream in after the first paint — wait until the count stabilizes.
            prev = -1
            for _ in range(12):  # up to ~9.6s
                cnt = await page.evaluate(
                    "() => { let m = 0; for (const t of document.querySelectorAll('table')) {"
                    " const n = t.querySelectorAll('tbody tr, tr').length; if (n > m) m = n; } return m; }"
                )
                if cnt == prev:
                    break
                prev = cnt
                await page.wait_for_timeout(800)

            html = await page.content()
            await page.close(); page = None

            parsed = self._parse_wgb_cds(html)
            # Always save the rendered DOM so the exact structure can be verified.
            try:
                dbg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cds_debug.html")
                with open(dbg, "w", encoding="utf-8") as fh:
                    fh.write(html)
            except Exception:
                pass

            return {
                "url": url,
                "items": parsed["items"],
                "updated": parsed["updated"],
                "crawled_at": datetime.utcnow().isoformat() + "Z",
                "count": len(parsed["items"]),
            }
        except Exception as e:
            if page:
                try: await page.close()
                except Exception: pass
            return {"url": url, "error": str(e), "items": [], "updated": ""}

    def _parse_wgb_cds(self, html: str) -> dict:
        """Parse WGB's sovereign CDS table. The table is JS-built with no readable
        headers, so this is CONTENT-based and order-independent: country comes from
        the row's link/flag, and each remaining cell is classified by what it holds
        (date / percentage = variation / plain number = CDS spread). Implied default
        probability is derived from the spread the way WGB does (40% recovery)."""
        soup = BeautifulSoup(html, "lxml")

        best, best_rows = None, 0
        for t in soup.find_all("table"):
            n = len(t.find_all("tr"))
            if n > best_rows:
                best, best_rows = t, n
        if best is None or best_rows < 5:
            log.warning("CDS: no data table found (%d tables)", len(soup.find_all("table")))
            return {"items": [], "updated": ""}

        body = best.find("tbody") or best
        rows = body.find_all("tr")

        # Diagnostic: show the real shape of the first data row.
        for r in rows:
            cs = r.find_all(["td", "th"])
            if len(cs) >= 2:
                log.info("CDS first-row cells: %s",
                         [_com_clean(c.get_text(" ", strip=True)) for c in cs][:12])
                break

        DATE_RE = re.compile(
            r"(\d{1,2}\s*[/\-]\s*\d{1,2})|"
            r"(\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))|"
            r"((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\.?\s*\d{1,2})", re.I)
        NUM_RE  = re.compile(r"^[+\-]?[\d,]+(\.\d+)?$")

        def slug_title(s):
            s = re.sub(r"[\-_]+", " ", s.strip().strip("/")).strip()
            return " ".join(w.capitalize() for w in s.split())

        def country_of(tr, cells):
            a = tr.find("a", href=True)
            if a:
                href = a["href"]
                m = (re.search(r"/cds-historical-data/([^/]+)/", href) or
                     re.search(r"/([a-z][a-z\-]{2,})/(?:5-years|cds|bond)", href, re.I))
                if m and "year" not in m.group(1).lower():
                    return slug_title(m.group(1))
                t = _com_clean(a.get_text(" ", strip=True))
                if re.search(r"[A-Za-z]{3,}", t):
                    return t
            img = tr.find("img")
            if img:
                for attr in ("alt", "title"):
                    v = (img.get(attr) or "").strip()
                    if re.search(r"[A-Za-z]{3,}", v) and "flag" not in v.lower():
                        return v
            for c in cells:
                t = _com_clean(c.get_text(" ", strip=True))
                if re.search(r"[A-Za-z]{3,}", t) and not DATE_RE.search(t):
                    return re.sub(r"^\s*\d+\s*", "", t).strip()
            return ""

        items = []
        for tr in rows:
            cells = tr.find_all(["td", "th"])
            if len(cells) < 2:
                continue

            country = country_of(tr, cells)
            if not country or country.lower() in ("country", "name"):
                continue

            texts = [_com_clean(c.get_text(" ", strip=True)) for c in cells]
            pcts = []
            date = ""
            nums = []   # (value, original_text)
            for t in texts:
                if not t or t == "-":
                    continue
                if DATE_RE.search(t):
                    if not date:
                        date = t
                    continue
                if "%" in t:
                    pcts.append(t)
                    continue
                clean = t.replace(" ", "")
                if NUM_RE.match(clean):
                    try:
                        nums.append((float(clean.replace(",", "")), t))
                    except ValueError:
                        pass

            # CDS spread = the largest plain number (drops a small leading rank int)
            cds = ""
            if nums:
                cds = max(nums, key=lambda x: x[0])[1]

            cds_n = 0.0
            try:
                cds_n = float(re.sub(r"[^\d.]", "", cds)) if cds else 0.0
            except ValueError:
                cds_n = 0.0
            if cds_n <= 0:
                continue  # not a real data row

            # WGB lists variation over 1 month and 6 months (in document order).
            var1m = pcts[0] if len(pcts) >= 1 else ""
            var6m = pcts[1] if len(pcts) >= 2 else ""

            # Implied PD, 40% recovery (WGB method), capped — a linear approx blows
            # past 100% on distressed names.
            pd_v = cds_n / 60.0
            pd = "%.2f%%" % pd_v if pd_v < 99.0 else ">99%"

            items.append({
                "country": country,
                "cds":     cds,
                "pd":      pd,
                "var1m":   var1m,
                "var6m":   var6m,
                "date":    date,
            })

        log.info("CDS: parsed %d rows", len(items))
        return {"items": items, "updated": ""}

    async def crawl_calendar(self) -> dict:
        """Scrape the TradingEconomics economic calendar (server-rendered, like the
        other TE boards). Returns events grouped by day, each with time / country /
        importance / event / reference / actual / previous / consensus / forecast."""
        url = CALENDAR_URL
        page = None
        try:
            page = await self._browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            try:
                await page.wait_for_selector("#calendar tr, table tr a[href*='/']", timeout=12000)
            except Exception:
                pass
            html = await page.content()
            await page.close(); page = None

            parsed = self._parse_te_calendar(html)
            n = sum(len(d["events"]) for d in parsed["days"])
            if n < 5:
                try:
                    dbg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "calendar_debug.html")
                    with open(dbg, "w", encoding="utf-8") as fh:
                        fh.write(html)
                    log.warning("Calendar parse thin (%d events) — wrote %s", n, dbg)
                except Exception:
                    pass

            return {
                "url": url,
                "days": parsed["days"],
                "crawled_at": datetime.utcnow().isoformat() + "Z",
                "count": n,
            }
        except Exception as e:
            if page:
                try: await page.close()
                except Exception: pass
            return {"url": url, "error": str(e), "days": []}

    @staticmethod
    def _cal_importance(tr) -> int:
        """Best-effort importance (1-3) from the row markup; 0 if unknown."""
        h = str(tr).lower()
        for pat in (r'data-importance=["\']?([1-3])',
                    r'importance["\':\s_-]*([1-3])',
                    r'calendar-date-([1-3])'):
            m = re.search(pat, h)
            if m:
                return int(m.group(1))
        for marker in ("calendar-bull", "ico-star-on", "importance-high"):
            c = h.count(marker)
            if c:
                return max(1, min(3, c))
        if "importance-high" in h:
            return 3
        if "importance-med" in h or "importance-medium" in h:
            return 2
        if "importance-low" in h:
            return 1
        return 0

    def _parse_te_calendar(self, html: str, max_events: int = 400) -> dict:
        """Parse the TE calendar table into day-grouped events. Tracks the current
        day from day-header rows; for each event row anchors on the event cell
        (its /country/indicator link, or the longest text cell for link-less items
        like auctions/summits) and reads the 4 value cells after it in column order
        Actual / Previous / Consensus / Forecast."""
        soup = BeautifulSoup(html, "lxml")
        table = soup.find("table", id="calendar")
        if table is None:
            tables = soup.find_all("table")
            table = max(tables, key=lambda t: len(t.find_all("tr")), default=None)
        if table is None:
            return {"days": [], "updated": ""}

        TIME_RE = re.compile(r"^\d{1,2}:\d{2}\s*(AM|PM)?$", re.I)
        DAY_RE  = re.compile(r"^(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+"
                             r"[A-Z][a-z]+\s+\d{1,2}\s+\d{4}")
        EVENT_HREF = re.compile(r"^/[a-z][a-z\-]+/[a-z0-9]")
        ISO_RE  = re.compile(r"^[A-Z][A-Z0-9]{1,4}$")
        MONTHS  = {"JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"}

        def clean(s):
            return _com_clean(s)

        days = []
        cur = None
        total = 0
        logged_sample = False
        for tr in table.find_all("tr"):
            if total >= max_events:
                break
            cells = tr.find_all(["td", "th"])
            if not cells:
                continue
            rowtext = clean(tr.get_text(" ", strip=True))
            dm = DAY_RE.match(rowtext)
            has_event_link = bool(tr.find("a", href=EVENT_HREF))
            if dm and not has_event_link:
                date = dm.group(0)
                if cur is None or cur["date"] != date:
                    cur = {"date": date, "events": []}
                    days.append(cur)
                continue
            if cur is None:
                cur = {"date": "", "events": []}
                days.append(cur)

            # locate the event cell
            ev_idx, event, ref = -1, "", ""
            for i, c in enumerate(cells):
                a = c.find("a", href=EVENT_HREF)
                if a and a.get_text(strip=True):
                    ev_idx = i
                    event = clean(a.get_text(" ", strip=True))
                    cell_txt = clean(c.get_text(" ", strip=True))
                    ref = clean(cell_txt[len(event):]) if cell_txt.startswith(event) else \
                          clean(cell_txt.replace(event, "", 1))
                    break
            if ev_idx < 0:
                best, bi, blen = "", -1, 0
                for i, c in enumerate(cells):
                    t = clean(c.get_text(" ", strip=True))
                    letters = len(re.sub(r"[^A-Za-z]", "", t))
                    if letters > blen and not TIME_RE.match(t) and not ISO_RE.match(t):
                        best, bi, blen = t, i, letters
                if blen >= 3:
                    event, ev_idx = best, bi
            if not event or ev_idx < 0:
                continue

            if not logged_sample:
                log.info("Calendar first event row cells: %s",
                         [clean(c.get_text(' ', strip=True)) for c in cells][:14])
                logged_sample = True

            # time + country from cells before the event
            time_txt, iso = "", ""
            for c in cells[:ev_idx]:
                t = clean(c.get_text(" ", strip=True))
                if not time_txt and TIME_RE.match(t) and ":" in t:
                    time_txt = t
                if ISO_RE.match(t) and t not in MONTHS and not re.match(r"^Q[1-4]$", t):
                    iso = t

            def cell_at(i):
                return clean(cells[i].get_text(" ", strip=True)) if 0 <= i < len(cells) else ""

            actual    = cell_at(ev_idx + 1)
            previous  = cell_at(ev_idx + 2)
            consensus = cell_at(ev_idx + 3)
            forecast  = cell_at(ev_idx + 4)

            revised = "®" in previous
            previous = previous.replace("®", "").strip()

            cur["events"].append({
                "time": time_txt, "country": iso, "event": event, "ref": ref,
                "actual": actual, "previous": previous,
                "consensus": consensus, "forecast": forecast,
                "revised": revised, "importance": self._cal_importance(tr),
            })
            total += 1

        days = [d for d in days if d["events"]]
        log.info("Calendar: parsed %d events across %d days", total, len(days))
        return {"days": days, "updated": ""}

    async def crawl_bonds(self) -> dict:
        """Scrape the TradingEconomics government bond yields board (10Y by region).
        Same simple crawl as the others; bonds have their own table layout so they
        use _parse_te_bonds."""
        url = BONDS_URL
        try:
            page = await self._browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_selector("table td a[href*='government-bond-yield']", timeout=10000)

            html = await page.content()
            await page.close()

            parsed = self._parse_te_bonds(html)
            return {
                "url": url,
                "groups": parsed["groups"],
                "updated": parsed["updated"],
                "crawled_at": datetime.utcnow().isoformat() + "Z",
                "count": sum(len(g["items"]) for g in parsed["groups"]),
            }
        except Exception as e:
            return {"url": url, "error": str(e), "groups": [], "updated": ""}

    def _parse_te_bonds(self, html: str) -> dict:
        """Parse the government-bond-yield tables. Layout differs from the price
        boards: value column is 'Yield', there's a leading flag cell, no daily-%
        column, and rows group by region (Major10Y, Europe, America, …)."""
        soup = BeautifulSoup(html, "lxml")
        STD = {"", "yield", "day", "weekly", "monthly", "ytd", "yoy", "date", "price", "%"}

        groups = []
        seen_categories = set()
        for table in soup.find_all("table"):
            ths = [_com_clean(th.get_text(" ", strip=True)) for th in table.find_all("th")]
            low = [t.lower() for t in ths]
            if "yield" not in low:
                continue
            # category = the one header that isn't a standard column label
            category = next((t for t in ths if t.lower() not in STD), "Bonds")
            if category in seen_categories:
                category = category + " "  # keep duplicates distinct, just in case
            seen_categories.add(category)

            body = table.find("tbody") or table
            items = []
            for tr in body.find_all("tr"):
                tds = tr.find_all("td")
                if not tds:
                    continue
                # locate the country cell by its bond link
                li = None
                link_a = None
                for j, td in enumerate(tds):
                    a = td.find("a", href=re.compile(r"government-bond-yield"))
                    if a:
                        li, link_a = j, a
                        break
                if li is None or li + 7 >= len(tds):
                    continue

                name = _com_clean(link_a.get_text(" ", strip=True))
                if not name:
                    continue
                url = link_a["href"] if link_a.has_attr("href") else ""
                if url.startswith("/"):
                    url = "https://tradingeconomics.com" + url

                day_td = tds[li + 2]
                day_txt = _com_clean(day_td.get_text(" ", strip=True))
                # direction: sign in text, else a red/green/up/down hint on the cell
                blob = (" ".join(day_td.get("class") or []) + " " +
                        (day_td.get("style") or "") + " " +
                        " ".join(" ".join(c.get("class") or []) for c in day_td.find_all(True))).lower()
                if day_txt.startswith("-") or "red" in blob or "down" in blob or "neg" in blob:
                    day_dir = "down"
                elif day_txt.startswith("+") or "green" in blob or "up" in blob or "pos" in blob:
                    day_dir = "up"
                else:
                    day_dir = ""

                def g(off):
                    return _com_clean(tds[li + off].get_text(" ", strip=True))

                items.append({
                    "name":    name,
                    "url":     url,
                    "yld":     g(1),       # Yield
                    "day":     day_txt,    # absolute daily change in yield
                    "day_dir": day_dir,
                    "weekly":  g(3),
                    "monthly": g(4),
                    "ytd":     g(5),
                    "yoy":     g(6),
                    "date":    g(7),
                })
            if items:
                groups.append({"category": category.strip(), "items": items})

        return {"groups": groups, "updated": ""}

    def _parse_te_market(self, html: str) -> dict:
        """Parse a TradingEconomics market board (commodities, currencies, …).
        Order-based (robust to class changes): each board table has a header row
        whose 2nd column is 'Price' and whose 1st column is the category."""
        soup = BeautifulSoup(html, "lxml")

        updated = ""
        mu = re.search(r"last updated on ([A-Za-z]+,?\s+[A-Za-z]+\s+\d+,\s+\d{4})",
                       soup.get_text(" ", strip=True))
        if mu:
            updated = mu.group(1)

        groups = []
        for table in soup.find_all("table"):
            ths = [_com_clean(th.get_text(" ", strip=True)) for th in table.find_all("th")]
            if len(ths) < 2 or ths[1].lower() != "price":
                continue
            category = ths[0] or "Commodities"

            body = table.find("tbody") or table
            items = []
            for tr in body.find_all("tr"):
                tds = tr.find_all("td")
                if len(tds) < 9:
                    continue
                a = tds[0].find("a")
                name = _com_clean(a.get_text(" ", strip=True)) if a else _com_clean(tds[0].get_text(" ", strip=True))
                if not name:
                    continue
                cell0 = _com_clean(tds[0].get_text(" ", strip=True))
                unit = cell0[len(name):].strip() if cell0.startswith(name) else cell0
                link = a["href"] if (a and a.has_attr("href")) else ""
                if link and link.startswith("/"):
                    link = "https://tradingeconomics.com" + link

                def g(i):
                    return _com_clean(tds[i].get_text(" ", strip=True))

                items.append({
                    "name":    name,
                    "unit":    unit,
                    "url":     link,
                    "sovereign": "/currency" in link,   # country FX pair vs crypto (…:cur)
                    "price":   g(1),
                    "day":     g(2),
                    "pct":     g(3),
                    "weekly":  g(4),
                    "monthly": g(5),
                    "ytd":     g(6),
                    "yoy":     g(7),
                    "date":    g(8),
                })
            if items:
                groups.append({"category": category, "items": items})

        return {"groups": groups, "updated": updated}

    def _parse_headlines(self, html: str, max_headlines: int) -> list:
        """Parse headlines from NewsNow HTML."""
        soup = BeautifulSoup(html, "lxml")
        headlines = []
        seen = set()

        for a_tag in soup.find_all("a", href=re.compile(r"newsnow\.co\.uk/A/")):
            text = a_tag.get_text(strip=True)
            if not text or len(text) < 10 or text in seen:
                continue
            seen.add(text)

            source = ""
            time_str = ""

            parent = a_tag.parent
            if parent:
                for sibling in parent.find_all(["span", "a"]):
                    sib_text = sibling.get_text(strip=True)
                    if sib_text and sib_text != text and len(sib_text) < 60:
                        if not source and not re.match(r"^\d", sib_text):
                            source = sib_text
                        if re.match(r"^\d{1,2}[h:]", sib_text) or "ago" in sib_text:
                            time_str = sib_text

                full_text = parent.get_text(" ", strip=True)
                after_headline = full_text.replace(text, "", 1).strip()
                parts = after_headline.split()
                if parts and not source:
                    for p in parts:
                        if not re.match(r"^\d{1,2}[h:]", p) and p not in ("Article", "paywall", "·"):
                            source = p
                            break

            topics = []
            parent_div = a_tag.find_parent("div")
            if parent_div:
                for topic_link in parent_div.find_all("a", href=re.compile(r"/h/")):
                    topic_text = topic_link.get_text(strip=True)
                    if topic_text and topic_text != text and len(topic_text) < 40:
                        topics.append(topic_text)

            headlines.append({
                "title": text,
                "source": source,
                "time": time_str,
                "topics": topics[:3],
                "link": a_tag.get("href", ""),
            })

            if len(headlines) >= max_headlines:
                break

        return headlines

    async def crawl_multiple(self, countries: list, max_headlines: int = 15) -> list:
        """Crawl multiple countries concurrently (batched)."""
        results = []
        for i in range(0, len(countries), 3):
            batch = countries[i:i+3]
            tasks = [self.crawl_country(c, max_headlines) for c in batch]
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)
            for r in batch_results:
                if isinstance(r, Exception):
                    results.append({"country": "unknown", "error": str(r), "headlines": []})
                else:
                    results.append(r)
        return results


def get_all_countries():
    return sorted(COUNTRIES.keys())

def get_regions():
    return REGIONS

def get_country_url(country: str) -> Optional[str]:
    path = COUNTRIES.get(country)
    return (BASE_URL + path) if path else None
