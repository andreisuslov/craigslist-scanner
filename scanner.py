#!/usr/bin/env python3
"""Craigslist scanner for rooms and apartments in greater Boston.

Scrapes rooms/shared and 2BR apartment listings, checks for utilities info,
and appends new finds to a CSV file. Designed to run every 15 minutes via launchd.
"""

import csv
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# --- Configuration ---
PROJECT_DIR = Path(__file__).parent
CSV_FILE = PROJECT_DIR / "listings.csv"
SEEN_FILE = PROJECT_DIR / ".seen_ids"

SEARCHES = [
    {
        "label": "Rooms $1300-$1900",
        "url": "https://boston.craigslist.org/search/roo",
        "params": {"min_price": 1300, "max_price": 1900, "availabilityMode": 0},
    },
    {
        "label": "2BR Apartments $1800-$3500",
        "url": "https://boston.craigslist.org/search/apa",
        "params": {"min_price": 1800, "max_price": 3500, "min_bedrooms": 2, "max_bedrooms": 2, "availabilityMode": 0},
    },
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}

# Only keep listings in these areas (case-insensitive match on location field)
TARGET_AREAS = {
    "boston", "cambridge", "somerville", "allston", "brighton",
    "brookline", "jamaica plain", "dorchester", "back bay",
    "beacon hill", "south end", "fenway", "mission hill",
    "roxbury", "charlestown", "east boston", "south boston",
    "medford", "davis square", "porter square", "harvard square",
    "central square", "inman square", "union square", "kendall",
    "lower allston", "north cambridge", "east cambridge",
    "west somerville", "spring hill", "teele square", "ball square",
    "magoun square", "winter hill", "east somerville",
    "mid cambridge", "cambridgeport", "riverside",
    "new town", "newton",  # CL sometimes says "New Town" for Newtonville area
    "lexington", "lincoln", "wellington", "arlington", "bedford",
    "belmont", "watertown",
}

UTILITIES_PATTERNS = re.compile(
    r"utilit(?:y|ies)\s+included"
    r"|utils?\s+included"
    r"|all\s+utilit(?:y|ies)"
    r"|includes?\s+utilit(?:y|ies)"
    r"|includes?\s+(?:heat|electric|water|gas|internet|wifi|wi-fi)"
    r"|heat\s+(?:and|&)\s+hot\s+water\s+included"
    r"|(?:heat|electric|water|gas|internet|wifi)\s+included"
    r"|no\s+(?:extra|additional)\s+(?:utility|utilities)"
    r"|everything\s+included"
    r"|all[\s-]+inclusive"
    r"|all\s+utils?\s+incl",
    re.IGNORECASE,
)

CSV_COLUMNS = [
    "id", "date_found", "title", "price", "location", "address",
    "utilities_included", "details_snippet", "images", "url",
]


def load_seen_ids() -> set:
    if not SEEN_FILE.exists():
        return set()
    return set(SEEN_FILE.read_text().strip().splitlines())


def save_seen_id(post_id: str):
    with open(SEEN_FILE, "a") as f:
        f.write(post_id + "\n")


def init_csv():
    if not CSV_FILE.exists():
        with open(CSV_FILE, "w", newline="") as f:
            csv.writer(f).writerow(CSV_COLUMNS)


def append_to_csv(row: dict):
    with open(CSV_FILE, "a", newline="") as f:
        csv.writer(f).writerow([row.get(c, "") for c in CSV_COLUMNS])


def extract_post_id(url: str) -> str:
    match = re.search(r"/(\d{8,})\.html", url)
    return match.group(1) if match else url


def parse_price(text: str) -> int | None:
    match = re.search(r"\$\s*([\d,]+)", text)
    return int(match.group(1).replace(",", "")) if match else None


def is_target_area(location: str) -> bool:
    loc_lower = location.lower().strip()
    return any(area in loc_lower for area in TARGET_AREAS)


def fetch_search_results(search_url: str, search_params: dict) -> list[dict]:
    """Fetch the search results page and parse all listings."""
    resp = requests.get(search_url, params=search_params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    listings = []
    for li in soup.select("li.cl-static-search-result"):
        a = li.select_one("a")
        if not a or not a.get("href"):
            continue

        url = a["href"]
        title = li.get("title", "") or a.select_one(".title").get_text(strip=True)
        price_el = a.select_one(".price")
        location_el = a.select_one(".location")

        price = parse_price(price_el.get_text()) if price_el else None
        location = location_el.get_text(strip=True) if location_el else ""

        listings.append({
            "id": extract_post_id(url),
            "title": re.sub(r"\s+", " ", title).strip(),
            "url": url,
            "price": price,
            "location": location,
        })

    return listings


def fetch_listing_page(url: str) -> dict:
    """Fetch individual listing for utilities, address, and extra detail."""
    try:
        time.sleep(1)  # rate limit
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        body_el = soup.select_one("#postingbody")
        body = ""
        if body_el:
            body = body_el.get_text(separator=" ", strip=True)
            body = re.sub(r"QR Code Link to This Post\s*", "", body).strip()

        utilities_match = UTILITIES_PATTERNS.search(body) or UTILITIES_PATTERNS.search(url)
        utilities = utilities_match.group(0).strip() if utilities_match else ""

        # Extract address from JSON-LD structured data
        address = ""
        for ld_tag in soup.select('script[type="application/ld+json"]'):
            try:
                ld_data = json.loads(ld_tag.string)
                addr = ld_data.get("address", {})
                if addr:
                    parts = [
                        addr.get("streetAddress", ""),
                        addr.get("addressLocality", ""),
                        addr.get("addressRegion", ""),
                        addr.get("postalCode", ""),
                    ]
                    address = ", ".join(p for p in parts if p)
                    break
            except (json.JSONDecodeError, AttributeError):
                pass

        # Fallback to .mapaddress element
        if not address:
            map_addr = soup.select_one(".mapaddress")
            if map_addr:
                address = map_addr.get_text(strip=True).replace("google map", "").strip()

        # Extract images from var imgList = [...] script
        images = []
        for script in soup.find_all("script"):
            if script.string and "imgList" in (script.string or ""):
                img_match = re.search(r"var\s+imgList\s*=\s*(\[.*?\]);", script.string, re.DOTALL)
                if img_match:
                    try:
                        img_data = json.loads(img_match.group(1))
                        images = [item["url"] for item in img_data if "url" in item]
                    except (json.JSONDecodeError, KeyError):
                        pass
                break

        # Grab housing attrs
        attrs = []
        for group in soup.select(".mapAndAttrs .attrgroup"):
            for span in group.select("span"):
                attrs.append(span.get_text(strip=True))

        snippet = body.replace("\n", " ").strip()

        return {
            "utilities": utilities,
            "address": address,
            "snippet": snippet,
            "images": images,
            "attrs": attrs,
        }
    except Exception as e:
        print(f"  Warning: could not fetch {url}: {e}", file=sys.stderr)
        return {"utilities": "", "address": "", "snippet": "", "images": [], "attrs": []}


def main():
    now = datetime.now()
    print(f"=== Craigslist Scanner — {now.strftime('%Y-%m-%d %H:%M:%S')} ===")
    print(f"Searches: {', '.join(s['label'] for s in SEARCHES)}")
    print(f"CSV: {CSV_FILE}\n")

    seen_ids = load_seen_ids()
    init_csv()

    total_new = 0
    for search in SEARCHES:
        print(f"--- {search['label']} ---")
        print("Fetching search results...")
        all_listings = fetch_search_results(search["url"], search["params"])
        print(f"  {len(all_listings)} total listings found")

        area_listings = [l for l in all_listings if is_target_area(l["location"])]
        print(f"  {len(area_listings)} in target areas")

        new_listings = [l for l in area_listings if l["id"] not in seen_ids]
        print(f"  {len(new_listings)} new listings to process\n")

        for listing in new_listings:
            print(f"  [{listing['price'] or '?'}] {listing['title'][:65]} ({listing['location']})")

            title_utils = UTILITIES_PATTERNS.search(listing["title"])
            details = fetch_listing_page(listing["url"])
            utilities = details["utilities"] or (title_utils.group(0) if title_utils else "")
            images_str = "|".join(details.get("images", []))

            append_to_csv({
                "id": listing["id"],
                "date_found": now.strftime("%Y-%m-%d %H:%M"),
                "title": listing["title"],
                "price": listing["price"] or "",
                "location": listing["location"],
                "address": details.get("address", ""),
                "utilities_included": utilities if utilities else "No",
                "details_snippet": details["snippet"],
                "images": images_str,
                "url": listing["url"],
            })
            save_seen_id(listing["id"])
            seen_ids.add(listing["id"])
            total_new += 1

        print()

    print(f"Done. {total_new} new listing(s) added to CSV.")
    print(f"Total unique listings seen: {len(seen_ids)}")


if __name__ == "__main__":
    main()
