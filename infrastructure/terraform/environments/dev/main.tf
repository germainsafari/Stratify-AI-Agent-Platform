terraform {
  required_version = ">= 1.9.0, < 2.0.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.100"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Environment = "dev", Project = "enterprise-agent-platform" }
  }
}

module "platform" {
  source            = "../../modules/platform"
  name              = "agent-platform-dev"
  region            = var.region
  vpc_cidr          = "10.42.0.0/16"
  container_image   = var.container_image
  adot_image        = var.adot_image
  database_name     = "agent_platform"
  database_username = "platform"
  database_password = var.database_password
  desired_count     = 2
  services_enabled  = var.services_enabled
  jwt_issuer        = var.jwt_issuer
  jwt_audience      = var.jwt_audience
  jwt_algorithm     = var.jwt_algorithm
  jwt_jwks_url      = var.jwt_jwks_url
  tags              = { Owner = var.owner }
}

output "url" {
  value = module.platform.url
}

output "ecr_repository_url" {
  value = module.platform.ecr_repository_url
}

output "cluster_name" {
  value = module.platform.cluster_name
}

output "migration_task_definition_arn" {
  value = module.platform.migration_task_definition_arn
}

output "private_subnet_ids" {
  value = module.platform.private_subnet_ids
}

output "application_security_group_id" {
  value = module.platform.application_security_group_id
}
