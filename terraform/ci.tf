# ═══ Datos para los workflows de GitHub Actions ══════════════════════════
# El repo del frontend no lee el estado de Terraform: toma de SSM lo que
# necesita para publicar. El rol de CI del frontend solo puede leer
# /zero-<env>/frontend/* (nunca el RPC de Base).

resource "aws_ssm_parameter" "ci_frontend_bucket" {
  count = var.enable_frontend ? 1 : 0
  name  = "/${local.name}/frontend/bucket"
  type  = "String"
  value = aws_s3_bucket.frontend[0].id
}

resource "aws_ssm_parameter" "ci_frontend_distribution" {
  count = var.enable_frontend ? 1 : 0
  name  = "/${local.name}/frontend/distribution-id"
  type  = "String"
  value = aws_cloudfront_distribution.frontend[0].id
}

resource "aws_ssm_parameter" "ci_frontend_url" {
  count = var.enable_frontend ? 1 : 0
  name  = "/${local.name}/frontend/url"
  type  = "String"
  value = "https://${local.frontend_domain}"
}

resource "aws_ssm_parameter" "ci_runtime_url" {
  name  = "/${local.name}/frontend/runtime-url"
  type  = "String"
  value = local.runtime_url
}

# Para el workflow de reinicio del demo (SSM SendCommand).
resource "aws_ssm_parameter" "ci_node_instance" {
  name  = "/${local.name}/node/instance-id"
  type  = "String"
  value = aws_instance.node.id
}
