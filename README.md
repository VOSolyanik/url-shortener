# URL Shortener API

Production-ready URL shortener built with FastAPI and DynamoDB.

## Local development

### Option 1: Virtual environment

1. Create and activate a virtual environment:
   - `python3.12 -m venv .venv`
   - `source .venv/bin/activate`
2. Install dependencies:
   - `pip install -r requirements.txt`
3. Create a `.env` file from `.env.example`.
4. Run the API:
   - `uvicorn app.main:app --reload --host 0.0.0.0 --port 8000`

### Option 2: Docker Compose

1. Create a `.env` file from `.env.example`.
2. Run:
   - `docker-compose up --build`

For live development with auto-sync/reload and automatic rebuild on `requirements.txt` or `Dockerfile` changes, run:

- `docker compose watch`

`docker compose watch` is configured to sync `./app` and rebuild on changes to `requirements.txt`, `Dockerfile`, `.env`, `.env.example`, and `docker-compose.yml`.

Docker Compose starts DynamoDB Local. Keep `DYNAMODB_ENDPOINT_URL=http://dynamodb:8000` in `.env` for local dev.

The `dynamodb-init` service runs once to create the table when missing.

The API will be available at `http://localhost:8000`.

### Health check behavior

- `GET /health` returns `200` with `{ "status": "ok" }` when DynamoDB is reachable.
- `GET /health` returns `503` with `{ "detail": "Database unavailable" }` when DynamoDB cannot be reached.

## Environment variables

- `AWS_ACCESS_KEY_ID`: AWS access key.
- `AWS_SECRET_ACCESS_KEY`: AWS secret key.
- `AWS_REGION`: AWS region for DynamoDB.
- `DYNAMODB_TABLE_NAME`: DynamoDB table name (default `url-shortener`).
- `DYNAMODB_ENDPOINT_URL`: Optional DynamoDB endpoint URL (use for DynamoDB Local).
- `BASE_URL`: Base URL used to build short URLs.
- `RATE_LIMIT_CREATE`: Rate limit for `POST /urls` (example `100/minute`).
- `ENV`: Runtime environment (`PRD` disables Swagger/OpenAPI docs; other values keep docs enabled).

## DynamoDB table setup

Create the table (on-demand capacity):

```bash
aws dynamodb create-table \
  --table-name url-shortener \
  --attribute-definitions AttributeName=short_code,AttributeType=S \
  --key-schema AttributeName=short_code,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST
```

For AWS deployments, prefer provisioning the table with IaC (CloudFormation/Terraform/CDK). Alternatively, run the create command once as a separate CI step or ECS one-off task.

For DynamoDB Local from your host shell, use a local endpoint and dummy credentials:

```bash
AWS_ACCESS_KEY_ID=local AWS_SECRET_ACCESS_KEY=local aws dynamodb list-tables --endpoint-url http://localhost:8001 --region us-east-1
```

## ECS Fargate deployment overview

### 1. Build and push to ECR

```bash
aws ecr create-repository --repository-name url-shortener
aws ecr get-login-password --region <region> | docker login --username AWS --password-stdin <account-id>.dkr.ecr.<region>.amazonaws.com

docker build -t url-shortener .
docker tag url-shortener:latest <account-id>.dkr.ecr.<region>.amazonaws.com/url-shortener:latest

docker push <account-id>.dkr.ecr.<region>.amazonaws.com/url-shortener:latest
```

### 2. ECS task definition essentials

- Fargate launch type
- Container image from ECR
- Port mapping: 8000
- Environment variables (or AWS Secrets Manager)
- CloudWatch Logs configuration

### 3. ALB basics

- Create an Application Load Balancer in public subnets
- Target group: IP target type, port 8000
- Listener: HTTP 80 forwarding to target group

### 4. IAM roles

- Task execution role with permissions for ECR and CloudWatch Logs
- Task role with DynamoDB permissions (`dynamodb:GetItem`, `dynamodb:PutItem`, `dynamodb:UpdateItem`, `dynamodb:DeleteItem`)

### 5. CloudWatch Logs

- Create a log group (e.g., `/ecs/url-shortener`)
- Configure log driver in task definition

### 6. Cost controls

- Enable Cost Explorer
- Create Budgets and capture screenshots for documentation

## AWS Console deployment steps (learning project)

1. Create a VPC with public and private subnets, attach an internet gateway, and configure route tables.
2. Create VPC endpoints (ECR API, ECR DKR, CloudWatch Logs, DynamoDB, S3) so private tasks can pull images and send logs without NAT.
3. Create security groups:
   - ALB SG: allow inbound HTTP 80 from 0.0.0.0/0
   - ECS SG: allow inbound 8000 from ALB SG
4. Create IAM roles:
   - ECS task execution role (AmazonECSTaskExecutionRolePolicy)
   - ECS task role with DynamoDB permissions
5. Create the DynamoDB table `url-shortener` (on-demand, PK `short_code`).
6. Build and push the container image to ECR.
7. Create an ECS cluster, task definition, and service (Fargate, awsvpc, private subnets).
8. Create an ALB, target group, and listener (HTTP 80 -> target group port 8000).
9. Create a CloudWatch log group (e.g. `/ecs/url-shortener`) and configure the task log driver.
10. Create CloudWatch alarms for CPU and Memory, configure SNS notifications.
11. Enable Cost Explorer and create a Budget for cost control evidence.
