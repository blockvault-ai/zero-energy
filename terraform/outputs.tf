output "rpc_url" {
  description = "RPC publico del fork (HTTPS). Va en el JSON de entorno y en la wallet."
  value       = local.rpc_url
}

output "runtime_url" {
  description = "JSON de entorno para el frontend (VITE_ZERO_RUNTIME_URL)."
  value       = local.runtime_url
}

output "chain_id" {
  value = var.chain_id
}

output "node_host" {
  value = local.node_host
}

output "node_public_ip" {
  value = aws_eip.node.public_ip
}

output "instance_id" {
  value = aws_instance.node.id
}

output "ssm_session" {
  description = "Shell en el nodo sin SSH."
  value       = "aws ssm start-session --region ${var.region} --target ${aws_instance.node.id}"
}

output "frontend_url" {
  value = var.enable_frontend ? "https://${local.frontend_domain}" : null
}

output "frontend_bucket" {
  value = var.enable_frontend ? aws_s3_bucket.frontend[0].id : null
}

output "frontend_distribution_id" {
  value = var.enable_frontend ? aws_cloudfront_distribution.frontend[0].id : null
}

output "frontend_env" {
  description = "Variables para compilar el frontend contra este entorno."
  value       = "VITE_ZERO_RUNTIME_URL=${local.runtime_url}"
}
