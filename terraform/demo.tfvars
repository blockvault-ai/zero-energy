# Variables NO secretas del entorno demo (versionadas; las usa CI).
# El RPC de Base es secreto: TF_VAR_base_rpc_url (local) o el secreto BASE_RPC_URL (CI).

region      = "eu-west-1"
environment = "demo"

# Wallets reales (MetaMask / WalletConnect) con asignacion Genesis en el demo.
demo_claimers = []

# Reinicio diario del demo (vacio = nunca).
reset_schedule = ""

enable_frontend = true
