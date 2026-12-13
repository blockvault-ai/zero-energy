output "state_bucket" {
  value = aws_s3_bucket.state.id
}

output "node_boundary_arn" {
  value = aws_iam_policy.node_boundary.arn
}

output "role_arns" {
  value = { for k, r in aws_iam_role.ci : k => r.arn }
}

output "backend_hcl" {
  description = "Contenido de ../backend.hcl para trabajar en local."
  value       = <<-EOT
    bucket       = "${aws_s3_bucket.state.id}"
    key          = "${var.environment}/terraform.tfstate"
    region       = "${var.region}"
    encrypt      = true
    use_lockfile = true
  EOT
}

output "github_settings" {
  description = "Valores a cargar en cada repo (Settings → Secrets and variables → Actions → Variables)."
  value       = <<-EOT
    ${var.contracts_repo}
      variable AWS_REGION        = ${var.region}
      secret AWS_PLAN_ROLE_ARN   = ${aws_iam_role.ci["plan"].arn}
      secret AWS_DEPLOY_ROLE_ARN = ${aws_iam_role.ci["deploy"].arn}
      secret TF_STATE_BUCKET     = ${aws_s3_bucket.state.id}
      secret BASE_RPC_URL        = <RPC de Base; publico: https://mainnet.base.org>
      (repo publico: lo que lleva el ID de cuenta va como secreto para que no salga en los logs)

    ${var.frontend_repo}
      AWS_REGION            = ${var.region}
      AWS_FRONTEND_ROLE_ARN = ${aws_iam_role.ci["frontend"].arn}
      ZERO_ENV              = ${var.environment}
      VITE_WALLETCONNECT_PROJECT_ID = <project id de cloud.reown.com>

    En los dos repos: Environment "${var.github_environment}" con revisores obligatorios.
  EOT
}
