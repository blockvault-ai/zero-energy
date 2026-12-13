# Políticas IAM para el usuario `web3`

Sustituir `ACCOUNT_ID` por el ID de la cuenta de AWS antes de pegarlas (no se versiona en el repo,
que es público). `../bootstrap/` hace esa sustitución sola al leer `deploy-policy.json`.

Crear como **políticas administradas** (*IAM → Policies → Create policy → JSON*) y adjuntarlas al usuario. No caben como políticas en línea (límite 2 048 caracteres).

| Fichero | Para quién | Cuándo |
| --- | --- | --- |
| [`bootstrap-policy.json`](bootstrap-policy.json) | Usuario `web3` (política `zero-web3-bootstrap`) | Solo para aplicar `../bootstrap/` (una vez). **Retirarla después** |
| [`deploy-policy.json`](deploy-policy.json) | **Rol de CI `zero-ci-deploy`** | No se adjunta a mano: `../bootstrap/` la lee y la aplica al rol (sin los bloques de claves y CloudShell) |

`web3` no necesita permisos de despliegue: los `apply` los hace GitHub Actions. Solo si algún día hay
que operar la pila principal desde local (recuperar el estado, un `destroy` sin CI), el admin puede
adjuntar `deploy-policy.json` a `web3` de forma temporal.

`bootstrap-policy.json` incluye además el autoservicio de claves de acceso y CloudShell.

## Advertencia

Quien puede crear políticas y cambiar la confianza de un rol puede escalar a administrador
(redactar una política `*` en `zero-ci-*` y hacer que el rol confíe en su propio usuario). Las
condiciones limitan los nombres de los recursos, no ese riesgo: por eso la política de bootstrap
es temporal.

## Orden

1. Admin: adjunta `zero-web3-bootstrap` a `web3`.
2. `web3`: crea una clave de acceso (o abre CloudShell en `eu-west-1`) y ejecuta
   `cd terraform/bootstrap && terraform init && terraform apply`.
3. Admin: retira `zero-web3-bootstrap`.
4. Desde aquí despliega GitHub Actions (roles `zero-ci-*`).
