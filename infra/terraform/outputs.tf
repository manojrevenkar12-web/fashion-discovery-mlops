output "cluster_name" {
  value = azurerm_kubernetes_cluster.this.name
}

output "gateway_client_id" {
  value       = azurerm_user_assigned_identity.gateway.client_id
  description = "Set as serviceAccount.clientId in the Helm values."
}

output "stock_eventhub" {
  value = "${azurerm_eventhub_namespace.this.name}/${azurerm_eventhub.stock.name}"
}

output "snapshot_container" {
  value = "${azurerm_storage_account.snapshots.primary_blob_endpoint}${azurerm_storage_container.snapshots.name}"
}

output "carousel_store" {
  value = azurerm_cosmosdb_account.carousels.endpoint
}
