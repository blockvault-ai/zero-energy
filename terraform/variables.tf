variable "region" {
  description = "Region AWS del nodo demo."
  type        = string
  default     = "eu-west-1"
}

variable "environment" {
  description = "Nombre del entorno (prefijo de recursos)."
  type        = string
  default     = "demo"
}

# ─── Nodo (Anvil fork de Base) ──────────────────────────────────────────

variable "instance_type" {
  description = "Tipo de instancia. Anvil en uso usa ~40-200 MB; el pico es la compilacion inicial (~2,5 GB), que se cubre con swap."
  type        = string
  default     = "t3.micro"
}

variable "use_spot" {
  description = "Instancia spot persistente (~70 % mas barata). Si AWS la interrumpe se detiene y vuelve sola; al arrancar, el demo se redespliega."
  type        = bool
  default     = true
}

variable "swap_gb" {
  description = "Swap en disco. Solo se nota en la compilacion del primer arranque."
  type        = number
  default     = 3
}

variable "root_volume_gb" {
  description = "Disco raiz (Ubuntu ~3 GB + toolchain ~2 GB + swap)."
  type        = number
  default     = 12
}

variable "base_rpc_url" {
  description = "RPC de Base Mainnet del que hace fork Anvil. El publico limita mucho: usa Alchemy/QuickNode/Infura. Se guarda en SSM (SecureString)."
  type        = string
  default     = "https://mainnet.base.org"
  sensitive   = true
}

variable "chain_id" {
  description = "Chain id del fork. Distinto de 8453 a proposito: lo firmado en el demo no vale en Base."
  type        = number
  default     = 845300
}

variable "fork_block_number" {
  description = "Bloque de Base fijo para el fork (reproducible). null = ultimo bloque."
  type        = number
  default     = null
}

variable "persist_state" {
  description = "Guardar el estado de Anvil en disco y recuperarlo al reiniciar. false = cada reinicio redespliega desde cero."
  type        = bool
  default     = false
}

variable "reset_schedule" {
  description = "Reinicio programado del demo (systemd OnCalendar, p. ej. \"*-*-* 04:00:00\"). Vacio = nunca."
  type        = string
  default     = ""
}

variable "demo_claimers" {
  description = "Wallets reales (MetaMask/WalletConnect) que reciben asignacion Genesis en el arbol de Merkle del demo."
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for a in var.demo_claimers : can(regex("^0x[0-9a-fA-F]{40}$", a))])
    error_message = "Cada claimer debe ser una direccion 0x de 40 hex."
  }
}

variable "ssh_cidr_blocks" {
  description = "CIDRs con SSH (22). Vacio = sin SSH; se entra por SSM Session Manager."
  type        = list(string)
  default     = []
}

variable "ssh_key_name" {
  description = "Key pair de EC2 para SSH (opcional)."
  type        = string
  default     = null
}

variable "node_permissions_boundary" {
  description = "Nombre de la politica limite del rol del nodo (la crea bootstrap/). null = sin limite (solo cuentas sin bootstrap)."
  type        = string
  default     = "zero-node-boundary"
}

variable "contracts_git_ref" {
  description = "Etiqueta informativa del codigo desplegado (commit o rama). No se usa para descargar: el bundle sale del working tree."
  type        = string
  default     = "working-tree"
}

# ─── Dominios (opcionales) ──────────────────────────────────────────────

variable "route53_zone_name" {
  description = "Zona de Route53 existente (p. ej. \"zero.energy\"). null = sin dominio propio: el nodo usa <ip>.sslip.io y el frontend el dominio de CloudFront."
  type        = string
  default     = null
}

variable "node_subdomain" {
  description = "Subdominio del nodo dentro de la zona (solo con route53_zone_name)."
  type        = string
  default     = "demo-rpc"
}

variable "frontend_subdomain" {
  description = "Subdominio del frontend dentro de la zona (solo con route53_zone_name)."
  type        = string
  default     = "demo"
}

# ─── Frontend ───────────────────────────────────────────────────────────

variable "enable_frontend" {
  description = "Crear el hosting estatico del frontend (S3 privado + CloudFront)."
  type        = bool
  default     = true
}

variable "acme_email" {
  description = "Email para Let's Encrypt (Caddy). Opcional."
  type        = string
  default     = ""
}
