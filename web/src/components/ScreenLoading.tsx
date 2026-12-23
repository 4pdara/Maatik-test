import { TopBar } from "./TopBar";

/** What a screen shows from the click until its data comes: its name, what is loading, and a thin
 *  moving line (DESIGN.md, states). Without it a click did nothing until the engine answered. */
export function ScreenLoading({ title, text }: { title?: string; text: string }) {
  return (
    <>
      <div className="loadline" aria-hidden="true" />
      <TopBar />
      <main className="gutter max-w-[1180px] py-8 phone:py-5" aria-busy="true">
        {title && <h1 className="title m-0 mb-6">{title}</h1>}
        <p className="m-0 text-muted" role="status">{text}</p>
      </main>
    </>
  );
}
