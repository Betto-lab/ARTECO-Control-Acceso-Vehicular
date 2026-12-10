resource "aws_backup_vault" "arteco" {
  count = var.enable_database ? 1 : 0

  name          = "${var.project_name}-${var.environment}-backup"
  kms_key_arn   = aws_kms_key.lambda.arn
  force_destroy = false
}

resource "aws_iam_role" "backup" {
  count = var.enable_database ? 1 : 0

  name = "${var.project_name}-${var.environment}-backup-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "backup.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "backup" {
  count = var.enable_database ? 1 : 0

  role       = aws_iam_role.backup[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
}

resource "aws_backup_plan" "arteco" {
  count = var.enable_database ? 1 : 0

  name = "${var.project_name}-${var.environment}-daily-backup"

  rule {
    rule_name         = "daily-aurora-backup"
    target_vault_name = aws_backup_vault.arteco[0].name
    schedule          = "cron(0 15 * * ? *)"
    start_window      = 60
    completion_window = 180

    lifecycle {
      delete_after = 7
    }
  }
}

resource "aws_backup_selection" "aurora" {
  count = var.enable_database ? 1 : 0

  name         = "${var.project_name}-${var.environment}-aurora"
  plan_id      = aws_backup_plan.arteco[0].id
  iam_role_arn = aws_iam_role.backup[0].arn

  resources = [
    aws_rds_cluster.arteco[0].arn
  ]

  depends_on = [
    aws_iam_role_policy_attachment.backup
  ]
}
