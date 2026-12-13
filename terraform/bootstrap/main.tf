# ═══ Bootstrap de CI: OIDC de GitHub, roles, limite del nodo y estado ═════
# Lo aplica UNA VEZ un administrador de la cuenta. Despues todo despliega
# GitHub Actions con credenciales temporales (sin claves en GitHub).
#
#   zero-ci-plan      PRs del repo de contratos: terraform plan (solo lectura + estado)
#   zero-ci-deploy    environment protegido del repo de contratos: apply y reinicio del demo
#   zero-ci-frontend  environment protegido del repo del frontend: subir el build

data "aws_caller_identity" "current" {}

locals {
  account   = data.aws_caller_identity.current.account_id
  name      = "zero-${var.environment}"
  oidc_host = "token.actions.githubusercontent.com"
  oidc_arn  = var.create_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : data.aws_iam_openid_connect_provider.github[0].arn

  # Permisos de despliegue (../iam/deploy-policy.json, fuente unica) adaptados
  # a esta cuenta y region, sin el autoservicio de claves ni CloudShell.
  deploy_policy_source = jsondecode(replace(replace(
    file("${path.module}/../iam/deploy-policy.json"),
    "ACCOUNT_ID", local.account),
  "eu-west-1", var.region))
  deploy_statements = [
    for s in local.deploy_policy_source.Statement : s
    if !contains(["SelfServiceAccessKeys", "CloudShell"], s.Sid)
  ]
}

# ─── Proveedor OIDC de GitHub ───────────────────────────────────────────

resource "aws_iam_openid_connect_provider" "github" {
  count          = var.create_oidc_provider ? 1 : 0
  url            = "https://${local.oidc_host}"
  client_id_list = ["sts.amazonaws.com"]
  # AWS ya no valida la huella para GitHub; se mantiene por compatibilidad.
  thumbprint_list = [
    "6938fd4d98bab03faadb97b34396831e3780aea1",
    "1c58a3a8518e8759bf075b76b750d4f2df264fcd",
  ]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 0 : 1
  url   = "https://${local.oidc_host}"
}

# Confianza: solo tokens de GitHub para estos repos y contextos exactos.
# Se aceptan los dos formatos de `sub`: el clasico (repo:owner/name:...) y el
# inmutable con IDs (repo:owner@id/name@id:...), que GitHub usa en repos nuevos
# y que no cambia si se renombra el repo o la organizacion.
locals {
  contracts_subjects = compact(["repo:${var.contracts_repo}", var.contracts_repo_immutable == null ? "" : "repo:${var.contracts_repo_immutable}"])
  frontend_subjects  = compact(["repo:${var.frontend_repo}", var.frontend_repo_immutable == null ? "" : "repo:${var.frontend_repo_immutable}"])
}

data "aws_iam_policy_document" "trust" {
  for_each = {
    plan     = [for s in local.contracts_subjects : "${s}:pull_request"]
    deploy   = [for s in local.contracts_subjects : "${s}:environment:${var.github_environment}"]
    frontend = [for s in local.frontend_subjects : "${s}:environment:${var.github_environment}"]
  }

  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.oidc_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:sub"
      values   = each.value
    }
  }
}

# ─── Estado de Terraform ────────────────────────────────────────────────

resource "aws_s3_bucket" "state" {
  bucket = "zero-tfstate-${local.account}"
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ─── Limite del rol del nodo ────────────────────────────────────────────
# Quien despliega puede crear el rol del nodo, pero solo con este limite:
# asi no puede fabricar un rol con mas permisos y pasarlo a una instancia.

data "aws_iam_policy_document" "node_boundary" {
  statement {
    sid       = "ReadBundle"
    actions   = ["s3:GetObject"]
    resources = ["arn:aws:s3:::zero-*/*"]
  }

  statement {
    sid       = "ReadOwnParameters"
    actions   = ["ssm:GetParameter", "ssm:GetParameters"]
    resources = ["arn:aws:ssm:${var.region}:${local.account}:parameter/zero-*"]
  }

  # Lo que necesita el agente de SSM (AmazonSSMManagedInstanceCore).
  statement {
    sid = "SsmAgent"
    actions = [
      "ssm:DescribeAssociation",
      "ssm:GetDeployablePatchSnapshotForInstance",
      "ssm:GetDocument",
      "ssm:DescribeDocument",
      "ssm:GetManifest",
      "ssm:ListAssociations",
      "ssm:ListInstanceAssociations",
      "ssm:PutInventory",
      "ssm:PutComplianceItems",
      "ssm:PutConfigurePackageResult",
      "ssm:UpdateAssociationStatus",
      "ssm:UpdateInstanceAssociationStatus",
      "ssm:UpdateInstanceInformation",
      "ssmmessages:CreateControlChannel",
      "ssmmessages:CreateDataChannel",
      "ssmmessages:OpenControlChannel",
      "ssmmessages:OpenDataChannel",
      "ec2messages:AcknowledgeMessage",
      "ec2messages:DeleteMessage",
      "ec2messages:FailMessage",
      "ec2messages:GetEndpoint",
      "ec2messages:GetMessages",
      "ec2messages:SendReply",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "node_boundary" {
  name        = "zero-node-boundary"
  description = "Permissions boundary del rol del nodo demo de ZERO"
  policy      = data.aws_iam_policy_document.node_boundary.json
}

# ─── Rol de plan (PRs) ──────────────────────────────────────────────────

data "aws_iam_policy_document" "plan" {
  statement {
    sid       = "Identity"
    actions   = ["sts:GetCallerIdentity"]
    resources = ["*"]
  }

  statement {
    sid       = "StateReadWriteLock"
    actions   = ["s3:ListBucket", "s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
  }

  statement {
    sid       = "Ec2Read"
    actions   = ["ec2:Describe*"]
    resources = ["*"]
  }

  statement {
    sid       = "IamRead"
    actions   = ["iam:Get*", "iam:List*"]
    resources = ["arn:aws:iam::${local.account}:role/zero-*", "arn:aws:iam::${local.account}:instance-profile/zero-*"]
  }

  statement {
    sid       = "S3Read"
    actions   = ["s3:Get*", "s3:List*"]
    resources = ["arn:aws:s3:::zero-*", "arn:aws:s3:::zero-*/*"]
  }

  statement {
    sid       = "SsmRead"
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:ListTagsForResource"]
    resources = ["arn:aws:ssm:${var.region}:${local.account}:parameter/zero-*"]
  }

  statement {
    sid = "MetadataRead"
    actions = [
      "ssm:DescribeParameters",
      "cloudfront:Get*",
      "cloudfront:List*",
      "acm:DescribeCertificate",
      "acm:ListCertificates",
      "acm:ListTagsForCertificate",
      "route53:Get*",
      "route53:List*",
    ]
    resources = ["*"]
  }
}

# ─── Rol de despliegue (apply + reinicio del demo) ──────────────────────

data "aws_iam_policy_document" "deploy_extra" {
  statement {
    sid     = "ResetDemoNode"
    actions = ["ssm:SendCommand"]
    resources = [
      "arn:aws:ssm:${var.region}::document/AWS-RunShellScript",
    ]
  }

  statement {
    sid       = "ResetOnlyZeroInstances"
    actions   = ["ssm:SendCommand"]
    resources = ["arn:aws:ec2:${var.region}:${local.account}:instance/*"]
    condition {
      test     = "StringEquals"
      variable = "ssm:resourceTag/Project"
      values   = ["zero-energy"]
    }
  }

  statement {
    sid       = "ResetStatus"
    actions   = ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations"]
    resources = ["*"]
  }
}

# ─── Rol del frontend (subir el build) ──────────────────────────────────

data "aws_iam_policy_document" "frontend" {
  statement {
    sid     = "ReadDeployTargets"
    actions = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = [
      "arn:aws:ssm:${var.region}:${local.account}:parameter/${local.name}/frontend",
      "arn:aws:ssm:${var.region}:${local.account}:parameter/${local.name}/frontend/*",
    ]
  }

  statement {
    sid       = "ListBucket"
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::${local.name}-frontend-*"]
  }

  statement {
    sid       = "SyncObjects"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["arn:aws:s3:::${local.name}-frontend-*/*"]
  }

  statement {
    sid       = "Invalidate"
    actions   = ["cloudfront:CreateInvalidation", "cloudfront:GetInvalidation"]
    resources = ["arn:aws:cloudfront::${local.account}:distribution/*"]
  }
}

# ─── Roles ──────────────────────────────────────────────────────────────

locals {
  roles = {
    plan = {
      description = "GitHub Actions: terraform plan en PRs de ${var.contracts_repo}"
      policies    = { plan = data.aws_iam_policy_document.plan.json }
    }
    deploy = {
      description = "GitHub Actions: apply y reinicio del demo desde ${var.contracts_repo}"
      policies = {
        deploy = jsonencode({ Version = "2012-10-17", Statement = local.deploy_statements })
        extra  = data.aws_iam_policy_document.deploy_extra.json
      }
    }
    frontend = {
      description = "GitHub Actions: publicar el frontend desde ${var.frontend_repo}"
      policies    = { frontend = data.aws_iam_policy_document.frontend.json }
    }
  }

  role_policies = merge([
    for role, cfg in local.roles : {
      for name, json in cfg.policies : "${role}/${name}" => { role = role, name = name, json = json }
    }
  ]...)
}

resource "aws_iam_role" "ci" {
  for_each             = local.roles
  name                 = "zero-ci-${each.key}"
  description          = each.value.description
  assume_role_policy   = data.aws_iam_policy_document.trust[each.key].json
  max_session_duration = 3600
}

resource "aws_iam_policy" "ci" {
  for_each = local.role_policies
  name     = "zero-ci-${each.value.role}-${each.value.name}"
  policy   = each.value.json
}

resource "aws_iam_role_policy_attachment" "ci" {
  for_each   = local.role_policies
  role       = aws_iam_role.ci[each.value.role].name
  policy_arn = aws_iam_policy.ci[each.key].arn
}
