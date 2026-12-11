# Lambda container image for both functions (brief and alert); see docs/plans/.
FROM public.ecr.aws/lambda/python:3.12

# The AWS base image is locked to its Amazon Linux release and lags behind security fixes;
# upgrade to the latest release at build time
# (Trivy in CI blocks HIGH/CRITICAL findings that have a fix).
RUN dnf -y upgrade --refresh --releasever=latest && dnf clean all && rm -rf /var/cache/dnf /var/cache/yum

COPY requirements.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

COPY clever_trade ${LAMBDA_TASK_ROOT}/clever_trade
COPY config ${LAMBDA_TASK_ROOT}/config

CMD ["clever_trade.lambda_handler.brief"]
