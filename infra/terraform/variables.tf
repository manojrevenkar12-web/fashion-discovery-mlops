variable "subscription_id" {
  type        = string
  description = "Azure subscription to deploy into."
}

variable "prefix" {
  type        = string
  default     = "discovery"
  description = "Prefix for resource names."
}

variable "location" {
  type    = string
  default = "uksouth"
}

variable "environment" {
  type    = string
  default = "prod"
}

variable "kubernetes_version" {
  type    = string
  default = "1.30"
}

variable "serving_vm_size" {
  type        = string
  default     = "Standard_D4s_v5"
  description = "Serving pool VM; the capacity study prices vCPU-hours at this size."
}

variable "serving_min_nodes" {
  type    = number
  default = 3
}

variable "serving_max_nodes" {
  type        = number
  default     = 60
  description = "Ceiling for the cluster autoscaler at peak (Black Friday, drops)."
}

variable "stock_partitions" {
  type        = number
  default     = 8
  description = "Stock event partitions; events are keyed by item id so one brand's peak cannot pin one consumer."
}

variable "aks_admin_group_object_ids" {
  type        = list(string)
  default     = []
  description = "Entra ID groups with cluster admin."
}

variable "tags" {
  type = map(string)
  default = {
    service = "search-and-recommendations"
    owner   = "ml-platform"
  }
}
