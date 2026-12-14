FROM python:3.13-slim
RUN pip install --index-url https://pypi.tuna.tsinghua.edu.cn/simple --no-cache-dir 'PyMySQL[rsa]==1.1.2' 'redis==5.2.1'
WORKDIR /opt/reset
COPY 构建/reset.py .
COPY 源码/jshERP-boot/docs/jsh_erp.sql seed/10-schema.sql
COPY 数据/30训练账号与业务.sql seed/30-training.sql
ENTRYPOINT ["python", "/opt/reset/reset.py"]
