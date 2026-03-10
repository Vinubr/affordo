import os
import re
from functools import lru_cache
from typing import Optional, Dict, Any, Tuple, List

from flask import Flask, render_template, request, redirect, url_for
from dotenv import load_dotenv
from serpapi import GoogleSearch

# ============================================================
# CONFIG
# ============================================================

load_dotenv()
SERP_KEY = os.getenv("SERPAPI_KEY")

app = Flask(__name__)

if not SERP_KEY:
    raise RuntimeError(
        "SERPAPI_KEY not found. Create a .env file with SERPAPI_KEY=your_key_here"
    )


# ============================================================
# UTILITIES
# ============================================================

def price_to_number(text: Optional[str]) -> Optional[int]:
    """Convert '₹21,999' -> 21999."""
    if not text:
        return None
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else None


def extract_name_from_url(url: str) -> str:
    """
    Extract a short product name from Amazon / Flipkart / Myntra / AJIO URLs.
    This helps get cleaner shopping results than using the raw URL.
    """
    url = url.lower().strip()

    # ---------------- Amazon ----------------
    if "amazon." in url:
        # typical: amazon.in/apple-iphone-15-black-128gb/dp/B0CHX7P2CK/...
        m = re.search(r"amazon\.[^/]+/([^/]+)/dp", url)
        if m:
            cleaned = m.group(1).replace("-", " ").replace("_", " ")
            return " ".join(cleaned.split()[:6])

    # ---------------- Flipkart ----------------
    if "flipkart.com" in url:
        # more robust: split path and take the FIRST meaningful segment
        # e.g. /milton-bold-1000-water-bottle/p/itm... -> "milton-bold-1000-water-bottle"
        try:
            # remove protocol & domain
            path = url.split("flipkart.com", 1)[1]
        except IndexError:
            path = ""
        segments = [seg for seg in path.split("/") if seg]  # non-empty segments

        # Find first segment that is not generic (p, view, buy, etc.)
        for seg in segments:
            if seg in {"p", "view", "buy", "search"}:
                continue
            cleaned = seg.replace("-", " ").replace("_", " ")
            words = cleaned.split()
            if words:
                return " ".join(words[:6])
        # fallback: just use entire URL text if nothing found
        cleaned = re.sub(r"[^a-z0-9 ]", " ", url)
        return " ".join(cleaned.split()[:6])

    # ---------------- Myntra ----------------
    if "myntra.com" in url:
        # typical: myntra.com/tshirts/roadster/solid-round-neck-t-shirt/12345/buy
        try:
            path = url.split("myntra.com", 1)[1]
        except IndexError:
            path = ""
        segments = [seg for seg in path.split("/") if seg]
        if segments:
            cleaned = segments[-2] if len(segments) >= 2 else segments[0]
            cleaned = cleaned.replace("-", " ").replace("_", " ")
            return " ".join(cleaned.split()[:6])

    # ---------------- AJIO ----------------
    if "ajio.com" in url:
        # typical: ajio.com/brand-product-name/p/12345
        try:
            path = url.split("ajio.com", 1)[1]
        except IndexError:
            path = ""
        segments = [seg for seg in path.split("/") if seg]
        for seg in segments:
            if seg in {"p", "buy"}:
                continue
            cleaned = seg.replace("-", " ").replace("_", " ")
            words = cleaned.split()
            if words:
                return " ".join(words[:6])

    # ---------------- Generic fallback ----------------
    cleaned = re.sub(r"[^a-z0-9 ]", " ", url)
    return " ".join(cleaned.split()[:6])



def tokenize(text: str) -> List[str]:
    """Tokenize a string into lowercase alphanumeric tokens."""
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def is_relevant_title(title: Optional[str], reference: str) -> bool:
    """
    Check if a candidate title is relevant to the reference product name.

    Rules:
      - If there are numeric tokens in the reference (e.g., '15', '128'),
        ALL of them must appear in the title.
      - Overall token overlap must be >= 0.4 (40% of reference tokens).
    """
    if not title:
        return False

    ref_tokens = set(tokenize(reference))
    title_tokens = set(tokenize(title))

    if not ref_tokens or not title_tokens:
        return False

    # Require numeric tokens from reference (like 15, 128) to be present in title
    ref_nums = {t for t in ref_tokens if t.isdigit()}
    if ref_nums and not ref_nums.issubset(title_tokens):
        return False

    overlap = len(ref_tokens & title_tokens) / len(ref_tokens)
    return overlap >= 0.4


def classify_platform(source: str) -> Optional[str]:
    """
    Map SerpAPI's merchant/source string to one of our platforms.
    """
    s = (source or "").lower()
    if "amazon" in s:
        return "Amazon"
    if "flipkart" in s:
        return "Flipkart"
    if "myntra" in s:
        return "Myntra"
    if "ajio" in s:
        return "AJIO"
    return None


def detect_category(product_name: str) -> str:
    """
    Very simple category detection so we don't try to match Myntra/AJIO
    for things like phones & laptops.

    Returns: "electronics", "fashion", or "generic".
    """
    tokens = set(tokenize(product_name))

    electronics_keywords = {
        "phone", "iphone", "smartphone", "mobile", "laptop", "tablet",
        "macbook", "ipad", "camera", "tv", "television", "headphone",
        "earbud", "earbuds", "airpods", "monitor", "watch"
    }

    fashion_keywords = {
        "tshirt", "t-shirt", "shirt", "jeans", "dress", "kurta", "saree",
        "lehenga", "hoodie", "sweatshirt", "jacket", "top", "skirt",
        "shoe", "shoes", "sneaker", "sneakers", "sandals", "heels"
    }

    if any(k in " ".join(tokens) for k in electronics_keywords):
        return "electronics"
    if any(k in " ".join(tokens) for k in fashion_keywords):
        return "fashion"
    return "generic"


# ============================================================
# SERPAPI HELPERS
# ============================================================

@lru_cache(maxsize=128)
def shopping_search(product_name: str) -> Dict[str, Any]:
    """
    ONE Google Shopping call per product name.
    """
    if not product_name:
        return {"error": "Empty product name"}

    params = {
        "engine": "google_shopping",
        "api_key": SERP_KEY,
        "q": product_name,
        "google_domain": "google.co.in",
        "gl": "in",
        "hl": "en",
        "num": 30,
    }

    try:
        search = GoogleSearch(params)
        data = search.get_dict()
        if isinstance(data, dict) and "error" in data:
            return {"error": f"SerpAPI error: {data['error']}"}
        return data
    except Exception as e:
        return {"error": f"SerpAPI exception: {e}"}


def make_candidate(item: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert a raw shopping_result item to our internal format:
    {title, price_raw, price_numeric, product_link, error}
    """
    # Prefer direct merchant link if present, else Google redirect
    product_link = item.get("product_link") or item.get("link") or None

    price_field = item.get("price") or item.get("extracted_price") or None
    if isinstance(price_field, (int, float)):
        price_numeric = int(price_field)
        price_raw = f"₹{price_numeric:,}"
    else:
        price_raw = str(price_field) if price_field else None
        price_numeric = price_to_number(price_raw)

    return {
        "title": item.get("title"),
        "price_raw": price_raw,
        "price_numeric": price_numeric,
        "product_link": product_link,
        "error": None if price_numeric and product_link else "Price or link not available",
    }


def google_site_fallback(product_name: str, site: str, platform_name: str) -> Dict[str, Any]:
    """
    Fallback using normal Google search with site:domain
    if Shopping didn't give us anything usable.
    """
    params = {
        "engine": "google",
        "api_key": SERP_KEY,
        "q": f"{product_name} site:{site}",
        "google_domain": "google.co.in",
        "gl": "in",
        "hl": "en",
        "num": 5,
    }

    try:
        search = GoogleSearch(params)
        data = search.get_dict()
    except Exception as e:
        return {"error": f"{platform_name} fallback error: {e}"}

    # Try any shopping_results inside this response first
    if data.get("shopping_results"):
        best_candidate = None
        for item in data["shopping_results"]:
            if not is_relevant_title(item.get("title"), product_name):
                continue
            cand = make_candidate(item)
            if best_candidate is None or (
                cand["price_numeric"]
                and cand["price_numeric"] < (best_candidate["price_numeric"] or 10**12)
            ):
                best_candidate = cand
        if best_candidate:
            best_candidate["error"] = None
            return best_candidate

    # Fallback to organic_results
    organic = data.get("organic_results", [])
    best_candidate = None

    for item in organic:
        title = item.get("title")
        if not is_relevant_title(title, product_name):
            continue

        link = item.get("link")
        snippet = item.get("snippet") or ""
        m = re.search(r"₹[\d,]+", snippet)
        price_raw = m.group(0) if m else None
        price_numeric = price_to_number(price_raw)

        cand = {
            "title": title,
            "price_raw": price_raw,
            "price_numeric": price_numeric,
            "product_link": link,
            "error": None if link else f"No {platform_name} link found",
        }

        if best_candidate is None or (
            cand["price_numeric"]
            and cand["price_numeric"] < (best_candidate["price_numeric"] or 10**12)
        ):
            best_candidate = cand

    if best_candidate:
        return best_candidate

    return {"error": f"No {platform_name} results found (fallback)"}


# ============================================================
# PLATFORM FETCHERS USING ONE SHOPPING RESPONSE + FALLBACKS
# ============================================================

def fetch_all_platforms(product_name: str) -> Dict[str, Dict[str, Any]]:
    data = shopping_search(product_name)

    # If SerpAPI reported an error, show it for all platforms
    if data.get("error"):
        msg = data["error"]
        return {
            "Amazon": {"error": msg},
            "Flipkart": {"error": msg},
            "Myntra": {"error": msg},
            "AJIO": {"error": msg},
        }

    shopping_results: List[Dict[str, Any]] = data.get("shopping_results", []) or []

    category = detect_category(product_name)
    print(f"Detected category for '{product_name}': {category}")

    # Start all platforms with a default error
    platforms: Dict[str, Dict[str, Any]] = {
        "Amazon": {"error": "No Amazon results found"},
        "Flipkart": {"error": "No Flipkart results found"},
        "Myntra": {"error": "No Myntra results found"},
        "AJIO": {"error": "No AJIO results found"},
    }

    # For electronics, we don't even try Myntra/AJIO (they are mostly fashion)
    if category == "electronics":
        platforms["Myntra"] = {
            "error": "Not applicable: Myntra mainly sells fashion products."
        }
        platforms["AJIO"] = {
            "error": "Not applicable: AJIO mainly sells fashion products."
        }

    # Debug: see what merchants SerpAPI is returning (check your Flask console)
    print("=== Sample shopping sources ===")
    for item in shopping_results[:10]:
        print(
            "source:",
            item.get("source") or item.get("seller") or item.get("merchant"),
            "| title:",
            item.get("title"),
        )

    # 1st pass: use Shopping results by merchant/source, filtered by relevance
    for item in shopping_results:
        source = item.get("source") or item.get("seller") or item.get("merchant") or ""
        platform = classify_platform(source)
        if not platform:
            continue

        # Skip Myntra/AJIO if we already marked them as not applicable for electronics
        if category == "electronics" and platform in {"Myntra", "AJIO"}:
            continue

        if not is_relevant_title(item.get("title"), product_name):
            continue

        cand = make_candidate(item)
        current = platforms.get(platform)
        if current is None or current.get("price_numeric") is None:
            platforms[platform] = cand
        else:
            if cand["price_numeric"] and cand["price_numeric"] < current["price_numeric"]:
                platforms[platform] = cand

    # 2nd pass: per-site fallback for any remaining platform (only where it makes sense)
    if platforms["Amazon"].get("error"):
        platforms["Amazon"] = google_site_fallback(product_name, "amazon.in", "Amazon")
    if platforms["Flipkart"].get("error"):
        platforms["Flipkart"] = google_site_fallback(product_name, "flipkart.com", "Flipkart")

    # Fallbacks for fashion products only
    if category != "electronics":
        if platforms["Myntra"].get("error"):
            platforms["Myntra"] = google_site_fallback(product_name, "myntra.com", "Myntra")
        if platforms["AJIO"].get("error"):
            platforms["AJIO"] = google_site_fallback(product_name, "ajio.com", "AJIO")

    return platforms


# ============================================================
# COMPARISON LOGIC
# ============================================================

def compare_prices(query: str) -> Tuple[str, Dict[str, Dict[str, Any]], Optional[Dict[str, Any]]]:
    """
    - Accepts product name or URL
    - Normalizes URL to product name
    - Fetches prices from all platforms
    - Returns (normalized_name, results_dict, best_deal_dict_or_None)
    """
    query = query.strip()
    if query.startswith("http://") or query.startswith("https://"):
        product_name = extract_name_from_url(query)
    else:
        product_name = query

    platform_results = fetch_all_platforms(product_name)

    # pick best among platforms by numeric price
    best = None
    for platform, data in platform_results.items():
        price = data.get("price_numeric")
        if not price:
            continue
        if best is None or price < best["price_numeric"]:
            best = {
                "platform": platform,
                "price_numeric": price,
                "price_raw": data["price_raw"],
            }

    return product_name, platform_results, best


# ============================================================
# ROUTES
# ============================================================

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/results")
def results():
    raw_query = request.args.get("query", "").strip()
    if not raw_query:
        return redirect(url_for("home"))

    product_name, platform_results, best = compare_prices(raw_query)

    return render_template(
        "results.html",
        query=product_name,
        results=platform_results,
        best=best,
    )


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":
    app.run(debug=True)
