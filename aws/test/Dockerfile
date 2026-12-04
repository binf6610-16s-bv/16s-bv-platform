FROM public.ecr.aws/amazonlinux/amazonlinux:2023

RUN dnf install -y awscli-2 diffutils \
    && dnf clean all

WORKDIR /app

COPY test-infrastructure.sh /app/test-infrastructure.sh

RUN chmod +x /app/test-infrastructure.sh

ENTRYPOINT ["/bin/bash", "/app/test-infrastructure.sh"]