import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useState } from "react";
import { Freshness } from "./features/overview/Freshness";
import { Peak } from "./features/peak/Peak";
import { Serving } from "./features/platform/Serving";
import { Releases } from "./features/releases/Releases";
import { useJson, type Results } from "./shared/data";
import { EmptyState, ErrorState, Skeleton } from "./shared/ui";
import "./app.css";

const VIEWS = [
  { id: "freshness", label: "Catalogue freshness", hint: "stock and new arrivals" },
  { id: "releases", label: "Model releases", hint: "the ladder" },
  { id: "peak", label: "Peak and incidents", hint: "capacity, stock stream" },
  { id: "serving", label: "Serving", hint: "gateway, SLOs, infra" },
] as const;
type View = (typeof VIEWS)[number]["id"];

export function App() {
  const [view, setView] = useState<View>("freshness");
  const reduce = useReducedMotion();
  const res = useJson<Results>("./data/results.json", (d) => !d.designs);
  const body = () => {
    if (res.state === "loading") return <Skeleton rows={7} label="Loading study results" />;
    if (res.state === "error") return <ErrorState message={res.message} onRetry={res.retry} />;
    if (res.state === "empty") return <EmptyState title="No results yet">Run <code>fdm dev</code> and <code>fdm export</code> to fill the dashboard.</EmptyState>;
    const d = res.data;
    if (view === "releases") return <Releases data={d} />;
    if (view === "peak") return <Peak data={d} />;
    if (view === "serving") return <Serving data={d} />;
    return <Freshness data={d} />;
  };
  return (
    <div className="shell">
      <header className="top">
        <div className="title">
          <h1>Discovery platform</h1>
          <p>Search and recommendations for a fashion catalogue that changes every hour.{res.state === "ready" && <> Results from the <b>{res.data.split === "heldout" ? "held-out" : "dev"}</b> world.</>}</p>
        </div>
        <nav aria-label="Views" className="pipeline">
          {VIEWS.map((v) => (
            <button key={v.id} className={view === v.id ? "stage stage-on" : "stage"} aria-current={view === v.id ? "page" : undefined} onClick={() => setView(v.id)}>
              <span className="stage-label">{v.label}</span>
              <span className="stage-hint">{v.hint}</span>
            </button>
          ))}
        </nav>
      </header>
      <main className="main">
        <AnimatePresence mode="wait">
          <motion.div key={view} initial={reduce ? false : { opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }}
            exit={reduce ? undefined : { opacity: 0, transition: { duration: 0.12 } }} transition={{ duration: 0.25, ease: [0.2, 0, 0, 1] }}>
            {body()}
          </motion.div>
        </AnimatePresence>
      </main>
      <footer className="foot">A simulated retailer with known truth; real serving code. Every number comes from <code>results/</code>.</footer>
    </div>
  );
}
