# agent.py
import os, re, io, datetime as dt
from dotenv import load_dotenv
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup
from apscheduler.schedulers.background import BackgroundScheduler
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, constants
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

load_dotenv()
BOT_TOKEN     = os.getenv("TELEGRAM_BOT_TOKEN")
OWNER_CHAT_ID = int(os.getenv("OWNER_CHAT_ID", "0"))
BRAND_URL     = os.getenv("BRAND_URL", "https://example.com/")

# ---------- Helpers ----------
def fetch_html(url: str, timeout=20):
    try:
        hdrs = {"User-Agent":"Mozilla/5.0 (compatible; SellOutAgent/1.0)"}
        r = requests.get(url, headers=hdrs, timeout=timeout)
        r.raise_for_status()
        return r.text
    except Exception as e:
        return f"__ERROR__ {e}"

def soup_text(soup):
    # Texto legível, remove scripts/styles
    for bad in soup(["script","style","noscript"]): 
        bad.extract()
    return " ".join(soup.get_text(separator=" ", strip=True).split())

def extract_ctas_and_nav(soup):
    ctas = []
    for tag in soup.find_all(["a","button"]):
        txt = (tag.get_text(" ", strip=True) or "").strip()
        if not txt: 
            continue
        if len(txt) > 60: 
            continue
        if any(k in txt.lower() for k in [
            "add to cart","buy","shop","sale","final","checkout","bag","cart",
            "shop now","learn more","buy now","view","size","express","shipping"
        ]):
            ctas.append(txt)
    navs = []
    for nav in soup.find_all(["nav","ul"]):
        items = [li.get_text(" ", strip=True) for li in nav.find_all("li")]
        items = [i for i in items if i and len(i) < 22]
        if len(items) >= 3:
            navs.extend(items[:8])
    return sorted(set(ctas))[:30], sorted(set(navs))[:30]

def detect_sale_signals(text_all):
    tx = text_all.lower()
    has_sale = any(k in tx for k in ["sale", "final", "clearance", "last", "outlet"])
    has_shipping = "shipping" in tx
    has_free_shipping = "free shipping" in tx or "free express shipping" in tx
    pricing_patterns = bool(re.search(r"\bwas\b.*\bnow\b|\d+%\s*off", tx))
    return {
        "sale_words": has_sale,
        "shipping_msg": has_shipping,
        "free_shipping": has_free_shipping,
        "pricing_anchors": pricing_patterns
    }

def quick_site_audit(url: str):
    html = fetch_html(url)
    if html.startswith("__ERROR__"):
        return {"error": html}
    soup = BeautifulSoup(html, "lxml")
    text_all = soup_text(soup)
    ctas, navs = extract_ctas_and_nav(soup)
    signals = detect_sale_signals(text_all)

    findings = []
    h1 = soup.find("h1")
    headline = h1.get_text(" ", strip=True) if h1 else ""
    if headline:
        findings.append(f"Homepage headline detected: “{headline}”.")
        if any(w in headline.lower() for w in ["timeless","elegant","durable"]) and not signals["sale_words"]:
            findings.append("Tone is premium; consider adding discreet urgency to match sell-out goal.")
    else:
        findings.append("No obvious H1 headline detected on homepage; add a premium+urgency headline.")

    if not signals["sale_words"]:
        findings.append("No clear SALE/CLEARANCE wording visible. Add a ‘SALE / FINAL FEW’ entry in top nav and a hero banner linking to /sale.")
    if not signals["pricing_anchors"]:
        findings.append("No “Was/Now” or %OFF detected in copy. Add price anchoring on PDPs and collection cards.")
    if not signals["free_shipping"]:
        findings.append("No ‘FREE EXPRESS SHIPPING’ detected. Surface shipping message in top bar and below Add to Cart.")

    if ctas:
        findings.append(f"Detected CTA/microcopy samples: {', '.join(ctas[:8])}.")
    else:
        findings.append("No obvious high-intent CTAs found. Ensure prominent ‘Add to Cart’, ‘Shop Now’, ‘View Details’ above the fold on mobile.")

    if navs:
        findings.append(f"Navigation hints: {', '.join(navs[:8])}.")

    exact_changes = [
        {"location":"Top bar", "current":"e.g., FREE SHIPPING ON ORDERS ABOVE 300€", 
         "replace":"FREE EXPRESS SHIPPING ON ALL ORDERS"},
        {"location":"Top nav", "current":"(no SALE link)", 
         "replace":"Add ‘SALE / FINAL FEW’ linking to /sale"},
        {"location":"Homepage hero", "current":"Timeless Sportswear (example)", 
         "replace":"Final Few — Up to 40% Off Our Signature Activewear"},
        {"location":"PDP pricing", "current":"Regular price only", 
         "replace":"Show ‘Was/Now’ and %OFF; add ‘Final few’ when stock low"},
        {"location":"PDP CTA (mobile)", "current":"CTA below fold", 
         "replace":"Move ‘Add to Cart’ above the fold"}
    ]
    return {
        "findings": findings,
        "ctas": ctas,
        "navs": navs,
        "exact_changes": exact_changes
    }

def parse_csv_bytes(file_bytes: bytes):
    import pandas as pd
    df = pd.read_csv(io.BytesIO(file_bytes))
    cols = [c.lower() for c in df.columns]
    if "filename" not in cols:
        raise ValueError("CSV must contain a 'filename' column.")
    df.columns = [c.lower() for c in df.columns]
    return df

# ---------- Ads generator (ethical, premium tone) ----------
ETHICAL_ANGLES = [
    ("Archive Clearance", "Final pieces from our archive, limited sizes."),
    ("Founder Capsule", "Signature styles from our latest production run."),
    ("Sustainability Move", "Reducing inventory to avoid waste."),
    ("Friends & Family", "Private pricing for our community."),
    ("Celebrity Capsule", "Limited selection inspired by our influencer shoots.")
]

def ads_for_market(market_label, discount_ceiling="Up to 40% Off", image_names=None):
    image_names = image_names or []
    base_head = f"Final Few — {discount_ceiling}"
    soft = "Timeless comfort, modern lines. When they’re gone, they’re gone."
    strong = "Last pieces. Limited sizes. Secure yours today."
    desc = "Signature activewear, designed to live beautifully."
    cta  = "Shop Now"

    angleA, angleB = ETHICAL_ANGLES[0], ETHICAL_ANGLES[2]
    imgs = ", ".join(image_names[:3]) if image_names else "Use influencer hero imagery"

    return {
        "market": market_label,
        "feed": {
            "headline": base_head,
            "primary_text_soft": f"{soft} {angleA[0]} — {angleA[1]}",
            "primary_text_strong": f"{strong} {angleB[0]} — {angleB[1]}",
            "description": desc,
            "cta": cta,
            "suggested_images": imgs,
            "AB": [
                {"variant":"A", "headline":base_head, "primary":soft, "cta":cta},
                {"variant":"B", "headline":f"{discount_ceiling} — Last Chance", "primary":strong, "cta":cta}
            ]
        },
        "stories": {
            "headline": base_head,
            "primary_text_soft": f"{soft}",
            "primary_text_strong": f"{strong}",
            "cta": cta,
            "suggested_images": imgs,
            "AB": [
                {"variant":"A", "overlay":"Final Few", "cta":cta},
                {"variant":"B", "overlay":"Ends Soon", "cta":cta}
            ]
        }
    }

# ---------- Telegram Bot ----------
STATE = {
    "drive_link": None,
    "images_df": None,  # DataFrame with filename/description
    "influencers": [],  # list of URLs
    "discount_ceiling": "Up to 40% Off",
    "priority_markets": ["Miami/US","Nordics (SE/NO/DK/FI)"]
}

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Hi! I’ll run Phase 0 now — website audit + influencer scan.\n"
        "Optionally, send /drive <link> (Google Drive folder, anyone-with-link can view) or upload a CSV (filename,description)."
    )

async def intake(update: Update, context: ContextTypes.DEFAULT_TYPE):
    audit = quick_site_audit(BRAND_URL)
    if "error" in audit:
        await update.message.reply_text(f"Site fetch error: {audit['error']}")
        return
    findings = "\n• " + "\n• ".join(audit["findings"])
    changes  = "\n".join([f"- [{c['location']}] “{c['current']}” → “{c['replace']}”" for c in audit["exact_changes"]])
    await update.message.reply_text(
        f"Website Findings — Exact Copy/UX Changes\n{findings}\n\nExact changes:\n{changes}",
        disable_web_page_preview=True
    )
    await update.message.reply_text(
        "Blocking questions:\n"
        "1) Max discount ceiling (e.g., up to 40–50%)?\n"
        "2) Priority SKUs/sizes/colors to clear first?\n"
        "3) Markets to start this week (Miami/US, Nordics)?\n"
        "4) Drive link or CSV for images?\n"
        "Reply here, then use /launch to generate ads."
    )

async def set_drive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.args:
        STATE["drive_link"] = context.args[0]
        await update.message.reply_text(f"Drive link saved: {STATE['drive_link']}")
    else:
        await update.message.reply_text("Usage: /drive <google-drive-link>")

async def set_discount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = " ".join(context.args).strip()
    if not txt:
        await update.message.reply_text("Usage: /discount <text>  e.g., /discount Up to 50% Off")
        return
    STATE["discount_ceiling"] = txt
    await update.message.reply_text(f"Discount ceiling set to: {txt}")

async def add_influencer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /influencer <instagram-profile-url>")
        return
    url = context.args[0]
    STATE["influencers"].append(url)
    await update.message.reply_text(f"Influencer added: {url}")

async def doc_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.document:
        return
    file = await update.message.document.get_file()
    b = await file.download_as_bytearray()
    try:
        df = parse_csv_bytes(bytes(b))
        STATE["images_df"] = df
        await update.message.reply_text(f"Images CSV loaded with {len(df)} rows.")
    except Exception as e:
        await update.message.reply_text(f"CSV parse error: {e}")

async def launch(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if STATE["images_df"] is not None and "filename" in STATE["images_df"].columns:
        imgs = STATE["images_df"]["filename"].tolist()
    else:
        imgs = []
    discount = STATE["discount_ceiling"]
    markets = STATE["priority_markets"]

    packs = []
    for m in markets:
        packs.append(ads_for_market(m, discount, imgs))

    for pack in packs:
        m = pack["market"]
        feed = pack["feed"]; stories = pack["stories"]
        txt = (
            f"*Launch — {m}*\n"
            f"*Feed*\nHeadline: {feed['headline']}\n"
            f"Primary (soft): {feed['primary_text_soft']}\n"
            f"Primary (strong): {feed['primary_text_strong']}\n"
            f"Desc: {feed['description']}\nCTA: {feed['cta']}\n"
            f"Images: {feed['suggested_images']}\nA/B: {feed['AB']}\n\n"
            f"*Stories*\nHeadline: {stories['headline']}\n"
            f"Soft: {stories['primary_text_soft']}\nStrong: {stories['primary_text_strong']}\n"
            f"CTA: {stories['cta']}\nImages: {stories['suggested_images']}\nA/B: {stories['AB']}\n"
        )
        await update.message.reply_text(txt, parse_mode=constants.ParseMode.MARKDOWN)

async def momentum(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Momentum phase: iterate winners, add bundles (e.g., 2 items → extra 10%), retargeting + localized copy."
    )

async def finalpush(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Final Push: ‘Final few’, last sizes/colors, end-date messaging, countdown overlays, cart-abandon retargeting."
    )

# ---------- Scheduler for check-ins ----------
scheduler = BackgroundScheduler()

async def scheduled_checkin(app: Application):
    msg = (
        "Optimization check-in:\n"
        "• New angles to test: Archive Clearance; Founder Capsule; Sustainability Move\n"
        "• Fresh headlines: ‘Final Few — Up to 40% Off’; ‘Last Chance — Signature Activewear’; ‘Ends Soon — Limited Sizes’\n"
        "• Primary ideas: premium materials; fit/comfort; limited colors\n"
        "Reply “approve 1/2/3” and I’ll expand into ready-to-paste ad sets."
    )
    try:
        await app.bot.send_message(chat_id=OWNER_CHAT_ID, text=msg)
    except Exception:
        pass

def start_scheduler(app: Application):
    scheduler.add_job(
        lambda: app.create_task(scheduled_checkin(app)),
        "interval", days=3, next_run_time=dt.datetime.now()+dt.timedelta(seconds=10)
    )
    scheduler.start()

# ---------- Main ----------
def main():
    if not BOT_TOKEN:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN in .env")
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("intake", intake))
    app.add_handler(CommandHandler("drive", set_drive))
    app.add_handler(CommandHandler("discount", set_discount))
    app.add_handler(CommandHandler("influencer", add_influencer))
    app.add_handler(CommandHandler("launch", launch))
    app.add_handler(CommandHandler("momentum", momentum))
    app.add_handler(CommandHandler("finalpush", finalpush))
    app.add_handler(MessageHandler(filters.Document.FileExtension("csv"), doc_handler))

    start_scheduler(app)
    app.run_polling(close_loop=False)

if __name__ == "__main__":
    main()
