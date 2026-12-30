"""Install only the project-local Java logging bridge and pinned Log4j binaries."""
import hashlib
import subprocess
import urllib.request
from pathlib import Path

root = Path(__file__).resolve().parent
out = root / "data/tools/log4j"
out.mkdir(parents=True, exist_ok=True)
version = "2.25.6"
for artifact, checksum in {
    "log4j-api": "601f1c52f6a0faf547917a70f488f7207cd18f201f3592b267bea42da7424a54",
    "log4j-core": "743a2167087f215799e6db0473c2360a1cd9660392215f440ea7d599676970c8",
}.items():
    jar = f"{artifact}-{version}.jar"
    url = f"https://repo.maven.apache.org/maven2/org/apache/logging/log4j/{artifact}/{version}/{jar}"
    data = urllib.request.urlopen(url, timeout=40).read()
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError("Log4j checksum mismatch")
    print(artifact,hashlib.sha256(data).hexdigest())
    (out / (artifact+".jar")).write_bytes(data)
subprocess.run(["javac","--release","17","-proc:none","-cp",str(out/"*"),"-d",str(out),
                str(root/"backend/AgentLog.java")],check=True)
print("Installed Log4j",version)
