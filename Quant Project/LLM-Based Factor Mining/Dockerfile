# 第一阶段：基础镜像和依赖安装
FROM  docker-app.nexus.test.camc/research-investing/python:3.10.6 AS base

# 设置工作目录
WORKDIR /app/agent_factor

RUN rm /usr/bin/python3
RUN ln -s /app/py310/Python-3.10.6/bin/python3 /usr/bin/python3
RUN chmod +x /app/py310/Python-3.10.6/bin/python3

## 设置 Python 环境变量
ENV PATH="/app/py310/Python-3.10.6/bin/python3:${PATH}"
# 设置 LD_LIBRARY_PATH 环境变量
ENV LD_LIBRARY_PATH=/app/py310/Python-3.10.6/instantclient_21_11:$LD_LIBRARY_PATH
# 设置 PATH 环境变量
ENV PATH="/app/py310/Python-3.10.6/bin:${PATH}"
# 移除 s3fs
RUN rm -rf /usr/bin/s3fs

# # 仅复制 requirements.txt 文件，避免代码更改时重新构建依赖
COPY requirements.txt /app/agent_factor/

# # 安装依赖
RUN pip3 install --no-cache-dir --default-timeout=120 --retries=5 -r requirements.txt

# 第二阶段：用于添加和更新应用代码
FROM base AS app
# 将代码复制到WORKDIR下
COPY . .

# 启动研报因子挖掘（含行情更新）和因子回测共用的 Streamlit 看板
EXPOSE 8501
CMD ["streamlit", "run", "/app/agent_factor/agent_factor_main.py"]
