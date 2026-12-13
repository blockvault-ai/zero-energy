terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.70"
    }
  }

  # Primer apply con estado local (el bucket aun no existe); despues se migro
  # al bucket que crea esta misma pila:
  #   terraform init -migrate-state -backend-config="bucket=zero-tfstate-<ACCOUNT>"
  backend "s3" {
    key          = "bootstrap/terraform.tfstate"
    region       = "eu-west-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "zero-energy"
      Component = "ci-bootstrap"
      ManagedBy = "terraform"
    }
  }
}
