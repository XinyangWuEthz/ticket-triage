工单分类器的最小版本。使用关键词规则处理楼宇维护工单，所有示例和测试数据均为虚构，没有使用公司数据。

`app.py` 提供 `handler(event, context)`，直接接收 Lambda JSON 事件：

```json
{"text": "3楼空调漏水，会议室不能用"}
```

返回：

```json
{"category": "HVAC", "urgency": "high"}
```

类别为 `HVAC`、`ELECTRICAL`、`PLUMBING` 或 `OTHER`。先匹配设备，再用漏水等症状兜底；没有匹配则返回 `OTHER`。紧急程度先匹配漏水、冒烟、无法使用等 `high` 词，再匹配例行维护等 `low` 词，其余有效工单返回 `medium`。

缺少 `text`、非字符串、空白文本或非 JSON 对象会抛出 `ValueError`。英文匹配忽略大小写，并使用词边界。这个版本不理解否定语义，也不拆分一张工单里的多个故障，例如“空调没有漏水”仍可能被判为 `high`。

入口是直接 Lambda 调用，没有 HTTP 路由或 API Gateway 事件适配。运行时只依赖 Python 标准库，pytest 只用于开发测试。

在项目目录执行本地测试：

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

Docker Desktop 启动后，可以在本机运行与部署相同的 ARM64 镜像：

```bash
docker buildx build --platform linux/arm64 --provenance=false \
  --load -t ticket-triage:local .
docker run --rm --platform linux/arm64 \
  -p 127.0.0.1:9000:8080 ticket-triage:local
```

保留容器运行，在另一个终端切换到项目目录调用：

```bash
curl --fail-with-body --silent --show-error \
  http://localhost:9000/2015-03-31/functions/function/invocations \
  -H 'Content-Type: application/json' \
  --data-binary @examples/ticket.json
```

部署需要 Terraform、AWS CLI v2 和 Docker buildx。浏览器登录不会自动配置 CLI。`No valid credential sources found` 表示 Terraform 没有拿到凭证；随后出现的 EC2 IMDS 错误是凭证链最后一次查找失败，不需要创建 EC2 或修改 `main.tf`。

保留免费计划时，可以使用有控制台访问权限的 IAM 部署用户。该用户需要 `SignInLocalDevelopmentAccess` 登录策略和项目部署策略。AWS CLI 版本需不低于 2.32.0；按以下步骤获取临时凭证，不需要创建长期访问密钥。登录时选择 IAM 部署用户，不能选择 root。

```bash
aws login --profile ticket-triage-login --region eu-central-1

# 给 Terraform 配置独立的凭证进程 profile，避免依赖 SDK 对 aws login 的支持。
aws configure set region eu-central-1 --profile ticket-triage
aws configure set credential_process \
  'aws configure export-credentials --profile ticket-triage-login --format process' \
  --profile ticket-triage

export AWS_PROFILE=ticket-triage
aws sts get-caller-identity
```

返回的 ARN 应是 IAM 部署用户，不能以 `:root` 结尾。后面的 Terraform 和 ECR 命令在同一个终端执行，就会使用该 profile。新终端需要重新 `export AWS_PROFILE=ticket-triage`；登录会话过期后重新运行 `aws login --profile ticket-triage-login --region eu-central-1`。不要单独打印或保存 `export-credentials` 的输出，它包含临时密钥。此配置采用 [AWS 官方的 credential_process 兼容方式](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html)。

按下面的顺序部署到 `eu-central-1`。所有命令都在项目目录运行。

1. 初始化 Terraform，只创建 ECR 仓库。

```bash
terraform init
terraform apply -target=aws_ecr_repository.app -var image_tag=v1
```

2. 从 Terraform 输出取得仓库地址，登录 ECR。`ECR_URL` 不需要手动填写。

```bash
ECR_URL="$(terraform output -raw repository_url)"
aws ecr get-login-password --region eu-central-1 \
  | docker login --username AWS --password-stdin "${ECR_URL%/*}"
```

3. 构建 ARM64 镜像并推送 `v1`。

```bash
docker buildx build --platform linux/arm64 --provenance=false \
  -t "$ECR_URL:v1" --push .
```

4. 镜像推送成功后，部署日志组、执行角色和 Lambda。

```bash
terraform apply -var image_tag=v1
```

5. 直接调用 Lambda，验证返回值。

```bash
aws lambda invoke --region eu-central-1 \
  --function-name ticket-triage \
  --cli-binary-format raw-in-base64-out \
  --payload file://examples/ticket.json \
  response.json
cat response.json
```

预期返回 `{"category":"HVAC","urgency":"high"}`。若调用命令返回 `FunctionError`，应查看 `response.json` 中的错误内容。

`main.tf` 将日志保留 14 天；Lambda 执行角色仅能为自己的日志组创建日志流和写入事件，超时为 30 秒。这里的执行角色权限与用于部署的 CLI 身份权限是两回事。

之后更新代码时使用新标签，例如 `v2`，先推送 `v2`，再执行 `terraform apply -var image_tag=v2`。单独覆盖同一个 ECR 标签不会让 Terraform 自动更新 Lambda 镜像。

实验结束后可执行 `terraform destroy -var image_tag=v1`，标签值使用最近一次部署值。按要求保留了 `force_delete = true`，因此销毁也会删除仓库内的镜像和该日志组。不要将 Terraform state、CLI 凭证或本地响应提交到仓库；`.terraform.lock.hcl` 应保留并提交。

Dockerfile 和本地调用方式参考 [AWS Lambda Python 容器镜像文档](https://docs.aws.amazon.com/lambda/latest/dg/python-image.html)，部署资源参考 [AWS provider Lambda 文档](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/lambda_function)。
