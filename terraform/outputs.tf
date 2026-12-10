output "api_url" {
  description = "URL publica del API Gateway"
  value       = aws_apigatewayv2_api.http_api.api_endpoint
}

output "upload_endpoint" {
  description = "Endpoint POST para cargar archivos"
  value       = "${aws_apigatewayv2_api.http_api.api_endpoint}/upload"
}

output "bucket_name" {
  description = "Nombre del bucket S3"
  value       = aws_s3_bucket.files.bucket
}

output "sqs_queue_url" {
  description = "URL de la cola principal SQS"
  value       = aws_sqs_queue.main.url
}

output "dlq_url" {
  description = "URL de la Dead Letter Queue"
  value       = aws_sqs_queue.dlq.url
}

output "upload_lambda_name" {
  value = aws_lambda_function.upload.function_name
}

output "processor_lambda_name" {
  value = aws_lambda_function.processor.function_name
}

output "vehicle_access_endpoint" {
  description = "Endpoint autenticado para eventos vehiculares"
  value       = "${aws_apigatewayv2_api.http_api.api_endpoint}/vehicle-access"
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.arteco.id
}

output "database_endpoint" {
  description = "Endpoint de Aurora cuando enable_database=true"
  value       = var.enable_database ? aws_rds_cluster.arteco[0].endpoint : null
  sensitive   = true
}

output "frontend_url" {
  description = "URL HTTPS del frontend ARTECO distribuido por CloudFront"
  value       = "https://${aws_cloudfront_distribution.frontend.domain_name}"
}

output "frontend_bucket_name" {
  description = "Bucket privado que contiene los archivos del frontend"
  value       = aws_s3_bucket.frontend.bucket
}

output "frontend_distribution_id" {
  description = "Identificador de CloudFront usado por Ansible para invalidar la caché"
  value       = aws_cloudfront_distribution.frontend.id
}

output "cognito_client_id" {
  description = "Identificador publico del cliente web Cognito"
  value       = aws_cognito_user_pool_client.web.id
}

output "cognito_domain" {
  description = "URL de autenticacion Cognito"
  value       = "https://${aws_cognito_user_pool_domain.web.domain}.auth.${var.aws_region}.amazoncognito.com"
}

output "frontend_kms_key_arn" {
  description = "Clave KMS utilizada para publicar el frontend"
  value       = aws_kms_key.lambda.arn
}

output "database_migration_config" {
  description = "Configuracion de Data API para migraciones"
  sensitive   = true

  value = var.enable_database ? {
    cluster_arn = aws_rds_cluster.arteco[0].arn
    secret_arn  = aws_rds_cluster.arteco[0].master_user_secret[0].secret_arn
    database    = var.database_name
  } : null
}
