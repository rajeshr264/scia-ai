# Option (b) of bake-off B1 (prototype). SCIA's image plus the job-table engine.
#   docker build -t scia-b1:dev -f prototypes/b1-durable-engine/Dockerfile .
FROM scia:dev
COPY prototypes/b1-durable-engine/b1jobs /app/prototypes/b1jobs
ENV PYTHONPATH=/app/prototypes
