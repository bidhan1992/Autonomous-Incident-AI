# SQS Backlog Exhaustion Runbook## OverviewThis runbook covers incidents where an SQS queue backlog grows unboundedly, causing message delivery failures and downstream service degradation.
## Symptoms- SQS ApproximateNumberOfMessagesVisible metric spiking- Notification service delivery failures increasing- Consumer service logs showing 'No messages processed in last N minutes'- Dead-letter queue receiving messages## Common Root Causes**1. Consumer thread pool exhausted**
All consumer threads blocked on a failing message. Check for MessageGroupId collision in FIFO queues.
**2. Missing Dead-Letter Queue (DLQ)**
Failing messages re-appear indefinitely with no max receive count.
**3. Consumer service down**
No active consumers pulling from the queue.
**4. Message visibility timeout too short**
Messages become visible again before processing completes, causing duplicate processing and apparent backlog growth.
## Diagnosis Steps1. Check SQS CloudWatch metrics: ApproximateNumberOfMessagesVisible, NumberOfMessagesDeleted, NumberOfMessagesFailed.
2. Check consumer service logs for error patterns.
3. Check DLQ depth — high DLQ depth confirms persistent message failures.
4. Check consumer thread pool utilisation.
## Remediation**If consumer thread pool exhausted:**
Increase consumer thread pool size or redrive the blocked message to DLQ manually: aws sqs change-message-visibility.
**If no DLQ configured:**
Add DLQ with maxReceiveCount=3. Existing failed messages will continue to block until manually removed or redriven.
**If consumer service down:**
Restart consumer service. Messages will be processed on recovery.
## EscalationIf backlog exceeds 10,000 messages and is not decreasing: page Platform Engineering team immediately.
## VerificationConfirm ApproximateNumberOfMessagesVisible is decreasing. Confirm NumberOfMessagesDeleted is increasing. Confirm downstream notification delivery is recovering.