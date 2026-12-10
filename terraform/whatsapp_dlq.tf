resource "aws_sqs_queue" "whatsapp_dlq" {
  count = local.whatsapp_enabled ? 1 : 0

  name                      = "${local.whatsapp_name}-dlq"
  sqs_managed_sse_enabled   = true
  message_retention_seconds = 1209600

  tags = {
    Name = "${local.whatsapp_name}-dlq"
  }
}

resource "aws_cloudwatch_metric_alarm" "whatsapp_dlq" {
  count = local.whatsapp_enabled ? 1 : 0

  alarm_name          = "${local.whatsapp_name}-dlq-messages"
  alarm_description   = "Invocaciones asincronas fallidas de WhatsApp"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 60
  statistic           = "Maximum"
  threshold           = 1
  treat_missing_data  = "notBreaching"

  dimensions = {
    QueueName = aws_sqs_queue.whatsapp_dlq[0].name
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
}
