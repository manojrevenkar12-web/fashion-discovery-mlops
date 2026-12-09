import type { Results } from "../../shared/data";
import { Section } from "../../shared/ui";

const PIECES: [string, string][] = [
  ["Gateway (Go)", "retrieval over item embeddings, size-aware stock filter, linear ranker on standardised features, fallback to precomputed carousels or best sellers when late; byte-for-byte parity with the Python reference"],
  ["AKS (Terraform)", "system pool plus a tainted, autoscaling serving pool across three zones; workload identity; Cilium; managed Prometheus"],
  ["Event Hubs", "stock events keyed by item id, one consumer group for the gateway's stock view"],
  ["Cosmos DB (serverless)", "precomputed carousels per customer, read only on fallback"],
  ["Blob", "nightly snapshots: embeddings, features, model"],
  ["Helm + KEDA", "CPU autoscaling with cron floors for Black Friday and drops; PDB; zone spread; read-only, non-root containers"],
  ["Prometheus rules", "multi-window burn-rate alerts for p99 latency and stock freshness, each pointing at a runbook section"],
  ["GitHub Actions", "tests, parity, container build, terraform validate, helm lint, promtool, and a model-release workflow that runs the ladder"],
];

export function Serving({ data }: { data: Results }) {
  const runs = data.loadtest?.runs ?? [];
  return (
    <>
      <Section title="The serving path, measured" lede="In-process load test of the Go gateway on a synthetic catalogue; brute-force retrieval, so cost grows with catalogue size. An ANN index would cut the full-scale number.">
        {runs.length === 0 ? <p className="note">No load test results: run <code>go run ./cmd/loadgen -out ../results/loadtest.json</code> in <code>gateway/</code>.</p> : (
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Items</th><th>CPU per request</th><th>p50</th><th>p99</th><th>Requests / s</th><th>Cores</th></tr></thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.items}><td>{r.items.toLocaleString()}</td><td>{r.cpu_ms_per_request.toFixed(2)} ms</td><td>{r.p50_ms.toFixed(1)} ms</td>
                    <td>{r.p99_ms.toFixed(1)} ms</td><td>{Math.round(r.throughput_per_second).toLocaleString()}</td><td>{r.cores}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
      <Section title="What runs where">
        <dl className="pieces">
          {PIECES.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
        </dl>
      </Section>
    </>
  );
}
