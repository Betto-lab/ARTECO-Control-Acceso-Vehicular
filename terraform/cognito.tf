
locals {
  cognito_redirect_urls = concat(
    ["https://${aws_cloudfront_distribution.frontend.domain_name}/"],
    var.environment == "dev" ? ["http://localhost:8080/"] : []
  )
}

resource "aws_cognito_user_pool" "arteco" {
  name                     = "${var.project_name}-${var.environment}-users"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_numbers                  = true
    require_symbols                  = true
    require_uppercase                = true
    temporary_password_validity_days = 3
  }

  mfa_configuration = "OPTIONAL"

  software_token_mfa_configuration {
    enabled = true
  }
}

resource "aws_cognito_user_pool_client" "web" {
  name                                 = "${var.project_name}-${var.environment}-web"
  user_pool_id                         = aws_cognito_user_pool.arteco.id
  generate_secret                      = false
  prevent_user_existence_errors        = "ENABLED"
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email"]
  callback_urls                        = local.cognito_redirect_urls
  logout_urls                          = local.cognito_redirect_urls
  supported_identity_providers         = ["COGNITO"]
}

resource "aws_cognito_user_pool_domain" "web" {
  domain       = "${var.project_name}-${var.environment}-${data.aws_caller_identity.current.account_id}"
  user_pool_id = aws_cognito_user_pool.arteco.id
}

resource "aws_cognito_user_group" "administrators" {
  name         = "administradores"
  user_pool_id = aws_cognito_user_pool.arteco.id
  description  = "Administradores de ARTECO"
}

resource "aws_cognito_user_group" "operators" {
  name         = "operadores"
  user_pool_id = aws_cognito_user_pool.arteco.id
  description  = "Operadores de acceso vehicular"
}