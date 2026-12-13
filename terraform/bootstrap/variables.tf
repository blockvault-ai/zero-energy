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

# Formato inmutable del claim `sub` (owner@owner_id/name@repo_id). Se obtiene con:
#   gh api repos/<owner>/<repo>/actions/oidc/customization/sub --jq .sub_claim_prefix
variable "contracts_repo_immutable" {
  description = "Repo de contratos en formato inmutable (owner@id/name@id). null = solo formato clasico."
  type        = string
  default     = "blockvault-ai@115724219/zero-energy@1361211484"
}

variable "frontend_repo_immutable" {
  description = "Repo del frontend en formato inmutable (owner@id/name@id). null = solo formato clasico."
  type        = string
  default     = "ZEROEnergyDAO@256346898/ZERO-Energy-Frontend-Ultima@1459904522"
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
