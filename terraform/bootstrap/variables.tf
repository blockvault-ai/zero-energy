variable "region" {
  description = "Region del entorno demo (la misma que usa ../demo.tfvars)."
  type        = string
  default     = "eu-west-1"
}

variable "environment" {
  description = "Entorno que despliega CI (prefijo zero-<env>-* de los recursos)."
  type        = string
  default     = "demo"
}

variable "contracts_repo" {
  description = "Repo de contratos + Terraform (owner/name)."
  type        = string
  default     = "blockvault-ai/zero-energy"
}

variable "frontend_repo" {
  description = "Repo del frontend (owner/name)."
  type        = string
  default     = "ZEROEnergyDAO/ZERO-Energy-Frontend-Ultima"
}

variable "github_environment" {
  description = "GitHub Environment que protege los despliegues (aprobacion manual)."
  type        = string
  default     = "demo"
}

variable "create_oidc_provider" {
  description = "false si la cuenta ya tiene el proveedor OIDC de GitHub (solo puede haber uno)."
  type        = bool
  default     = true
}
