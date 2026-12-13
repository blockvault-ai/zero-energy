# ═══ Nodo demo: Anvil fork de Base + contratos ZERO + Caddy (TLS) ═══════

locals {
  name        = "zero-${var.environment}"
  use_domain  = var.route53_zone_name != null
  node_host   = local.use_domain ? "${var.node_subdomain}.${var.route53_zone_name}" : "${replace(aws_eip.node.public_ip, ".", "-")}.sslip.io"
  rpc_url     = "https://${local.node_host}/rpc"
  runtime_url = "https://${local.node_host}/zero.runtime.json"

  # Codigo que se despliega: contratos, scripts y la utilidad de Merkle.
  bundle_root = abspath("${path.module}/..")
  bundle_files = setunion(
    fileset(local.bundle_root, "contracts/**/*.sol"),
    fileset(local.bundle_root, "scripts/*.{py,sh}"),
    fileset(local.bundle_root, "tests/utils/*.py"),
    toset(["ape-config.yaml", "requirements-demo.txt"]),
  )
}

data "aws_availability_zones" "available" {
  state = "available"
}

# ─── Red ────────────────────────────────────────────────────────────────

resource "aws_vpc" "this" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = local.name }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = local.name }
}

resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.this.id
  cidr_block              = "10.42.1.0/24"
  availability_zone       = data.aws_availability_zones.available.names[0]
  map_public_ip_on_launch = false
  tags                    = { Name = "${local.name}-public" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }

  tags = { Name = "${local.name}-public" }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

resource "aws_security_group" "node" {
  name        = "${local.name}-node"
  description = "ZERO demo node: HTTPS RPC via Caddy"
  vpc_id      = aws_vpc.this.id

  ingress {
    description = "HTTP (ACME challenge + redirect)"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "HTTPS (RPC + runtime config)"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  dynamic "ingress" {
    for_each = length(var.ssh_cidr_blocks) > 0 ? [1] : []
    content {
      description = "SSH"
      from_port   = 22
      to_port     = 22
      protocol    = "tcp"
      cidr_blocks = var.ssh_cidr_blocks
    }
  }

  egress {
    description = "Egress: Base RPC, apt, pip, GitHub (foundry), ACME"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${local.name}-node" }
}

# IP fija: el hostname sslip.io (y el certificado) sobreviven a reemplazar la instancia.
resource "aws_eip" "node" {
  domain = "vpc"
  tags   = { Name = "${local.name}-node" }
}

# ─── Bundle de contratos (S3) ───────────────────────────────────────────

data "archive_file" "bundle" {
  type        = "zip"
  output_path = "${path.module}/.build/zero-contracts.zip"

  dynamic "source" {
    for_each = local.bundle_files
    content {
      content  = file("${local.bundle_root}/${source.value}")
      filename = source.value
    }
  }
}

resource "aws_s3_bucket" "artifacts" {
  bucket_prefix = "${local.name}-artifacts-"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_object" "bundle" {
  bucket      = aws_s3_bucket.artifacts.id
  key         = "contracts/${data.archive_file.bundle.output_sha256}.zip"
  source      = data.archive_file.bundle.output_path
  source_hash = data.archive_file.bundle.output_sha256
}

# ─── Secretos (SSM) ─────────────────────────────────────────────────────

resource "aws_ssm_parameter" "base_rpc_url" {
  name  = "/${local.name}/base-rpc-url"
  type  = "SecureString"
  value = var.base_rpc_url
}

# ─── IAM: leer el bundle y el RPC; acceso por Session Manager ───────────

data "aws_iam_policy_document" "assume_ec2" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

data "aws_caller_identity" "current" {}

resource "aws_iam_role" "node" {
  name_prefix        = "${local.name}-node-"
  assume_role_policy = data.aws_iam_policy_document.assume_ec2.json

  # Limite creado por bootstrap/: aunque alguien edite la politica inline,
  # el rol del nodo nunca puede superar lo que el limite permite.
  permissions_boundary = var.node_permissions_boundary == null ? null : "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.node_permissions_boundary}"
}

resource "aws_iam_role_policy_attachment" "ssm_core" {
  role       = aws_iam_role.node.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

data "aws_iam_policy_document" "node" {
  statement {
    sid       = "ReadBundle"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.artifacts.arn}/contracts/*"]
  }

  statement {
    sid       = "ReadRpcSecret"
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.base_rpc_url.arn]
  }
}

resource "aws_iam_role_policy" "node" {
  name   = "zero-node"
  role   = aws_iam_role.node.id
  policy = data.aws_iam_policy_document.node.json
}

resource "aws_iam_instance_profile" "node" {
  name_prefix = "${local.name}-node-"
  role        = aws_iam_role.node.name
}

# ─── Instancia ──────────────────────────────────────────────────────────

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

resource "aws_instance" "node" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.node.id]
  iam_instance_profile   = aws_iam_instance_profile.node.name
  key_name               = var.ssh_key_name

  # Spot persistente: si AWS la interrumpe se DETIENE (disco y EIP intactos) y
  # se reinicia sola cuando vuelve la capacidad. Al destruir, el provider
  # cancela la peticion spot. Precio maximo = on-demand.
  dynamic "instance_market_options" {
    for_each = var.use_spot ? [1] : []
    content {
      market_type = "spot"
      spot_options {
        spot_instance_type             = "persistent"
        instance_interruption_behavior = "stop"
      }
    }
  }

  # "unlimited": T3 en modo standard arranca sin creditos y la compilacion
  # inicial iria al 10 % de CPU. En reposo Anvil apenas usa CPU, asi que no
  # hay cargos extra (solo se cobra si la media de 24 h supera el 10 %).
  credit_specification {
    cpu_credits = "unlimited"
  }

  # Cambiar contratos, scripts o configuracion reemplaza la instancia (la EIP se conserva).
  user_data_replace_on_change = true
  user_data = templatefile("${path.module}/templates/user-data.sh.tftpl", {
    region         = var.region
    bundle_s3_uri  = "s3://${aws_s3_bucket.artifacts.id}/${aws_s3_object.bundle.key}"
    rpc_param_name = aws_ssm_parameter.base_rpc_url.name
    node_host      = local.node_host
    public_rpc_url = local.rpc_url
    chain_id       = var.chain_id
    fork_block     = var.fork_block_number == null ? "" : tostring(var.fork_block_number)
    persist_state  = var.persist_state
    reset_schedule = var.reset_schedule
    demo_claimers  = join(",", var.demo_claimers)
    acme_email     = var.acme_email
    eip_public_ip  = aws_eip.node.public_ip
    swap_gb        = var.swap_gb
  })

  metadata_options {
    http_tokens = "required" # IMDSv2
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = var.root_volume_gb
    encrypted   = true
  }

  tags = {
    Name      = "${local.name}-node"
    CodeRef   = var.contracts_git_ref
    BundleSha = substr(data.archive_file.bundle.output_sha256, 0, 12)
  }
}

resource "aws_eip_association" "node" {
  instance_id   = aws_instance.node.id
  allocation_id = aws_eip.node.id
}

# ─── DNS propio (opcional) ──────────────────────────────────────────────

data "aws_route53_zone" "this" {
  count = local.use_domain ? 1 : 0
  name  = var.route53_zone_name
}

resource "aws_route53_record" "node" {
  count   = local.use_domain ? 1 : 0
  zone_id = data.aws_route53_zone.this[0].zone_id
  name    = local.node_host
  type    = "A"
  ttl     = 300
  records = [aws_eip.node.public_ip]
}
