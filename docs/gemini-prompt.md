# פרומפט מתוקן לסוכן (Gemini ב-Antigravity) עבור Maatik-test

אתה עובד בריפו 4pdara/Maatik-test בלבד. המטרה: לבדוק אם הגהה של גמיני אחרי OCR משפרת את דיוק מודלי ה-HTR של מעתיק, בניסוי נקי ומדיד. קודם תכנן, הצג לי את התוכנית ואת רשימת הקבצים, וחכה לאישור לפני כל קוד, פריסה או הוצאה.

## כללים שאסור לעבור
1. המאגר 4pdara/maatik לקריאה בלבד. אל תעשה בו commit, branch, push, מחיקה או שינוי. אל תציע שלב שדורש זאת.
2. אל תעביר כתבי יד, תמונות, תעתוקים, ALTO או משתמשים מהאתר הראשי. אל תקרא ואל תכתוב לנפח Modal בשם maatik-data. חריג יחיד, ורק אחרי אישור מפורש: העתקה בקריאה בלבד של קבצי המודל הכללי ומוצא השורות v5.
3. כל משאב Modal חי בסביבת Modal בשם maatik-test ושמו מתחיל ב-maatik-test-. כל workflow נכשל אם MODAL_ENVIRONMENT אינו maatik-test.
4. data/, .env* וקבצי מודל ב-.gitignore. אל תריץ git add . על תיקיות נתונים. מפתחות רק במשתני סביבה ובסודות.
5. מפתח גמיני רק מסוד Modal בשם maatik-test-gemini (או .env מקומי שלא נכנס ל-git). אל תדפיס אותו ללוג.
6. תקרת עלות בקוד: עצור ושאל לפני ריצה שעלותה מעל 2$, ועצור אם סך ההוצאה של הניסוי עובר 15$.
7. עמודי מבחן לא נכנסים לאימון ולא לבחירת epoch, אף פעם.
8. גמיני לא משנה את לשון המחבר ולא משלים מילים בלי ראיה. שום טיוטה לא נכנסת לעמוד באתר בלי אישור אדם.

## שלב 0: העתקת התשתית
- שכפל את maatik בקריאה בלבד ב-commit קבוע ורשום אותו ב-SOURCE.
- העתק רק: engine/maatik_engine/, engine/modal_app.py, engine/pyproject.toml, engine/tests/, web/ (בלי node_modules ו-.next), ואת ה-workflows deploy-engine.yml, deploy-web.yml, web-tests.yml, check-approved.yml, וגם .gitignore, LICENSE, CLAUDE.md, AGENTS.md.
- אל תעתיק: android/, desktop/, docs/, STATUS.md הישן, engine/scripts/approved_known.json, engine/scripts/signature_boxes/, experiments/, וכל workflow אחר.
- שנה שמות: maatik-engine ל-maatik-test-engine, maatik-web ל-maatik-test-web, maatik-data ל-maatik-test-data, וכל סוד לשם עם הקידומת maatik-test-. החלף את ENGINE_URL הקבוע בכתובת מנוע הבדיקה. שנה את מחרוזת ההקשר ב-auth.py ל-maatik-test-engine-api-v1.
- הבדיקות של engine ו-web חייבות לעבור לפני פריסה.
- פתח STATUS.md חדש ועדכן אותו אחרי כל שלב.

## שלב 1: מדידה בלבד (בלי אימון)
- נתונים: ספר שהועלה לאתר הבדיקה. 3 עמודי מבחן מאושרים, נבחרים במנגנון החלוקה של מעתיק (split.py) ונשמרים בו.
- קלט לגמיני לכל שורה: מזהה השורה של מעתיק, תמונת השורה (חיתוך לפי הפוליגון), טקסט ה-OCR, וקובצי knowledge/ של הערכה.
- פלט: JSON אחד לכל שורה עם אותו מזהה, טקסט מתוקן, ודגל ספק. אסור לאחד, לפצל או להזיז שורות בין עמודות.
- מודל: gemini-3.8-flash ב-Interactions API, thinking_level low. שמור לכל שורה: gemini_model, prompt_sha, תאריך, עלות.
- מדוד CER ו-WER עם engine/maatik_engine/metrics.py (נרמול NFC ורווחים בלבד), ועוד גרסה מקלה בלי גרשיים וגרש. השווה: OCR גולמי מול מאושר, טיוטה מול מאושר.
- מדוד דיוק תיקונים: מתוך המילים שגמיני שינה, כמה תוקנו וכמה קולקלו, לפי רמת השינוי בשורה.
- דוח: reports/stage1.md עם המספרים, העלות, ו-20 דוגמאות של תיקון וקלקול. עצור כאן וחכה לאישור.

## שלב 2: אימון השוואתי (רק אחרי אישור)
- זרועות: v0 (מודל בסיס), gold_only, gold_plus_silver. כל אחת ב-2 זרעים.
- הגדרות זהות: מודל בסיס PP-OCRv6 small הנעול, ketos_frozen_bn, LR 1e-4, batch 8, מספר צעדים קבוע לכולן.
- בחירת epoch לפי dev: עמודים מוחזקים מתוך עמודי האימון (calibrate.split_validation).
- silver: שורות שגמיני החזיר בלי דגל ספק ובלי [?] או [רעש-OCR?]. שורה עם סימון כזה נשארת בחוץ.
- manifest: השדות של הסכמה בערכה, ועוד split עם הערך dev, gemini_model, prompt_sha. val/test מכיל רק עמודים מאושרים שלמים.
- כל מודל נשמר בתיקייה חדשה. לא דורסים מודל.
- דוח: reports/training/benchmark.md עם ממוצע וטווח לכל זרוע. הבדל קטן מ-0.5 נקודת CER נכתב כרעש.
