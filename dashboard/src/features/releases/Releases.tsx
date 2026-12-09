import { motion, useReducedMotion } from "motion/react";
import { CAND_LABEL, PATH_LABEL, pct, signed, type Candidate, type Results } from "../../shared/data";
import { Section, Verdict } from "../../shared/ui";
import "./releases.css";

const STAGES = ["offline", "shadow", "interleave", "canary"] as const;

function evidence(c: Candidate, s: (typeof STAGES)[number]): string {
  const st = c.stages;
  if (s === "offline") return `NDCG@10 ${signed(100 * st.offline.gain)}% vs production`;
  if (s === "shadow") return st.shadow.pass ? "serving features match training" : `${pct(st.shadow.mismatch[st.shadow.worst] ?? 0)} of ${st.shadow.worst.replace("_", " ")} values differ`;
  if (s === "interleave") return `customers picked it ${pct(st.interleave.cand_preference)} of the time`;
  const [d, lo] = st.canary.est_net_diff as number[];
  return `${signed(100 * d!, 1)}p per session after predicted returns (low ${signed(100 * lo!, 1)}p)`;
}

function Ladder({ name, c }: { name: string; c: Candidate }) {
  const reduce = useReducedMotion();
  const stop = STAGES.find((s) => !c.stages[s].pass);
  return (
    <article className="ladder">
      <header>
        <h3><span className="id">{name}</span></h3>
        <p>{CAND_LABEL[name]}. Truth, if shipped to everyone: <b className={c.oracle_net_vs_prod.diff_per_1k >= 0 ? "good" : "bad"}>{signed(c.oracle_net_vs_prod.diff_per_1k)} £ per 1,000 sessions</b>.</p>
      </header>
      <ol className="rungs">
        {STAGES.map((s, i) => {
          const reached = !stop || STAGES.indexOf(stop) >= i;
          return (
            <motion.li key={s} className={`rung ${reached ? "" : "rung-after"} ${stop === s ? "rung-stop" : ""}`}
              initial={reduce ? false : { opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: reduce ? 0 : 0.06 * i, duration: 0.2 }}>
              <span className="rung-name">{s}</span>
              <Verdict ok={c.stages[s].pass} />
              <span className="rung-ev">{evidence(c, s)}</span>
              {!reached && <span className="rung-tag">not reached: shown for the record</span>}
            </motion.li>
          );
        })}
      </ol>
    </article>
  );
}

export function Releases({ data }: { data: Results }) {
  const r = data.release;
  const names = Object.keys(r.candidates);
  return (
    <>
      <Section title="Every model change climbs the same ladder"
        lede={<>Three candidates against the production ranker, from day {r.window[0]}: one chases popular, hot items and sells more but keeps less after returns; one is a better model with a serving bug (prices in pence); one is genuinely better. Each stage answers one question with the evidence available at that point. Returns take one to two weeks to come back, so the canary judges value on predicted returns.</>}>
        <div className="ladders">{names.map((n) => <Ladder key={n} name={n} c={r.candidates[n]!} />)}</div>
      </Section>
      <Section title="Three ways to decide, played out to the end of the window"
        lede="Value after returns against staying on production, and how many sessions saw a model that should not have shipped.">
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th>How the team decides</th><th>Right calls</th><th>Sessions shown a wrong model</th><th>£ per 1,000 sessions vs production, all three</th></tr></thead>
            <tbody>
              {(["offline_only", "ab_conversion", "platform"] as const).map((p) => (
                <tr key={p} className={p === "platform" ? "mine" : undefined}>
                  <td>{PATH_LABEL[p]}</td><td>{r.right_calls[p]} of {names.length}</td>
                  <td>{r.exposed_to_wrong_model[p]!.toLocaleString()}</td><td>{signed(r.net_vs_prod_total_per_1k[p]!)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="table-wrap" style={{ marginTop: 16 }}>
          <table className="data">
            <thead><tr><th>Candidate × decision</th><th>Shipped</th><th>Decided on day</th><th>Stopped at</th><th>£ / 1k vs production (95% CI)</th></tr></thead>
            <tbody>
              {names.flatMap((n) => Object.entries(r.candidates[n]!.paths).map(([p, x]) => (
                <tr key={n + p}>
                  <td><span className="id">{n}</span> · {PATH_LABEL[p]}</td><td>{x.ship ? "yes" : "no"}</td><td>{x.decided_day}</td><td>{x.stopped_at ?? "–"}</td>
                  <td>{signed(x.net_vs_prod.diff_per_1k)} ({x.net_vs_prod.lo} to {x.net_vs_prod.hi})</td>
                </tr>
              )))}
            </tbody>
          </table>
        </div>
      </Section>
    </>
  );
}
