
resource "aws_db_subnet_group" "arteco" {
  count      = var.enable_database ? 1 : 0
  name       = "${var.project_name}-${var.environment}-db-subnets"
  subnet_ids = [aws_subnet.private_a.id, aws_subnet.private_b.id]
}

resource "aws_security_group" "database" {
  count       = var.enable_database ? 1 : 0
  name        = "${var.project_name}-${var.environment}-database-sg"
  description = "PostgreSQL solo desde las funciones Lambda de ARTECO"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "PostgreSQL desde Lambda"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.lambda_sg[0].id]
  }
}

resource "aws_rds_cluster_parameter_group" "arteco" {
  count       = var.enable_database ? 1 : 0
  name        = "${var.project_name}-${var.environment}-postgres17"
  family      = "aurora-postgresql17"
  description = "PostgreSQL logging parameters for ARTECO"

  parameter {
    name         = "log_statement"
    value        = "ddl"
    apply_method = "immediate"
  }

  parameter {
    name         = "log_min_duration_statement"
    value        = "1000"
    apply_method = "immediate"
  }

  parameter {
    name         = "log_parameter_max_length"
    value        = "0"
    apply_method = "immediate"
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-postgres17"
  }
}

resource "aws_rds_cluster" "arteco" {
  count                           = var.enable_database ? 1 : 0
  cluster_identifier              = "${var.project_name}-${var.environment}"
  engine                          = "aurora-postgresql"
  engine_version                  = "17.9"
  engine_mode                     = "provisioned"
  database_name                   = var.database_name
  master_username                 = "arteco_admin"
  manage_master_user_password     = true
  enable_http_endpoint            = true
  storage_encrypted               = true
  backup_retention_period         = 7
  preferred_backup_window         = "03:00-04:00"
  db_subnet_group_name            = aws_db_subnet_group.arteco[0].name
  db_cluster_parameter_group_name = aws_rds_cluster_parameter_group.arteco[0].name
  vpc_security_group_ids          = [aws_security_group.database[0].id]
  enabled_cloudwatch_logs_exports = ["postgresql"]
  deletion_protection             = var.environment != "dev"
  skip_final_snapshot             = false
  final_snapshot_identifier       = "${var.project_name}-${var.environment}-final"

  serverlessv2_scaling_configuration {
    min_capacity = 0.5
    max_capacity = 2
  }
}

resource "aws_rds_cluster_instance" "arteco" {
  count               = var.enable_database ? 1 : 0
  identifier          = "${var.project_name}-${var.environment}-01"
  cluster_identifier  = aws_rds_cluster.arteco[0].id
  instance_class      = "db.serverless"
  engine              = aws_rds_cluster.arteco[0].engine
  publicly_accessible = false
}
