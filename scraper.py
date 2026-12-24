import json
import os
import re
from datetime import datetime, date
from urllib.parse import urljoin, quote
import requests
from bs4 import BeautifulSoup

SITES = [
    {"city": "İstanbul", "url": "http://istanbul.tsf.org.tr/"},
    {"city": "Tekirdağ", "url": "http://tekirdag.tsf.org.tr/"},
    {"city": "Edirne", "url": "http://edirne.tsf.org.tr/"},
    {"city": "Kırklareli", "url": "http://kirklareli.tsf.org.tr/"},
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

MONTHS_TR = {
    "ocak": 1, "şubat": 2, "subat": 2, "mart": 3, "nisan": 4,
    "mayıs": 5, "mayis": 5, "haziran": 6, "temmuz": 7,
    "ağustos": 8, "agustos": 8, "eylül": 9, "eylul": 9,
    "ekim": 10, "kasım": 11, "kasim": 11, "aralık": 12, "aralik": 12
}

INCLUDE_KEYWORDS = [
    "turnuva", "şampiyona", "sampiyona", "kupası", "kupasi",
    "ukd", "elo", "lig", "açık", "acik", "etap",
    "birinciliği", "birinciligi", "seçme", "secme"
]

EXCLUDE_KEYWORDS = [
    "sorgulama", "itiraz", "bildirimi", "bildirim", "yönerge", "yonerge",
    "talimat", "iletişim", "iletisim", "hakkımızda", "hakkimizda",
    "arşiv", "arsiv", "hakem", "antrenör", "antrenor", "kurul",
    "temsilci", "lisans", "vize", "form", "takvim", "mevzuat", "linkler",
    "kurs", "seminer", "toplantı", "toplanti", "vefat", "başsağlığı",
    "tebrik", "kutlama", "eğitim", "egitim", "sınav", "sinav", "terfi",
    "atama", "kulüp", "kulup", "tescil", "galeri", "fotoğraf", "video",
    "başvuru formu", "belge", "ücret", "ucret", "hesap no", "iban"
]


def send_whatsapp(message):
    phone = os.environ.get("WHATSAPP_PHONE", "").strip()
    apikey = os.environ.get("WHATSAPP_APIKEY", "").strip()
    if not phone or not apikey:
        print("WhatsApp Secrets tanımlı değil, mesaj gönderilmedi.")
        return

    url = f"https://api.callmebot.com/whatsapp.php?phone={quote(phone)}&text={quote(message)}&apikey={quote(apikey)}"
    try:
        r = requests.get(url, timeout=20)
        print(f"WhatsApp bildirim durumu: {r.status_code}")
    except Exception as e:
        print(f"WhatsApp gönderim hatası: {e}")


def load_existing_urls():
    if not os.path.exists("turnuvalar.json"):
        return set()
    try:
        with open("turnuvalar.json", "r", encoding="utf-8") as f:
            data = json.load(f)
            return {t.get("url") for t in data.get("tournaments", []) if t.get("url")}
    except Exception:
        return set()


def parse_date_from_text(text):
    clean = " ".join(text.split())
    lower = clean.lower()

    m = re.search(
        r"(\d{1,2})\s*(?:[-–/]\s*(\d{1,2}))?\s+"
        r"(ocak|şubat|subat|mart|nisan|mayıs|mayis|haziran|temmuz|ağustos|agustos|eylül|eylul|ekim|kasım|kasim|aralık|aralik)"
        r"\s+(202[4-9])",
        lower
    )
    if m:
        d1 = int(m.group(1))
        d2 = int(m.group(2)) if m.group(2) else None
        month_name = m.group(3)
        month = MONTHS_TR[month_name]
        year = int(m.group(4))
        try:
            iso = date(year, month, d1).isoformat()
            display = f"{d1}-{d2} {month_name.capitalize()} {year}" if d2 else f"{d1} {month_name.capitalize()} {year}"
            return iso, display
        except ValueError:
            pass

    m2 = re.search(r"(\d{1,2})[./](\d{1,2})[./](202[4-9])", clean)
    if m2:
        d1, month, year = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
        try:
            iso = date(year, month, d1).isoformat()
            return iso, f"{d1:02d}.{month:02d}.{year}"
        except ValueError:
            pass

    return None, None


def detect_type(text):
    t = text.lower()
    if "elo" in t and "ukd" in t:
        return "ELO / UKD"
    if "elo" in t:
        return "ELO"
    if "ukd" in t:
        return "UKD"
    if "okul" in t or "küçükler" in t or "yıldızlar" in t or "yaş" in t:
        return "Yaş Grupları"
    return "İl Turnuvası"


def scrape_site(site):
    city = site["city"]
    base_url = site["url"]
    domain = base_url.split("//")[1].split("/")[0]
    results = []
    seen_urls = set()

    try:
        resp = requests.get(base_url, headers=HEADERS, timeout=20)
        resp.encoding = resp.apparent_encoding or "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")
    except Exception as e:
        print(f"[{city}] Ana sayfa hatası: {e}")
        return results

    for tag in soup.select("nav, header, footer, aside, .navbar, .menu, .nav, #menu, #nav, .breadcrumb, .sidebar"):
        tag.decompose()

    candidate_links = []
    for a in soup.find_all("a", href=True):
        title = " ".join(a.get_text().split())
        href = a["href"].strip()
        lower_title = title.lower()

        if len(title) < 18 or href.startswith("#") or href.startswith("javascript"):
            continue
        if any(bad in lower_title for bad in EXCLUDE_KEYWORDS):
            continue
        if not any(good in lower_title for good in INCLUDE_KEYWORDS):
            continue

        full_url = urljoin(base_url, href)
        if domain in full_url and full_url != base_url and full_url not in seen_urls:
            if re.search(r"/\d+[-/]", full_url) or "id=" in full_url or "turnuva" in full_url.lower():
                seen_urls.add(full_url)
                candidate_links.append((title, full_url))

    today_iso = date.today().isoformat()

    for title, url in candidate_links[:25]:
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            r.encoding = r.apparent_encoding or "utf-8"
            detail_soup = BeautifulSoup(r.text, "html.parser")

            for tag in detail_soup.select("nav, header, footer, aside, .navbar, .menu, .nav"):
                tag.decompose()

            content = detail_soup.get_text(" ", strip=True)
            start_iso, date_display = parse_date_from_text(content)
            if not start_iso:
                start_iso, date_display = parse_date_from_text(title)

            if not start_iso:
                continue

            status = "yaklasan" if start_iso >= today_iso else "tamamlanan"

            results.append({
                "id": f"{city.lower()}-{abs(hash(url)) % 100000}",
                "city": city,
                "title": title,
                "dateDisplay": date_display,
                "startISO": start_iso,
                "venue": f"{city} TSF Duyurusu",
                "type": detect_type(title + " " + content[:1000]),
                "status": status,
                "url": url,
                "summary": f"{city} TSF İl Temsilciliği resmi turnuva duyurusu."
            })
        except Exception as e:
            print(f"[{city}] Detay hatası ({url}): {e}")

    return results


def main():
    old_urls = load_existing_urls()
    all_tournaments = []

    for site in SITES:
        print(f"Taranıyor: {site['city']}...")
        all_tournaments.extend(scrape_site(site))

    all_tournaments.sort(key=lambda x: x["startISO"], reverse=True)

    # Yeni eklenen yaklaşan turnuvaları bul
    new_tournaments = [
        t for t in all_tournaments
        if t["url"] not in old_urls and t["status"] == "yaklasan"
    ]

    output = {
        "lastUpdated": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "count": len(all_tournaments),
        "tournaments": all_tournaments
    }

    with open("turnuvalar.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Toplam {len(all_tournaments)} turnuva kaydedildi. Yeni eklenen: {len(new_tournaments)}")

    if new_tournaments:
        lines = ["♟️ Yeni TSF Turnuvası Eklendi!\n"]
        for t in new_tournaments[:5]:
            lines.append(f"• {t['city']} | {t['title']}\n  📅 {t['dateDisplay']}\n  🔗 {t['url']}")
        if len(new_tournaments) > 5:
            lines.append(f"\n(+{len(new_tournaments) - 5} turnuva daha portalda)")
        send_whatsapp("\n".join(lines))


if __name__ == "__main__":
    main()
