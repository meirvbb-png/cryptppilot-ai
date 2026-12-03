# CoinPilot — חדר הסוכנים החי (עצמאי)

פרויקט **עצמאי לגמרי**, ללא תלות ב-`app/`, `sigapp/`, `research/` או `pinelab/`.
חדר מסחר חי בסגנון הסרטון: רשת גרפים חיים עם סימוני BUY/SELL + כניסה/סטופ/יעד,
פאנל של 6 סוכני-תפקיד, ופיד פעולות זורם. בנוי על **נתונים אמיתיים** (MEXC/Bybit/CoinGecko)
עם **תיק דמו** (עסקאות תרגול על מחירים חיים — אין ברוקר אמיתי, לא ייעוץ).

## הרצה מקומית
```bash
pip install -r coinpilot/requirements.txt
CP_TOKEN=secret python -m coinpilot.main      # http://localhost:8300/?token=secret
```

## משתני סביבה
- `CP_TOKEN` — קוד גישה (נוצר אוטומטית אם לא נקבע; נשמר ב-`CP_DATA_DIR/token.txt`).
- `CP_PORT` / `PORT` — פורט (ברירת מחדל 8300).
- `CP_DATA_DIR` — תיקיית הנתונים (SQLite + טוקן).
- `CP_WATCHLIST` — רשימת מטבעות, מופרדת בפסיקים (ברירת מחדל `BTC,ETH,SOL,BNB,XRP,DOGE,PEPE,ADA`).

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
