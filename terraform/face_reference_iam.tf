locals {
  face_reference_enabled = var.environment == "dev" && var.enable_database && !var.enable_lambda_vpc
  face_function_name     = "${var.project_name}-${var.environment}-face-verification"
}

resource "aws_iam_policy" "face_reference" {
  count = local.face_reference_enabled ? 1 : 0
  name  = "${local.face_function_name}-restricted"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "PrivateFaceReferences"
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObjectVersion",
          "s3:DeleteObjectVersion"
        ]
        Resource = "${aws_s3_bucket.files.arn}/evidence/face-references/drivers/*"
      },
      {
        Sid    = "AnalyzeFaces"
        Effect = "Allow"
        Action = [
          "rekognition:DetectFaces",
          "rekognition:CompareFaces"
        ]
        Resource = "*"
        Condition = {
          StringEquals = {
            "aws:RequestedRegion" = var.aws_region
          }
        }
      },
      {
        Sid    = "EncryptReferences"
        Effect = "Allow"
        Action = [
          "kms:GenerateDataKey",
          "kms:Decrypt"
        ]
        Resource = aws_kms_key.lambda.arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.aws_region}.amazonaws.com"
          }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = [
              aws_s3_bucket.files.arn,
              "${aws_s3_bucket.files.arn}/evidence/face-references/drivers/*"
            ]
          }
        }
      },
      {
        Sid    = "DatabaseAccess"
        Effect = "Allow"
        Action = [
          "rds-data:ExecuteStatement",
          "rds-data:BeginTransaction",
          "rds-data:CommitTransaction",
          "rds-data:RollbackTransaction"
        ]
        Resource = aws_rds_cluster.arteco[0].arn
      },
      {
        Sid      = "DatabaseSecret"
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = aws_rds_cluster.arteco[0].master_user_secret[0].secret_arn
      },
      {
        Sid    = "OwnLogs"
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/lambda/${local.face_function_name}:log-stream:*"
      },
      {
        Sid    = "Tracing"
        Effect = "Allow"
        Action = [
          "xray:PutTraceSegments",
          "xray:PutTelemetryRecords",
          "xray:GetSamplingRules",
          "xray:GetSamplingTargets",
          "xray:GetSamplingStatisticSummaries"
        ]
        Resource = "*"
        Condition = {
          StringEquals = {
            "aws:RequestedRegion" = var.aws_region
          }
        }
      },
      {
        Sid      = "PreventPrivilegeEscalation"
        Effect   = "Deny"
        Action   = ["iam:*", "sts:AssumeRole"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_iam_role" "face_reference" {
  count = local.face_reference_enabled ? 1 : 0

  name                 = "${local.face_function_name}-role"
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume_role.json
  permissions_boundary = aws_iam_policy.face_reference[0].arn
}

resource "aws_iam_role_policy_attachment" "face_reference" {
  count = local.face_reference_enabled ? 1 : 0

  role       = aws_iam_role.face_reference[0].name
  policy_arn = aws_iam_policy.face_reference[0].arn
}
