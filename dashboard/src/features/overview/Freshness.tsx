import { DESIGN_COLOUR, DESIGN_LABEL, DESIGNS, pct, signed, type Results } from "../../shared/data";
import { LineChart } from "../../shared/LineChart";
import { Figure, Section } from "../../shared/ui";

export function Freshness({ data }: { data: Results }) {
  const d = data.designs;
  const s = d.streaming!, n = d.nightly!, p = d.paired.streaming_vs_nightly!;
  const peak = data.world.peak_days;
  return (
    <>
      <Section title="A catalogue that changes every hour"
        lede={<>About 6% of the catalogue is new each week and popular sizes sell out within days. A nightly index keeps recommending sizes that have gone and hides today's arrivals until tomorrow. The streaming design upserts new items within minutes and filters on stock in the customer's own size. {data.world.sessions.toLocaleString()} sessions over {data.world.days} days, a Black Friday weekend inside.</>}>
        <div className="figures">
          <Figure tone="bad" value={pct(n.oos_slot_share)} label="of slots showed a size already sold out, nightly index" />
          <Figure tone="good" value={pct(s.oos_slot_share, 1)} label="with streaming, size-aware stock" />
          <Figure tone="good" value={signed(p.diff_per_1k)} label={<>£ per 1,000 sessions after returns (95% CI {p.lo} to {p.hi})</>} />
          <Figure tone="good" value={`${s.new_item_impressions_24h} vs ${n.new_item_impressions_24h}`} label="impressions per new arrival in its first day" />
        </div>
        <LineChart ariaLabel="Value per 1,000 sessions after returns, by day and design" format={(v) => `£${v.toFixed(0)}`}
          xLabel={(i) => `day ${i}`} bands={[{ from: peak[0]!, to: peak[peak.length - 1]! + 1, label: "Black Friday to Cyber Monday" }]}
          series={DESIGNS.map((k) => ({ key: k, label: DESIGN_LABEL[k]!, colour: DESIGN_COLOUR[k]!, values: d[k]!.net_per_1k_by_day, dashed: k === "nightly_stock" }))} />
      </Section>
      <Section title="Every design, same customers and same luck">
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th>Design</th><th>Sold-out sizes shown</th><th>Failed bag adds / 1k</th><th>Orders / 1k</th><th>Returned</th><th>£ / 1k after returns</th><th>New items seen day one</th></tr></thead>
            <tbody>
              {DESIGNS.map((k) => {
                const x = d[k]!;
                return (
                  <tr key={k} className={k === "streaming" ? "mine" : undefined}>
                    <td>{DESIGN_LABEL[k]}</td><td>{pct(x.oos_slot_share, 1)}</td><td>{x.bag_fail_per_1k.toFixed(1)}</td><td>{x.orders_per_1k.toFixed(0)}</td>
                    <td>{pct(x.return_rate)}</td><td>{x.net_per_1k.toFixed(0)}</td><td>{pct(x.new_items_shown_24h)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="note">A stock filter that ignores size barely helps (nightly index + stock filter): whole items rarely sell out; a customer's size does.</p>
      </Section>
    </>
  );
}
