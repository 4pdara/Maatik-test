// The engine routes the browser may reach through /api/engine (the pass-through allows no others).
// Every path the site calls must match one of these: scripts/check-engine-routes.mts checks it
// before each deploy (a new engine route that was not added here failed with "not allowed", 14.12.2026).

export const SLUG = "[a-z0-9][a-z0-9-]{0,63}";
export const ALLOWED: Record<string, RegExp[]> = {
  GET: [
    /^v1\/health$/,
    /^v1\/manuscripts$/,
    new RegExp(`^v1/manuscripts/${SLUG}$`),
    new RegExp(`^v1/manuscripts/${SLUG}/(pages|models|training|search|error-report|transcription|doubt-stats|export\\.(?:txt|docx|zip))$`),
    new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}$`),
    new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}/(image|thumb)$`),
    new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}/review$`),
    new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}/writer-guess$`),
    /^v1\/jobs\/fc-[A-Za-z0-9]+$/,
    /^v1\/(stats|users|shared-models|lexicon|lexicon\/estimate|invites)$/,
    new RegExp(`^v1/manuscripts/${SLUG}/doubt/estimate$`),
    new RegExp(`^v1/manuscripts/${SLUG}/review/(estimate|status)$`),
    /^v1\/assistant\/usage$/,
    new RegExp(`^v1/manuscripts/${SLUG}/assistant/conversations$`),
    new RegExp(`^v1/manuscripts/${SLUG}/assistant/conversations/c-\\d{8}T\\d{6}-[0-9a-f]{6}$`),
  ],
  PUT: [
    new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}$`), new RegExp(`^v1/manuscripts/${SLUG}/meta$`),
    /^v1\/users\/[a-z0-9][a-z0-9._-]{1,31}$/,
    new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}/image$`),
  ],
  POST: [
    /^v1\/(users|activity|manuscripts|lexicon|invites|calibrate-all|dictionary)$/,
    /^v1\/dictionary\/remove$/,
    /^v1\/shared-models\/(general|script-[a-z_]+)\/train$/,
    new RegExp(`^v1/manuscripts/${SLUG}/(calibrate|recognize-all|replace|error-report|transcription|transcription-marks|doubt|review)$`),
    new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}/(recognize|reading-order|restore|realign|transcription|sideways|assistant|review|doubt)$`),
    new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}/lines/l_[0-9a-f]{12}/box$`),
    new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}/lines/cut-and-read$`),
    new RegExp(`^v1/manuscripts/${SLUG}/transcription/fix(/undo)?$`),
    new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}/review/decide$`),
    new RegExp(`^v1/manuscripts/${SLUG}/pages/(delete|order-from-transcription)$`),
    new RegExp(`^v1/manuscripts/${SLUG}/delete$`),
  ],
  DELETE: [new RegExp(`^v1/manuscripts/${SLUG}/pages/\\d{1,4}$`), /^v1\/invites\/[0-9a-f]{8}$/],
};

export const isAllowed = (method: string, path: string) =>
  (ALLOWED[method] ?? []).some((re) => re.test(path));
