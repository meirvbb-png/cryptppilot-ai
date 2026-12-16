# CoinPilot — חדר הסוכנים החי (עצמאי)

פרויקט **עצמאי לגמרי**, ללא תלות ב-`app/`, `sigapp/`, `research/` או `pinelab/`.
חדר מסחר חי בסגנון הסרטון: רשת גרפים חיים עם סימוני BUY/SELL + כניסה/סטופ/יעד,
פאנל של 6 סוכני-תפקיד, ופיד פעולות זורם. בנוי על **נתונים אמיתיים** (MEXC/Bybit/CoinGecko)
עם **תיק דמו** (עסקאות תרגול על מחירים חיים — אין ברוקר אמיתי, לא ייעוץ).

## הרצה מקומית
```bash
pip install -r coinpilot/requirements.txt
CP_TOKEN=secret python -m coinpilot.main      # http://localhost:8300  — enter the code in the login form, not in the URL
```

## משתני סביבה
- `CP_TOKEN` — קוד גישה (נוצר אוטומטית אם לא נקבע; נשמר ב-`CP_DATA_DIR/token.txt`).
- `CP_PORT` / `PORT` — פורט (ברירת מחדל 8300).
- `CP_DATA_DIR` — תיקיית הנתונים (SQLite + טוקן).
- `CP_WATCHLIST` — רשימת מטבעות, מופרדת בפסיקים (ברירת מחדל `BTC,ETH,SOL,XRP,DOGE,PEPE,BNB,ADA,AVAX,LINK,SUI,TON,TRX,LTC,WIF,BONK,SHIB,DOT` — 18 מטבעות שהסוכנים חוקרים וסוחרים).
- `CP_AUTORUN` — סורק אוטומטי 24/7: החדר מתחיל לסחור מיד בעלייה (ברירת מחדל `1`). `CP_AUTORUN=0` מעלה בהשהיה.
- `CP_LLM_KEY` / `CP_LLM_BASE` / `CP_LLM_MODEL` — סוכן "חדשות AI" (כל ספק תואם-OpenAI). בלי מפתח הסוכן כבוי ובמקומו רץ מדד פחד/חמדנות.

### סוכן החדשות (אופציונלי, חינמי)
עובד עם כל ספק תואם-OpenAI — רק מחליפים שלושה משתנים:

| ספק | `CP_LLM_BASE` | `CP_LLM_MODEL` | מפתח |
|---|---|---|---|
| **Groq** (ברירת מחדל) | `https://api.groq.com/openai/v1` | `openai/gpt-oss-120b` | https://console.groq.com/keys |
| **Google Gemini** | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-2.0-flash` | https://aistudio.google.com/apikey |
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o-mini` | https://platform.openai.com |

מודלי reasoning (gpt-oss, qwen3, o1/o3) מקבלים אוטומטית `reasoning_effort=low` כדי שלא יבלעו את תקציב ה-tokens.

## מבנה
- `data.py` — שכבת נתונים: MEXC → Bybit → CoinGecko, Fear&Greed, long/short, עם מטמון ונפילה חיננית.
- `agents.py` — 9 סוכנים אנליטיים + שופט משוקלל + שער מצב-שוק (מגמת BTC + מדד פחד).
- `room.py` — החדר החי: Entry/Scalper/Hedge/Risk/Exit/News, תיק דמו, פיד פעולות.
- `server.py` — FastAPI: `/`, `/api/snapshot`, `/api/room/*`, `/api/analyze`.
- `static/` — ממשק RTL נייד (canvas טהור, ללא ספריות חיצוניות).

## על הטבלט (נתונים מלאים, בלי חסימות)
ה-IP הישראלי של הטבלט מגיע חופשי ל-Binance/Bybit/MEXC — כך גם סוכן 🐋 מיצוב-ההמון מקבל נתונים.
הרצה חד-פעמית (Termux):
```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/meirvbb-png/cryptppilot-ai/claude/computer-check-optimization-l2lweg/deploy/coinpilot-tablet.sh)"
```
הסקריפט מתקין, מריץ, ומושך כל קוד חדש אוטומטית כל דקה.
