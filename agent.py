# agent.py (v2 - NL intents + auto workflow)
import os, re, io, datetime as dt, asyncio
from typing import List
from dotenv import load_dotenv
import requests
from bs4 import BeautifulSoup
from apscheduler.schedulers.background import BackgroundScheduler
from telegram import Update, constants
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

load_dotenv()
BOT_TOKEN     = os.getenv("TELEGRAM_BOT_TOKEN")
OWNER_CHAT_ID = int(os.getenv("OWNER_CHAT_ID", "0"))
BRAND_URL     = os.getenv("BRAND_URL", "https://richesabode.com/")

# ----------------- Helpers -----------------
UA = {"User-Agent":"Mozilla/5.0 (compatible; SellOutAgent/2.0)"}

def fetch_html(url: str, timeout=20):
    try:
        r = requests.get(url, headers=UA, timeout=timeout)
        r.raise_for_status()
        return r.text
    except Exception as e:
        return f"__ERROR__ {e}"

def soup_text(soup):
    for bad in soup(["script","style","noscript"]): bad.extract()
    return " ".join(soup.get_text(separator=" ", strip=True).split())

def extract_ctas_and_nav(soup):
    ctas = []
    for tag in soup.find_all(["a","button"]):
        txt = (tag.get_text(" ", strip=True) or "").strip()
        if not txt or len(txt) > 60: 
            continue
        if any(k in txt.lower() for k in ["add to cart","buy","shop","sale","final","checkout","bag","cart","shop now","learn more","buy now","view","size","express","shipping"]):
            ctas.append(txt)
    navs = []
    for nav in soup.find_all(["nav","ul"]):
        items = [li.get_text(" ", strip=True) for li in nav.find_all("li")]
        items = [i for i in items if i and len(i) < 22]
        if len(items) >= 3: navs.extend(items[:8])
    return sorted(set(ctas))[:30], sorted(set(navs))[:30]

def detect_sale_signals(text_all):
    import re
    tx = text_all.lower()
    return {
        "sale_words": any(k in tx for k in ["sale","final","clearance","last","outlet"]),
        "shipping_msg": "shipping" in tx,
        "free_shipping": ("free shipping" in tx) or ("free express shipping" in tx),
        "pricing_anchors": bool(re.search(r"\bwas\b.*\bnow\b|\d+%\s*off", tx))
    }

def quick_site_audit(url: str):
    html = fetch_html(url)
    if html.startswith("__ERROR__"): return {"error": html}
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
            findings.append("Tone is premium; add discreet urgency to match sell‑out goal.")
    else:
        findings.append("No clear H1 on homepage; add premium+urgency headline.")
    if not signals["sale_words"]:
        findings.append("No SALE/CLEARANCE wording. Add “SALE / FINAL FEW” to top nav + hero banner to /sale.")
    if not signals["pricing_anchors"]:
        findings.append("No Was/Now or %OFF. Add price anchoring on PDPs and collection cards.")
    if not signals["free_shipping"]:
        findings.append("No ‘FREE EXPRESS SHIPPING’ detected. Surface in top bar and below Add to Cart.")
    if ctas: findings.append("Detected CTA/microcopy: " + ", ".join(ctas[:8]) + ".")
    if navs: findings.append("Navigation hints: " + ", ".join(navs[:8]) + ".")
    exact_changes = [
        {"location":"Top bar","current":"e.g., FREE SHIPPING ON ORDERS ABOVE 300€","replace":"FREE EXPRESS SHIPPING ON ALL ORDERS"},
        {"location":"Top nav","current":"(no SALE link)","replace":"Add ‘SALE / FINAL FEW’ linking to /sale"},
        {"location":"Homepage hero","current":"Timeless Sportswear (example)","replace":"Final Few — Up to 40% Off Our Signature Activewear"},
        {"location":"PDP pricing","current":"Regular price only","replace":"Show ‘Was/Now’ and %OFF; add ‘Final few’ on low stock"},
        {"location":"PDP CTA (mobile)","current":"CTA below fold","replace":"Move ‘Add to Cart’ above the fold"}
    ]
    return {"findings":findings,"ctas":ctas,"navs":navs,"exact_changes":exact_changes}

# ---------- Simple NL intent detection ----------
INTENTS = {
    "intake": ["review website","audit","intake","analyze site","website analysis","site analysis"],
    "launch": ["launch","generate ads","create ads","ads","start launch"],
    "momentum": ["momentum","iterate","new angles"],
    "finalpush": ["final push","last chance","last call","final"],
    "set_discount": ["discount","% off"],
    "set_drive": ["drive","folder","images"],
    "add_influencer": ["influencer","instagram"]
}

def detect_intent(text: str):
    t = text.lower().strip()
    for intent, keys in INTENTS.items():
        for k in keys:
            if k in t:
                return intent
    return "help"

def extract_urls(text: str):
    import re
    return re.findall(r'(https?://\S+)', text or "")

def extract_discount(text: str) -> str:
    import re
    m = re.search(r'(\d{1,2})\s*%|\bup to\s*\d{1,2}\s*%.*off', text.lower())
    if m:
        pct = m.group(1) if m.group(1) else None
        if pct: return f"Up to {pct}% Off"
    if "free shipping" in text.lower(): return "Free Shipping"
    return ""

# ---------- Ads generator ----------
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
        "feed": {"headline":base_head,"primary_text_soft":f"{soft} {angleA[0]} — {angleA[1]}",
                 "primary_text_strong":f"{strong} {angleB[0]} — {angleB[1]}","description":desc,
                 "cta":cta,"suggested_images":imgs,"AB":[{"variant":"A","headline":base_head,"primary":soft,"cta":cta},
                                                         {"variant":"B","headline":f"{discount_ceiling} — Last Chance","primary":strong,"cta":cta}]},
        "stories": {"headline":base_head,"primary_text_soft":soft,"primary_text_strong":strong,"cta":cta,
                    "suggested_images":imgs,"AB":[{"variant":"A","overlay":"Final Few","cta":cta},
                                                  {"variant":"B","overlay":"Ends Soon","cta":cta}]}
    }

# ---------- Global state ----------
STATE = {
    "drive_link": None,
    "images_df": None,
    "influencers": [],
    "discount_ceiling": "Up to 40% Off",
    "priority_markets": ["Miami/US","Nordics (SE/NO/DK/FI)"],
    "auto_started": False
}

# ---------- Core flows ----------
async def do_intake(context, chat_id, brand_url=None):
    brand_url = brand_url or BRAND_URL
    audit = quick_site_audit(brand_url)
    if "error" in audit:
        await context.bot.send_message(chat_id, f"Site fetch error: {audit['error']}")
        return
    findings = "\n• " + "\n• ".join(audit["findings"])
    changes  = "\n".join([f"- [{c['location']}] “{c['current']}” → “{c['replace']}”" for c in audit["exact_changes"]])
    await context.bot.send_message(chat_id, f"Website Findings — Exact Copy/UX Changes\n{findings}\n\nExact changes:\n{changes}")
    await context.bot.send_message(chat_id,
        "Next: share your Drive folder (anyone-with-link can view) or upload CSV (filename,description).\n"
        "Also tell me your discount ceiling (e.g., ‘Up to 50% Off’) and priority markets.\n"
        "Say ‘generate ads’ when ready to produce Launch Feed/Stories with A/B variants.")

async def do_launch(context, chat_id):
    if STATE["images_df"] is not None and "filename" in STATE["images_df"].columns:
        imgs = STATE["images_df"]["filename"].tolist()
    else:
        imgs = []
    packs = [ads_for_market(m, STATE["discount_ceiling"], imgs) for m in STATE["priority_markets"]]
    for p in packs:
        m = p["market"]; f=p["feed"]; s=p["stories"]
        txt = (f"*Launch — {m}*\n"
               f"*Feed*\nHeadline: {f['headline']}\nSoft: {f['primary_text_soft']}\nStrong: {f['primary_text_strong']}\nDesc: {f['description']}\nCTA: {f['cta']}\nImages: {f['suggested_images']}\nA/B: {f['AB']}\n\n"
               f"*Stories*\nHeadline: {s['headline']}\nSoft: {s['primary_text_soft']}\nStrong: {s['primary_text_strong']}\nCTA: {s['cta']}\nImages: {s['suggested_images']}\nA/B: {s['AB']}")
        await context.bot.send_message(chat_id, txt, parse_mode=constants.ParseMode.MARKDOWN)

# ---------- Telegram handlers ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Hi! I’ll begin with a website audit and then ask for images/markets to generate your ads. "
        "You can type natural messages like ‘review website’, ‘set discount to 50%’, ‘drive: <link>’, ‘generate ads’."
    )
    if not STATE["auto_started"]:
        STATE["auto_started"] = True
        await do_intake(context, update.effective_chat.id, BRAND_URL)

async def drive_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.args:
        STATE["drive_link"] = context.args[0]
        await update.message.reply_text(f"Drive link saved: {STATE['drive_link']}")
    else:
        await update.message.reply_text("Usage: /drive <google-drive-link>")

async def discount_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = " ".join(context.args).strip()
    if not txt:
        await update.message.reply_text("Usage: /discount <text>  e.g., /discount Up to 50% Off"); return
    STATE["discount_ceiling"] = txt
    await update.message.reply_text(f"Discount ceiling set to: {txt}")

async def influencer_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /influencer <instagram-url>"); return
    url = context.args[0]; STATE["influencers"].append(url)
    await update.message.reply_text(f"Influencer added: {url}")

async def intake_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await do_intake(context, update.effective_chat.id, BRAND_URL)

async def launch_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await do_launch(context, update.effective_chat.id)

async def doc_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.document: return
    file = await update.message.document.get_file()
    b = await file.download_as_bytearray()
    try:
        import pandas as pd
        df = pd.read_csv(io.BytesIO(bytes(b)))
        if "filename" not in [c.lower() for c in df.columns]:
            await update.message.reply_text("CSV must contain a 'filename' column."); return
        df.columns = [c.lower() for c in df.columns]
        STATE["images_df"] = df
        await update.message.reply_text(f"Images CSV loaded with {len(df)} rows.")
    except Exception as e:
        await update.message.reply_text(f"CSV parse error: {e}")

async def nl_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    intent = detect_intent(text)
    urls = extract_urls(text)
    if intent == "set_drive" and urls:
        STATE["drive_link"] = urls[0]
        await update.message.reply_text(f"Drive link saved: {STATE['drive_link']}")
        return
    if intent == "set_discount":
        val = extract_discount(text)
        if val:
            STATE["discount_ceiling"] = val
            await update.message.reply_text(f"Discount ceiling set to: {val}")
            return
    if intent == "add_influencer" and urls:
        STATE["influencers"].extend(urls)
        await update.message.reply_text(f"Influencer(s) added: {', '.join(urls)}")
        return
    if intent == "intake":
        await do_intake(context, update.effective_chat.id, BRAND_URL); return
    if intent == "launch":
        await do_launch(context, update.effective_chat.id); return
    if intent == "momentum":
        await update.message.reply_text("Momentum: iterate winners, add bundles (2 items → extra 10%), retargeting, localized copy."); return
    if intent == "finalpush":
        await update.message.reply_text("Final Push: ‘Final few’, last sizes/colors, end‑date messaging, countdown overlays, cart‑abandon retargeting."); return
    await update.message.reply_text(
        "Try natural phrases like:\n"
        "• review website / audit / intake\n"
        "• drive: <link> (or upload CSV)\n"
        "• set discount to 50%\n"
        "• add influencer https://instagram.com/...\n"
        "• generate ads / launch / final push"
    )

scheduler = BackgroundScheduler()

async def scheduled_checkin(app: Application):
    msg = ("Optimization check‑in:\n"
           "• New angles: Archive Clearance; Founder Capsule; Sustainability Move\n"
           "• Headlines: ‘Final Few — Up to 40% Off’; ‘Last Chance — Signature Activewear’\n"
           "• Primary ideas: premium materials; fit/comfort; limited colors")
    try:
        if OWNER_CHAT_ID:
            await app.bot.send_message(chat_id=OWNER_CHAT_ID, text=msg)
    except Exception:
        pass

def start_scheduler(app: Application):
    scheduler.add_job(lambda: app.create_task(scheduled_checkin(app)),
                      "interval", days=3, next_run_time=dt.datetime.now()+dt.timedelta(minutes=1))
    scheduler.start()

def main():
    if not BOT_TOKEN:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN in .env")
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("intake", intake_cmd))
    app.add_handler(CommandHandler("drive", drive_cmd))
    app.add_handler(CommandHandler("discount", discount_cmd))
    app.add_handler(CommandHandler("influencer", influencer_cmd))
    app.add_handler(CommandHandler("launch", launch_cmd))
    app.add_handler(MessageHandler(filters.Document.FileExtension("csv"), doc_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, nl_handler))
    start_scheduler(app)
    app.run_polling(close_loop=False)

if __name__ == "__main__":
    main()
