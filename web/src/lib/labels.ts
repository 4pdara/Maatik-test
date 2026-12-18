// Names shown for a manuscript's settings. Plain data, so server pages can use it too.
export const SCRIPT_TYPES: Record<string, string> = {
  moroccan: "מרוקאי", yemenite: "תימני", italian: "איטלקי", baghdadi: "בגדדי / עיראקי",
  sephardi_eastern: "ספרדי-מזרחי", ashkenazi: "אשכנזי", other: "אחר",
};
export const PERMISSIONS: Record<string, string> = {
  none: "לא: רק המודל של כתב היד הזה לומד ממנו",
  owner: "כן: יש אישור בכתב מהבעלים",
  public: "כן: נחלת הכלל, או רישיון שמתיר אימון",
};
