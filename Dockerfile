FROM condaforge/miniforge3:latest

# Use Bash for build commands
SHELL ["/bin/bash", "-c"]

# Set the working directory
WORKDIR /app

# Install AWS CLI v2 for S3 data transfers
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl \
        unzip \
        ca-certificates \
    && curl -fsSL \
        "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" \
        -o /tmp/awscliv2.zip \
    && unzip -q /tmp/awscliv2.zip -d /tmp \
    && /tmp/aws/install \
    && rm -rf /tmp/aws /tmp/awscliv2.zip \
    && rm -rf /var/lib/apt/lists/*

# Copy the team's Conda environment configuration
COPY pipeline/env.yml /tmp/env.yml

# Create the scientific pipeline environment
RUN conda config --set channel_priority strict \
    && mamba env create -f /tmp/env.yml \
    && conda clean --all --yes \
    && rm /tmp/env.yml

# Make the Conda environment available by default
ENV PATH="/opt/conda/envs/16s-bv/bin:${PATH}"

# Prevent Python from buffering output or creating cache files
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Copy scientific pipeline code and supporting files
COPY pipeline/ /app/pipeline/

# Copy automation scripts
COPY scripts/ /app/scripts/

# Ensure the component test runner is executable
RUN chmod +x \
    /app/scripts/run_tests.sh \
    /app/scripts/run_batch.sh

# Default command until the pipeline entry point is available
CMD ["/bin/bash"]