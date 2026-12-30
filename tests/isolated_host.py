"""Initialize the Flask host against scratch storage before importing the app."""
import os
import tempfile
from unittest.mock import patch

# Never inherit real integrations or a terminal opt-in from the operator.
for name in list(os.environ):
    if name.startswith(("OPENAI_", "JIRA_", "OUTLOOK_", "AEROTEST_")) and name not in {
        "AEROTEST_JAVA_HOME", "AEROTEST_ALLURE_BIN", "AEROTEST_MAVEN_BIN"
    }:
        del os.environ[name]
from pathlib import Path

_root = tempfile.TemporaryDirectory()
os.environ["AEROTEST_SQLITE_PATH"] = str(Path(_root.name)/"host.db")
os.environ["AEROTEST_ARTIFACTS_DIR"] = str(Path(_root.name)/"artifacts")
with patch("dotenv.load_dotenv", return_value=False):
    from app import app
