from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

import edge_tts
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"
HISTORY = ROOT / "state" / "topics.json"
load_dotenv(ROOT / ".env")

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("telugu-facts-free")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
UA = "TeluguFactsVideoFactory/1.0 (https://github.com/Dilip0006/Tradevoice2026; educational project)"
VOICE = os.getenv("TELUGU_VOICE", "te-IN-MohanNeural")
MIN_VIDEO_SECONDS = 210.0
MIN_NARRATION_WORDS = 260
MAX_NARRATION_WORDS = 760
BUSINESS_VISUAL_COUNT = 8
VIDEO_WIDTH = 720
VIDEO_HEIGHT = 1280
TRUSTED = ("nasa.gov", "noaa.gov", "usgs.gov", "si.edu", "nps.gov", "britannica.com", "nationalgeographic.com", "worldwildlife.org", "science.org", "edu", "gov", "int")

# Curated official source pages and facts used to constrain AI-generated scripts.
# URLs were checked against the publishers' current pages.
SOURCE_CATALOG = {
    "udyam": {
        "name": "Government of India — Udyam Registration Portal",
        "url": "https://udyamregistration.gov.in/Important.aspx",
        "facts": "The official Udyam portal says MSME registration is free, paperless and based on self-declaration. Do not claim that registration automatically gives a loan, subsidy, order or guaranteed benefit."
    },
    "ondc": {
        "name": "ONDC — Seller Network Participants",
        "url": "https://www.ondc.org/pages/seller-network-participants.html",
        "facts": "ONDC explains that seller network participants can digitize sellers' catalogues, connect sellers to the network, help disperse payments and train sellers in good fulfilment practices. Do not promise guaranteed orders or sales."
    },
    "fssai": {
        "name": "Food Safety and Standards Authority of India — Registration",
        "url": "https://fssai.gov.in/business/registration",
        "facts": "FSSAI says food business operators must be registered or licensed as applicable. Do not guess the exact category for a specific business; tell viewers to check the current FoSCoS eligibility rules before selling food."
    },
    "warangal_food_incubation": {
        "name": "Ministry of Food Processing Industries — PMFME Telangana Special Edition",
        "url": "https://pmfme.mofpi.gov.in/pmfme/newsletters/PMFMENewsletterTelanganaSpecialEdition.pdf",
        "facts": "The official newsletter reports that a Common Incubation Centre at RARS Warangal was inaugurated on 5 October 2026, with pilot-scale chilli, turmeric, regional-spice and pickle processing facilities for stakeholders. It does not state that access is free; viewers must contact the centre to confirm availability, eligibility and charges."
    },
    "startup_india": {
        "name": "Startup India — Government of India",
        "url": "https://www.startupindia.gov.in/",
        "facts": "Startup India provides official information for startups and entrepreneurship. Do not imply that every small shop or service business qualifies for DPIIT startup recognition or its benefits."
    },
    "gem": {
        "name": "Government e-Marketplace — Seller Registration Guide",
        "url": "https://assets-bg.gem.gov.in/resources/pdf/register-on-gem-consolidated-11-languages.pdf",
        "facts": "The official GeM guide explains seller registration and adding products or services to a catalogue. It states seller registration is free. Do not promise a government order or guaranteed sales."
    }
}



def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing GitHub secret/environment variable: {name}")
    return value


def slug(value: str) -> str:
    import unicodedata

    value = unicodedata.normalize("NFC", value).strip().lower()
    result = []
    separator = False

    for char in value:
        category = unicodedata.category(char)

        if category[0] in ("L", "M", "N"):
            if separator and result:
                result.append("-")
            result.append(char)
            separator = False
        else:
            separator = True

    return "".join(result).strip("-")[:70] or "telugu-fact"

def clean(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value or ""))).strip()


def licence_ok(value: str) -> bool:
    name = (value or "").strip().lower()
    if not name:
        return False
    # Reject non-commercial and no-derivatives variants, including long-form labels.
    if re.search(r"non[- ]?commercial|no[- ]?derivatives|noderivs|\b(?:nc|nd)\b", name):
        return False
    # Commons uses both short labels (CC BY-SA 4.0) and long labels
    # (Attribution-ShareAlike 4.0 International).
    return (
        name.startswith(("cc0", "cc by", "public domain", "pd", "attribution"))
        or "creative commons attribution" in name
    )


def get_history() -> list[str]:
    try:
        return json.loads(HISTORY.read_text(encoding="utf-8")).get("topics", []) if HISTORY.exists() else []
    except (OSError, json.JSONDecodeError):
        return []


def save_history(topics: list[str]) -> None:
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps({"topics": topics[-100:]}, ensure_ascii=False, indent=2), encoding="utf-8")


def verify_sources(sources: list[dict]) -> list[dict]:
    verified = []
    for item in sources:
        url = str(item.get("url", "")).strip()
        host = (urlparse(url).hostname or "").lower()
        if not url.startswith("https://") or not any(host == x or host.endswith("." + x) for x in TRUSTED):
            continue
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=15, allow_redirects=True)
            if 200 <= r.status_code < 400:
                verified.append({"name": str(item.get("name", "Source"))[:100], "url": r.url})
        except requests.RequestException:
            pass
    return verified


def gemini(prompt: str) -> dict:
    payload = {
        "systemInstruction": {"parts": [{"text": "You are an India-first Telugu documentary storyteller and practical small-business mentor. Write like a warm, confident human presenter: vivid opening hook, curiosity, short spoken sentences, natural pauses, one relatable example, a surprising but truthful detail, and a satisfying explanation. Never sound like a textbook, advertisement or robotic list. Return valid JSON only. Never invent facts, sources, government benefits, market research or guaranteed profit."}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.55, "maxOutputTokens": 3000, "responseMimeType": "application/json"},
    }
    last_error = None
    for attempt in range(3):
        try:
            response = requests.post(
                GEMINI_URL,
                params={"key": required("GEMINI_API_KEY")},
                headers={"Content-Type": "application/json"},
                json=payload,
                timeout=120,
            )
            response.raise_for_status()
            body = response.json()
            text_value = "".join(
                part.get("text", "")
                for part in body["candidates"][0]["content"]["parts"]
            )
            return json.loads(text_value)
        except (requests.RequestException, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            last_error = exc
            transient = (
                isinstance(exc, requests.RequestException)
                and (
                    getattr(getattr(exc, "response", None), "status_code", 0) in (408, 429, 500, 502, 503, 504)
                    or isinstance(exc, (requests.Timeout, requests.ConnectionError))
                )
            )
            if attempt < 2 and transient:
                delay = 3 * (attempt + 1)
                log.warning("Gemini temporary error; retry %s/3 in %ss: %s", attempt + 1, delay, exc)
                time.sleep(delay)
                continue
            raise
    raise RuntimeError(f"Gemini request failed: {last_error}")


def has_foreign_indic_script(value: str) -> bool:
    """Return True for Devanagari/Tamil/Kannada/Malayalam glyphs in Telugu copy."""
    return bool(re.search(r"[\u0900-\u097F\u0B80-\u0BFF\u0C80-\u0CFF\u0D00-\u0D7F]", str(value or "")))


def simple_telugu(value: str) -> str:
    text_value = str(value or "")
    replacements = (
        (r"(?i)\bpreventive maintenance\b", "ముందస్తు తనిఖీ చేసి శుభ్రం చేయడం"),
        (r"(?i)\bmaintenance\b", "నిర్వహణ మరియు చిన్న మరమ్మత్తులు"),
        (r"(?i)\bsubscription\b", "నెలవారీ సభ్యత్వం"),
        (r"(?i)\bAMC\b", "ఏడాది సేవా ఒప్పందం"),
        ("సబ్‌స్క్రిప్షన్", "నెలవారీ సభ్యత్వం"),
        ("సబ్స్క్రిప్షన్", "నెలవారీ సభ్యత్వం"),
        ("మెయింటెనెన్స్", "నిర్వహణ"),
        ("ప్రివెంటివ్ మెయింటెనెన్స్", "ముందస్తు తనిఖీ మరియు శుభ్రపరచడం"),
        ("రెన్యూవల్", "మళ్లీ కొనసాగించడం"),
        ("ఫీడ్‌బ్యాక్", "అభిప్రాయం"),
        ("ఫీడ్ బ్యాక్", "అభిప్రాయం"),
        ("డోర్‌స్టెప్", "ఇంటి వద్దకే"),
        ("సర్వీసింగ్", "తనిఖీ మరియు చిన్న మరమ్మత్తులు"),
        (r"(?i)FSSAI", "ఆహార భద్రతా శాఖ"),
        (r"(?i)FoSCoS|ఫొస్కాస్", "ఆహార వ్యాపార నమోదు వెబ్‌సైట్"),
        (r"(?i)Udyam|ఉడ్యమ్", "చిన్న వ్యాపార నమోదు వెబ్‌సైట్"),
        (r"(?i)MSME|ఎంఎస్ఎంఈ", "చిన్న వ్యాపారం"),
        (r"(?i)millet tiffin", "చిరుధాన్యాల టిఫిన్"),
        ("మిల్హెట్స్", "చిరుధాన్యాలు"),
        ("మిల్లెట్స్", "చిరుధాన్యాలు"),
        ("రిస్టాక్", "మళ్లీ నింపడం"),
        ("అడ్వాన్స్", "ముందుగానే చెల్లింపు"),
        ("పైలట్ రన్", "చిన్న పరీక్ష"),
        ("స్టెయిన్‌లెస్ స్టీల్", "స్టీల్"),
        ("కస్టమర్లు", "కొనేవారు"),
        ("కస్టమర్", "కొనేవారు"),
        ("మెటీరియల్", "వస్తువులు"),
        ("డెలివరీ", "ఇంటి వద్దకు అందించడం"),
        ("బిజినెస్", "వ్యాపారం"),
        ("ఐడియా", "ఆలోచన"),
        ("రిఫిల్", "మళ్లీ నింపడం"),
        ("రిటర్న్", "తిరిగి ఇవ్వడం"),
        ("కిట్", "పెట్టె"),
        ("కనెక్ట్", "సంప్రదిస్తారు"),
        ("స్టాక్", "నిల్వలోని సరుకు"),
        ("ఫోన్ పే లేదా గూగుల్ పే ద్వారా", "ఫోన్ ద్వారా డబ్బు చెల్లించి"),
        ("సెక్యూరిటీ డిపాజిట్", "తిరిగి ఇచ్చే హామీ డబ్బు"),
        ("సెక్యూరిటీ", "హామీ"),
        ("రీసబుల్", "తిరిగి వాడగలిగే"),
        ("కన్స్యూమబుల్", "వాడి అయిపోయే వస్తువు"),
        ("డిస్కౌంట్ ధర", "తక్కువ ధర"),
        ("డిస్కౌంట్", "తక్కువ ధర"),
        ("ట్రయల్", "మొదటి చిన్న పరీక్ష"),
        ("చిన్న ఆఫీసులు", "చిన్న కార్యాలయాలు"),
        ("ఆఫీసులకు", "కార్యాలయాలకు"),
        ("ఆఫీసులో", "కార్యాలయంలో"),
        ("ఆఫీసుకు", "కార్యాలయానికి"),
        ("ఆఫీసులు", "కార్యాలయాలు"),
        ("ఆఫీస్", "కార్యాలయం"),
        ("క్లినిక్", "వైద్యశాల"),
        ("గార్డెనర్స్", "తోటమాలులు"),
        ("నర్సరీలు", "మొక్కల దుకాణాలు"),
        ("నర్సరీ", "మొక్కల దుకాణం"),
        ("ఆన్‌లైన్", "ఇంటర్నెట్‌లో"),
        ("లోకల్", "దగ్గరలోని"),
        ("డిమాండ్", "అవసరం"),
        ("లుక్", "చూపు"),
        ("ఇండోర్", "ఇంటి లోపల పెరిగే"),
        ("ప్లాంట్", "మొక్క"),
        ("సబ్‌స్క్రిప్షన్", "నెలవారీ అద్దె చెల్లింపు"),
        ("సబ్స్క్రిప్షన్", "నెలవారీ అద్దె చెల్లింపు"),
        ("ఫోన్ పే", "ఫోన్ ద్వారా డబ్బు చెల్లింపు"),
        ("గూగుల్ పే", "ఫోన్ ద్వారా డబ్బు చెల్లింపు"),
        ("ప్లాన్ ఎంచుకుంటారు", "సేవను ఎంచుకుంటారు"),
        ("ప్లాన్", "పథకం"),
        ("డిపాజిట్", "తిరిగి ఇచ్చే హామీ డబ్బు"),
        ("రీ-యూజబుల్", "మళ్లీ వాడగలిగే"),
        ("రీసైక్లింగ్", "మళ్లీ వాడటం"),
        ("రీసైకిల్", "మళ్లీ వాడటం"),
        (r"(?i)\bUPI\b", "ఫోన్ ద్వారా చెల్లింపు"),
        (r"(?i)\breusable\b", "మళ్లీ వాడగలిగే"),
        (r"(?i)\brental\b", "అద్దె"),
    )
    for old, new in replacements:
        text_value = re.sub(old, new, text_value)
    return text_value


def format_inr(value: int) -> str:
    """Format rupees with Indian digit grouping."""
    digits = str(int(value))
    if len(digits) <= 3:
        return digits
    last = digits[-3:]
    prefix = digits[:-3]
    groups = []
    while len(prefix) > 2:
        groups.insert(0, prefix[-2:])
        prefix = prefix[:-2]
    if prefix:
        groups.insert(0, prefix)
    return ",".join(groups + [last])


def validate_startup_cost_breakdown(idea: dict) -> int:
    """Check quantity × unit-price arithmetic and match line subtotals to the stated budget."""
    line_pattern = re.compile(
        r"(\d+)\s*[×x]\s*(?:₹|రూ\.?\s*)?([\d,]+)\s*=\s*(?:₹|రూ\.?\s*)?([\d,]+)"
    )
    subtotals = []
    for item in idea.get("cost_breakdown", []):
        match = line_pattern.search(str(item))
        if match:
            quantity = int(match.group(1))
            unit_price = int(match.group(2).replace(",", ""))
            subtotal = int(match.group(3).replace(",", ""))
            if quantity <= 0 or unit_price <= 0 or subtotal != quantity * unit_price:
                raise ValueError(f"Incorrect quantity × price arithmetic in cost line: {item}")
        else:
            # Some model responses give a plain itemised amount rather than a formula.
            # Use the last amount on the line as its subtotal, then still reconcile the full budget.
            amounts = re.findall(r"\d[\d,]*", str(item))
            if not amounts:
                raise ValueError(f"Startup cost line is missing its rupee amount: {item}")
            subtotal = int(amounts[-1].replace(",", ""))
            if subtotal <= 0:
                raise ValueError(f"Startup cost line must be positive: {item}")
        subtotals.append(subtotal)

    total = sum(subtotals)
    budget_values = [
        int(value.replace(",", ""))
        for value in re.findall(r"\d[\d,]*", str(idea.get("estimated_startup_budget", "")))
    ]
    if len(budget_values) < 2:
        raise ValueError("Startup budget must show a low and high estimate.")
    low, high = budget_values[0], budget_values[1]
    if low <= 0 or high < low or not low <= total <= high:
        raise ValueError(
            f"Startup cost lines total ₹{total}, but stated startup budget is ₹{low}–₹{high}. Make them match."
        )
    return total


def build_monthly_calculation(idea: dict) -> str:
    """Calculate a cautious monthly example from numeric inputs."""
    fields = (
        "monthly_transactions",
        "price_per_transaction_inr",
        "direct_cost_per_transaction_inr",
        "monthly_fixed_cost_inr",
    )
    values = {}
    for field in fields:
        value = idea.get(field)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{field} must be an integer")
        values[field] = value

    transactions = values["monthly_transactions"]
    price = values["price_per_transaction_inr"]
    direct_cost = values["direct_cost_per_transaction_inr"]
    fixed_cost = values["monthly_fixed_cost_inr"]
    if not 1 <= transactions <= 10000:
        raise ValueError("monthly_transactions must be between 1 and 10000")
    if not 1 <= price <= 100000:
        raise ValueError("price_per_transaction_inr must be between 1 and 100000")
    if not 0 <= direct_cost < price:
        raise ValueError("Each transaction must earn more than its direct cost")
    if not 0 <= fixed_cost <= 1000000:
        raise ValueError("monthly_fixed_cost_inr must be between 0 and 1000000")

    revenue = transactions * price
    variable_cost = transactions * direct_cost
    remainder = revenue - variable_cost - fixed_cost
    if remainder <= 0:
        raise ValueError("The example must leave a positive amount before owner pay and taxes")

    return (
        f"ఉదాహరణకు, నెలలో {transactions} సార్లు అమ్మకం లేదా సేవ జరిగితే, "
        f"{transactions} × రూ. {format_inr(price)} = రూ. {format_inr(revenue)} మొత్తం రాబడి. "
        f"ప్రతి సారి నేరుగా అయ్యే ఖర్చు రూ. {format_inr(direct_cost)} అయితే, "
        f"మొత్తం ఆ ఖర్చు రూ. {format_inr(variable_cost)}. "
        f"నెలకు ఇతర స్థిర ఖర్చులు రూ. {format_inr(fixed_cost)}. "
        f"ఇవన్నీ తీసేసిన తర్వాత రూ. {format_inr(remainder)} మిగులుతుంది. "
        "ఇది యజమాని జీతం, పన్నులు, వడ్డీ మరియు మొదటి పెట్టుబడి తిరిగి పొందే ఖర్చులకు ముందున్న లెక్క మాత్రమే; పూర్తి లాభం కాదు."
    )


def compose_narration(idea: dict) -> str:
    """Build a detailed spoken Telugu explainer using simple words and short sentences."""
    cost_items = idea["cost_breakdown"][:5]
    day_steps = idea["first_30_days"][:4]
    risks = idea["risks"][:3]
    calculation = build_monthly_calculation(idea)
    parts = [
        idea.get("narration", ""),
        f"ముందుగా సమస్య ఏంటంటే, {idea['problem']}",
        f"ఈ సమస్యకు మన పరిష్కారం, {idea['solution']}",
        f"ఈ వ్యాపారం ఎలా పనిచేస్తుందంటే, {idea['how_customer_uses_it']}",
        f"ఇందులో కొత్తదనం ఏమిటంటే, {idea['innovation_mechanism']}",
        f"ఇప్పటికే ఉన్న దుకాణాలు లేదా సేవల్లో కనిపించే లోటు, {idea['what_existing_options_miss']}",
        f"ఈ ఆలోచన ముఖ్యంగా వీళ్లకు ఉపయోగపడుతుంది: {idea['target_customer']}",
        f"వాళ్లు మళ్లీ ఎందుకు వస్తారంటే, {idea['repeat_customer_reason']}",
        f"ఏడాది పొడవునా ఈ వ్యాపారానికి పని ఎలా ఉంటుందంటే, {idea['seasonality']}",
        f"ఏవి తిరిగి తీసుకోవాలి, ఏవి వాడి అయిపోతాయి అంటే, {idea['reusable_vs_consumable']}",
        f"ధర ఎలా పెట్టాలి, డబ్బు ఎప్పుడు తీసుకోవాలి అంటే, {idea['pricing_and_payment']}",
        "తిరిగి ఇచ్చే హామీ డబ్బు మీ ఆదాయం కాదు. వస్తువు తిరిగి వచ్చినప్పుడు ఆ డబ్బు కొనేవారికి తిరిగి ఇవ్వాలి. నెల లెక్కలో అద్దె లేదా సేవకు తీసుకున్న డబ్బు మాత్రమే ఆదాయంగా లెక్క పెట్టాలి.",
        f"మనకు నిజంగా ఆదాయం ఎలా వస్తుందంటే, {idea['revenue_model']}",
        f"ఈ వ్యాపారానికి మొదట అవసరమైన ఖర్చు సుమారు {idea['estimated_startup_budget']}.",
        "ఈ ఖర్చు ఏ దేనికి అనేది చూద్దాం. " + " ".join(cost_items),
        "ఇప్పుడు ఒక నెల లెక్క చూద్దాం. " + calculation,
        "ఈ లెక్కలో మిగిలిన డబ్బు పూర్తి లాభం కాదు. మీ పని సమయం, పాడైన వస్తువులు, మరమ్మత్తులు, పన్నులు కూడా లెక్కలో పెట్టాలి.",
        f"మొదటి ఐదుగురు కొనేవారిని ఇలా వెతకాలి. {idea['customer_getting_plan']}",
        f"పెట్టుబడి పెట్టే ముందు దగ్గరలోని పోటీని ఇలా చూడాలి. {idea['nearby_competitor_check']}",
        f"ఎక్కువ డబ్బు ఖర్చు చేయకముందు ఇలా పరీక్షించండి. {idea['test_before_spending']}",
        "మొదటి ముప్పై రోజుల్లో చేయాల్సిన పనులు ఇవి. " + " ".join(day_steps),
        "ఈ వ్యాపారంలో వచ్చే సమస్యలు, వాటిని తగ్గించే మార్గాలు ఇవి. " + " ".join(risks),
        f"ఈ ఆలోచన వెనుక అసలు కథ ఏంటంటే, {idea.get('backstory', 'ఈ సమస్య ఎందుకు ఉందో స్థానికంగా తెలుసుకుని మాత్రమే నిర్ణయం తీసుకోవాలి.')}",
        f"ఇందులో దాగి ఉన్న లోపాలు, జాగ్రత్తలు ఇవి. {idea.get('loopholes', 'కొనేవారు ముందుగా డబ్బు చెల్లించకపోవచ్చు. ఖర్చులు పెరగవచ్చు. అందుకే చిన్నగా పరీక్షించాలి.')}",
        f"ఈ వ్యాపారం విఫలమయ్యే ఒక ఉదాహరణ ఇలా ఉండొచ్చు. {idea.get('failure_scenario', 'ముందస్తు ఆర్డర్లు లేకుండా ఎక్కువ సరుకు కొంటే డబ్బు నిలిచిపోవచ్చు.')}",
        "మొదట ఐదు నుంచి పది మంది కొనేవారితోనే పరీక్షించండి. వాళ్లు నిజంగా డబ్బు చెల్లిస్తేనే మరిన్ని వస్తువులు కొనండి. అవసరం లేకుండా అప్పు చేయకండి.",
        "ఇక్కడ చెప్పిన పెట్టుబడి, ధరలు మరియు నెలవారీ లెక్కలు ఉదాహరణలు మాత్రమే. ప్రతి ఊరిలో ధరలు, పోటీ మరియు కొనేవారి సంఖ్య మారుతుంది. ఆదాయం లేదా లాభం ఖచ్చితంగా వస్తుందని హామీ లేదు.",
        "ముందుగా మాట్లాడండి. చిన్నగా పరీక్షించండి. ఫలితం బాగుంటేనే నెమ్మదిగా పెంచండి. ఇదే తెలివైన వ్యాపార పద్ధతి.",
    ]
    result = " ".join(part.strip() for part in parts if part and part.strip())
    if len(result.split()) < MIN_NARRATION_WORDS:
        result += (
            " ప్రతి రూపాయి ఎక్కడ ఖర్చు అవుతుందో రాసుకోండి. వచ్చిన డబ్బు, వెళ్లిన డబ్బు రెండూ వేరుగా నమోదు చేయండి. "
            "ఒక వారం తర్వాత కొనేవారిని మళ్లీ అడిగి ఏది బాగుంది, ఏది మార్చాలి తెలుసుకోండి."
        )
    return result


def make_idea(history: list[str]) -> dict:
    avoid = "\n".join("- " + x for x in history[-60:]) or "- none"
    source_options = "\n".join(
        f"- source_id: {source_id}\n  publisher: {item['name']}\n  URL: {item['url']}\n  verified background: {item['facts']}"
        for source_id, item in SOURCE_CATALOG.items()
    )
    prompt = f"""
You are an imaginative but practical India-first small-business mentor and Telugu explainer.
Create ONE fresh, useful business idea that an ordinary person in India can test on a small scale.
The idea must have a genuinely useful twist: combine at least TWO things such as a local service,
shared-use/rental, doorstep convenience, scheduled pickup, repair/reuse, a small subscription,
local-language help, returnable packaging, or a focused B2B service.
Do NOT suggest a plain commodity product. Reject ordinary ideas such as generic tea/food shops,
dry-fruit mixes, homemade laddus, pickles, snacks, candles, soaps, generic tiffin centres,
dropshipping, generic digital marketing or generic reselling.
If food is involved, the business model itself must be distinctly different; selling another homemade
food item with a new brand or packet is not sufficiently original.
Do not claim the idea is the first ever in India. Prefer low initial investment (pilot target ₹500–₹25,000),
no large shop rent, no heavy machinery and little or no inventory.
The idea must be possible in an Indian town, district, village or city, with realistic local customers.
Prefer ideas that can earn throughout the year. Avoid a business that only earns on one festival day
unless the same products or service can serve multiple festivals, weddings, housewarmings, shops and
other occasions across the year. Explain exactly why the target customer would pay and why they might
come back next month. State clearly whether demand is year-round or seasonal. Monthly transactions
must be a conservative average across all 12 months, not a festival-month peak.
The difference from existing options must be a real process or business-model improvement, not merely
"better quality", "low price", "good service" or attractive packaging.
When describing the competition gap, never claim that no similar service exists anywhere or that
nobody in India is doing it. Do not invent competitor research. Include a practical check of three nearby alternatives.
Do not assume every buyer has a laptop, English skills or large capital.
Make the idea work with ordinary Indian town logistics: phone, WhatsApp or in-person orders,
cash or UPI, and simple local delivery or collection.
Use rupees. Give cautious, illustrative estimates, not guaranteed income or profit.
Show a tiny paid pilot that can be tested with customers before spending much money.
Use short spoken Telugu sentences that a 5th-standard student can follow. Explain the customer journey. Build a story, not a bullet-point lecture: open with a surprising question or everyday scene in the first 10 seconds; reveal the real problem and why it exists; explain the hidden mechanism and who earns money; expose practical loopholes, hidden costs, legal/compliance issues and common failure reasons; show a small real-world test before investing; end with a memorable takeaway. Include a believable failure scenario and explain exactly what would make this idea NOT work. Never claim it is guaranteed to succeed. Avoid repeating facts. Vary sentence length and use conversational transitions so the Telugu male narration feels like a human host.
Do not write English business words in Telugu letters (for example, avoid transliterated words like
"రీసబుల్", "కన్స్యూమబుల్", "సెక్యూరిటీ", "డిస్కౌంట్", "ట్రయల్", "ప్లాన్", "డిమాండ్").
Use familiar Telugu alternatives such as "తిరిగి వాడగలిగేవి", "వాడి అయిపోయేవి", "హామీ డబ్బు",
"తక్కువ ధర", "చిన్న పరీక్ష", "ఎంపిక", and "అవసరం". Prefer "కార్యాలయం" instead of "ఆఫీస్"
and "మొక్కల దుకాణం" instead of "నర్సరీ" where the sentence stays natural.
Clearly separate reusable or returnable items from things that get used up or replaced.
Give a clear price, payment timing, deposit and return rule where relevant.
A refundable deposit is NOT sales, income or profit. Never count refundable deposits in revenue or in
the monthly calculation; explain that the deposit is returned after the reusable item comes back.
Show a cost list with quantity × unit price = subtotal; line subtotals must add up to the lower end
of the startup budget range. Keep startup costs separate from monthly costs.
The Python program calculates the monthly example from numeric inputs; do not invent free-text arithmetic.
If food is involved, remind viewers to check FSSAI requirements before selling.
If registration is mentioned, describe only what the official source actually says.
Never promise loans, subsidies, government approval, ONDC orders or assured earnings.
Do not repeat these earlier ideas/topics:
{avoid}

Official background references (choose 1 or 2 relevant IDs; they do not prove market demand):
{source_options}

Return valid JSON with these exact keys:
source_ids (array with 0, 1 or 2 relevant IDs from the list above),
topic (short unique English label),
title (an attractive English video title, 6 to 12 words, ASCII English only),
business_name (short English name for this idea),
innovation_mechanism (simple Telugu; name the unusual combination/process that makes the idea different),
what_existing_options_miss (simple Telugu; describe a possible gap in the usual buying/service process without claiming there are no competitors),
repeat_customer_reason (simple Telugu; explain why a customer may pay again),
target_customer (simple Telugu),
problem (simple Telugu, with an everyday example),
solution (simple Telugu),
how_customer_uses_it (simple Telugu, 2–4 short sentences explaining how one buyer uses and pays),
reusable_vs_consumable (simple Telugu; clearly say what is returned/reused and what is used up/replaced),
pricing_and_payment (simple Telugu; exact example price, payment timing and deposit/return rules),
nearby_competitor_check (simple Telugu; how to check 3 local alternatives),
seasonality (simple Telugu; say whether demand is year-round or seasonal and explain the yearly average),
why_different (simple Telugu; explain the clever new combination),
estimated_startup_budget (a realistic rupee range, clearly called an estimate),
cost_breakdown (array of 3 to 5 Telugu items; each shows quantity × unit price = subtotal),
monthly_transactions (integer),
price_per_transaction_inr (integer),
direct_cost_per_transaction_inr (integer),
monthly_fixed_cost_inr (integer),
revenue_model (simple Telugu; exactly how the business gets paid),
first_30_days (array of 4 simple practical steps in Telugu),
customer_getting_plan (simple Telugu; explain first 5 customers and how to reach them),
risks (array of at least 2 real risks and how to reduce each),
loopholes (simple Telugu; 2–4 specific ways the model can fail, be abused or lose money, and how to detect them),
backstory (simple Telugu; explain the real-world reason this problem exists and how the current system evolved, without inventing a named origin story),
failure_scenario (simple Telugu; a believable example of how a beginner could lose money and what warning sign to watch),
test_before_spending (simple Telugu; a low-cost way to check demand before investing),
narration (a short, friendly Telugu opening hook of about 25–45 words; do not repeat the whole business plan in the hook because the Python program expands the structured details into the complete spoken explanation; use only Telugu script for Telugu words, never Hindi/Devanagari/Tamil/Kannada/Malayalam letters; avoid jargon unless explained in very simple Telugu),
description (2 or 3 simple Telugu sentences),
hashtags (array of up to 8 short hashtags),
visual_keywords (exactly 8 short English photo-search phrases for the business, customers, tools and workflow).
Make all rupee calculations internally consistent. In monthly examples, show sales, direct costs and the amount left before any other overheads; do not call it guaranteed net profit. Clearly say real costs and demand vary by city and must be checked locally. Keep the complete spoken explanation detailed but focused, ideally 350–700 words, and never repeat the same fact in multiple sections.
Do not invent market-size statistics, laws, grants, official partnerships or exact government benefits.
"""
    last = None
    retry_note = ""
    for attempt in range(5):
        try:
            # Feed the exact failed validation back to Gemini. Repeating the same
            # prompt caused five unrelated drafts and wasted the generation budget.
            idea = gemini(
                prompt
                + f"\nAttempt {attempt + 1} of 5. Return JSON only."
                + retry_note
            )
            required_text = (
                "topic", "title", "business_name", "innovation_mechanism", "what_existing_options_miss",
                "repeat_customer_reason", "target_customer", "problem", "solution",
                "why_different", "estimated_startup_budget", "revenue_model",
                "customer_getting_plan", "test_before_spending", "narration", "description", "loopholes", "backstory", "failure_scenario",
                "how_customer_uses_it", "reusable_vs_consumable", "pricing_and_payment",
                "nearby_competitor_check", "seasonality",
            )
            for key in required_text:
                if not isinstance(idea.get(key), str) or not idea[key].strip():
                    raise ValueError(f"Missing {key}")
            title_words = idea["title"].split()
            if (
                not idea["title"].isascii()
                or not 6 <= len(title_words) <= 12
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 &'(),:!?-]{8,89}", idea["title"])
            ):
                raise ValueError("Video title must be 6–12 clear English words")
            idea["sample_monthly_calculation"] = build_monthly_calculation(idea)
            idea["narration"] = compose_narration(idea)
            if not MIN_NARRATION_WORDS <= len(idea["narration"].split()) <= MAX_NARRATION_WORDS:
                raise ValueError(
                    f"Composed narration must be {MIN_NARRATION_WORDS}-{MAX_NARRATION_WORDS} words; "
                    f"got {len(idea['narration'].split())}"
                )
            if idea["topic"].lower() in {x.lower() for x in history[-60:]}:
                raise ValueError("Repeated topic")
            telugu_fields = (
                "innovation_mechanism", "what_existing_options_miss", "repeat_customer_reason",
                "target_customer", "problem", "solution", "how_customer_uses_it",
                "reusable_vs_consumable", "pricing_and_payment", "nearby_competitor_check", "seasonality",
                "why_different", "estimated_startup_budget", "revenue_model",
                "sample_monthly_calculation", "test_before_spending", "description", "narration",
                "loopholes", "backstory", "failure_scenario",
            )
            for key in telugu_fields:
                if has_foreign_indic_script(idea.get(key, "")):
                    raise ValueError(f"{key} contains a non-Telugu Indic script; regenerate in simple Telugu.")
            for key in ("cost_breakdown", "first_30_days", "risks"):
                for item in idea.get(key, []):
                    if has_foreign_indic_script(item):
                        raise ValueError(f"{key} contains a non-Telugu Indic script; regenerate in simple Telugu.")
            simple_fields = telugu_fields
            for key in simple_fields:
                idea[key] = simple_telugu(idea[key])
            for key in ("cost_breakdown", "first_30_days", "risks"):
                idea[key] = [simple_telugu(item) for item in idea[key]]
            source_ids = idea.get("source_ids")
            if not isinstance(source_ids, list) or len(source_ids) > 2:
                raise ValueError("Choose zero to two official source IDs")
            if any(x not in SOURCE_CATALOG for x in source_ids):
                raise ValueError("Unknown official source ID")
            business_context = " ".join(
                str(idea.get(key, "")) for key in ("title", "business_name", "problem", "solution", "description")
            ).lower()
            food_related = bool(re.search(
                r"food|kitchen|meal|tiffin|snack|pickle|spice|ఆహార|వంట|టిఫిన్|తినుబండార|పచ్చడి",
                business_context,
            ))
            if not food_related:
                source_ids = [source_id for source_id in source_ids if source_id != "fssai"]
            for key, minimum in (("cost_breakdown", 3), ("first_30_days", 4), ("risks", 2), ("visual_keywords", 8)):
                if not isinstance(idea.get(key), list) or len(idea[key]) < minimum:
                    raise ValueError(f"{key} must contain at least {minimum} items")
            if len(idea["cost_breakdown"]) > 5 or len(idea["first_30_days"]) != 4 or len(idea["risks"]) > 3:
                raise ValueError("Use 3–5 cost lines, exactly 4 first-month steps and 2–3 risks")
            validate_startup_cost_breakdown(idea)
            if re.search(r"హామీ డబ్బు|డిపాజిట్", idea["revenue_model"]):
                raise ValueError("Refundable deposit is not revenue. Put only rental/service fees in revenue_model.")
            if len(idea["visual_keywords"]) != BUSINESS_VISUAL_COUNT:
                raise ValueError("Need exactly 8 visual keywords")
            idea["sources"] = [
                {"name": SOURCE_CATALOG[x]["name"], "url": SOURCE_CATALOG[x]["url"]}
                for x in source_ids
            ]
            idea["hashtags"] = idea.get("hashtags", []) if isinstance(idea.get("hashtags", []), list) else []
            return idea
        except (ValueError, KeyError, IndexError, TypeError, requests.RequestException, json.JSONDecodeError) as exc:
            last = exc
            if attempt < 4:
                retry_note = (
                    "\nIMPORTANT VALIDATION FEEDBACK FROM THE PREVIOUS DRAFT: "
                    + str(exc)
                    + "\\nRegenerate the JSON and correct this exact issue. "
                    + "Do not merely repeat the previous values. "
                    + "For startup costs, use a numeric range such as ₹2,000–₹3,000; "
                    + "the cost line subtotals must add up exactly to the lower bound. "
                    + "Keep all monthly arithmetic consistent with the numeric inputs."
                )
                delay = min(2 ** (attempt + 1), 16)
                log.warning("Business script validation retry %s/5 in %ss: %s", attempt + 1, delay, exc)
                time.sleep(delay)
    raise RuntimeError(f"Could not generate a validated business idea after 5 attempts: {last}")



def find_commons_image(query: str, path: Path, fallback_index: int = 1) -> dict:
    words = [x for x in re.findall(r"[A-Za-z0-9]+", query) if len(x) > 2]
    search_terms = [query]
    if len(words) >= 2:
        search_terms.append(" ".join(words[:2]))
    if words:
        search_terms.append(words[0])

    # A specific phrase may have no reusable Commons image, especially for
    # newer Indian food or service ideas. Fall back to broader, still relevant
    # India photos rather than failing the entire video.
    if re.search(r"food|kitchen|cook|millet|ragi|tiffin|snack|meal|pickle|spice|recipe", query, re.I):
        fallback_pool = [
            "Indian food preparation", "Indian street food market",
            "traditional Indian kitchen", "Indian vegetables market",
            "Indian home cooking", "Indian food packaging",
            "Indian farmers market", "Indian local food shop",
        ]
    else:
        fallback_pool = [
            "Indian small business", "Indian local shop",
            "Indian street market customers", "India delivery service",
            "Indian entrepreneur working", "Indian market stall",
            "small business owner India", "Indian customer service",
        ]
    offset = max(0, fallback_index - 1) % len(fallback_pool)
    search_terms.extend(fallback_pool[offset:] + fallback_pool[:offset])
    tried = set()

    for search_term in search_terms:
        if search_term.lower() in tried:
            continue
        tried.add(search_term.lower())
        params = {
            "action": "query", "generator": "search", "gsrsearch": search_term,
            "gsrnamespace": 6, "gsrlimit": 100, "prop": "imageinfo",
            "iiprop": "url|extmetadata", "iiurlwidth": 1400,
            "iiextmetadatalanguage": "en", "format": "json",
        }
        try:
            r = requests.get(COMMONS_API, params=params, headers={"User-Agent": UA}, timeout=40)
            r.raise_for_status()
            pages = list(r.json().get("query", {}).get("pages", {}).values())
        except (requests.RequestException, ValueError) as exc:
            log.warning("Wikimedia search failed for %r: %s", search_term, exc)
            continue

        pages.sort(key=lambda p: p.get("index", 999))
        for page in pages:
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            url = info.get("thumburl") or info.get("url")
            ext = Path(urlparse(url or "").path).suffix.lower()
            if not url or ext not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            meta = info.get("extmetadata") or {}
            licence = clean(meta.get("LicenseShortName", {}).get("value", ""))
            if not licence:
                licence = clean(meta.get("UsageTerms", {}).get("value", ""))
            if not licence_ok(licence):
                continue
            try:
                with requests.get(url, stream=True, headers={"User-Agent": UA}, timeout=90) as download:
                    download.raise_for_status()
                    with path.open("wb") as out:
                        for chunk in download.iter_content(1024 * 1024):
                            if chunk:
                                out.write(chunk)
            except (requests.RequestException, OSError) as exc:
                log.warning("Could not download Commons image %s: %s", page.get("title", ""), exc)
                continue
            if not path.exists() or path.stat().st_size < 1024:
                continue
            artist = clean(meta.get("Artist", {}).get("value", "")) or clean(meta.get("Credit", {}).get("value", "")) or "Author not stated"
            return {
                "file": page.get("title", "Wikimedia Commons image"),
                "author": artist[:250],
                "license": licence,
                "license_url": clean(meta.get("LicenseUrl", {}).get("value", "")),
                "page_url": info.get("descriptionurl", ""),
            }

    raise RuntimeError(f"No suitable openly licensed Wikimedia Commons image found for: {query} (searched {', '.join(search_terms)})")


async def make_voice(text: str, path: Path) -> None:
    """Prefer ElevenLabs when configured; keep a reliable free Telugu fallback."""
    api_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    voice_id = os.getenv("ELEVENLABS_VOICE_ID", "").strip()
    if api_key and voice_id:
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
        try:
            response = requests.post(
                url,
                params={"output_format": "mp3_44100_128"},
                headers={"xi-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "text": text,
                    "model_id": os.getenv("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2"),
                    "voice_settings": {
                        "stability": 0.42,
                        "similarity_boost": 0.78,
                        "style": 0.28,
                        "use_speaker_boost": True,
                    },
                },
                timeout=180,
            )
            response.raise_for_status()
            if not response.content or len(response.content) < 1000:
                raise RuntimeError("ElevenLabs returned an empty or unusually small audio file.")
            path.write_bytes(response.content)
            log.info("Narration generated with ElevenLabs voice %s.", voice_id)
            return
        except (requests.RequestException, OSError, RuntimeError) as exc:
            log.warning("ElevenLabs unavailable; falling back to the free Telugu neural voice: %s", exc)

    tts = edge_tts.Communicate(
        text,
        VOICE,
        rate=os.getenv("TELUGU_VOICE_RATE", "-5%"),
        pitch=os.getenv("TELUGU_VOICE_PITCH", "-1Hz"),
    )
    await tts.save(str(path))
    log.info("Narration generated with Edge TTS voice %s.", VOICE)



def ffmpeg(args: list[str]) -> None:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError("FFmpeg failed: " + (result.stderr or result.stdout)[-4000:])


def duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return max(float(result.stdout.strip()), 1.0)


def stamp(seconds: float) -> str:
    ms = int(max(seconds, 0) * 1000)
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def write_srt(text: str, total: float, path: Path, title: str = "") -> None:
    words = text.split()
    chunks = [" ".join(words[i:i + 5]) for i in range(0, len(words), 5)] or [text]
    weights = [max(1, len(chunk)) for chunk in chunks]
    cursor, entries = 0.0, []
    index = 1
    if title:
        entries.append("1\n00:00:00,000 --> 00:00:06,000\n{\\an8}" + title + "\n")
        index = 2
    total_weight = sum(weights)
    for offset, (chunk, weight) in enumerate(zip(chunks, weights)):
        end = total if offset == len(chunks) - 1 else cursor + total * weight / total_weight
        entries.append(f"{index}\n{stamp(cursor)} --> {stamp(end)}\n{chunk}\n")
        cursor = end
        index += 1
    path.write_text("\n".join(entries), encoding="utf-8")


def render(images: list[Path], voice: Path, narration: str, output: Path, title: str = "") -> None:
    """Assemble short animated scene clips into a long-form Telugu video."""
    if not images:
        raise RuntimeError("At least one visual scene is required.")
    with tempfile.TemporaryDirectory(prefix="telugu-business-") as tmp:
        tmpdir = Path(tmp)
        voice_seconds = duration(voice)
        target_seconds = max(MIN_VIDEO_SECONDS, voice_seconds + 2.0)
        clips = []
        # Each Blender scene is a short moving shot. Repeat the sequence to cover
        # the full narration; vary the crop motion so repeated shots do not freeze.
        scene_seconds = 5.0
        for idx, source in enumerate(images, 1):
            clip = tmpdir / f"scene-{idx:02}.mp4"
            if source.suffix.lower() in (".mp4", ".mov", ".mkv"):
                ffmpeg([
                    "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(source),
                    "-t", f"{scene_seconds:.3f}", "-vf",
                    "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,fps=30,format=yuv420p",
                    "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-r", "30", str(clip),
                ])
            else:
                frames = int(scene_seconds * 30)
                direction = "1" if idx % 2 else "-1"
                ffmpeg([
                    "ffmpeg", "-y", "-loop", "1", "-i", str(source), "-t", f"{scene_seconds:.3f}",
                    "-vf",
                    "scale=900:1600:force_original_aspect_ratio=increase,crop=900:1600,"
                    f"zoompan=z='min(zoom+0.0012,1.12)':x='iw/2-(iw/zoom/2)+{direction}*on/8':"
                    f"y='ih/2-(ih/zoom/2)':d={frames}:s=720x1280:fps=30,format=yuv420p",
                    "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-r", "30", str(clip),
                ])
            clips.append(clip)

        # Repeat the animated sequence until the narration is covered.
        sequence = tmpdir / "sequence.txt"
        sequence.write_text("".join(f"file '{x.as_posix()}'\\n" for x in clips), encoding="utf-8")
        one_pass = tmpdir / "one-pass.mp4"
        ffmpeg(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(sequence),
                "-c", "copy", str(one_pass)])
        repeat_count = max(1, int(target_seconds // (scene_seconds * len(clips))) + 1)
        repeated = tmpdir / "repeated.mp4"
        ffmpeg(["ffmpeg", "-y", "-stream_loop", str(repeat_count - 1), "-i", str(one_pass),
                "-t", f"{target_seconds:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "22", "-pix_fmt", "yuv420p", str(repeated)])
        sub = tmpdir / "captions.srt"
        write_srt(narration, voice_seconds, sub)
        output.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg([
            "ffmpeg", "-y", "-i", str(repeated), "-i", str(voice),
            "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "22", "-r", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(output),
        ])
        output.with_suffix(".srt").write_text(sub.read_text(encoding="utf-8"), encoding="utf-8")

def caption_for(idea: dict, credits: list[dict]) -> str:
    sources = "\n".join(f"- {x['name']}: {x['url']}" for x in idea["sources"])
    visuals = "\n".join(
        f"- {x['file']} — {x['author']} — {x['license']} — {x['page_url']}" for x in credits
    )
    costs = "\n".join(f"- {x}" for x in idea["cost_breakdown"])
    steps = "\n".join(f"{i + 1}. {x}" for i, x in enumerate(idea["first_30_days"]))
    risks = "\n".join(f"- {x}" for x in idea["risks"])
    return (
        f"{idea['description']}\n\n"
        f"Business idea: {idea['business_name']}\n"
        f"New mechanism: {idea['innovation_mechanism']}\n"
        f"What existing options miss: {idea['what_existing_options_miss']}\n"
        f"Why customers return: {idea['repeat_customer_reason']}\n"
        f"Demand across the year: {idea['seasonality']}\n"
        f"Who it helps: {idea['target_customer']}\n"
        f"Problem: {idea['problem']}\n"
        f"Solution: {idea['solution']}\n"
        f"How a buyer uses it: {idea['how_customer_uses_it']}\n"
        f"Reusable vs used-up items: {idea['reusable_vs_consumable']}\n"
        f"Pricing and payment: {idea['pricing_and_payment']}\n"
        f"Nearby competitor check: {idea['nearby_competitor_check']}\n"
        f"Why different: {idea['why_different']}\n"
        f"Estimated startup budget: {idea['estimated_startup_budget']}\n"
        f"Cost breakdown:\n{costs}\n"
        f"How it earns: {idea['revenue_model']}\n"
        f"Example calculation: {idea['sample_monthly_calculation']}\n"
        "Important: the remainder after listed costs is not final profit. Also account for cleaning, damage/replacement, owner time and recovery of initial stock cost.\n"
        f"First 30 days:\n{steps}\n"
        f"First customers: {idea['customer_getting_plan']}\n"
        f"Risks:\n{risks}\n"
        f"Test before spending: {idea['test_before_spending']}\n\n"
        "Estimates are examples, not guaranteed income. Check local prices, demand and rules before investing.\n\n"
        f"Official references:\n{sources}\n\nVisual credits:\n{visuals}\n\n"
        "AI-generated Telugu narration with open-licensed visuals.\n"
        + " ".join(idea.get("hashtags", []))
    )



def publish_youtube(video: Path, idea: dict, caption: str) -> str:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        token=None, refresh_token=required("GOOGLE_REFRESH_TOKEN"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=required("GOOGLE_CLIENT_ID"),
        client_secret=required("GOOGLE_CLIENT_SECRET"),
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    privacy = os.getenv("YOUTUBE_PRIVACY_STATUS", "private").lower()
    if privacy not in {"private", "unlisted", "public"}:
        privacy = "private"
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    result = yt.videos().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": idea["title"][:100], "description": caption[:4900],
                "tags": ["Telugu Facts", "తెలుగు", "Science"], "categoryId": "27",
                "defaultLanguage": "te",
            },
            "status": {"privacyStatus": privacy},
        },
        media_body=media,
    ).execute()
    return f"https://www.youtube.com/watch?v={result['id']} ({privacy})"


def publish_instagram(video: Path, caption: str) -> str:
    import cloudinary
    import cloudinary.uploader

    cloudinary.config(secure=True)
    hosted = cloudinary.uploader.upload(str(video), resource_type="video", folder="telugu-facts")
    video_url = hosted.get("secure_url")
    if not video_url:
        raise RuntimeError("Cloudinary did not return a public video URL.")
    user_id, token = required("INSTAGRAM_USER_ID"), required("META_ACCESS_TOKEN")
    base = f"https://graph.facebook.com/{os.getenv('META_GRAPH_VERSION', 'v27.0')}"
    created = requests.post(
        f"{base}/{user_id}/media",
        data={"media_type": "REELS", "video_url": video_url, "caption": caption[:2200], "share_to_feed": "true", "access_token": token},
        timeout=60,
    )
    created.raise_for_status()
    container = created.json()["id"]
    for _ in range(36):
        status = requests.get(
            f"{base}/{container}", params={"fields": "status_code", "access_token": token}, timeout=30
        )
        status.raise_for_status()
        code = status.json().get("status_code", "IN_PROGRESS")
        if code == "FINISHED":
            break
        if code in {"ERROR", "EXPIRED"}:
            raise RuntimeError(f"Instagram processing failed: {code}")
        time.sleep(10)
    else:
        raise RuntimeError("Instagram processing timed out.")
    posted = requests.post(
        f"{base}/{user_id}/media_publish",
        data={"creation_id": container, "access_token": token},
        timeout=60,
    )
    posted.raise_for_status()
    return "Instagram media ID: " + posted.json()["id"]


def publish(video: Path, idea: dict, credits: list[dict]) -> list[str]:
    if os.getenv("AUTO_PUBLISH", "false").lower() != "true":
        return ["Draft only: AUTO_PUBLISH is false."]
    caption = caption_for(idea, credits)
    results = []
    if all(os.getenv(x) for x in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN")):
        try:
            results.append("YouTube: " + publish_youtube(video, idea, caption))
        except Exception as exc:
            log.exception("YouTube upload failed.")
            results.append(f"YouTube failed: {exc}")
    else:
        results.append("YouTube skipped: OAuth secrets missing.")
    if all(os.getenv(x) for x in ("CLOUDINARY_URL", "META_ACCESS_TOKEN", "INSTAGRAM_USER_ID")):
        try:
            results.append("Instagram: " + publish_instagram(video, caption))
        except Exception as exc:
            log.exception("Instagram upload failed.")
            results.append(f"Instagram failed: {exc}")
    else:
        results.append("Instagram skipped: Meta/Cloudinary secrets missing.")
    return results


def _font(size: int, bold: bool = False):
    candidates = (
        ["/usr/share/fonts/truetype/noto/NotoSansTelugu-Bold.ttf",
         "/usr/share/fonts/truetype/noto/NotoSansTelugu-Regular.ttf"]
        if bold else
        ["/usr/share/fonts/truetype/noto/NotoSansTelugu-Regular.ttf",
         "/usr/share/fonts/truetype/noto/NotoSansTelugu-Bold.ttf"]
    )
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size, layout_engine=ImageFont.Layout.RAQM)
    raise RuntimeError("Noto Sans Telugu font not found on the video runner.")


def _body_font(text: str, size: int, bold: bool = False):
    # Use a Latin font for English business names; Telugu Noto font lacks
    # some Latin glyphs and can otherwise display square tofu characters.
    if str(text).isascii():
        font_path = (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold else
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        )
        return ImageFont.truetype(font_path, size=size)
    return _font(size, bold=bold)


def _font_for_word(word: str, size: int, bold: bool = False):
    # Mixed Telugu/English text is drawn word-by-word with a font that has
    # the needed glyphs, avoiding empty square boxes for English terms.
    if re.search(r"[A-Za-z]", str(word)):
        path = (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold else
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        )
        return ImageFont.truetype(path, size=size)
    return _font(size, bold=bold)


def _wrap_mixed_text(draw, text: str, size: int, max_width: int,
                     bold: bool = False) -> list[str]:
    words = str(text).split()
    if not words:
        return [""]
    lines, current = [], []
    space_width = draw.textlength(" ", font=ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size=size
    ))
    for word in words:
        trial = current + [word]
        width = sum(
            draw.textlength(part, font=_font_for_word(part, size, bold=bold))
            for part in trial
        ) + space_width * max(0, len(trial) - 1)
        if current and width > max_width:
            lines.append(" ".join(current))
            current = [word]
        else:
            current = trial
    if current:
        lines.append(" ".join(current))
    return lines


def _draw_mixed_line(draw, text: str, x: int, y: int, size: int,
                     fill, bold: bool = False) -> None:
    space_font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size=size
    )
    space_width = draw.textlength(" ", font=space_font)
    cursor = x
    for word in str(text).split():
        font = _font_for_word(word, size, bold=bold)
        draw.text((cursor, y), word, font=font, fill=fill, stroke_width=0)
        cursor += draw.textlength(word, font=font) + space_width


def _wrap_text(draw, text: str, font, max_width: int) -> list[str]:
    words = str(text).split()
    if not words:
        return [""]
    lines, current = [], words[0]
    for word in words[1:]:
        trial = current + " " + word
        if draw.textlength(trial, font=font) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _draw_wrapped(draw, text: str, x: int, y: int, max_width: int,
                  font_size: int = 27, fill=(35, 45, 65), max_height: int = 290,
                  bold: bool = False) -> int:
    size = font_size
    while size >= 18:
        lines = _wrap_mixed_text(draw, text, size, max_width, bold=bold)
        line_height = size + 15
        if len(lines) * line_height <= max_height:
            break
        size -= 2
    else:
        size = 18
        lines = _wrap_mixed_text(draw, text, size, max_width, bold=bold)
        line_height = 33

    for line in lines:
        _draw_mixed_line(draw, line, x, y, size, fill, bold=bold)
        y += line_height
    return y


def create_business_slides(idea: dict, output_dir: Path) -> list[Path]:
    """Create original, business-specific infographic scenes; no unrelated stock photos."""
    output_dir.mkdir(parents=True, exist_ok=True)
    title = str(idea["title"])
    business = str(idea["business_name"])
    budget = str(idea["estimated_startup_budget"])

    scenes = [
        {
            "heading": "ఈ రోజు వ్యాపార ఆలోచన",
            "blocks": [
                ("వ్యాపారం పేరు", business),
                ("కొత్త ఆలోచన ఏమిటి?", idea["innovation_mechanism"]),
                ("ఏడాది పొడవునా పని ఉందా?", idea["seasonality"]),
                ("ఎంత డబ్బుతో మొదలు?", budget),
                ("గుర్తుంచుకోండి", "ముందు చిన్నగా పరీక్షించండి. కస్టమర్లు నచ్చితేనే పెద్దగా ప్రారంభించండి."),
            ],
        },
        {
            "heading": "ఎవరికి ఇది ఉపయోగపడుతుంది?",
            "blocks": [
                ("ఎవరికి ఉపయోగం?", idea["target_customer"]),
                ("వారి సమస్య", idea["problem"]),
                ("వారు ఎలా వాడతారు?", idea["how_customer_uses_it"]),
            ],
        },
        {
            "heading": "మన పరిష్కారం ఏమిటి?",
            "blocks": [
                ("మన ఐడియా", idea["solution"]),
                ("పాత పద్ధతిలో లోటు", idea["what_existing_options_miss"]),
                ("కొత్త పద్ధతి", idea["innovation_mechanism"]),
                ("ఇది ఎందుకు ప్రత్యేకం?", idea["why_different"]),
                ("తిరిగి ఇచ్చేవి / వాడి అయిపోయేవి", idea["reusable_vs_consumable"]),
            ],
        },
        {
            "heading": "ప్రారంభ ఖర్చు ఎంత?",
            "blocks": [
                ("మొత్తం అంచనా", budget),
                *[("ఖర్చు", item) for item in idea["cost_breakdown"]],
            ],
        },
        {
            "heading": "డబ్బు ఎలా వస్తుంది?",
            "blocks": [
                ("ధర, చెల్లింపు", idea["pricing_and_payment"]),
                ("ఎలా డబ్బు వస్తుంది?", idea["revenue_model"]),
                ("ఒక నెల లెక్క", idea["sample_monthly_calculation"]),
                ("జాగ్రత్త", "ఇది పూర్తి లాభం కాదు. శుభ్రపరచడం, మరమ్మత్తు, పని సమయం, మొదట కొన్న సరుకుల ఖర్చు కూడా తీసేయాలి."),
            ],
        },
        {
            "heading": "మొదటి 5 కస్టమర్లు",
            "blocks": [
                ("ఎక్కడ వెతకాలి?", idea["customer_getting_plan"]),
                ("పక్క వ్యాపారాలను ఎలా చూడాలి?", idea["nearby_competitor_check"]),
                ("చిన్న చిట్కా", "ముందుగా నమూనా చూపించండి. నచ్చితే ఆర్డర్ తీసుకోండి."),
            ],
        },
        {
            "heading": "మొదటి 30 రోజులు",
            "blocks": [
                (f"వారం {i + 1}", item)
                for i, item in enumerate(idea["first_30_days"])
            ],
        },
        {
            "heading": "ముందు పరీక్షించండి",
            "blocks": [
                ("పెట్టుబడి పెట్టే ముందు", idea["test_before_spending"]),
                *[("జాగ్రత్త", item) for item in idea["risks"]],
                ("ముఖ్య గమనిక", "ఖర్చులు, అమ్మకాలు ప్రాంతాన్ని బట్టి మారుతాయి. లాభం గ్యారెంటీ కాదు."),
            ],
        },
    ]

    # Render real procedural 3D scenes with Blender before adding readable Telugu overlays.
    blender_script = ROOT / "blender_business_visuals.py"
    blender_output = subprocess.run(
        ["blender", "-b", "--python", str(blender_script), "--", str(output_dir)],
        capture_output=True, text=True,
    )
    if blender_output.returncode:
        raise RuntimeError("Blender 3D rendering failed: " + (blender_output.stderr or blender_output.stdout)[-5000:])

    paths = []
    for index, scene in enumerate(scenes, 1):
        background_path = output_dir / f"3d-scene-{index:02}.png"
        if not background_path.exists():
            raise RuntimeError(f"Missing Blender render: {background_path}")
        image = Image.open(background_path).convert("RGB").resize((VIDEO_WIDTH, VIDEO_HEIGHT), Image.Resampling.LANCZOS)
        draw = ImageDraw.Draw(image)
        # Darken only the top/bottom safe zones so English title and footer remain legible.
        draw.rectangle((0, 0, VIDEO_WIDTH, 260), fill=(7, 16, 29))
        draw.rectangle((0, 1040, VIDEO_WIDTH, VIDEO_HEIGHT), fill=(7, 16, 29))
        draw.rounded_rectangle((42, 48, 678, 56), radius=4, fill=(64, 204, 175))
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18)
        english = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 23)
        draw.text((48, 83), "INDIA BUSINESS IDEA", font=english, fill=(125, 228, 205))
        draw.text((592, 86), f"{index:02}/08", font=small, fill=(205, 220, 239))

        hy = 145
        card_top = 285
        if index == 1:
            # The cover uses the actual English title in a clear, prominent line.
            title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 29)
            title_lines = _wrap_text(draw, title, title_font, 620)
            for line in title_lines[:3]:
                draw.text((48, hy), line, font=title_font, fill=(255, 255, 255))
                hy += 40
            hy += 8
            heading_font = _font(38, bold=True)
            card_top = max(365, hy + 58)
        else:
            heading_font = _font(43, bold=True)

        heading_lines = _wrap_text(draw, scene["heading"], heading_font, 620)
        for line in heading_lines[:2]:
            draw.text((48, hy), line, font=heading_font, fill=(255, 255, 255))
            hy += 58

        # Main information card leaves the bottom caption-safe region clear.
        card_bottom = 1030
        draw.rounded_rectangle(
            (32, card_top, 688, card_bottom),
            radius=30,
            fill=(245, 248, 252),
            outline=(185, 215, 228),
            width=2,
        )
        y = card_top + 28
        content_height = card_bottom - card_top - 48
        block_count = len(scene["blocks"])
        per_block = max(130, content_height // block_count)

        for block_index, (label, body) in enumerate(scene["blocks"]):
            remaining_blocks = block_count - block_index
            remaining_space = card_bottom - 28 - y
            block_height = max(105, min(per_block, remaining_space // max(1, remaining_blocks)))
            draw.rounded_rectangle((55, y + 4, 66, y + 35), radius=5, fill=(26, 151, 133))
            label_font = _font(25, bold=True)
            draw.text((84, y), str(label), font=label_font, fill=(22, 105, 105))
            y += 42
            body = str(body)
            y = _draw_wrapped(
                draw, body, 84, y, 550,
                font_size=26, fill=(32, 43, 61),
                max_height=max(62, block_height - 48), bold=False,
            )
            y += 16
            if block_index < block_count - 1:
                draw.line((78, min(y, card_bottom - 20), 642, min(y, card_bottom - 20)),
                          fill=(220, 229, 237), width=2)
                y += 15

        footer_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
        draw.text((48, 1070), "Simple Telugu • Realistic steps • Start small", font=footer_font,
                  fill=(178, 199, 221))
        draw.rounded_rectangle((48, 1112, 672, 1118), radius=3, fill=(64, 204, 175))
        path = output_dir / f"business-scene-{index:02}.jpg"
        image.save(path, quality=94, optimize=True)
        paths.append(path)

    return paths


def make_video(history: list[str]) -> tuple[str, dict]:
    idea = make_idea(history)
    date = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")
    path = OUTPUT / date / f"{date}-{slug(idea['topic'])}-{int(time.time())}.mp4"
    with tempfile.TemporaryDirectory(prefix="telugu-business-assets-") as tmp:
        tmpdir = Path(tmp)
        images = create_business_slides(idea, tmpdir)
        credits = []
        voice = tmpdir / "telugu-voice.mp3"
        asyncio.run(make_voice(idea["narration"], voice))
        render(images, voice, idea["narration"], path, idea["title"])
    publication = publish(path, idea, caption_for(idea, credits))
    business_fields = (
        "business_name", "innovation_mechanism", "what_existing_options_miss", "repeat_customer_reason",
        "target_customer", "problem", "solution", "how_customer_uses_it",
        "reusable_vs_consumable", "pricing_and_payment", "nearby_competitor_check",
        "seasonality", "why_different", "estimated_startup_budget", "cost_breakdown", "revenue_model",
        "sample_monthly_calculation", "first_30_days", "customer_getting_plan",
        "risks", "test_before_spending", "loopholes", "backstory", "failure_scenario",
    )
    metadata = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "topic": idea["topic"],
        "title": idea["title"],
        "description": idea["description"],
        "narration": idea["narration"],
        "business_plan": {key: idea[key] for key in business_fields},
        "fact_sources": idea["sources"],
        "visual_credits": credits,
        "video_duration_seconds": round(duration(path), 1),
        "video_resolution": "720x1280",
        "visual_style": "procedural Blender 3D scenes with PBR materials, Cycles reflections, volumetric lighting, depth of field and Telugu information overlays",
        "subtitle_file": str(path.with_suffix(".srt").relative_to(ROOT)),
        "voice": os.getenv("ELEVENLABS_VOICE_ID") and "ElevenLabs multilingual v2" or VOICE,
        "voice_provider": "ElevenLabs" if os.getenv("ELEVENLABS_API_KEY") and os.getenv("ELEVENLABS_VOICE_ID") else "Edge TTS fallback",
        "video_file": str(path.relative_to(ROOT)),
        "publication": publication,
    }
    path.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return idea["topic"], metadata



def main() -> None:
    required("GEMINI_API_KEY")
    count = max(1, min(int(os.getenv("VIDEO_COUNT", "1")), 3))
    history, videos = get_history(), []
    for n in range(1, count + 1):
        log.info("Creating video %s of %s", n, count)
        topic, metadata = make_video(history)
        history.append(topic)
        save_history(history)
        videos.append(metadata)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "latest-run.json").write_text(json.dumps(videos, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Finished creating %s video(s)", len(videos))


if __name__ == "__main__":
    main()
