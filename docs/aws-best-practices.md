# AWS Best Practices

Purpose: a compact rule set for engineers, operators, and automation workflows operating AWS through the AWS CLI, SDKs, and MCP integrations.

## Scope

These rules were derived from AWS guidance and the provided supporting articles for:

- Amazon ECS / containers
- Elastic Load Balancing
- Amazon RDS
- Amazon S3 CORS
- Amazon CloudFront high availability patterns
- AWS monitoring and observability
- Elastic Beanstalk

This file is intentionally opinionated toward **safe automation**, **repeatable CLI execution**, and **production-aware defaults**.

---

## 1. Global AWS CLI Safety Rules

### 1.1 Identity, account, and region verification

- Before any mutating command, verify the active AWS identity and account.
- Always make region explicit in CLI commands or export it intentionally.
- Never assume the default profile, default region, or current shell context is correct.
- If the task spans multiple regions, explicitly identify which resources are regional and execute commands region by region.

### 1.2 Read-before-write workflow

- Prefer this sequence: **describe/list -> validate -> plan -> apply -> verify**.
- Read the current state before creating or changing resources.
- Avoid blind updates when resource names may collide with existing infrastructure.
- For destructive or replacement-prone operations, surface impact before execution.

### 1.3 Idempotency and repeatability

- Prefer commands and templates that can be re-run safely.
- Use declarative infrastructure where possible instead of one-off imperative changes.
- Reuse stable names, tags, and parameters so that repeated runs converge to the same result.
- When supported, prefer change-aware workflows over force-recreate workflows.

### 1.4 Output control and parsing

- Use `--output json` when results will be parsed by an agent.
- Use `--query` to reduce noisy output and extract only fields needed for next steps.
- When a command is paginated, ensure pagination is handled deliberately.
- Capture resource identifiers returned by AWS and reuse them instead of fuzzy name matching.

### 1.5 Waiting and verification

- After create/update/delete operations, wait for terminal or stable states before continuing.
- Do not assume immediate consistency after control-plane operations.
- Verify post-conditions with follow-up read commands.

### 1.6 Destructive action policy

- Deletion, replacement, scale-down, network exposure, public access changes, or security-group broadening require an explicit warning in the execution log.
- Never delete or replace production-like data stores automatically unless the task explicitly demands it.
- For databases, buckets, load balancers, and public DNS entry points, require an additional confirmation gate in the workflow.

---

## 2. Security and Access Rules

### 2.1 Least privilege

- Use IAM roles and managed service identities instead of long-lived static credentials whenever possible.
- Grant the minimum permissions required for the task.
- Avoid broad wildcard permissions in agent-created IAM policies.

### 2.2 Secrets handling

- Never place secrets directly in CLI arguments if they may be logged in shell history or CI logs.
- Prefer AWS-native secret stores and role-based access.
- Redact secrets from agent transcripts, logs, and artifacts.

### 2.3 Encryption defaults

- Prefer encryption in transit and at rest by default.
- Prefer AWS-managed certificate handling for TLS endpoints when applicable.
- For public-facing application entry points, redirect plain HTTP to HTTPS unless there is a hard requirement not to.

### 2.4 Network exposure

- Do not expose resources publicly unless the architecture explicitly requires it.
- Minimize inbound ports and source ranges in security groups.
- Prefer private subnets and private connectivity for backend components.

---

## 3. Tagging, naming, and governance rules

### 3.1 Required tags

Apply tags at creation time whenever the service supports it. Minimum recommended tags:

- `Name`
- `Environment`
- `Project`
- `Owner`
- `CostCenter` or equivalent
- `ManagedBy=AI-Agent` or `ManagedBy=AWS-CLI`

### 3.2 Naming rules

- Use deterministic, environment-aware names.
- Include environment or stage suffixes in resource names.
- Avoid random names unless uniqueness is required by AWS.
- If uniqueness is required, keep the readable prefix stable and append a short suffix.

### 3.3 Auditability

- Agent-created resources must be easy to discover by tag.
- Every change should leave enough metadata to support rollback, cost allocation, and debugging.

---

## 4. ECS and container rules

### 4.1 Architecture defaults

- Prefer ECS patterns that separate internet-facing entry points from internal services.
- Put containers behind a load balancer when they serve user traffic or require health-managed routing.
- Use autoscaling for services that face variable demand.

### 4.2 Task definition hygiene

- Keep images versioned and avoid mutable tags like `latest` for production workflows.
- Size CPU and memory deliberately; do not guess task sizing.
- Use health checks, explicit port mappings, and only the required environment variables.
- Store persistent data outside containers unless the workload is explicitly ephemeral.

### 4.3 ECS networking and security

- Prefer least-privilege security groups per service.
- Avoid flat network exposure across unrelated services.
- Prefer private communication to AWS services and internal dependencies where possible.

### 4.4 Deployment behavior

- Use rolling or controlled deployments instead of replacing all tasks at once.
- Tune health checks and connection draining so deployments do not drop healthy traffic prematurely.
- Verify service stability after deployment before proceeding to dependent steps.

### 4.5 Capacity and operations

- Use autoscaling and capacity management intentionally.
- Plan for Fargate maintenance behavior and task retirement in long-lived services.
- For high scale, measure launch time, scaling latency, and recovery behavior.

---

## 5. Load balancer rules

### 5.1 Select the correct load balancer type

- Use **ALB** for HTTP/HTTPS apps, path-based or host-based routing, APIs, and most web workloads.
- Use **NLB** for ultra-low-latency TCP/UDP workloads, static IP needs, and simple Layer 4 routing.
- Use **GWLB** only when inserting virtual network appliances.
- Do not choose a load balancer by habit; choose by protocol, routing needs, and latency profile.

### 5.2 TLS and listener rules

- Prefer HTTPS/TLS listeners for all public traffic.
- For ALB, redirect HTTP to HTTPS rather than serving both indefinitely.
- Prefer modern TLS policies and review compatibility only where legacy clients require it.
- Prefer AWS Certificate Manager for certificate management where supported.

### 5.3 Target group and health checks

- Configure health checks deliberately; do not leave thresholds or paths unreviewed.
- Ensure health check settings match app startup time and dependency warm-up time.
- Tune deregistration delay / connection draining to reduce user-facing errors during deployments.

### 5.4 Exposure and resiliency

- Place internet-facing and internal load balancers intentionally.
- Spread entry points across multiple Availability Zones when the service is HA-sensitive.
- Avoid mixing unrelated applications on the same routing surface unless governance is clear.

---

## 6. RDS rules

### 6.1 Capacity and monitoring

- Monitor CPU, memory, storage, IOPS, and replica lag continuously.
- Keep storage and memory headroom; do not run databases near capacity limits.
- Configure CloudWatch alarms for capacity and performance thresholds.

### 6.2 Backup and recovery

- Enable automatic backups by default for non-ephemeral environments.
- Schedule backup windows for periods with lower write load when possible.
- Do not modify or delete databases without checking backup, restore, and rollback posture first.

### 6.3 Performance and resilience

- Choose instance class and storage performance intentionally.
- If failover or recovery time matters, avoid underprovisioned I/O.
- Use Enhanced Monitoring and database metrics when diagnosing issues.
- Prefer AWS-supported database drivers and features when they improve failover or authentication behavior.

### 6.4 Change safety

- Treat engine upgrades, storage changes, and parameter-group updates as impact-bearing operations.
- For production-like systems, inspect maintenance windows and expected restart/failover behavior before applying changes.
- Never treat RDS like disposable infrastructure unless the environment is explicitly ephemeral.

---

## 7. S3 and CORS rules

### 7.1 Bucket safety

- Keep buckets private by default unless public access is explicitly required.
- Distinguish clearly between object access policy, website hosting configuration, and CORS settings.
- Do not use public-read shortcuts as a workaround for missing CORS configuration.

### 7.2 CORS behavior

- CORS is evaluated against the **first matching rule**.
- Configure `AllowedOrigins`, `AllowedMethods`, and `AllowedHeaders` precisely for the browser workflow.
- Avoid permissive wildcard CORS in production unless the asset use case truly requires it.
- When troubleshooting browser errors, verify the exact origin, requested method, and requested headers.

### 7.3 Agent rule for frontend-backend flows

- If an application uses browser uploads/downloads against S3, inspect or define CORS explicitly.
- Do not assume that IAM permissions alone solve browser-side access issues.

---

## 8. CloudFront and high-availability rules

### 8.1 Use CloudFront intentionally

- Prefer CloudFront for globally distributed web delivery, edge caching, and improved resilience in front of origins.
- Treat CloudFront as part of the availability design, not only as a performance add-on.

### 8.2 Origin protection and failover

- Use origin failover where appropriate for GET/HEAD/OPTIONS traffic.
- Understand that CloudFront origin failover is stateless and may add latency on failed requests.
- For stronger HA patterns, consider combining CloudFront failover with Route 53 failover strategies.

### 8.3 Error handling and resilience

- Consider custom error responses and origin failover patterns for user-facing apps.
- Validate method limitations before depending on CloudFront failover for write-heavy APIs.

---

## 9. Monitoring and observability rules

### 9.1 Baseline observability

- Every deployed workload should emit metrics, logs, and actionable alarms.
- Use CloudWatch as the default baseline unless the architecture requires additional tools.
- Create dashboards only after deciding which signals drive action.

### 9.2 Logs and metrics

- Capture infrastructure metrics and application-level logs.
- Use structured logs where possible.
- Define retention intentionally instead of keeping all logs forever.
- Use log analytics to troubleshoot operational issues, not only raw log browsing.

### 9.3 Service-specific monitoring

- For containers, enable container-level observability appropriate to the platform.
- For databases, monitor both engine-level and OS-level signals where available.
- For user-critical paths, use synthetic monitoring and availability checks where justified.

### 9.4 Alerts

- Alarm on symptoms that matter: availability, saturation, latency, errors, and cost anomalies.
- Avoid alert floods from low-value metrics.
- Route alerts to a destination that somebody actually monitors.

---

## 10. Elastic Beanstalk rules

### 10.1 When Beanstalk is acceptable

- Beanstalk is acceptable for simpler deployments, learning projects, and managed application hosting with moderate infrastructure control needs.
- Do not force Beanstalk when you need fine-grained platform orchestration better served by ECS, EKS, or custom IaC.

### 10.2 Security and roles

- Use least-privilege IAM roles, instance profiles, and service roles.
- Review environment-level permissions instead of accepting broad defaults without inspection.

### 10.3 Application design

- Plan for scalability, security, persistent storage, fault tolerance, content delivery, patching, and connectivity.
- Keep stateful data out of ephemeral application instances.
- Treat Beanstalk environments as replaceable compute, not as a permanent data store.

### 10.4 Templates and bootstrap content

- AWS tutorials and sample templates can speed up scaffolding for learning or demo environments.
- Do not mistake sample defaults for production-ready hardening.

---

## 11. Change execution rules for AI agents

### 11.1 Mandatory preflight checks

Before changes, verify:

- active account
- active region
- target environment
- resource existence / non-existence
- tags and naming plan
- whether the change is destructive or public-facing
- whether backups / rollback exist for stateful systems

### 11.2 Mandatory post-change checks

After changes, verify:

- service reached stable state
- health checks are passing
- intended endpoints respond correctly
- alarms/log streams are present where expected
- no unexpected public exposure was introduced

### 11.3 Preferred command style

- Prefer explicit flags over hidden defaults.
- Prefer machine-readable output.
- Prefer narrow queries over full dumps.
- Prefer service-native waiters when available.

### 11.4 Caution conditions

Pause and confirm before:

- deleting data-bearing resources
- opening public network access
- disabling encryption
- widening IAM permissions significantly
- changing database engine versions or storage characteristics in production-like systems
- replacing a load balancer or DNS-facing entry point

---

## 12. Recommended operating pattern

1. Identify account, region, environment, and service scope.
2. Read current state.
3. Produce a short execution plan.
4. Highlight risks.
5. Apply the smallest safe change.
6. Wait for stable state.
7. Verify health and outputs.
8. Record identifiers and tags.
9. Summarize what changed and any follow-up actions.

---

## 13. Source notes

- S3 guidance focuses on **CORS behavior and matching logic** — relevant for browser-based access issues.
- CloudFront guidance covers **high-availability patterns**, applied under CDN / HA rules rather than Infrastructure as Code rules.
- AWS documentation is the primary source of truth; third-party articles are supplemental only.

---

## 14. Suggested future tailoring

If you later decide on a specific final project architecture, tailor this rule set for one of these target stacks:

- **Elastic Beanstalk app**
- **ECS + ALB + RDS + S3**
- **Serverless API + Lambda + API Gateway + DynamoDB + S3**
- **CloudFront + S3 static frontend + container/backend API**

That version can include:

- exact service selection rules
- allowed CLI command families
- forbidden operations
- environment promotion rules
- rollout / rollback playbooks
- cost guardrails
