"""
بوت تيليجرام لحل منصة QUREO تلقائياً.

الطالب يبعت رسالة فيها: Login ID ثم الباسورد (في رسالة واحدة).
البوت يمسح الرسالة فوراً، يسجّل الدخول في متصفح حقيقي، ويحل الأسئلة والتمارين
خطوة بخطوة بموديل رؤية، ويرجع بالنتيجة.

التشغيل:
    pip install -r requirements.txt
    playwright install chromium
    cp .env.example .env     # حط BOT_TOKEN و GEMINI_API_KEY
    python bot.py

أمان:
- الباسورد بيتستخدم في الذاكرة بس، ومش بيتكتب على القرص ولا في اللوجز.
- رسالة الباسورد بتتمسح من الشات فوراً بعد قراءتها.
- الأفضل إنك تغيّر باسورد الحساب بعد الحل.
"""
from __future__ import annotations

import io
import os
import threading
import time
from typing import Literal

import requests
from dotenv import load_dotenv
from google import genai
from PIL import Image
from pydantic import BaseModel
from playwright.sync_api import sync_playwright

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN", "").strip()
API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
HEADLESS = os.getenv("HEADLESS", "true").lower() != "false"
MAX_STEPS = int(os.getenv("MAX_STEPS", "260"))
STEP_PAUSE = float(os.getenv("STEP_PAUSE", "2.0"))
LOGIN_URL = os.getenv("LOGIN_URL", "https://me-portal.qureo.education")
VIEWPORT = {"width": 1280, "height": 720}
API = f"https://api.telegram.org/bot{TOKEN}"

client = genai.Client(api_key=API_KEY) if API_KEY else None

STOP_FLAGS: dict[int, threading.Event] = {}
BUSY: set[int] = set()
LOCK = threading.Lock()


# ---------------------------------------------------------------- telegram
def tg(method: str, **kwargs):
    try:
        return requests.post(f"{API}/{method}", json=kwargs, timeout=40).json()
    except Exception:
        return {"ok": False}


def say(chat_id: int, text: str) -> None:
    tg("sendMessage", chat_id=chat_id, text=text[:4000])


def delete_message(chat_id: int, message_id: int) -> None:
    tg("deleteMessage", chat_id=chat_id, message_id=message_id)


# ---------------------------------------------------------------- vision
class Step(BaseModel):
    detected_track: str
    action: Literal["click", "type_code", "wait", "done"]
    x: int
    y: int
    code: str
    description: str


PROMPT = """أنت خبير في منصة QUREO التعليمية المصرية وتحل اختباراتها.
الصورة من شاشة 1280x720. حدد المسار (الصف الأول الثانوي / الثاني الثانوي / الثقافة المالية) من الصفحة.

اختر خطوة واحدة فقط:
- "click": اضغط على زر ظاهر (التالي، متابعة، ابدأ، دخول الدرس، خيار إجابة، تحقق، تشغيل الكود، إنهاء).
- "type_code": لو فيه محرر أكواد أو خانة إجابة كتابية، حدد إحداثيات منتصفها واكتب الحل الصحيح كامل في code.
- "wait": الصفحة لسه بتحمل.
- "done": مفيش خطوة متاحة أو المستوى خلص بالكامل.

قواعد:
- الإحداثيات داخل العنصر بالظبط (مركزه).
- في الاختيار من متعدد اختر الإجابة الصحيحة فعلياً وحدد إحداثياتها.
- description جملة قصيرة بالعربي توضح الخطوة.
"""


def analyze(raw_jpeg: bytes) -> Step:
    img = Image.open(io.BytesIO(raw_jpeg))
    res = client.models.generate_content(
        model=MODEL,
        contents=[img, PROMPT],
        config={
            "response_mime_type": "application/json",
            "response_schema": Step,
            "temperature": 0.1,
        },
    )
    return Step.model_validate_json(res.text)


def login(page, login_id: str, password: str) -> None:
    page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=45_000)
    time.sleep(1.5)

    # البوابة فيها اختيار "Go to Learning Login"
    try:
        btn = page.get_by_text("Go to Learning Login", exact=False)
        if btn.count() > 0 and btn.first.is_visible():
            btn.first.click()
            page.wait_for_load_state("domcontentloaded", timeout=20_000)
            time.sleep(1.5)
    except Exception:
        pass

    if "/login" not in page.url:
        page.goto(LOGIN_URL.rstrip("/") + "/login", wait_until="domcontentloaded", timeout=45_000)
        time.sleep(1.5)

    fields = page.locator("input:visible")
    if fields.count() < 2:
        raise RuntimeError("فورم الدخول مش ظاهر — يمكن المنصة مغيّرة شكلها")
    fields.nth(0).fill(login_id)
    fields.nth(1).fill(password)
    page.keyboard.press("Enter")
    try:
        page.wait_for_load_state("networkidle", timeout=25_000)
    except Exception:
        pass
    time.sleep(2)


# ---------------------------------------------------------------- solving
def solve(chat_id: int, login_id: str, password: str) -> str:
    stop = STOP_FLAGS.setdefault(chat_id, threading.Event())
    stop.clear()
    steps = 0
    last_note = ""

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=HEADLESS, args=["--no-sandbox"])
            context = browser.new_context(viewport=VIEWPORT, locale="ar-EG")
            page = context.new_page()
            page.set_default_timeout(25_000)

            login(page, login_id, password)

            while not stop.is_set() and steps < MAX_STEPS:
                steps += 1
                raw = page.screenshot(type="jpeg", quality=65)
                step = analyze(raw)
                last_note = step.description or step.action

                if step.action == "done":
                    break
                if step.action == "click":
                    page.mouse.click(step.x, step.y)
                elif step.action == "type_code":
                    page.mouse.click(step.x, step.y)
                    time.sleep(0.3)
                    page.keyboard.press("Control+A")
                    page.keyboard.press("Backspace")
                    page.keyboard.type(step.code, delay=15)
                else:
                    time.sleep(2)

                try:
                    page.wait_for_load_state("networkidle", timeout=8_000)
                except Exception:
                    pass
                time.sleep(STEP_PAUSE)

                if steps % 15 == 0:
                    say(chat_id, f"… لسه شغال ({steps} خطوة)")

            context.close()
            browser.close()
    except Exception as exc:  # noqa: BLE001
        return f"وقفت بسبب خطأ: {str(exc).splitlines()[0][:200]}"
    finally:
        password = ""

    if stop.is_set():
        return f"اتوقف بأمرك عند الخطوة {steps}."
    if steps >= MAX_STEPS:
        return f"وقفت عند الحد الأقصى للخطوات ({MAX_STEPS}). آخر خطوة: {last_note}"
    return f"خلصت ✅ ({steps} خطوة). آخر خطوة: {last_note}"


# ---------------------------------------------------------------- handlers
def on_message(msg: dict) -> None:
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    mid = msg["message_id"]

    if chat_id != msg["from"]["id"]:
        return  # يعمل في الخاص بس

    if text.startswith("/start") or text.startswith("/help"):
        say(
            chat_id,
            "ابعت Login ID والباسورد في رسالة واحدة، مثال:\n"
            "123456789 كلمة_السر\n\n"
            "الرسالة هتتمسح على طول، والحل يبدأ لوحده.\n"
            "/stop لإيقاف الحل.",
        )
        return

    if text.startswith("/stop"):
        ev = STOP_FLAGS.get(chat_id)
        if ev:
            ev.set()
            say(chat_id, "هقف بعد الخطوة الحالية.")
        else:
            say(chat_id, "مفيش حل شغال.")
        return

    with LOCK:
        if chat_id in BUSY:
            say(chat_id, "لسه فيه حل شغال — استنى أو ابعت /stop.")
            return
        BUSY.add(chat_id)

    parts = text.split()
    if len(parts) < 2:
        with LOCK:
            BUSY.discard(chat_id)
        say(chat_id, "محتاج Login ID وباسورد مع بعض في رسالة واحدة.")
        return

    login_id, password = parts[0], parts[1]
    delete_message(chat_id, mid)  # امسح رسالة الباسورد فوراً
    say(chat_id, f"بدأت على الحساب {login_id}… هبعتلك أول ما أخلص.")

    def runner() -> None:
        try:
            result = solve(chat_id, login_id, password)
            say(chat_id, result)
        finally:
            password = ""
            with LOCK:
                BUSY.discard(chat_id)

    threading.Thread(target=runner, daemon=True).start()


def main() -> None:
    if not TOKEN or not API_KEY:
        raise SystemExit("حط BOT_TOKEN و GEMINI_API_KEY في .env")

    me = tg("getMe")
    print("Bot:", me.get("result", {}).get("username"))
    offset = 0
    while True:
        try:
            r = requests.get(
                f"{API}/getUpdates",
                params={"offset": offset, "timeout": 30},
                timeout=45,
            ).json()
            for upd in r.get("result", []):
                offset = upd["update_id"] + 1
                if "message" in upd:
                    on_message(upd["message"])
        except Exception as exc:  # noqa: BLE001
            print("poll error:", exc)
            time.sleep(3)


if __name__ == "__main__":
    main()
