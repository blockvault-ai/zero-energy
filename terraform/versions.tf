terraform {
  required_version = ">= 1.10" # use_lockfile del backend S3

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.70"
    }
    archive = {
      source  = "hashicorp/archive"
      version = ">= 2.4"
    }
  }

  # Estado remoto en S3 (bucket creado por bootstrap/). Configuracion parcial:
  #   local: terraform init -backend-config=backend.hcl
  #   CI:    -backend-config="bucket=..." (ver .github/workflows/terraform.yml)
  backend "s3" {}
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = "zero-energy"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

# CloudFront solo acepta certificados ACM de us-east-1.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      Project     = "zero-energy"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}
