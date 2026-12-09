# Serving platform for search and recommendations: AKS with a dedicated autoscaling serving pool, the stock event
# stream (Event Hubs, keyed by item), the precomputed carousel store used as a fallback (Cosmos DB, serverless),
# nightly snapshots (Blob), managed Prometheus, and a workload identity for the gateway with least privilege.

locals {
  name = "${var.prefix}-${var.environment}"
  tags = merge(var.tags, { environment = var.environment })
}

resource "azurerm_resource_group" "this" {
  name     = "rg-${local.name}"
  location = var.location
  tags     = local.tags
}

resource "azurerm_log_analytics_workspace" "this" {
  name                = "log-${local.name}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = local.tags
}

resource "azurerm_monitor_workspace" "this" {
  name                = "amw-${local.name}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

resource "azurerm_kubernetes_cluster" "this" {
  name                      = "aks-${local.name}"
  location                  = azurerm_resource_group.this.location
  resource_group_name       = azurerm_resource_group.this.name
  dns_prefix                = local.name
  kubernetes_version        = var.kubernetes_version
  sku_tier                  = "Standard"
  oidc_issuer_enabled       = true
  workload_identity_enabled = true

  default_node_pool {
    name                         = "system"
    vm_size                      = "Standard_D2s_v5"
    auto_scaling_enabled         = true
    min_count                    = 2
    max_count                    = 4
    zones                        = ["1", "2", "3"]
    only_critical_addons_enabled = true
    temporary_name_for_rotation  = "systemtmp"
    upgrade_settings {
      max_surge = "33%"
    }
  }

  identity {
    type = "SystemAssigned"
  }

  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay"
    network_policy      = "cilium"
    network_data_plane  = "cilium"
  }

  azure_active_directory_role_based_access_control {
    azure_rbac_enabled     = true
    admin_group_object_ids = var.aks_admin_group_object_ids
  }

  oms_agent {
    log_analytics_workspace_id = azurerm_log_analytics_workspace.this.id
  }

  monitor_metrics {}

  tags = local.tags
}

# Serving pool: tainted for the gateway, autoscaled between a floor and the peak ceiling. Scheduled prescaling for
# known peaks raises the gateway's replica floor (KEDA cron in the Helm chart) so nodes are ready before traffic.
resource "azurerm_kubernetes_cluster_node_pool" "serving" {
  name                  = "serving"
  kubernetes_cluster_id = azurerm_kubernetes_cluster.this.id
  vm_size               = var.serving_vm_size
  mode                  = "User"
  auto_scaling_enabled  = true
  min_count             = var.serving_min_nodes
  max_count             = var.serving_max_nodes
  zones                 = ["1", "2", "3"]
  node_labels           = { workload = "serving" }
  node_taints           = ["workload=serving:NoSchedule"]
  upgrade_settings {
    max_surge = "33%"
  }
  tags = local.tags
}

resource "azurerm_eventhub_namespace" "this" {
  name                         = "evh-${local.name}"
  location                     = azurerm_resource_group.this.location
  resource_group_name          = azurerm_resource_group.this.name
  sku                          = "Standard"
  capacity                     = 2
  auto_inflate_enabled         = true
  maximum_throughput_units     = 10
  local_authentication_enabled = false
  tags                         = local.tags
}

resource "azurerm_eventhub" "stock" {
  name                = "stock-events"
  namespace_name      = azurerm_eventhub_namespace.this.name
  resource_group_name = azurerm_resource_group.this.name
  partition_count     = var.stock_partitions
  message_retention   = 3
}

resource "azurerm_eventhub_consumer_group" "gateway" {
  name                = "discovery-gateway"
  namespace_name      = azurerm_eventhub_namespace.this.name
  eventhub_name       = azurerm_eventhub.stock.name
  resource_group_name = azurerm_resource_group.this.name
  user_metadata       = "stock view for serving; freshness SLO 99% within 5 minutes"
}

resource "azurerm_cosmosdb_account" "carousels" {
  name                          = "cosmos-${local.name}"
  location                      = azurerm_resource_group.this.location
  resource_group_name           = azurerm_resource_group.this.name
  offer_type                    = "Standard"
  kind                          = "GlobalDocumentDB"
  local_authentication_disabled = true

  capabilities {
    name = "EnableServerless"
  }

  consistency_policy {
    consistency_level = "Session"
  }

  geo_location {
    location          = azurerm_resource_group.this.location
    failover_priority = 0
  }

  tags = local.tags
}

resource "azurerm_cosmosdb_sql_database" "discovery" {
  name                = "discovery"
  resource_group_name = azurerm_resource_group.this.name
  account_name        = azurerm_cosmosdb_account.carousels.name
}

# Precomputed carousels per customer, written nightly, read only when the model path is late or down.
resource "azurerm_cosmosdb_sql_container" "carousels" {
  name                = "carousels"
  resource_group_name = azurerm_resource_group.this.name
  account_name        = azurerm_cosmosdb_account.carousels.name
  database_name       = azurerm_cosmosdb_sql_database.discovery.name
  partition_key_paths = ["/customerId"]
  default_ttl         = 172800
}

resource "azurerm_storage_account" "snapshots" {
  name                            = substr(replace("st${local.name}snap", "-", ""), 0, 24)
  resource_group_name             = azurerm_resource_group.this.name
  location                        = azurerm_resource_group.this.location
  account_tier                    = "Standard"
  account_replication_type        = "ZRS"
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  allow_nested_items_to_be_public = false
  tags                            = local.tags
}

resource "azurerm_storage_container" "snapshots" {
  name                  = "snapshots"
  storage_account_name  = azurerm_storage_account.snapshots.name
  container_access_type = "private"
}

# The gateway's identity: read snapshots, receive stock events, read carousels. Nothing else.
resource "azurerm_user_assigned_identity" "gateway" {
  name                = "id-${local.name}-gateway"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

resource "azurerm_federated_identity_credential" "gateway" {
  name                = "discovery-gateway"
  resource_group_name = azurerm_resource_group.this.name
  parent_id           = azurerm_user_assigned_identity.gateway.id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = azurerm_kubernetes_cluster.this.oidc_issuer_url
  subject             = "system:serviceaccount:discovery:discovery-gateway"
}

resource "azurerm_role_assignment" "snapshots_read" {
  scope                = azurerm_storage_account.snapshots.id
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = azurerm_user_assigned_identity.gateway.principal_id
}

resource "azurerm_role_assignment" "stock_receive" {
  scope                = azurerm_eventhub.stock.id
  role_definition_name = "Azure Event Hubs Data Receiver"
  principal_id         = azurerm_user_assigned_identity.gateway.principal_id
}

resource "azurerm_cosmosdb_sql_role_assignment" "carousels_read" {
  resource_group_name = azurerm_resource_group.this.name
  account_name        = azurerm_cosmosdb_account.carousels.name
  role_definition_id  = "${azurerm_cosmosdb_account.carousels.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000001"
  principal_id        = azurerm_user_assigned_identity.gateway.principal_id
  scope               = azurerm_cosmosdb_account.carousels.id
}
