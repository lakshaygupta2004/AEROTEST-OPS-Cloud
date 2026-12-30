import io
import os
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

with patch("dotenv.load_dotenv", return_value=False):
    import verify_environment
from verify_environment import external_settings, java_ready


class JavaDetection(unittest.TestCase):
    def test_version_and_exit_status_are_checked(self):
        for text, code, expected in (
            ('java version "1.8.0_401"', 0, False),
            ('openjdk version "11.0.2"', 0, False),
            ('openjdk version "17.0.12"', 0, True),
            ('openjdk 22.0.2 2024-07-16', 0, True),
            ('javac 17.0.12', 0, True),
            ('javac 22.0.2', 1, False),
            ('not a Java executable', 0, False),
        ):
            with self.subTest(text=text, code=code), \
                    patch("verify_environment.shutil.which", return_value="selected-java"), \
                    patch("verify_environment.subprocess.run", return_value=
                          subprocess.CompletedProcess([], code, "", text)) as run:
                self.assertEqual(java_ready("java"), expected)
                run.assert_called_once_with(["selected-java", "-version"],
                                            capture_output=True, text=True, timeout=15)

    def test_missing_broken_and_hanging_java_fail_closed(self):
        with patch("verify_environment.shutil.which", return_value=None), \
                patch("verify_environment.subprocess.run") as run:
            self.assertFalse(java_ready("java"))
            run.assert_not_called()
        for error in (OSError("unavailable"), subprocess.TimeoutExpired("java", 15)):
            with self.subTest(error=type(error).__name__), \
                    patch("verify_environment.shutil.which", return_value="java"), \
                    patch("verify_environment.subprocess.run", side_effect=error):
                self.assertFalse(java_ready("java"))


class ProvisionedTools(unittest.TestCase):
    def test_command_names_and_java_home_are_checked_without_services(self):
        output = io.StringIO()
        with patch.dict(os.environ, {"JAVA_HOME": "approved-jdk"}, clear=True), \
                patch.object(verify_environment.db, "MAVEN", "mvn.cmd"), \
                patch.object(verify_environment.db, "ALLURE", "allure.bat"), \
                patch("verify_environment.shutil.which", return_value="resolved-tool") as which, \
                patch("verify_environment.java_ready", return_value=True) as java, \
                patch("verify_environment.subprocess.run", return_value=
                      subprocess.CompletedProcess([], 0)), \
                patch("verify_environment.sync_playwright") as playwright, \
                redirect_stdout(output):
            playwright.return_value.__enter__.return_value.chromium.launch.return_value.new_page.return_value.evaluate.return_value = 2
            verify_environment.main()
        self.assertIn("PASS Maven", output.getvalue())
        self.assertIn("PASS Allure", output.getvalue())
        self.assertIn("PASS JAVA_HOME JDK 17+", output.getvalue())
        which.assert_any_call("mvn.cmd")
        which.assert_any_call("allure.bat")
        self.assertEqual([str(call.args[0]) for call in java.call_args_list],
                         ["java", "javac", str(verify_environment.Path("approved-jdk") / "bin" / "java.exe"),
                          str(verify_environment.Path("approved-jdk") / "bin" / "javac.exe")])

    def test_invalid_java_home_and_missing_maven_are_reported(self):
        output = io.StringIO()
        with patch.dict(os.environ, {"JAVA_HOME": "missing-jdk"}, clear=True), \
                patch("verify_environment.java_ready", side_effect=[True, True, False]), \
                patch("verify_environment.shutil.which", return_value=None), \
                patch("verify_environment.subprocess.run", return_value=
                      subprocess.CompletedProcess([], 0)), \
                patch("verify_environment.sync_playwright"), redirect_stdout(output):
            self.assertEqual(verify_environment.main(), 1)
        self.assertIn("MISSING Maven", output.getvalue())
        self.assertIn("MISSING JAVA_HOME JDK 17+", output.getvalue())
        self.assertNotIn("missing-jdk", output.getvalue())


class ExternalSettings(unittest.TestCase):
    def summary(self, **env):
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), redirect_stdout(output):
            external_settings()
        return output.getvalue()

    def test_presence_never_echoes_values_or_claims_acceptance(self):
        keys = ("OPENAI_API_KEY", "JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN",
                "JIRA_PROJECT", "OUTLOOK_MCP_TOKEN", "OUTLOOK_REPORT_TO",
                "OUTLOOK_MCP_URL", "AEROTEST_APPIUM_SESSION", "AEROTEST_ANDROID_PACKAGE",
                "AEROTEST_VALIDATION_DB", "AEROTEST_JUNIT_DIR", "AEROTEST_TARGETS")
        summary = self.summary(**dict.fromkeys(keys, "private-sentinel"),
                               OPENAI_MODEL_PRIMARY="sample", AEROTEST_PRICES='{"sample":[1,2]}')
        self.assertNotIn("private-sentinel", summary)
        self.assertNotIn("PASS", summary)
        self.assertIn("Primary model rates present, unverified", summary)
        self.assertIn("Appium settings present, unverified", summary)

    def test_named_and_legacy_rates_match_backend_format(self):
        for rates in ('{"sample":[1,2]}', '{"sample":{"input":1,"output":2}}'):
            with self.subTest(rates=rates):
                summary = self.summary(OPENAI_MODEL_PRIMARY=" sample ", AEROTEST_PRICES=rates)
                self.assertIn("Primary model rates present, unverified", summary)

    def test_missing_and_invalid_rates(self):
        for rates in ("{}", "bad", "null", '{"sample":[true,1]}', '{"sample":[-1,2]}',
                      '{"sample":[1,Infinity]}', '{"sample":[1]}',
                      '{"sample":{"input":1}}', '{"sample":{"input":true,"output":2}}',
                      '{"sample":{"input":1,"output":2,"extra":3}}'):
            with self.subTest(rates=rates):
                summary = self.summary(OPENAI_MODEL_PRIMARY="sample", AEROTEST_PRICES=rates)
                self.assertIn("missing or invalid AEROTEST_PRICES", summary)
                self.assertIn("missing OPENAI_API_KEY", summary)
                self.assertIn("missing AEROTEST_VALIDATION_DB", summary)
