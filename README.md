# QUREO Telegram Bot

بوت تيليجرام: الطالب يبعت Login ID والباسورد، البوت يمسح الرسالة ويحل المنصة
خطوة بخطوة ويرجع بالنتيجة.

## التشغيل

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium --with-deps
cp .env.example .env        # حط BOT_TOKEN و GEMINI_API_KEY
python bot.py
```

على Railway: اربط الريبو، وهو هيبني بـ Dockerfile لوحده.
ضيف متغيرات: BOT_TOKEN، GEMINI_API_KEY.

## الأمان

1. الطالب يبعت `123456789 كلمة_السر` في رسالة واحدة.
2. البوت يمسح الرسالة فوراً.
3. الباسورد في الذاكرة بس طول الحل.

## أوامر البوت

- `/start` شرح الاستخدام
- `/stop` إيقاف الحل الجاري
