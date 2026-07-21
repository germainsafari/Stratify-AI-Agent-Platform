variable "region" {
  type    = string
  default = "eu-central-1"
}

variable "container_image" {
  type        = string
  description = "Immutable ECR image URI with digest"
}

variable "adot_image" {
  type        = string
  description = "Immutable public ECR ADOT collector image URI with digest"
}

variable "database_password" {
  type      = string
  sensitive = true
}

variable "owner" {
  type = string
}

variable "services_enabled" {
  type    = bool
  default = false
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
