terraform {
  required_version = ">= 1.5, < 2.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = "eu-central-1"
}

variable "image_tag" {
  description = "Tag of the arm64 image already pushed to the ECR repository."
  type        = string
}

variable "classifier_backend" {
  description = "Use bedrock for LLM triage or keyword for the baseline."
  type        = string
  default     = "bedrock"
  validation {
    condition     = contains(["keyword", "bedrock"], var.classifier_backend)
    error_message = "classifier_backend must be keyword or bedrock."
  }
}

data "aws_caller_identity" "current" {}

locals {
  bedrock_model_id = "openai.gpt-oss-20b-1:0"
}

resource "aws_ecr_repository" "app" {
  name         = "ticket-triage"
  force_delete = true
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/aws/lambda/ticket-triage"
  retention_in_days = 14
}

resource "aws_iam_role" "app" {
  name = "ticket-triage"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
      Action = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "logs" {
  name = "ticket-triage-logs"
  role = aws_iam_role.app.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "logs:CreateLogStream",
        "logs:PutLogEvents",
      ]
      Resource = "${aws_cloudwatch_log_group.app.arn}:*"
    }]
  })
}

resource "aws_lambda_function" "app" {
  function_name = "ticket-triage"
  role          = aws_iam_role.app.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.app.repository_url}:${var.image_tag}"
  architectures = ["arm64"]
  # A new structured-output schema can require about 90 seconds to compile.
  timeout     = var.classifier_backend == "bedrock" ? 150 : 30
  memory_size = var.classifier_backend == "bedrock" ? 256 : 128

  environment {
    variables = {
      TRIAGE_BACKEND   = var.classifier_backend
      BEDROCK_MODEL_ID = local.bedrock_model_id
    }
  }

  depends_on = [aws_iam_role_policy.logs, aws_iam_role_policy.bedrock]
}

resource "aws_iam_role_policy" "bedrock" {
  count = var.classifier_backend == "bedrock" ? 1 : 0
  name  = "ticket-triage-bedrock"
  role  = aws_iam_role.app.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = "bedrock:InvokeModel"
      Resource = [
        "arn:aws:bedrock:eu-central-1::foundation-model/${local.bedrock_model_id}",
        "arn:aws:bedrock:eu-central-1:${data.aws_caller_identity.current.account_id}:project/default",
      ]
    }]
  })
}

output "repository_url" {
  description = "ECR repository URL for tagging and pushing the container image."
  value       = aws_ecr_repository.app.repository_url
}

output "function_name" {
  description = "Lambda function name for direct invocation."
  value       = aws_lambda_function.app.function_name
}
