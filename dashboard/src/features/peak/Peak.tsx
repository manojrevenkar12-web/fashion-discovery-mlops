import { pct, POLICY_LABEL, type Results } from "../../shared/data";
import { LineChart } from "../../shared/LineChart";
import { Figure, Section } from "../../shared/ui";

const POLICIES = ["static_normal", "static_peak", "hpa", "hpa_prescale", "hpa_prescale_shed"] as const;

export function Peak({ data }: { data: Results }) {
  const c = data.capacity, inc = data.incident;
  const d0 = c.days[0]!;
  const hourLabel = (start: number) => (i: number) => `day ${start + Math.floor(i / 24)} ${String(i % 24).padStart(2, "0")}:00`;
  const na = inc.no_alert, sa = inc.slo_alert;
  return (
    <>
      <Section title="Through the peak, minute by minute"
        lede={<>Service time per request is measured by the Go gateway's load test ({c.service_ms} ms of CPU, {c.service_source}); traffic and prices are assumptions at full scale, with app push campaigns that double traffic within a minute on peak days. Peak {c.static_peak!.peak_rps.toLocaleString()} requests a second.</>}>
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th>Fleet policy</th><th>Minutes over 120 ms p99</th><th>Requests failed</th><th>Served the fallback</th><th>Fleet cost, 8 days</th></tr></thead>
            <tbody>
              {POLICIES.map((p) => {
                const x = c[p]!;
                return (
                  <tr key={p} className={p === "hpa_prescale_shed" ? "mine" : undefined}>
                    <td>{POLICY_LABEL[p]}</td><td>{x.minutes_over_slo.toLocaleString()}</td><td>{x.requests_failed.toLocaleString()}</td>
                    <td>{pct(x.fallback_share, 3)}</td><td>£{x.cost_gbp.toLocaleString()}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div style={{ marginTop: 16 }}>
          <LineChart ariaLabel="Worst p99 latency each hour, autoscaling alone against autoscaling with scheduled floors" format={(v) => `${v.toFixed(0)} ms`}
            xLabel={hourLabel(d0)} yMin={0}
            series={[{ key: "hpa", label: POLICY_LABEL.hpa!, colour: "var(--sky)", values: c.hpa!.p99_ms_series_hourly },
              { key: "shed", label: POLICY_LABEL.hpa_prescale_shed!, colour: "var(--denim)", values: c.hpa_prescale_shed!.p99_ms_series_hourly }]} />
        </div>
      </Section>
      <Section title="The stock consumer crash-loops during a limited drop"
        lede={<>Noon on day {inc.window_days[0]! + 3}: a malformed event in the new collection's feed stops the consumer group. Without an alert someone notices next morning, and the backlog then takes hours to drain at peak. With the freshness SLO the page goes out within the hour, the gateway checks stock at serve time for the lagging partitions, and the consumer restarts with the event dead-lettered.</>}>
        <div className="figures">
          <Figure tone="bad" value={`${na.hours_stale} h`} label={<>stock more than 5 minutes stale, no alert (lag up to {Math.round(na.max_lag_minutes / 60)} h)</>} />
          <Figure tone="good" value={`${sa.detected_after_hours ?? "–"} h`} label="to page and mitigate with the freshness SLO" />
          <Figure tone="bad" value={`+${na.vs_clean!.failed_bag_adds_extra}`} label={<>failed bag adds without an alert; {na.vs_clean!.orders_lost} orders lost</>} />
          <Figure tone="good" value={`+${sa.vs_clean!.failed_bag_adds_extra}`} label="failed bag adds with the alert and runbook" />
        </div>
        <LineChart ariaLabel="Stock stream lag per hour, without an alert and with the freshness SLO" format={(v) => `${v.toFixed(0)} min`}
          xLabel={hourLabel(inc.window_days[0]!)} yMin={0}
          series={[{ key: "na", label: "No alert", colour: "var(--brick)", values: na.lag_minutes_hourly },
            { key: "sa", label: "Freshness SLO page + runbook", colour: "var(--denim)", values: sa.lag_minutes_hourly }]} />
        <p className="note">Keyed by brand instead of item, the same peak with no incident lags up to {inc.brand_key.max_lag_minutes} minutes ({inc.brand_key.hours_over_slo} hours over the SLO); keyed by item, {inc.brand_key.item_key_max_lag_minutes} minutes.</p>
      </Section>
    </>
  );
}
