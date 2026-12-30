"""Optional project-local Java tooling from Maven Central."""
from pathlib import Path
import hashlib
import urllib.request
import zipfile

root = Path("data/tools").resolve()
root.mkdir(parents=True, exist_ok=True)
for artifact in ("org/apache/maven/apache-maven/3.9.9/apache-maven-3.9.9-bin.zip",
                 "io/qameta/allure/allure-commandline/2.32.0/allure-commandline-2.32.0.zip"):
    url = "https://repo.maven.apache.org/maven2/" + artifact
    path = root / Path(artifact).name
    urllib.request.urlretrieve(url, path)
    digest = urllib.request.urlopen(url + ".sha1", timeout=30).read().decode().split()[0]
    if hashlib.sha1(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Download checksum mismatch")
    with zipfile.ZipFile(path) as z:
        if any(not (root / name).resolve().is_relative_to(root) for name in z.namelist()):
            raise ValueError("Invalid path")
        z.extractall(root)
    print(path.name)

from selenium.webdriver.common.selenium_manager import SeleniumManager
SeleniumManager().binary_paths(["--browser","chrome","--cache-path","data/selenium","--avoid-stats"])
