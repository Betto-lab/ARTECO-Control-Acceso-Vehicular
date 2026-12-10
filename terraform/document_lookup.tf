locals {
  factiliza_enabled    = var.environment == "dev"
  document_lookup_name = "${var.project_name}-${var.environment}-document-lookup"
}

resource "aws_secretsmanager_secret" "factiliza" {
  count = local.factiliza_enabled ? 1 : 0

  name                    = "${var.project_name}/${var.environment}/factiliza"
  description             = "Private Factiliza API token"
  recovery_window_in_days = 7
}

data "archive_file" "document_lookup" {
  count = local.factiliza_enabled ? 1 : 0

  type        = "zip"
  source_file = "${path.module}/../lambda/document_lookup/index.py"
  output_path = "${path.module}/document_lookup.zip"
}

resource "aws_cloudwatch_log_group" "document_lookup" {
  count = local.factiliza_enabled ? 1 : 0

  name              = "/aws/lambda/${local.document_lookup_name}"
  retention_in_days = 7
  kms_key_id        = aws_kms_key.lambda.arn
}

resource "aws_iam_role" "document_lookup" {
  count = local.factiliza_enabled ? 1 : 0

  name               = "${local.document_lookup_name}-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

resource "aws_iam_role_policy" "document_lookup" {
  count = local.factiliza_enabled ? 1 : 0

  name = "document-lookup-restricted"
  role = aws_iam_role.document_lookup[0].name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = aws_secretsmanager_secret.factiliza[0].arn
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "${aws_cloudwatch_log_group.document_lookup[0].arn}:*"
      }
    ]
  })
}

resource "aws_lambda_function" "document_lookup" {
  count = local.factiliza_enabled ? 1 : 0

  function_name = local.document_lookup_name

  filename         = data.archive_file.document_lookup[0].output_path
  source_code_hash = data.archive_file.document_lookup[0].output_base64sha256

  role        = aws_iam_role.document_lookup[0].arn
  handler     = "index.lambda_handler"
  runtime     = "python3.12"
  timeout     = 20
  memory_size = 256
  kms_key_arn = aws_kms_key.lambda.arn

  environment {
    variables = {
      FACTILIZA_SECRET_ARN = aws_secretsmanager_secret.factiliza[0].arn
    }
  }

  depends_on = [
    aws_iam_role_policy.document_lookup
  ]
}

resource "aws_apigatewayv2_integration" "document_lookup" {
  count = local.factiliza_enabled ? 1 : 0

  api_id                 = aws_apigatewayv2_api.http_api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.document_lookup[0].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "document_lookup" {
  count = local.factiliza_enabled ? 1 : 0

  api_id               = aws_apigatewayv2_api.http_api.id
  route_key            = "POST /document-lookup"
  target               = "integrations/${aws_apigatewayv2_integration.document_lookup[0].id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.cognito.id
  authorization_scopes = ["openid"]
}

resource "aws_lambda_permission" "document_lookup" {
  count = local.factiliza_enabled ? 1 : 0

  statement_id  = "AllowDocumentLookupAPIGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.document_lookup[0].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http_api.execution_arn}/*/POST/document-lookup"
}
