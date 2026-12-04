# AWS Infrastructure Setup

## Repository Structure

The following diagram illustrates the desired repository
structure, including the AWS infrastructure configuration,
CI/CD workflows, and scientific pipeline components.

![Repository Structure](images/repository-structure.png)

## 0. Configure the AWS Environment

Verify the authenticated AWS identity:

```bash
aws sts get-caller-identity
```

Configure the environment variables:

```bash
export AWS_REGION=us-east-1
export AWS_DEFAULT_REGION="$AWS_REGION"

export ACCOUNT_ID=$(aws sts get-caller-identity \
    --query Account \
    --output text)

export S3_BUCKET="binf6610-16s-bv-${ACCOUNT_ID}"

export ECR_REPOSITORY="16s-bv-pipeline"

export ECR_REGISTRY="${ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"

export ECR_URI="${ECR_REGISTRY}/${ECR_REPOSITORY}"

export CLOUDWATCH_LOG_GROUP="/aws/batch/16s-bv"
export CLOUDWATCH_RETENTION_DAYS=14

export BATCH_COMPUTE_ENV="16s-bv-compute"
export BATCH_SECURITY_GROUP="16s-bv-security-group"
export BATCH_MAX_VCPUS=4

export BATCH_JOB_QUEUE="16s-bv-queue"
export BATCH_QUEUE_PRIORITY=1
```

Verify the configuration:

```bash
echo "AWS Region: $AWS_REGION"
echo "AWS Account ID: $ACCOUNT_ID"
echo "S3 Bucket: $S3_BUCKET"
echo "ECR Repository: $ECR_REPOSITORY"
echo "ECR Registry: $ECR_REGISTRY"
echo "ECR URI: $ECR_URI"
echo "CloudWatch Log Group: $CLOUDWATCH_LOG_GROUP"
echo "Log Retention Days: $CLOUDWATCH_RETENTION_DAYS"
echo "Batch Compute Environment: $BATCH_COMPUTE_ENV"
echo "Batch Security Group: $BATCH_SECURITY_GROUP"
echo "Batch Maximum vCPUs: $BATCH_MAX_VCPUS"
echo "Batch Job Queue: $BATCH_JOB_QUEUE"
echo "Batch Queue Priority: $BATCH_QUEUE_PRIORITY"
```

## 1. Create the Batch Execution Role

Create the IAM role using the ECS task trust policy:

```bash
aws iam create-role \
    --role-name 16s-bv-execution-role \
    --assume-role-policy-document \
    file://aws/policies/ecs-task-trust-policy.json
```

Attach the AWS-managed execution role policy:

```bash
aws iam attach-role-policy \
    --role-name 16s-bv-execution-role \
    --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy
```

Verify that the policy is attached:

```bash
aws iam list-attached-role-policies \
    --role-name 16s-bv-execution-role
```

Retrieve the execution role ARN:

```bash
aws iam get-role \
    --role-name 16s-bv-execution-role \
    --query 'Role.Arn' \
    --output text
```
## 2. Create the Batch Job Role

Create the IAM role using the ECS task trust policy:

```bash
aws iam create-role \
    --role-name 16s-bv-job-role \
    --assume-role-policy-document \
    file://aws/policies/ecs-task-trust-policy.json
```

Replace BUCKET_NAME in aws/policies/batch-job-policy.json
with the actual project S3 bucket name before continuing.

Attach the custom S3 permissions policy as an inline policy:

```bash
aws iam put-role-policy \
    --role-name 16s-bv-job-role \
    --policy-name 16s-bv-s3-access \
    --policy-document \
    file://aws/policies/batch-job-policy.json
```

Verify that the inline policy exists:

```bash
aws iam list-role-policies \
    --role-name 16s-bv-job-role
```

Verify the policy contents:

```bash
aws iam get-role-policy \
    --role-name 16s-bv-job-role \
    --policy-name 16s-bv-s3-access
```

Retrieve the job role ARN:

```bash
aws iam get-role \
    --role-name 16s-bv-job-role \
    --query 'Role.Arn' \
    --output text
```
## 3. Create the GitHub Actions CD IAM User

Create a dedicated IAM user for continuous deployment:

```bash
aws iam create-user \
    --user-name 16s-bv-github-cd
```

Replace AWS_REGION and ACCOUNT_ID in
aws/policies/github-cd-policy.json with the actual
AWS region and account ID before continuing.

Attach the custom deployment permissions:

```bash
aws iam put-user-policy \
    --user-name 16s-bv-github-cd \
    --policy-name 16s-bv-cd-permissions \
    --policy-document \
    file://aws/policies/github-cd-policy.json
```

Verify that the policy exists:

```bash
aws iam list-user-policies \
    --user-name 16s-bv-github-cd
```

Verify the policy contents:

```bash
aws iam get-user-policy \
    --user-name 16s-bv-github-cd \
    --policy-name 16s-bv-cd-permissions
```

Create an access key for GitHub Actions using the
AWS IAM console under the user's Security credentials tab.

Store the credentials directly in GitHub Actions secrets.
Never commit AWS credentials to the repository.

## 4. Create the S3 Bucket

Create the project S3 bucket:

```bash
aws s3 mb "s3://$S3_BUCKET" \
    --region "$AWS_REGION"
```

Block all public access:

```bash
aws s3api put-public-access-block \
    --bucket "$S3_BUCKET" \
    --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
```

Configure server-side encryption:

```bash
aws s3api put-bucket-encryption \
    --bucket "$S3_BUCKET" \
    --server-side-encryption-configuration \
    '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
```

Configure bucket ownership:

```bash
aws s3api put-bucket-ownership-controls \
    --bucket "$S3_BUCKET" \
    --ownership-controls \
    '{"Rules":[{"ObjectOwnership":"BucketOwnerEnforced"}]}'
```

Verify that the bucket exists:

```bash
aws s3api head-bucket \
    --bucket "$S3_BUCKET"
```

Verify public access settings:

```bash
aws s3api get-public-access-block \
    --bucket "$S3_BUCKET"
```

Verify encryption settings:

```bash
aws s3api get-bucket-encryption \
    --bucket "$S3_BUCKET"
```

Verify bucket ownership settings:

```bash
aws s3api get-bucket-ownership-controls \
    --bucket "$S3_BUCKET"
```

### Upload the Smoke Dataset

Confirm that the course permits uploading the dataset
to the group's private AWS account before proceeding.

Set the path to the local smoke dataset:

```bash
export SMOKE_DATA_DIR="/path/to/smoke"
```

Verify the dataset contents:

```bash
ls -lah "$SMOKE_DATA_DIR"
du -sh "$SMOKE_DATA_DIR"
```

Preview the upload:

```bash
aws s3 sync "$SMOKE_DATA_DIR/" \
    "s3://$S3_BUCKET/input/smoke/" \
    --dryrun
```

Upload the smoke dataset:

```bash
aws s3 sync "$SMOKE_DATA_DIR/" \
    "s3://$S3_BUCKET/input/smoke/"
```

Verify the uploaded files:

```bash
aws s3 ls "s3://$S3_BUCKET/input/smoke/" \
    --recursive \
    --human-readable \
    --summarize
```

## 5. Create the ECR Repository

Create a private ECR repository with immutable image
tags, image scanning, and encryption enabled:

```bash
aws ecr create-repository \
    --repository-name "$ECR_REPOSITORY" \
    --image-tag-mutability IMMUTABLE \
    --image-scanning-configuration scanOnPush=true \
    --encryption-configuration encryptionType=AES256 \
    --region "$AWS_REGION"
```

Verify that the repository exists:

```bash
aws ecr describe-repositories \
    --repository-names "$ECR_REPOSITORY"
```

Retrieve the repository URI:

```bash
aws ecr describe-repositories \
    --repository-names "$ECR_REPOSITORY" \
    --query 'repositories[0].repositoryUri' \
    --output text
```

Authenticate Docker with the ECR registry:

```bash
aws ecr get-login-password \
    --region "$AWS_REGION" | \
    docker login \
    --username AWS \
    --password-stdin "$ECR_REGISTRY"
```

List the images currently stored in the repository:

```bash
aws ecr list-images \
    --repository-name "$ECR_REPOSITORY"
```

## 6. Create the CloudWatch Log Group

Create a dedicated log group for pipeline executions:

```bash
aws logs create-log-group \
    --log-group-name "$CLOUDWATCH_LOG_GROUP" \
    --region "$AWS_REGION"
```

Configure the log retention period:

```bash
aws logs put-retention-policy \
    --log-group-name "$CLOUDWATCH_LOG_GROUP" \
    --retention-in-days "$CLOUDWATCH_RETENTION_DAYS"
```

Verify the log group configuration:

```bash
aws logs describe-log-groups \
    --log-group-name-prefix "$CLOUDWATCH_LOG_GROUP"
```

List available log streams:

```bash
aws logs describe-log-streams \
    --log-group-name "$CLOUDWATCH_LOG_GROUP"
```

Monitor pipeline logs during execution:

```bash
aws logs tail "$CLOUDWATCH_LOG_GROUP" \
    --follow
```

Press Ctrl+C to stop monitoring the logs.

## 7. Create the AWS Batch Compute Environment

### 7.1 Identify the VPC and Subnets

List available VPCs:

```bash
aws ec2 describe-vpcs \
    --query 'Vpcs[].{VpcId:VpcId,Default:IsDefault,CIDR:CidrBlock}' \
    --output table
```

Retrieve the default VPC ID:

```bash
export VPC_ID=$(aws ec2 describe-vpcs \
    --filters Name=isDefault,Values=true \
    --query 'Vpcs[0].VpcId' \
    --output text)
```

Verify the selected VPC:

```bash
echo "VPC ID: $VPC_ID"
```

If no default VPC exists, stop and identify an
appropriate existing VPC before continuing.

List subnets associated with the VPC:

```bash
aws ec2 describe-subnets \
    --filters "Name=vpc-id,Values=$VPC_ID" \
    --query 'Subnets[].{SubnetId:SubnetId,AZ:AvailabilityZone,PublicIP:MapPublicIpOnLaunch}' \
    --output table
```

Inspect the VPC route tables:

```bash
aws ec2 describe-route-tables \
    --filters "Name=vpc-id,Values=$VPC_ID"
```

Select two subnets in different availability zones
that have routes to an internet gateway.

```bash
export SUBNET_1="subnet-REPLACE_ME"
export SUBNET_2="subnet-REPLACE_ME"
```
### 7.2 Create the Batch Security Group

Create a dedicated security group for the pipeline:

```bash
export SECURITY_GROUP_ID=$(aws ec2 create-security-group \
    --group-name "$BATCH_SECURITY_GROUP" \
    --description "Security group for 16S BV Batch jobs" \
    --vpc-id "$VPC_ID" \
    --query GroupId \
    --output text)
```

Verify the security group ID:

```bash
echo "Security Group ID: $SECURITY_GROUP_ID"
```

Inspect the security group configuration:

```bash
aws ec2 describe-security-groups \
    --group-ids "$SECURITY_GROUP_ID"
```

Verify that no inbound rules exist and that
outbound connectivity is enabled.

### 7.3 Create the Compute Environment

Replace the following placeholders in
aws/compute-environment.json:

- SUBNET_ID_1
- SUBNET_ID_2
- SECURITY_GROUP_ID

Create the managed Fargate compute environment:

```bash
aws batch create-compute-environment \
    --cli-input-json file://aws/compute-environment.json \
    --region "$AWS_REGION"
```

Verify the compute environment status:

```bash
aws batch describe-compute-environments \
    --compute-environments "$BATCH_COMPUTE_ENV" \
    --query 'computeEnvironments[].{Name:computeEnvironmentName,State:state,Status:status,Message:statusReason}' \
    --output table
```

Retrieve the compute environment ARN:

```bash
export BATCH_COMPUTE_ENV_ARN=$(aws batch describe-compute-environments \
    --compute-environments "$BATCH_COMPUTE_ENV" \
    --query 'computeEnvironments[0].computeEnvironmentArn' \
    --output text)
```

Verify the ARN:

```bash
echo "$BATCH_COMPUTE_ENV_ARN"
```

Wait until the compute environment has a state
of ENABLED and a status of VALID before creating
the job queue.

## 8. Create the AWS Batch Job Queue

Ensure the compute environment is ENABLED and VALID
before creating the job queue.

Create the job queue and associate it with the
Fargate compute environment:

```bash
aws batch create-job-queue \
    --job-queue-name "$BATCH_JOB_QUEUE" \
    --state ENABLED \
    --priority "$BATCH_QUEUE_PRIORITY" \
    --compute-environment-order \
    "order=1,computeEnvironment=$BATCH_COMPUTE_ENV_ARN" \
    --region "$AWS_REGION"
```

Verify the job queue status:

```bash
aws batch describe-job-queues \
    --job-queues "$BATCH_JOB_QUEUE" \
    --query 'jobQueues[].{Name:jobQueueName,State:state,Status:status,Message:statusReason,Priority:priority}' \
    --output table
```

Retrieve the job queue ARN:

```bash
export BATCH_JOB_QUEUE_ARN=$(aws batch describe-job-queues \
    --job-queues "$BATCH_JOB_QUEUE" \
    --query 'jobQueues[0].jobQueueArn' \
    --output text)
```

Verify the ARN:

```bash
echo "$BATCH_JOB_QUEUE_ARN"
```

Verify the associated compute environment:

```bash
aws batch describe-job-queues \
    --job-queues "$BATCH_JOB_QUEUE" \
    --query 'jobQueues[0].computeEnvironmentOrder' \
    --output table
```

Wait until the job queue has a state of ENABLED
and a status of VALID before submitting any jobs.

## 9. Register the AWS Batch Job Definition

The job definition template is located at:

aws/job-definition.json

Before registering the job definition, replace the
following placeholders in a separate rendered copy:

- ECR_IMAGE_URI
- EXECUTION_ROLE_ARN
- JOB_ROLE_ARN
- AWS_REGION
- BUCKET_NAME
- RELEASE_TAG

The ECR image must be available before attempting
to execute a pipeline job.

Register the rendered job definition:

```bash
aws batch register-job-definition \
    --cli-input-json file:///tmp/16s-bv-job-definition.json \
    --region "$AWS_REGION"
```

Verify the registered job definition:

```bash
aws batch describe-job-definitions \
    --job-definition-name 16s-bv-pipeline \
    --status ACTIVE \
    --query 'jobDefinitions[].{Name:jobDefinitionName,Revision:revision,Status:status,ARN:jobDefinitionArn}' \
    --output table
```

The CD workflow will automate placeholder replacement
and job definition registration for each release.

The workflow should use the exact job definition ARN
returned by registration when submitting a job.