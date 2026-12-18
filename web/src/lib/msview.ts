/** The manuscripts list's look (MsViewSwitch), kept in a cookie so the server draws it. Not in the
 *  "use client" file: a server component would get a client reference there, not the string. */
export type MsView = "cards" | "rows" | "list";
export const MS_VIEW_COOKIE = "maatik-home-view";
