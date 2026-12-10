resource "aws_cloudwatch_log_group" "s3_audit" {
  name              = "/aws/events/${var.project_name}-${var.environment}-s3-audit"
  retention_in_days = 365
  kms_key_id        = aws_kms_key.lambda.arn
}

resource "aws_cloudwatch_event_rule" "s3_deletions" {
  name        = "${var.project_name}-${var.environment}-s3-deletions"
  description = "Auditoria de eliminaciones de objetos S3"
  state       = "ENABLED"

  event_pattern = jsonencode({
    source        = ["aws.s3"]
    "detail-type" = ["Object Deleted"]

    account = [data.aws_caller_identity.current.account_id]

    detail = {
      bucket = {
        name = [
          aws_s3_bucket.frontend.id,
          aws_s3_bucket.files.id,
          aws_s3_bucket.access_logs.id
        ]
      }
      reason = ["DeleteObject"]
    }
  })
}

resource "aws_cloudwatch_log_resource_policy" "s3_audit" {
  policy_name = "${var.project_name}-${var.environment}-s3-audit"

  policy_document = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = [
            "events.amazonaws.com",
            "delivery.logs.amazonaws.com"
          ]
        }
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "${aws_cloudwatch_log_group.s3_audit.arn}:*"
      }
    ]
  })
}

resource "aws_cloudwatch_event_target" "s3_audit" {
  rule      = aws_cloudwatch_event_rule.s3_deletions.name
  target_id = "S3DeletionAudit"
  arn       = aws_cloudwatch_log_group.s3_audit.arn

  depends_on = [
    aws_cloudwatch_log_resource_policy.s3_audit
  ]
}

resource "aws_s3_bucket_notification" "frontend" {
  bucket      = aws_s3_bucket.frontend.id
  eventbridge = true

  depends_on = [aws_cloudwatch_event_target.s3_audit]
}

resource "aws_s3_bucket_notification" "files" {
  bucket      = aws_s3_bucket.files.id
  eventbridge = true

  depends_on = [aws_cloudwatch_event_target.s3_audit]
}

resource "aws_s3_bucket_notification" "access_logs" {
  bucket      = aws_s3_bucket.access_logs.id
  eventbridge = true

  depends_on = [aws_cloudwatch_event_target.s3_audit]
}
