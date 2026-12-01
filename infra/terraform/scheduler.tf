data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "weekly_reports_scheduler" {
  name               = "ironwise-weekly-reports-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

data "aws_iam_policy_document" "scheduler_send" {
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.weekly_reports.arn]
  }
}

resource "aws_iam_role_policy" "weekly_reports_scheduler_send" {
  name   = "weekly-reports-send"
  role   = aws_iam_role.weekly_reports_scheduler.id
  policy = data.aws_iam_policy_document.scheduler_send.json
}

# Fridays 12:00 UTC: Thursday has ended in every time zone, so the Friday-to-Thursday week is complete
resource "aws_scheduler_schedule" "weekly_reports" {
  name                         = "weekly-reports-fan-out"
  schedule_expression          = "cron(0 12 ? * FRI *)"
  schedule_expression_timezone = "UTC"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_sqs_queue.weekly_reports.arn
    role_arn = aws_iam_role.weekly_reports_scheduler.arn
    input = jsonencode({
      type           = "fan_out"
      scheduled_time = "<aws.scheduler.scheduled-time>"
    })
  }
}
