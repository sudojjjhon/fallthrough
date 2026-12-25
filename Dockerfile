FROM python:3.13-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir . && useradd --create-home router && install -d -o router -g router /home/router/.fallthrough
USER router
EXPOSE 8411
CMD ["fallthrough", "serve", "--host", "0.0.0.0"]
