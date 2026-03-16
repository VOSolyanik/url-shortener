# AWS CLI Deployment Guide — URL Shortener on ECS Fargate

This guide documents every AWS CLI command used to deploy the URL Shortener service on ECS Fargate with a private VPC, Application Load Balancer, DynamoDB, and Auto Scaling.
All values use generic placeholders (see [Variables Reference](#variables-reference)) — safe to commit to a public repository.

> 📚 **AWS CLI Reference Index:** <https://docs.aws.amazon.com/cli/latest/reference/>
> 📚 **AWS CLI User Guide:** <https://docs.aws.amazon.com/cli/latest/userguide/>

---

## Table of Contents

- [Variables Reference](#variables-reference)
- [Prerequisites \& Setup](#prerequisites--setup)
- [Architecture Overview](#architecture-overview)
- [Preflight Checks](#preflight-checks)
- [ECR — Repository \& Image Push](#ecr--repository--image-push)
- [VPC \& Networking](#vpc--networking)
- [VPC Interface Endpoints](#vpc-interface-endpoints)
- [Security Groups](#security-groups)
- [IAM Roles \& Policies](#iam-roles--policies)
- [DynamoDB Table](#dynamodb-table)
- [ECS Cluster, ALB \& Service](#ecs-cluster-alb--service)
- [Troubleshooting: Wrong Image Architecture](#troubleshooting-wrong-image-architecture)
- [Auto Scaling](#auto-scaling)

---

## Variables Reference

All commands in this guide use these placeholders. Replace with your actual values locally — never commit real IDs.

| Placeholder | Description | Example shape |
|---|---|---|
| `<account-id>` | AWS account ID | `123456789012` |
| `<region>` | AWS region | `us-east-1` |
| `<profile>` | AWS CLI named profile | `aws-homework` |
| `<vpc-id>` | VPC ID created in the VPC step | `vpc-0abc1234...` |
| `<subnet-public-1a>` | Public subnet ID in AZ 1a | `subnet-0abc...` |
| `<subnet-public-1b>` | Public subnet ID in AZ 1b | `subnet-0def...` |
| `<subnet-private-1a>` | Private subnet ID in AZ 1a | `subnet-0ghi...` |
| `<subnet-private-1b>` | Private subnet ID in AZ 1b | `subnet-0jkl...` |
| `<igw-id>` | Internet Gateway ID | `igw-0abc...` |
| `<rt-public-id>` | Public route table ID | `rtb-0abc...` |
| `<rt-private-id>` | Private route table ID | `rtb-0def...` |
| `<vpce-sg-id>` | Security group ID for VPC endpoints | `sg-0abc...` |
| `<alb-sg-id>` | Security group ID for ALB | `sg-0def...` |
| `<ecs-sg-id>` | Security group ID for ECS tasks | `sg-0ghi...` |
| `<alb-arn>` | ARN of the Application Load Balancer | `arn:aws:elasticloadbalancing:...` |
| `<tg-arn>` | ARN of the ALB Target Group | `arn:aws:elasticloadbalancing:...` |
| `<alb-dns>` | DNS name of the ALB | `url-shortener-alb-xxx.us-east-1.elb.amazonaws.com` |
| `<task-exec-role-arn>` | ARN of ECS task execution role | `arn:aws:iam::<account-id>:role/...` |
| `<task-role-arn>` | ARN of ECS task role | `arn:aws:iam::<account-id>:role/...` |
| `<dynamodb-policy-arn>` | ARN of the custom DynamoDB IAM policy | `arn:aws:iam::<account-id>:policy/...` |
| `<image-tag>` | Docker image tag pushed to ECR | `1.0.0`, `1.0.1` |

---

## Prerequisites & Setup

> 📎 [Getting started with the AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/cli-chap-getting-started.html)
> 📎 [Configure the AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-quickstart.html)

Before running any commands:

1. **Install AWS CLI v2**

   ```bash
   # macOS
   brew install awscli

   # Verify
   aws --version
   ```

2. **Configure a named profile**

   ```bash
   aws configure --profile <profile>
   # Prompts for: Access Key ID, Secret Access Key, Region, Output format
   ```

3. **Required IAM permissions** — the caller identity must have (or assume a role with):
   - `ec2:*` for VPC, subnets, IGW, route tables, SGs, endpoints
   - `ecr:*` for repository management
   - `iam:CreateRole`, `iam:AttachRolePolicy`, `iam:CreatePolicy`
   - `dynamodb:CreateTable`, `dynamodb:DescribeTable`
   - `ecs:*` for cluster, task definition, service
   - `elasticloadbalancing:*` for ALB, listener, target group
   - `logs:*` for CloudWatch log groups
   - `application-autoscaling:*` for scaling policies

4. **Docker** — required to build and push the container image: <https://docs.docker.com/get-docker/>

---

## Architecture Overview

```
Internet
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│  VPC  10.0.0.0/16                                           │
│                                                             │
│  ┌──────────────┐    ┌──────────────┐   (Public Subnets)   │
│  │ public-1a    │    │ public-1b    │   10.0.1.0/24         │
│  │ 10.0.1.0/24  │    │ 10.0.2.0/24 │   10.0.2.0/24         │
│  │     ALB ◄────┼────┼────────┐    │                       │
│  └──────────────┘    └────────┼────┘                       │
│                               │                            │
│  ┌──────────────┐    ┌────────┼────┐   (Private Subnets)   │
│  │ private-1a   │    │ private│1b  │   10.0.101.0/24        │
│  │10.0.101.0/24 │    │10.0.102│/24 │   10.0.102.0/24        │
│  │ ECS Tasks ◄──┼────┘        │   │                        │
│  └──────┬───────┘    └────────────┘                       │
│         │                                                   │
│         │  VPC Endpoints (no NAT Gateway)                   │
│         ├──► ecr.api  (Interface)                           │
│         ├──► ecr.dkr  (Interface)                           │
│         ├──► logs     (Interface)                           │
│         ├──► s3       (Gateway)                             │
│         └──► dynamodb (Gateway)                             │
└─────────────────────────────────────────────────────────────┘
```

**Key design decisions:**

- ECS tasks run in **private subnets** — no direct public internet access.
- VPC endpoints replace a NAT Gateway, reducing cost and improving security.
- The DynamoDB and S3 endpoints are **Gateway** type (free); ECR and CloudWatch Logs are **Interface** type (ENI-based).
- The ALB sits in **public subnets**, acting as the only public ingress point.

---

## Preflight Checks

Verify that the local CLI profile is correctly configured and pointing at the intended account before provisioning anything.

### Verify caller identity

> 📎 [aws sts get-caller-identity](https://docs.aws.amazon.com/cli/latest/reference/sts/get-caller-identity.html)

```bash
aws sts get-caller-identity \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--profile` | `<profile>` | Named CLI profile from `~/.aws/credentials` |
| `--region` | `<region>` | AWS region to target (overrides profile default) |

Returns `UserId`, `Account`, and `Arn` of the caller. Confirms credentials are valid and shows which account will be billed.

---

### List profile configuration

> 📎 [aws configure list](https://docs.aws.amazon.com/cli/latest/reference/configure/list.html)

```bash
aws configure list --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--profile` | `<profile>` | Named CLI profile to inspect |

Prints the source of each config value (env var, config file, CLI flag). Useful to confirm the correct region and credential source are active.

---

## ECR — Repository & Image Push

Create a private ECR repository and push the application image. ECS Fargate pulls the image from ECR at task launch time.

> 📎 [Amazon ECR CLI reference](https://docs.aws.amazon.com/cli/latest/reference/ecr/)

### Check if repository exists

> 📎 [aws ecr describe-repositories](https://docs.aws.amazon.com/cli/latest/reference/ecr/describe-repositories.html)

```bash
aws ecr describe-repositories \
  --repository-names url-shortener \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--repository-names` | `url-shortener` | One or more repository names to look up |
| `--profile` | `<profile>` | Named CLI profile |
| `--region` | `<region>` | AWS region |

Returns a `404` / `RepositoryNotFoundException` if the repository does not exist — use this as an idempotency check before creating.

---

### Create ECR repository

> 📎 [aws ecr create-repository](https://docs.aws.amazon.com/cli/latest/reference/ecr/create-repository.html)

```bash
aws ecr create-repository \
  --repository-name url-shortener \
  --image-scanning-configuration scanOnPush=true \
  --image-tag-mutability MUTABLE \
  --tags Key=Project,Value=url-shortener Key=Environment,Value=<env> Key=ManagedBy,Value=aws-cli \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--repository-name` | `url-shortener` | Name of the ECR repository (lowercase, hyphens allowed) |
| `--image-scanning-configuration` | `scanOnPush=true` | Automatically scan images for CVEs on every push |
| `--image-tag-mutability` | `MUTABLE` | Allows overwriting an existing tag (`IMMUTABLE` prevents it) |
| `--tags` | `Key=...` | Resource tags as space-separated `Key=K,Value=V` pairs |
| `--profile` | `<profile>` | Named CLI profile |
| `--region` | `<region>` | AWS region |

Response includes `repositoryUri` — the full registry URL used in `docker tag` and `docker push`.

---

### Authenticate Docker to ECR

> 📎 [aws ecr get-login-password](https://docs.aws.amazon.com/cli/latest/reference/ecr/get-login-password.html)

```bash
aws ecr get-login-password \
  --profile <profile> \
  --region <region> \
  | docker login \
      --username AWS \
      --password-stdin \
      <account-id>.dkr.ecr.<region>.amazonaws.com
```

| Flag | Value used | Description |
|---|---|---|
| `--profile` | `<profile>` | Named CLI profile |
| `--region` | `<region>` | Must match the ECR registry region |

`get-login-password` outputs a short-lived authorization token (12-hour TTL). It is piped directly to `docker login` — never stored in a variable or shell history. `--username AWS` is the fixed username for ECR authentication.

---

### Build, tag and push the image

```bash
# Build for linux/amd64 (required for Fargate x86_64)
docker buildx build --platform linux/amd64 \
  -t url-shortener:<image-tag> --load .

# Tag for ECR
docker tag url-shortener:<image-tag> \
  <account-id>.dkr.ecr.<region>.amazonaws.com/url-shortener:<image-tag>

# Push
docker push \
  <account-id>.dkr.ecr.<region>.amazonaws.com/url-shortener:<image-tag>
```

> ⚠️ Always build with `--platform linux/amd64` when developing on Apple Silicon (arm64). Fargate's default runtime is x86_64; pushing an arm64 image causes tasks to fail with `exec format error`. See [Troubleshooting: Wrong Image Architecture](#troubleshooting-wrong-image-architecture).

---

## VPC & Networking

Creates an isolated network with public subnets (for the ALB) and private subnets (for ECS tasks) across two availability zones.

> 📎 [Amazon EC2 CLI reference](https://docs.aws.amazon.com/cli/latest/reference/ec2/)

### List availability zones

> 📎 [aws ec2 describe-availability-zones](https://docs.aws.amazon.com/cli/latest/reference/ec2/describe-availability-zones.html)

```bash
aws ec2 describe-availability-zones \
  --region <region> \
  --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--region` | `<region>` | Region to query AZs for |
| `--profile` | `<profile>` | Named CLI profile |

Lists available AZs in the region. Used to select two AZs for subnet placement (ALB requires subnets in at least two AZs).

---

### Check for existing VPC

> 📎 [aws ec2 describe-vpcs](https://docs.aws.amazon.com/cli/latest/reference/ec2/describe-vpcs.html)

```bash
aws ec2 describe-vpcs \
  --filters Name=tag:Name,Values=url-shortener-vpc \
  --region <region> \
  --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--filters` | `Name=tag:Name,Values=url-shortener-vpc` | Filter by the `Name` tag to check for an existing VPC before creating |
| `--region` | `<region>` | AWS region |
| `--profile` | `<profile>` | Named CLI profile |

Idempotency check — returns the VPC if it already exists, avoiding duplicates.

---

### Create VPC

> 📎 [aws ec2 create-vpc](https://docs.aws.amazon.com/cli/latest/reference/ec2/create-vpc.html)

```bash
aws ec2 create-vpc \
  --cidr-block 10.0.0.0/16 \
  --tag-specifications 'ResourceType=vpc,Tags=[{Key=Name,Value=url-shortener-vpc},{Key=Project,Value=url-shortener},{Key=Environment,Value=<env>},{Key=ManagedBy,Value=aws-cli}]' \
  --region <region> \
  --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--cidr-block` | `10.0.0.0/16` | IPv4 CIDR block for the VPC — provides 65 536 addresses |
| `--tag-specifications` | `ResourceType=vpc,Tags=[...]` | Attach tags at creation time. `Name` tag is shown in the console |
| `--region` | `<region>` | AWS region |
| `--profile` | `<profile>` | Named CLI profile |

Note the `VpcId` in the response — you will use it in every subsequent subnet, route table, and endpoint command.

---

### Enable DNS support and hostnames

> 📎 [aws ec2 modify-vpc-attribute](https://docs.aws.amazon.com/cli/latest/reference/ec2/modify-vpc-attribute.html)

```bash
aws ec2 modify-vpc-attribute \
  --vpc-id <vpc-id> \
  --enable-dns-support \
  --region <region> \
  --profile <profile>

aws ec2 modify-vpc-attribute \
  --vpc-id <vpc-id> \
  --enable-dns-hostnames \
  --region <region> \
  --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--vpc-id` | `<vpc-id>` | Target VPC |
| `--enable-dns-support` | _(flag)_ | Enables the Amazon-provided DNS resolver inside the VPC |
| `--enable-dns-hostnames` | _(flag)_ | Assigns public DNS names to EC2 instances / VPC endpoints with public IPs |
| `--region` | `<region>` | AWS region |
| `--profile` | `<profile>` | Named CLI profile |

Both flags are required for **VPC Interface endpoints** to resolve via private DNS. Without them, `ecr.api` and `logs` endpoint private DNS names will not resolve inside the VPC.

---

### Create subnets

> 📎 [aws ec2 create-subnet](https://docs.aws.amazon.com/cli/latest/reference/ec2/create-subnet.html)

Create two public subnets and two private subnets across different AZs for high availability.

```bash
# Public subnets (ALB placement)
aws ec2 create-subnet \
  --vpc-id <vpc-id> \
  --cidr-block 10.0.1.0/24 \
  --availability-zone <region>a \
  --tag-specifications 'ResourceType=subnet,Tags=[{Key=Name,Value=url-shortener-public-1a},{Key=Project,Value=url-shortener}]' \
  --region <region> --profile <profile>

aws ec2 create-subnet \
  --vpc-id <vpc-id> \
  --cidr-block 10.0.2.0/24 \
  --availability-zone <region>b \
  --tag-specifications 'ResourceType=subnet,Tags=[{Key=Name,Value=url-shortener-public-1b},{Key=Project,Value=url-shortener}]' \
  --region <region> --profile <profile>

# Private subnets (ECS task placement)
aws ec2 create-subnet \
  --vpc-id <vpc-id> \
  --cidr-block 10.0.101.0/24 \
  --availability-zone <region>a \
  --tag-specifications 'ResourceType=subnet,Tags=[{Key=Name,Value=url-shortener-private-1a},{Key=Project,Value=url-shortener}]' \
  --region <region> --profile <profile>

aws ec2 create-subnet \
  --vpc-id <vpc-id> \
  --cidr-block 10.0.102.0/24 \
  --availability-zone <region>b \
  --tag-specifications 'ResourceType=subnet,Tags=[{Key=Name,Value=url-shortener-private-1b},{Key=Project,Value=url-shortener}]' \
  --region <region> --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--vpc-id` | `<vpc-id>` | Parent VPC for the subnet |
| `--cidr-block` | `10.0.x.0/24` | IPv4 CIDR — `/24` gives 256 addresses (251 usable after AWS reservation) |
| `--availability-zone` | `<region>a / b` | Pins the subnet to a specific AZ. Spreading across AZs enables HA |
| `--tag-specifications` | `ResourceType=subnet,Tags=[...]` | Tags attached at creation |

Private subnets use the `10.0.101/102` range intentionally, leaving `10.0.2-100` free for future use (e.g. a DB subnet tier).

---

### Enable public IP assignment on public subnets

> 📎 [aws ec2 modify-subnet-attribute](https://docs.aws.amazon.com/cli/latest/reference/ec2/modify-subnet-attribute.html)

```bash
aws ec2 modify-subnet-attribute \
  --subnet-id <subnet-public-1a> \
  --map-public-ip-on-launch \
  --region <region> --profile <profile>

aws ec2 modify-subnet-attribute \
  --subnet-id <subnet-public-1b> \
  --map-public-ip-on-launch \
  --region <region> --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--subnet-id` | `<subnet-public-1a/b>` | Subnet to modify |
| `--map-public-ip-on-launch` | _(flag)_ | Auto-assigns a public IPv4 to any instance/ENI launched in this subnet |

Only applied to public subnets. Private subnets intentionally do **not** have this flag — ECS tasks in private subnets reach the internet only through VPC endpoints.

---

### Create and attach Internet Gateway

> 📎 [aws ec2 create-internet-gateway](https://docs.aws.amazon.com/cli/latest/reference/ec2/create-internet-gateway.html)
> 📎 [aws ec2 attach-internet-gateway](https://docs.aws.amazon.com/cli/latest/reference/ec2/attach-internet-gateway.html)

```bash
aws ec2 create-internet-gateway \
  --tag-specifications 'ResourceType=internet-gateway,Tags=[{Key=Name,Value=url-shortener-igw},{Key=Project,Value=url-shortener}]' \
  --region <region> --profile <profile>

aws ec2 attach-internet-gateway \
  --internet-gateway-id <igw-id> \
  --vpc-id <vpc-id> \
  --region <region> --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--internet-gateway-id` | `<igw-id>` | ID of the IGW to attach (from the `create-internet-gateway` response) |
| `--vpc-id` | `<vpc-id>` | VPC to attach the IGW to. Only one IGW can be attached per VPC |

The IGW is the VPC's on-ramp to the public internet. Without it, the ALB (in public subnets) cannot receive inbound traffic.

---

### Create route tables and routes

> 📎 [aws ec2 create-route-table](https://docs.aws.amazon.com/cli/latest/reference/ec2/create-route-table.html)
> 📎 [aws ec2 create-route](https://docs.aws.amazon.com/cli/latest/reference/ec2/create-route.html)
> 📎 [aws ec2 associate-route-table](https://docs.aws.amazon.com/cli/latest/reference/ec2/associate-route-table.html)

```bash
# Public route table
aws ec2 create-route-table \
  --vpc-id <vpc-id> \
  --tag-specifications 'ResourceType=route-table,Tags=[{Key=Name,Value=url-shortener-rt-public}]' \
  --region <region> --profile <profile>

# Default route → IGW
aws ec2 create-route \
  --route-table-id <rt-public-id> \
  --destination-cidr-block 0.0.0.0/0 \
  --gateway-id <igw-id> \
  --region <region> --profile <profile>

# Associate with public subnets
aws ec2 associate-route-table \
  --route-table-id <rt-public-id> \
  --subnet-id <subnet-public-1a> \
  --region <region> --profile <profile>

aws ec2 associate-route-table \
  --route-table-id <rt-public-id> \
  --subnet-id <subnet-public-1b> \
  --region <region> --profile <profile>

# Private route table (no 0.0.0.0/0 route — traffic stays inside VPC or via endpoints)
aws ec2 create-route-table \
  --vpc-id <vpc-id> \
  --tag-specifications 'ResourceType=route-table,Tags=[{Key=Name,Value=url-shortener-rt-private}]' \
  --region <region> --profile <profile>

# Associate with private subnets
aws ec2 associate-route-table \
  --route-table-id <rt-private-id> \
  --subnet-id <subnet-private-1a> \
  --region <region> --profile <profile>

aws ec2 associate-route-table \
  --route-table-id <rt-private-id> \
  --subnet-id <subnet-private-1b> \
  --region <region> --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--route-table-id` | `<rt-public-id>` / `<rt-private-id>` | Route table to add a route to or associate with a subnet |
| `--destination-cidr-block` | `0.0.0.0/0` | Matches all traffic not covered by a more specific route |
| `--gateway-id` | `<igw-id>` | Next-hop for the default route — sends unmatched traffic out via IGW |
| `--subnet-id` | `<subnet-*>` | Subnet to associate with the route table |

The private route table intentionally has **no default route**. ECS tasks can only reach AWS services via VPC endpoints added to this route table.

---

### Create DynamoDB gateway endpoint

> 📎 [aws ec2 create-vpc-endpoint](https://docs.aws.amazon.com/cli/latest/reference/ec2/create-vpc-endpoint.html)

```bash
aws ec2 create-vpc-endpoint \
  --vpc-id <vpc-id> \
  --service-name com.amazonaws.<region>.dynamodb \
  --vpc-endpoint-type Gateway \
  --route-table-ids <rt-private-id> \
  --tag-specifications 'ResourceType=vpc-endpoint,Tags=[{Key=Name,Value=url-shortener-dynamodb-endpoint}]' \
  --region <region> --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--service-name` | `com.amazonaws.<region>.dynamodb` | AWS service endpoint to connect to |
| `--vpc-endpoint-type` | `Gateway` | Gateway endpoints are free and inject routes into route tables |
| `--route-table-ids` | `<rt-private-id>` | Route tables that receive the injected DynamoDB route prefix |

A **Gateway endpoint** adds a managed route entry to the specified route tables, so traffic to DynamoDB never leaves the AWS network and does not use a NAT Gateway.

---

## VPC Interface Endpoints

ECS tasks in private subnets need to pull images from ECR and write logs to CloudWatch. Interface endpoints create private ENIs inside the VPC for these services, eliminating the need for a NAT Gateway.

> 📎 [aws ec2 create-vpc-endpoint](https://docs.aws.amazon.com/cli/latest/reference/ec2/create-vpc-endpoint.html)

### Create security group for endpoints

> 📎 [aws ec2 create-security-group](https://docs.aws.amazon.com/cli/latest/reference/ec2/create-security-group.html)
> 📎 [aws ec2 authorize-security-group-ingress](https://docs.aws.amazon.com/cli/latest/reference/ec2/authorize-security-group-ingress.html)

```bash
aws ec2 create-security-group \
  --group-name url-shortener-vpce-sg \
  --description "VPC endpoint interface SG" \
  --vpc-id <vpc-id> \
  --tag-specifications 'ResourceType=security-group,Tags=[{Key=Name,Value=url-shortener-vpce-sg}]' \
  --region <region> --profile <profile>

aws ec2 authorize-security-group-ingress \
  --group-id <vpce-sg-id> \
  --protocol tcp \
  --port 443 \
  --cidr 10.0.0.0/16 \
  --region <region> --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--group-id` | `<vpce-sg-id>` | Security group to add the rule to |
| `--protocol` | `tcp` | Protocol for the rule |
| `--port` | `443` | Interface endpoints communicate over HTTPS (port 443) |
| `--cidr` | `10.0.0.0/16` | Allow any resource inside the VPC to use the endpoints |

---

### Create interface endpoints

```bash
# ECR API endpoint (authentication / image manifest requests)
aws ec2 create-vpc-endpoint \
  --vpc-id <vpc-id> \
  --service-name com.amazonaws.<region>.ecr.api \
  --vpc-endpoint-type Interface \
  --subnet-ids <subnet-private-1a> <subnet-private-1b> \
  --security-group-ids <vpce-sg-id> \
  --private-dns-enabled \
  --tag-specifications 'ResourceType=vpc-endpoint,Tags=[{Key=Name,Value=url-shortener-ecr-api}]' \
  --region <region> --profile <profile>

# ECR DKR endpoint (actual Docker layer transfers)
aws ec2 create-vpc-endpoint \
  --vpc-id <vpc-id> \
  --service-name com.amazonaws.<region>.ecr.dkr \
  --vpc-endpoint-type Interface \
  --subnet-ids <subnet-private-1a> <subnet-private-1b> \
  --security-group-ids <vpce-sg-id> \
  --private-dns-enabled \
  --tag-specifications 'ResourceType=vpc-endpoint,Tags=[{Key=Name,Value=url-shortener-ecr-dkr}]' \
  --region <region> --profile <profile>

# CloudWatch Logs endpoint (container stdout/stderr → log streams)
aws ec2 create-vpc-endpoint \
  --vpc-id <vpc-id> \
  --service-name com.amazonaws.<region>.logs \
  --vpc-endpoint-type Interface \
  --subnet-ids <subnet-private-1a> <subnet-private-1b> \
  --security-group-ids <vpce-sg-id> \
  --private-dns-enabled \
  --tag-specifications 'ResourceType=vpc-endpoint,Tags=[{Key=Name,Value=url-shortener-logs}]' \
  --region <region> --profile <profile>

# S3 gateway endpoint (ECR layers are backed by S3)
aws ec2 create-vpc-endpoint \
  --vpc-id <vpc-id> \
  --service-name com.amazonaws.<region>.s3 \
  --vpc-endpoint-type Gateway \
  --route-table-ids <rt-private-id> \
  --tag-specifications 'ResourceType=vpc-endpoint,Tags=[{Key=Name,Value=url-shortener-s3-endpoint}]' \
  --region <region> --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--service-name` | `com.amazonaws.<region>.<service>` | Fully qualified service endpoint name |
| `--vpc-endpoint-type` | `Interface` / `Gateway` | Interface = ENI in subnet; Gateway = route injection (free, no ENI) |
| `--subnet-ids` | `<subnet-private-1a/b>` | Subnets where ENIs are created (Interface endpoints only) |
| `--security-group-ids` | `<vpce-sg-id>` | SG controlling inbound access to the endpoint ENI |
| `--private-dns-enabled` | _(flag)_ | Overrides the public DNS name for the service with a private one, so existing SDK calls work transparently |

> 💡 ECR image pulls require **both** `ecr.api` + `ecr.dkr` + `s3` endpoints. Missing any one causes task image pull failures.

---

## Security Groups

Two security groups enforce the principle of least privilege: only the ALB is exposed to the internet, and ECS tasks only accept traffic from the ALB.

> 📎 [aws ec2 create-security-group](https://docs.aws.amazon.com/cli/latest/reference/ec2/create-security-group.html)
> 📎 [aws ec2 authorize-security-group-ingress](https://docs.aws.amazon.com/cli/latest/reference/ec2/authorize-security-group-ingress.html)

### ALB security group

```bash
aws ec2 create-security-group \
  --group-name url-shortener-alb-sg \
  --description "ALB security group" \
  --vpc-id <vpc-id> \
  --tag-specifications 'ResourceType=security-group,Tags=[{Key=Name,Value=url-shortener-alb-sg}]' \
  --region <region> --profile <profile>

# Allow HTTP from anywhere
aws ec2 authorize-security-group-ingress \
  --group-id <alb-sg-id> \
  --protocol tcp \
  --port 80 \
  --cidr 0.0.0.0/0 \
  --region <region> --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--group-name` | `url-shortener-alb-sg` | Name for the security group |
| `--description` | `"ALB security group"` | Required human-readable description |
| `--vpc-id` | `<vpc-id>` | Security groups are scoped to a VPC |
| `--cidr` | `0.0.0.0/0` | Accept HTTP from the entire internet |
| `--port` | `80` | Standard HTTP listener port |

---

### ECS tasks security group

```bash
aws ec2 create-security-group \
  --group-name url-shortener-ecs-sg \
  --description "ECS tasks security group" \
  --vpc-id <vpc-id> \
  --tag-specifications 'ResourceType=security-group,Tags=[{Key=Name,Value=url-shortener-ecs-sg}]' \
  --region <region> --profile <profile>

# Allow port 8000 only from the ALB security group
aws ec2 authorize-security-group-ingress \
  --group-id <ecs-sg-id> \
  --protocol tcp \
  --port 8000 \
  --source-group <alb-sg-id> \
  --region <region> --profile <profile>
```

| Flag | Value used | Description |
|---|---|---|
| `--port` | `8000` | The port the FastAPI application listens on inside the container |
| `--source-group` | `<alb-sg-id>` | Only traffic originating from the ALB's security group is accepted — this is a **security group reference**, not a CIDR, so it updates automatically if the ALB SG changes |

Using a security group reference instead of a CIDR means no IP range management is needed when the ALB scales or changes IPs.

---

## IAM Roles & Policies

ECS Fargate uses two separate IAM roles: an **execution role** (used by the ECS control plane to pull images and write logs) and a **task role** (assumed by the running application container to access DynamoDB).

> 📎 [aws iam create-role](https://docs.aws.amazon.com/cli/latest/reference/iam/create-role.html)
> 📎 [aws iam create-policy](https://docs.aws.amazon.com/cli/latest/reference/iam/create-policy.html)
> 📎 [aws iam attach-role-policy](https://docs.aws.amazon.com/cli/latest/reference/iam/attach-role-policy.html)

### Create ECS task execution role

```bash
aws iam create-role \
  --role-name url-shortener-ecs-task-exec \
  --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{
      "Effect": "Allow",
      "Principal": { "Service": "ecs-tasks.amazonaws.com" },
      "Action": "sts:AssumeRole"
    }]
  }' \
  --tags Key=Project,Value=url-shortener Key=ManagedBy,Value=aws-cli \
  --profile <profile> --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--role-name` | `url-shortener-ecs-task-exec` | Name for the IAM role |
| `--assume-role-policy-document` | JSON trust policy | Defines **who can assume** this role. `Principal: ecs-tasks.amazonaws.com` allows ECS to assume it on behalf of tasks |

---

### Create ECS task role (application role)

```bash
aws iam create-role \
  --role-name url-shortener-ecs-task \
  --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{
      "Effect": "Allow",
      "Principal": { "Service": "ecs-tasks.amazonaws.com" },
      "Action": "sts:AssumeRole"
    }]
  }' \
  --tags Key=Project,Value=url-shortener Key=ManagedBy,Value=aws-cli \
  --profile <profile> --region <region>
```

This role is **assumed by the application code** running inside the container (boto3 picks up the credentials from the metadata endpoint). It should follow the principle of least privilege — grant only the permissions the app needs.

---

### Attach AWS-managed execution policy

```bash
aws iam attach-role-policy \
  --role-name url-shortener-ecs-task-exec \
  --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy \
  --profile <profile> --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--role-name` | `url-shortener-ecs-task-exec` | Role to attach the policy to |
| `--policy-arn` | `arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy` | AWS-managed policy granting ECR pull (`ecr:GetAuthorizationToken`, `ecr:BatchGetImage`) and CloudWatch Logs write (`logs:CreateLogStream`, `logs:PutLogEvents`) |

Do not attach this policy to the **task role** — the task role should only have application-level permissions.

---

### Create custom DynamoDB access policy

```bash
aws iam create-policy \
  --policy-name url-shortener-dynamodb-policy \
  --policy-document '{
    "Version": "2012-10-17",
    "Statement": [{
      "Effect": "Allow",
      "Action": [
        "dynamodb:PutItem",
        "dynamodb:GetItem",
        "dynamodb:UpdateItem",
        "dynamodb:DeleteItem",
        "dynamodb:Query",
        "dynamodb:DescribeTable"
      ],
      "Resource": ["arn:aws:dynamodb:<region>:<account-id>:table/url-shortener"]
    }]
  }' \
  --tags Key=Project,Value=url-shortener Key=ManagedBy,Value=aws-cli \
  --profile <profile> --region <region>
```

| Policy action | Description |
|---|---|
| `dynamodb:PutItem` | Create a new short URL record |
| `dynamodb:GetItem` | Fetch a record by `short_code` |
| `dynamodb:UpdateItem` | Increment the click counter |
| `dynamodb:DeleteItem` | Delete a short URL |
| `dynamodb:Query` | Query by partition key |
| `dynamodb:DescribeTable` | Used by the `/health` endpoint to verify DB connectivity |

The `Resource` ARN is scoped to the single table — not `*`. This denies access to any other DynamoDB table in the account.

---

### Attach DynamoDB policy to task role

```bash
aws iam attach-role-policy \
  --role-name url-shortener-ecs-task \
  --policy-arn <dynamodb-policy-arn> \
  --profile <profile> --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--role-name` | `url-shortener-ecs-task` | The **task role** — not the exec role |
| `--policy-arn` | `<dynamodb-policy-arn>` | ARN returned from the `create-policy` command above |

---

## DynamoDB Table

The table uses on-demand (PAY_PER_REQUEST) billing — no capacity planning required, and cost is zero when the table is idle.

> 📎 [aws dynamodb create-table](https://docs.aws.amazon.com/cli/latest/reference/dynamodb/create-table.html)
> 📎 [aws dynamodb describe-table](https://docs.aws.amazon.com/cli/latest/reference/dynamodb/describe-table.html)

### Check if table exists

```bash
aws dynamodb describe-table \
  --table-name url-shortener \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--table-name` | `url-shortener` | Table to describe |

Returns `TableStatus: ACTIVE` if the table is ready. Throws `ResourceNotFoundException` if it does not exist — use as an idempotency check.

---

### Create table

```bash
aws dynamodb create-table \
  --table-name url-shortener \
  --attribute-definitions AttributeName=short_code,AttributeType=S \
  --key-schema AttributeName=short_code,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST \
  --tags Key=Project,Value=url-shortener Key=Environment,Value=<env> Key=ManagedBy,Value=aws-cli \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--table-name` | `url-shortener` | Name of the DynamoDB table |
| `--attribute-definitions` | `AttributeName=short_code,AttributeType=S` | Declares attributes used in the key schema. `S` = String. Only key attributes need to be declared here |
| `--key-schema` | `AttributeName=short_code,KeyType=HASH` | `HASH` = partition key. No sort key is needed — each short code is unique |
| `--billing-mode` | `PAY_PER_REQUEST` | On-demand capacity — no provisioned read/write units to set. AWS scales automatically and charges per request |

After creation, the table status is `CREATING`. Use `describe-table` to poll until `ACTIVE` before sending traffic.

---

## ECS Cluster, ALB & Service

Deploys the container workload: an ECS Fargate cluster behind an Application Load Balancer, with structured container logging to CloudWatch.

> 📎 [Amazon ECS CLI reference](https://docs.aws.amazon.com/cli/latest/reference/ecs/)
> 📎 [Amazon ELBv2 CLI reference](https://docs.aws.amazon.com/cli/latest/reference/elbv2/)
> 📎 [Amazon CloudWatch Logs CLI reference](https://docs.aws.amazon.com/cli/latest/reference/logs/)

### Create ECS cluster

> 📎 [aws ecs create-cluster](https://docs.aws.amazon.com/cli/latest/reference/ecs/create-cluster.html)

```bash
aws ecs create-cluster \
  --cluster-name url-shortener-cluster \
  --tags key=Project,value=url-shortener key=Environment,value=<env> key=ManagedBy,value=aws-cli \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--cluster-name` | `url-shortener-cluster` | Logical grouping for ECS services and tasks |
| `--tags` | `key=...,value=...` | Note: ECS tags use lowercase `key`/`value` (unlike EC2 which uses `Key`/`Value`) |

An ECS cluster is a logical namespace — it does not provision any servers in Fargate mode.

---

### Create CloudWatch log group

> 📎 [aws logs create-log-group](https://docs.aws.amazon.com/cli/latest/reference/logs/create-log-group.html)
> 📎 [aws logs put-retention-policy](https://docs.aws.amazon.com/cli/latest/reference/logs/put-retention-policy.html)

```bash
aws logs create-log-group \
  --log-group-name /ecs/url-shortener \
  --tags Project=url-shortener,Environment=<env>,ManagedBy=aws-cli \
  --profile <profile> \
  --region <region>

aws logs put-retention-policy \
  --log-group-name /ecs/url-shortener \
  --retention-in-days 7 \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--log-group-name` | `/ecs/url-shortener` | Must match `awslogs-group` in the task definition's `logConfiguration` |
| `--retention-in-days` | `7` | Auto-deletes log events older than 7 days. Without this, logs are kept indefinitely and cost accumulates |

---

### Create ALB target group

> 📎 [aws elbv2 create-target-group](https://docs.aws.amazon.com/cli/latest/reference/elbv2/create-target-group.html)

```bash
aws elbv2 create-target-group \
  --name url-shortener-tg \
  --protocol HTTP \
  --port 8000 \
  --vpc-id <vpc-id> \
  --target-type ip \
  --health-check-protocol HTTP \
  --health-check-path /health \
  --matcher HttpCode=200 \
  --tags Key=Project,Value=url-shortener Key=ManagedBy,Value=aws-cli \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--port` | `8000` | Port the container listens on — must match `containerPort` in the task definition |
| `--target-type` | `ip` | Required for Fargate — targets are registered by ENI IP, not instance ID |
| `--health-check-path` | `/health` | ALB probes this path periodically. The endpoint must return HTTP `200` |
| `--matcher` | `HttpCode=200` | Only HTTP 200 marks a target as healthy. Adjust if the health endpoint returns e.g. 204 |

---

### Create Application Load Balancer

> 📎 [aws elbv2 create-load-balancer](https://docs.aws.amazon.com/cli/latest/reference/elbv2/create-load-balancer.html)

```bash
aws elbv2 create-load-balancer \
  --name url-shortener-alb \
  --subnets <subnet-public-1a> <subnet-public-1b> \
  --security-groups <alb-sg-id> \
  --scheme internet-facing \
  --type application \
  --ip-address-type ipv4 \
  --tags Key=Project,Value=url-shortener Key=ManagedBy,Value=aws-cli \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--subnets` | `<subnet-public-1a/b>` | ALB nodes are placed here. Must be in **at least two AZs** and in **public subnets** |
| `--security-groups` | `<alb-sg-id>` | Restricts inbound/outbound traffic on the ALB's ENIs |
| `--scheme` | `internet-facing` | Assigns a public DNS name and routes external traffic. Use `internal` for private ALBs |
| `--type` | `application` | ALB (Layer 7). Use `network` for TCP/UDP load balancing |

Note `LoadBalancerArn` and `DNSName` from the response — needed for the listener and `BASE_URL` env var.

---

### Create ALB listener

> 📎 [aws elbv2 create-listener](https://docs.aws.amazon.com/cli/latest/reference/elbv2/create-listener.html)

```bash
aws elbv2 create-listener \
  --load-balancer-arn <alb-arn> \
  --protocol HTTP \
  --port 80 \
  --default-actions Type=forward,TargetGroupArn=<tg-arn> \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--load-balancer-arn` | `<alb-arn>` | ALB to attach this listener to |
| `--port` | `80` | External port clients connect to |
| `--default-actions` | `Type=forward,TargetGroupArn=<tg-arn>` | Forward all requests to the target group |

For HTTPS, use `--protocol HTTPS --port 443` and add `--certificates CertificateArn=<acm-arn>`.

---

### Register ECS task definition

> 📎 [aws ecs register-task-definition](https://docs.aws.amazon.com/cli/latest/reference/ecs/register-task-definition.html)

```bash
aws ecs register-task-definition \
  --family url-shortener-task \
  --network-mode awsvpc \
  --requires-compatibilities FARGATE \
  --cpu 256 \
  --memory 512 \
  --execution-role-arn <task-exec-role-arn> \
  --task-role-arn <task-role-arn> \
  --container-definitions '[{
    "name": "url-shortener",
    "image": "<account-id>.dkr.ecr.<region>.amazonaws.com/url-shortener:<image-tag>",
    "essential": true,
    "portMappings": [{"containerPort": 8000, "hostPort": 8000, "protocol": "tcp"}],
    "environment": [
      {"name": "AWS_REGION",          "value": "<region>"},
      {"name": "DYNAMODB_TABLE_NAME", "value": "url-shortener"},
      {"name": "BASE_URL",            "value": "http://<alb-dns>"},
      {"name": "RATE_LIMIT_CREATE",   "value": "100/minute"},
      {"name": "ENV",                 "value": "PROD"}
    ],
    "logConfiguration": {
      "logDriver": "awslogs",
      "options": {
        "awslogs-group":         "/ecs/url-shortener",
        "awslogs-region":        "<region>",
        "awslogs-stream-prefix": "ecs"
      }
    }
  }]' \
  --profile <profile> \
  --region <region>
```

**Top-level parameters:**

| Flag | Value used | Description |
|---|---|---|
| `--family` | `url-shortener-task` | Task definition family name. Each registration increments the revision number (`:1`, `:2`, …) |
| `--network-mode` | `awsvpc` | Required for Fargate — each task gets its own ENI and IP in the VPC |
| `--requires-compatibilities` | `FARGATE` | Restricts the task to the Fargate launch type |
| `--cpu` | `256` | CPU units (256 = 0.25 vCPU). Valid Fargate values: `256`, `512`, `1024`, `2048`, `4096` |
| `--memory` | `512` | Memory in MiB. Must be a valid Fargate CPU/memory combination |
| `--execution-role-arn` | `<task-exec-role-arn>` | Used by ECS agent to pull image and write logs |
| `--task-role-arn` | `<task-role-arn>` | Assumed by the application code inside the container |

**Container definition fields:**

| Field | Value used | Description |
|---|---|---|
| `name` | `url-shortener` | Container name — referenced by `--load-balancers containerName` in `create-service` |
| `image` | `<account-id>.dkr.ecr...` | Full ECR image URI including tag |
| `essential` | `true` | If this container exits, stop the entire task |
| `portMappings.containerPort` | `8000` | Port inside the container |
| `portMappings.hostPort` | `8000` | Must match `containerPort` in `awsvpc` mode |
| `environment` | array of name/value | Plain-text environment variables injected into the container at launch |
| `logConfiguration.logDriver` | `awslogs` | Send stdout/stderr to CloudWatch Logs |
| `awslogs-group` | `/ecs/url-shortener` | Must match the log group created earlier |
| `awslogs-stream-prefix` | `ecs` | Each container's log stream is named `ecs/<container-name>/<task-id>` |

---

### Create ECS service

> 📎 [aws ecs create-service](https://docs.aws.amazon.com/cli/latest/reference/ecs/create-service.html)

```bash
aws ecs create-service \
  --cluster url-shortener-cluster \
  --service-name url-shortener-service \
  --task-definition url-shortener-task:1 \
  --desired-count 1 \
  --launch-type FARGATE \
  --health-check-grace-period-seconds 60 \
  --network-configuration '{
    "awsvpcConfiguration": {
      "subnets": ["<subnet-private-1a>", "<subnet-private-1b>"],
      "securityGroups": ["<ecs-sg-id>"],
      "assignPublicIp": "DISABLED"
    }
  }' \
  --load-balancers '[{
    "targetGroupArn": "<tg-arn>",
    "containerName": "url-shortener",
    "containerPort": 8000
  }]' \
  --tags key=Project,value=url-shortener key=Environment,value=<env> key=ManagedBy,value=aws-cli \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--task-definition` | `url-shortener-task:1` | Specific revision to deploy. Omit the revision to use the latest |
| `--desired-count` | `1` | Number of task instances to run. Auto Scaling will manage this within the bounds set later |
| `--launch-type` | `FARGATE` | Serverless compute — no EC2 instances to manage |
| `--health-check-grace-period-seconds` | `60` | Waits this long before checking ALB health. Prevents premature task killing during slow startup |
| `assignPublicIp` | `DISABLED` | Tasks are in private subnets — they must not have public IPs |
| `containerName` | `url-shortener` | Must match the `name` field in the container definition |
| `containerPort` | `8000` | Port the ALB registers the target on |

---

## Troubleshooting: Wrong Image Architecture

When an image built on Apple Silicon (arm64) is pushed to ECR and pulled by Fargate (x86_64), the task fails immediately with `CannotPullContainerError` or exits with `exec format error`.

> 📎 [aws ecs describe-services](https://docs.aws.amazon.com/cli/latest/reference/ecs/describe-services.html)
> 📎 [aws ecs list-tasks](https://docs.aws.amazon.com/cli/latest/reference/ecs/list-tasks.html)
> 📎 [aws ecs update-service](https://docs.aws.amazon.com/cli/latest/reference/ecs/update-service.html)

### Diagnose

```bash
# Inspect service events for failure messages
aws ecs describe-services \
  --cluster url-shortener-cluster \
  --services url-shortener-service \
  --profile <profile> \
  --region <region>

# List task ARNs to check task state
aws ecs list-tasks \
  --cluster url-shortener-cluster \
  --service-name url-shortener-service \
  --profile <profile> \
  --region <region>
```

Look for `stopCode: EssentialContainerExited` and `stoppedReason` containing `exec format error` in the `describe-services` events.

---

### Fix: rebuild for linux/amd64 and re-register

```bash
# Rebuild with explicit target platform
docker buildx build --platform linux/amd64 \
  -t url-shortener:<new-tag> --load .

# Push new image
docker tag url-shortener:<new-tag> \
  <account-id>.dkr.ecr.<region>.amazonaws.com/url-shortener:<new-tag>
docker push \
  <account-id>.dkr.ecr.<region>.amazonaws.com/url-shortener:<new-tag>

# Register a new task definition revision pointing to the fixed image
aws ecs register-task-definition \
  # ... (same parameters as before, update "image" to <new-tag>) ...

# Deploy the new revision
aws ecs update-service \
  --cluster url-shortener-cluster \
  --service url-shortener-service \
  --task-definition url-shortener-task:2 \
  --profile <profile> \
  --region <region>
```

| Flag (`update-service`) | Value used | Description |
|---|---|---|
| `--cluster` | `url-shortener-cluster` | Target cluster |
| `--service` | `url-shortener-service` | Service to update |
| `--task-definition` | `url-shortener-task:2` | New revision to deploy. ECS performs a rolling update — launches new tasks before draining old ones |

---

## Auto Scaling

Registers the ECS service as a scalable target and attaches a CPU-based target tracking policy. ECS will add/remove tasks to keep average CPU near 50%.

> 📎 [aws application-autoscaling register-scalable-target](https://docs.aws.amazon.com/cli/latest/reference/application-autoscaling/register-scalable-target.html)
> 📎 [aws application-autoscaling put-scaling-policy](https://docs.aws.amazon.com/cli/latest/reference/application-autoscaling/put-scaling-policy.html)
> 📎 [aws application-autoscaling describe-scalable-targets](https://docs.aws.amazon.com/cli/latest/reference/application-autoscaling/describe-scalable-targets.html)
> 📎 [aws application-autoscaling describe-scaling-policies](https://docs.aws.amazon.com/cli/latest/reference/application-autoscaling/describe-scaling-policies.html)

### Register ECS service as scalable target

```bash
aws application-autoscaling register-scalable-target \
  --service-namespace ecs \
  --resource-id service/url-shortener-cluster/url-shortener-service \
  --scalable-dimension ecs:service:DesiredCount \
  --min-capacity 1 \
  --max-capacity 2 \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--service-namespace` | `ecs` | The AWS service owning the scalable resource |
| `--resource-id` | `service/<cluster>/<service>` | Identifies the specific ECS service |
| `--scalable-dimension` | `ecs:service:DesiredCount` | The property being scaled — the number of running task replicas |
| `--min-capacity` | `1` | Floor: Auto Scaling will never scale below this. Ensures at least one task is always running |
| `--max-capacity` | `2` | Ceiling: prevents unbounded cost growth during traffic spikes |

---

### Create CPU target tracking policy

```bash
aws application-autoscaling put-scaling-policy \
  --service-namespace ecs \
  --resource-id service/url-shortener-cluster/url-shortener-service \
  --scalable-dimension ecs:service:DesiredCount \
  --policy-name url-shortener-cpu-50 \
  --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration '{
    "TargetValue": 50.0,
    "PredefinedMetricSpecification": {
      "PredefinedMetricType": "ECSServiceAverageCPUUtilization"
    },
    "ScaleInCooldown": 60,
    "ScaleOutCooldown": 60
  }' \
  --profile <profile> \
  --region <region>
```

| Flag | Value used | Description |
|---|---|---|
| `--policy-name` | `url-shortener-cpu-50` | Human-readable name for the policy |
| `--policy-type` | `TargetTrackingScaling` | Automatically adjusts capacity to keep the metric at the target value |
| `TargetValue` | `50.0` | Target CPU utilisation (%). Scale out when above, scale in when below |
| `PredefinedMetricType` | `ECSServiceAverageCPUUtilization` | Built-in metric: average CPU across all running tasks in the service |
| `ScaleInCooldown` | `60` | Seconds to wait after a scale-in event before allowing another. Prevents flapping |
| `ScaleOutCooldown` | `60` | Seconds to wait after a scale-out event before evaluating again |

> ⚠️ AWS Auto Scaling creates CloudWatch Alarms automatically for target tracking policies. Do not delete these alarms manually — they are managed by the scaling policy.

---

### Verify configuration

```bash
# Confirm min/max and scalable dimension
aws application-autoscaling describe-scalable-targets \
  --service-namespace ecs \
  --resource-ids service/url-shortener-cluster/url-shortener-service \
  --profile <profile> \
  --region <region>

# Confirm policy type and target value
aws application-autoscaling describe-scaling-policies \
  --service-namespace ecs \
  --resource-id service/url-shortener-cluster/url-shortener-service \
  --profile <profile> \
  --region <region>
```

Both commands return the current configuration. Use them after any policy change to confirm the update was applied.
