# Demo environment — Terraform

Servidor en AWS con un **fork de Base Mainnet en Anvil**, los contratos de ZERO desplegados y el JSON de entorno que consume el frontend. Opcionalmente, hosting estático del frontend (S3 + CloudFront).

Todo lo de AWS vive aquí. El build del frontend se publica con [`scripts/deploy_frontend.sh`](scripts/deploy_frontend.sh).

## Arquitectura

```mermaid
flowchart LR
    U["Navegador<br/>dApp Vue"] -->|HTTPS| CF["CloudFront<br/>(S3 privado, OAC)"]
    U -->|"/zero.runtime.json"| C
    U -->|"JSON-RPC /rpc"| C
    W["MetaMask / WalletConnect"] -->|"JSON-RPC /rpc<br/>chain 845300"| C

    subgraph EC2["EC2 · Ubuntu 24.04 · EIP"]
        C["Caddy<br/>TLS Let's Encrypt"] --> A["Anvil<br/>127.0.0.1:8545"]
        C --> J["/var/www/zero/<br/>zero.runtime.json"]
        D["zero-deploy<br/>ape run deploy_demo"] -->|deploy + seed| A
        D -->|escribe| J
    end

    A -->|"estado bajo demanda"| B["RPC Base Mainnet<br/>(SSM SecureString)"]
    S3["S3 artifacts<br/>bundle de contratos"] -->|boot| D
```

| Pieza | Detalle |
| --- | --- |
| Red | VPC propia `10.42.0.0/16`, una subred pública, IP elástica |
| Nodo | `t3.medium`, IMDSv2, disco cifrado, acceso por **SSM Session Manager** (SSH opcional) |
| Puertos | 80/443 (Caddy). Anvil solo escucha en `127.0.0.1` |
| TLS | Caddy + Let's Encrypt sobre `<ip>.sslip.io` (sin dominio) o `node_subdomain.route53_zone_name` |
| Chain id | `845300`, distinto de Base (`8453`): una firma del demo no se puede reproducir en mainnet |
| Secretos | RPC de Base en SSM Parameter Store (SecureString), leído en cada arranque |
| Código | Bundle zip del working tree (`contracts/`, `scripts/`, `tests/utils/`, `ape-config.yaml`) en S3 |

## Arranque del nodo

`user-data` instala Python + Ape (versiones de [`requirements-demo.txt`](../requirements-demo.txt)), Foundry y Caddy, compila los contratos y deja tres unidades systemd:

| Unidad | Qué hace |
| --- | --- |
| `zero-anvil.service` | `scripts/start_demo.sh` (fork, chain `845300`). Al (re)arrancar lanza `zero-deploy` |
| `zero-deploy.service` | Espera al RPC y ejecuta `ape run deploy_demo --network base:demo:node --skip-if-deployed` |
| `zero-demo-reset.timer` | Solo con `reset_schedule`: fork nuevo + redespliegue |

`deploy_demo.py` reutiliza `deploy.py` (cableado de producción sin cambios) y añade lo propio del demo: faucet de ZREC, árbol de Merkle con las cuentas de Anvil y `demo_claimers`, actividad de ejemplo y el JSON de entorno. Ver [`scripts/README.md`](../scripts/README.md).

Cambiar contratos, scripts o variables **reemplaza la instancia** (`user_data_replace_on_change`); la IP elástica y el hostname se conservan.

## CI/CD con GitHub Actions (recomendado)

Sin claves de AWS en GitHub: los workflows piden credenciales temporales por **OIDC**.

```mermaid
flowchart LR
    subgraph GH["GitHub Actions"]
        PR["PR (zero-energy)"] -->|plan| RP[zero-ci-plan]
        M["main + aprobación (zero-energy)"] -->|apply · reset| RD[zero-ci-deploy]
        F["main + aprobación (frontend)"] -->|s3 sync · invalidation| RF[zero-ci-frontend]
    end
    RP & RD --> ST[("S3 zero-tfstate-ACCOUNT<br/>estado + lock")]
    RD --> AWS["VPC · EC2 · S3 · SSM · CloudFront"]
    RF -->|"lee /zero-demo/frontend/*"| SSM[(SSM)]
    RF --> CDN[S3 frontend + CloudFront]
```

| Workflow | Repo | Disparo | Qué hace |
| --- | --- | --- | --- |
| `contracts.yml` | zero-energy | PR / main | `ape compile` + `ape test` (los de fork se saltan) |
| `terraform.yml` | zero-energy | PR | `fmt`, `validate`, **plan comentado en el PR** |
| `terraform.yml` | zero-energy | main / manual | **apply** en el environment `demo` (aprobación) |
| `demo-reset.yml` | zero-energy | manual | Fork nuevo + redespliegue por SSM, espera al JSON nuevo |
| `ci.yml` | frontend | PR / main | `typecheck` + `build` |
| `deploy.yml` | frontend | main / manual | Build contra el `runtime_url` del demo, S3 + invalidación |

### Puesta en marcha (una vez)

1. **Bootstrap** ([`bootstrap/`](bootstrap/)): proveedor OIDC de GitHub, los tres roles, el bucket de estado y el límite `zero-node-boundary`. **Aplicado el 2026-12-13** (`eu-west-1`); su estado vive en `s3://zero-tfstate-<ACCOUNT_ID>/bootstrap/terraform.tfstate`.
   ```bash
   cd terraform/bootstrap
   terraform init -backend-config="bucket=zero-tfstate-<ACCOUNT_ID>"
   terraform output github_settings         # valores para los dos repos
   ```
   En una cuenta nueva: comentar el `backend "s3"` de `bootstrap/versions.tf`, `terraform apply` con estado local y después `terraform init -migrate-state -backend-config="bucket=zero-tfstate-<ACCOUNT>"`.
2. En **cada repo**: *Settings → Environments → `demo`* con revisores obligatorios, y las variables de `github_settings` (*Secrets and variables → Actions*). En zero-energy, el secreto `BASE_RPC_URL`.
3. Merge a `main` en zero-energy → aprobar → `apply`. Después, merge (o *Run workflow*) en el frontend.

Los roles solo aceptan tokens de esos repos y contextos (`pull_request` para plan, `environment:demo` para desplegar); un PR desde un fork no obtiene credenciales.

**El rol del nodo** solo se puede crear con el límite `zero-node-boundary` y con `AmazonSSMManagedInstanceCore` como única política gestionada: quien despliega no puede fabricar un rol más potente y pasarlo a una instancia.

## Uso local

```bash
cd terraform
cp backend.hcl.example backend.hcl               # bucket de `bootstrap output state_bucket`
terraform init -backend-config=backend.hcl
export TF_VAR_base_rpc_url=https://base-mainnet.g.alchemy.com/v2/<KEY>
terraform apply -var-file=demo.tfvars
```

[`iam/deploy-policy.json`](iam/deploy-policy.json) es la fuente de los permisos del rol `zero-ci-deploy`. Para operar desde local (solo en caso de emergencia), el admin la adjunta temporalmente al usuario; requiere el bootstrap, por el límite del nodo.

El primer arranque tarda ~5-8 min (toolchain + compilación + despliegue). Comprobar:

```bash
curl -s "$(terraform output -raw runtime_url)" | jq '.contracts'
curl -s -X POST "$(terraform output -raw rpc_url)" -H 'content-type: application/json' \
  --data '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}'
```

Publicar el frontend:

```bash
FRONTEND_DIR=~/dev/ZERO-Energy-Frontend-Ultima \
VITE_WALLETCONNECT_PROJECT_ID=<reown project id> \
./scripts/deploy_frontend.sh
```

En desarrollo local basta con `VITE_ZERO_RUNTIME_URL=$(terraform output -raw runtime_url) npm run dev`.

## Operación

```bash
$(terraform output -raw ssm_session)                 # shell en el nodo
sudo journalctl -u zero-anvil -u zero-deploy -f       # logs
sudo tail -f /var/log/zero-setup.log                  # bootstrap
sudo zero-demo-reset                                  # demo desde cero
```

## Variables principales

| Variable | Por defecto | Uso |
| --- | --- | --- |
| `base_rpc_url` | RPC público | **Usar uno con cuota** (Alchemy, QuickNode): un fork hace muchas lecturas |
| `fork_block_number` | `null` | Fork reproducible |
| `demo_claimers` | `[]` | Wallets reales con asignación Genesis (Preventa 10 000 + Méritos 5 000) |
| `persist_state` | `false` | Guardar el estado de Anvil entre reinicios |
| `reset_schedule` | `""` | Reinicio programado (`OnCalendar`) |
| `route53_zone_name` | `null` | Dominio propio para nodo y frontend (ACM + alias) |
| `enable_frontend` | `true` | S3 + CloudFront para la dApp |
| `ssh_cidr_blocks` | `[]` | Abrir SSH; por defecto solo SSM |

## Seguridad (demo)

- El RPC es **público y sin autenticación**: cualquiera puede llamar a `anvil_*` / `evm_*` (faucet, tiempo, incluso `anvil_reset`). Es un entorno desechable; `zero-demo-reset` o un `terraform apply` lo restauran.
- Las cuentas de Anvil usan el mnemonic público de test. Nunca enviar fondos reales a esas direcciones en ninguna red.
- El chain id propio impide reutilizar en Base Mainnet las transacciones firmadas en el demo.

## Coste aproximado

Precios de `eu-west-1`, mes de 730 h (diciembre de 2026). El spot varía; su tope es el precio on-demand.

| Concepto | Antes | Ahora |
| --- | --- | --- |
| EC2 | `t3.medium` on-demand, 0,0456 USD/h → **33,3** | `t3.micro` **spot**, ~0,0033 USD/h → **~2,4** (tope 8,3) |
| IPv4 pública (EIP) | 0,005 USD/h → 3,65 | 3,65 |
| Disco gp3 | 20 GB → 1,76 | 12 GB → 1,06 |
| S3, CloudFront, SSM | < 0,1 (capa gratuita permanente de CloudFront: 1 TB y 10 M peticiones) | < 0,1 |
| **Total** | **~39 USD/mes** | **~7 USD/mes** (máx. ~13) |

- Lo que queda es casi todo fijo: la IPv4 pública (AWS la cobra siempre) y el disco. Parar la instancia de noche solo ahorraría ~2 USD/mes.
- Coste 0 entre demos: `terraform destroy` (o `-target=aws_instance.node`) y volver a aplicar cuando haga falta (~10 min).
- T3 en modo `unlimited`: solo se cobran créditos extra si la CPU media de 24 h supera el 10 %; Anvil en reposo está muy por debajo.
