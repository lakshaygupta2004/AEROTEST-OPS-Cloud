# AEROTEST OPS — Production-Ready Cloud Container (Python 3.12 + JDK 17 + Maven + Allure + Playwright + Selenium)
# Zero Node.js / zero npm / non-root execution / no weakened browser sandboxing.

FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    AEROTEST_RUNTIME_PROFILE=cloud \
    AEROTEST_DEPLOYMENT_MODE=protected_cloud \
    AEROTEST_HOST=0.0.0.0 \
    PORT=10000 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/playwright-browsers \
    AEROTEST_M2_DIR=/opt/aerotest-m2 \
    AEROTEST_ALLURE_BIN=/opt/allure-2.32.0/bin/allure \
    AEROTEST_MAVEN_BIN=/usr/bin/mvn \
    AEROTEST_CHROMEDRIVER_BIN=/usr/local/bin/chromedriver \
    CHROME_BIN=/usr/local/bin/chrome-for-testing

# 1. OS packages: OpenJDK 17 headless, Maven, curl/unzip, and Chromium runtime libraries
RUN apt-get update && apt-get install -y --no-install-recommends \
    openjdk-17-jdk-headless \
    maven \
    ca-certificates \
    curl \
    unzip \
    gnupg \
    fonts-liberation \
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libcups2 \
    libdbus-1-3 \
    libdrm2 \
    libgbm1 \
    libgtk-3-0 \
    libnspr4 \
    libnss3 \
    libx11-xcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxkbcommon0 \
    libxrandr2 \
    xdg-utils \
    && rm -rf /var/lib/apt/lists/*

# 2. Pinned Allure CLI 2.32.0 with SHA-1 verification
RUN curl -fsSL "https://repo.maven.apache.org/maven2/io/qameta/allure/allure-commandline/2.32.0/allure-commandline-2.32.0.zip" -o /tmp/allure.zip \
    && EXPECTED_SHA1="$(curl -fsSL https://repo.maven.apache.org/maven2/io/qameta/allure/allure-commandline/2.32.0/allure-commandline-2.32.0.zip.sha1 | awk '{print $1}')" \
    && echo "${EXPECTED_SHA1}  /tmp/allure.zip" | sha1sum -c - \
    && unzip -q /tmp/allure.zip -d /opt \
    && chmod +x /opt/allure-2.32.0/bin/allure \
    && rm -f /tmp/allure.zip

WORKDIR /app

# 3. Python dependencies + Playwright Chromium + Selenium Chrome/ChromeDriver (cache-friendly layer)
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /app/requirements.txt \
    && mkdir -p /opt/playwright-browsers /opt/selenium /opt/aerotest-m2 \
    && playwright install chromium \
    && python -c "import os, shutil; from pathlib import Path; from selenium.webdriver.common.selenium_manager import SeleniumManager; res = SeleniumManager().binary_paths(['--browser','chrome','--cache-path','/opt/selenium','--avoid-stats']); os.symlink(res['driver_path'], '/usr/local/bin/chromedriver'); os.symlink(res['browser_path'], '/usr/local/bin/chrome-for-testing'); print('Selenium provisioned:', res)" \
    && chmod -R a+rX /opt/playwright-browsers /opt/selenium

# 4. Copy application source & prebuild Java reporting/logging adapters
COPY . /app
RUN python /app/install_logging.py \
    && mvn -B -ntp -f /app/backend/pom.xml -Dmaven.repo.local=/opt/aerotest-m2 compile dependency:copy-dependencies -DoutputDirectory=/app/backend/target/dependency \
    && chmod +x /app/scripts/start_cloud.sh

# 5. Non-root runtime user & writable data/artifact mounts
RUN groupadd --system aerotest \
    && useradd --system --gid aerotest --create-home --home-dir /home/aerotest aerotest \
    && mkdir -p /app/data /app/artifacts /var/data \
    && chown -R aerotest:aerotest /app/data /app/artifacts /var/data /opt/aerotest-m2 /app/backend/target \
    && chmod -R a+rX /app/static /app/templates /app/backend /app/scripts

USER aerotest

EXPOSE 10000

HEALTHCHECK --interval=30s --timeout=10s --start-period=25s --retries=3 \
    CMD python -c "import os, urllib.request; port=os.environ.get('PORT','10000'); r=urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health', timeout=5); assert r.status==200"

ENTRYPOINT ["/app/scripts/start_cloud.sh"]
