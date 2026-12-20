# מעתיק · אתר בדיקה

**כתובת האתר:** https://pdara-maatik-test--maatik-test-web.us-east.modal.run

כתובת המנוע (API): https://pdara-maatik-test--maatik-test-engine-api.us-east.modal.run

עותק נפרד של מעתיק לניסוי הגהת AI (Gemini) אחרי זיהוי, ואימון מחדש של המודל מהשורות המוגהות.

- מקור: 4pdara/maatik, הקומיט שבקובץ SOURCE. המאגר הראשי לא משתנה מכאן.
- הכל נפרד מהייצור: Modal Environment בשם `maatik-test`, אפליקציות `maatik-test-engine` ו-`maatik-test-web`, volume בשם `maatik-test-data`, וסודות משלו.
- להמשך העבודה בסשן אחר: [docs/HANDOFF.md](docs/HANDOFF.md).
- התוכנית: [docs/maatik-test-plan.md](docs/maatik-test-plan.md). הפרומפט המתוקן לגמיני: [docs/gemini-prompt.md](docs/gemini-prompt.md).

## הפעלה ראשונה
1. ב-GitHub: Settings → Secrets and variables → Actions → New repository secret, ולהוסיף:
   - `MODAL_TOKEN_ID` ו-`MODAL_TOKEN_SECRET` (טוקן חדש מ-Modal, לא של הייצור)
   - `MAATIK_WEB_PASSWORD` (לפחות 10 תווים, שונה מהייצור)
   - `GEMINI_API_KEY`
   - `ANTHROPIC_API_KEY` (רשות, רק אם רוצים את תכונות Claude באתר הבדיקה)
2. Actions → deploy-engine → Run workflow. אחרי שהוא מצליח, deploy-web ו-copy-models רצים לבד.
   copy-models מעתיק מהייצור, בקריאה בלבד, את המודל הכללי הפעיל ואת מאתר השורות v5 (אישור בעל השירות, 18.12.2026). בלי כתבי יד, עמודים, תעתוקים או משתמשים.
3. הכתובת של האתר מופיעה כ-status בשם web-url על הקומיט.

כל הזכויות שמורות.
