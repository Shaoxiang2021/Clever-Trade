# Lambda container image for both functions (brief and alert); see docs/plans/.
FROM public.ecr.aws/lambda/python:3.12

COPY requirements.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

COPY clever_trade ${LAMBDA_TASK_ROOT}/clever_trade
COPY config ${LAMBDA_TASK_ROOT}/config

CMD ["clever_trade.lambda_handler.brief"]
