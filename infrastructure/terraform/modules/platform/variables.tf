variable "name" {
  type = string
}

variable "region" {
  type = string
}

variable "vpc_cidr" {
  type = string
}

variable "container_image" {
  type = string
}

variable "adot_image" {
  type        = string
  description = "Immutable public ECR ADOT collector image URI with digest"
}

variable "database_name" {
  type = string
}

variable "database_username" {
  type = string
}

variable "database_password" {
  type      = string
  sensitive = true
}

variable "desired_count" {
  type    = number
  default = 2
}

variable "services_enabled" {
  type        = bool
  default     = false
  description = "Start ECS services only after the migration task succeeds"
}

variable "jwt_issuer" {
  type    = string
  default = "agent-platform-local"
}

variable "jwt_audience" {
  type    = string
  default = "agent-platform"
}

variable "jwt_algorithm" {
  type    = string
  default = "HS256"
}

variable "jwt_jwks_url" {
  type    = string
  default = ""
}

variable "tags" {
  type    = map(string)
  default = {}
}
