locals {
  whatsapp_enabled = var.environment == "dev" && var.enable_database && !var.enable_lambda_vpc
  whatsapp_name    = "${var.project_name}-${var.environment}-whatsapp-alerts"
}

resource "aws_secretsmanager_secret" "twilio" {
  count                   = local.whatsapp_enabled ? 1 : 0
  name                    = "${var.project_name}/${var.environment}/twilio"
  description             = "Private Twilio WhatsApp Sandbox credentials"
  recovery_window_in_days = 7
}

resource "aws_cloudwatch_log_group" "whatsapp" {
  count             = local.whatsapp_enabled ? 1 : 0
  name              = "/aws/lambda/${local.whatsapp_name}"
  retention_in_days = 7
  kms_key_id        = aws_kms_key.lambda.arn
}

resource "aws_iam_policy" "whatsapp" {
  count = local.whatsapp_enabled ? 1 : 0
  name  = "${local.whatsapp_name}-restricted"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["rds-data:ExecuteStatement"]
        Resource = aws_rds_cluster.arteco[0].arn
      },
      {
        Effect = "Allow"
        Action = ["secretsmanager:GetSecretValue"]
        Resource = [
          aws_rds_cluster.arteco[0].master_user_secret[0].secret_arn,
          aws_secretsmanager_secret.twilio[0].arn
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "${aws_cloudwatch_log_group.whatsapp[0].arn}:*"
      },
      {
        Effect   = "Deny"
        Action   = ["iam:*", "sts:AssumeRole"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_iam_role" "whatsapp" {
  count                = local.whatsapp_enabled ? 1 : 0
  name                 = "${local.whatsapp_name}-role"
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume_role.json
  permissions_boundary = aws_iam_policy.whatsapp[0].arn
}

resource "aws_iam_role_policy_attachment" "whatsapp" {
  count      = local.whatsapp_enabled ? 1 : 0
  role       = aws_iam_role.whatsapp[0].name
  policy_arn = aws_iam_policy.whatsapp[0].arn
}

data "archive_file" "whatsapp" {
  count       = local.whatsapp_enabled ? 1 : 0
  type        = "zip"
  source_file = "${path.module}/../lambda/whatsapp_alerts/index.py"
  output_path = "${path.module}/whatsapp_alerts.zip"
}

resource "aws_lambda_function" "whatsapp" {
  count            = local.whatsapp_enabled ? 1 : 0
  function_name    = local.whatsapp_name
  filename         = data.archive_file.whatsapp[0].output_path
  source_code_hash = data.archive_file.whatsapp[0].output_base64sha256

  role        = aws_iam_role.whatsapp[0].arn
  handler     = "index.lambda_handler"
  runtime     = "python3.12"
  timeout     = 45
  memory_size = 256
  kms_key_arn = aws_kms_key.lambda.arn

  environment {
    variables = {
      DB_CLUSTER_ARN    = aws_rds_cluster.arteco[0].arn
      DB_SECRET_ARN     = aws_rds_cluster.arteco[0].master_user_secret[0].secret_arn
      DB_NAME           = var.database_name
      TWILIO_SECRET_ARN = aws_secretsmanager_secret.twilio[0].arn
    }
  }

  depends_on = [
    aws_iam_role_policy_attachment.whatsapp,
    aws_cloudwatch_log_group.whatsapp
  ]
}

resource "aws_cloudwatch_event_rule" "whatsapp" {
  count               = local.whatsapp_enabled ? 1 : 0
  name                = "${local.whatsapp_name}-schedule"
  schedule_expression = "rate(1 minute)"
  state               = "ENABLED"
}

resource "aws_lambda_permission" "whatsapp_eventbridge" {
  count         = local.whatsapp_enabled ? 1 : 0
  statement_id  = "AllowEventBridgeWhatsApp"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.whatsapp[0].function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.whatsapp[0].arn
}

resource "aws_cloudwatch_event_target" "whatsapp" {
  count     = local.whatsapp_enabled ? 1 : 0
  rule      = aws_cloudwatch_event_rule.whatsapp[0].name
  target_id = "WhatsAppAlerts"
  arn       = aws_lambda_function.whatsapp[0].arn

  retry_policy {
    maximum_event_age_in_seconds = 60
    maximum_retry_attempts       = 0
  }

  depends_on = [aws_lambda_permission.whatsapp_eventbridge]
}
