"""The deployable pieces stay consistent with the study's settings."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_helm_floor_matches_capacity_study_and_alerts_cover_slos():
    vals = yaml.safe_load((ROOT / "deploy/helm/discovery-gateway/values.yaml").read_text())
    pcfg = yaml.safe_load((ROOT / "configs/platform.yml").read_text())
    assert vals["replicas"]["targetCPU"] == int(pcfg["capacity"]["hpa"]["target_utilisation"] * 100)
    rules = yaml.safe_load((ROOT / "deploy/prometheus/rules.yml").read_text())
    alerts = {r["alert"]: r for g in rules["groups"] for r in g["rules"] if "alert" in r}
    assert {"DiscoveryLatencyBudgetBurnFast", "DiscoveryStockStale"} <= set(alerts)
    rec = " ".join(r.get("expr", "") for g in rules["groups"] for r in g["rules"])
    assert f'le="{pcfg["slo"]["latency_p99_ms"]}"' in rec
    assert f"<= bool {pcfg['slo']['stock_freshness_minutes'] * 60}" in rec
    for a in alerts.values():
        assert a["annotations"]["runbook"].startswith("docs/RUNBOOK.md#")


def test_terraform_keys_stock_by_item_and_pins_provider():
    tf = (ROOT / "infra/terraform/main.tf").read_text() + (ROOT / "infra/terraform/variables.tf").read_text()
    assert re.search(r'version\s*=\s*"= 4\.\d+\.\d+"', (ROOT / "infra/terraform/versions.tf").read_text())
    assert "keyed by item id" in tf and "workload_identity_enabled = true" in tf
    assert "shared_access_key_enabled       = false" in tf and "local_authentication_disabled = true" in tf
    pcfg = yaml.safe_load((ROOT / "configs/platform.yml").read_text())
    assert pcfg["eventhub"]["key"] == "item"
    assert f'default     = {pcfg["eventhub"]["partitions"]}' in tf
