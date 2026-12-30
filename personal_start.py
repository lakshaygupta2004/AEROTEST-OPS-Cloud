"""Start only the approved single-operator loopback deployment."""
from pathlib import Path
import os,sys,time,subprocess,socket
from dotenv import dotenv_values
base=Path(__file__).resolve().parent
workspace=base.parent/'AEROTEST-OPS'
if sys.version_info[:2]!=(3,12) or not Path(sys.executable).samefile(workspace/'.venv/Scripts/python.exe'):
    raise SystemExit('Use Start-Personal.ps1 from the installed project.')
if (base/'data/launcher.json').exists():
    print('Launcher already present. Open http://127.0.0.1:5051/live or check the local service.')
    sys.exit()
cfg=dotenv_values(workspace/'.env',interpolate=False)
env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','PATH','COMSPEC','LOCALAPPDATA','APPDATA','USERPROFILE','HOMEDRIVE','HOMEPATH','PATHEXT','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMDATA','NUMBER_OF_PROCESSORS','JAVA_HOME','MAVEN_HOME','M2_HOME','PLAYWRIGHT_BROWSERS_PATH','TEMP','TMP','SYSTEMDRIVE'}}
keys=set(dotenv_values(base/'.env.example',interpolate=False))|{'OPENAI_BASE_URL','JIRA_RULES_FIELD','JIRA_AC_FIELD'}
for k in keys-{'AEROTEST_SQLITE_PATH','AEROTEST_ARTIFACTS_DIR','AEROTEST_PORT','AEROTEST_HOST','AEROTEST_EXTERNAL_APPROVALS'}:
    if cfg.get(k):env[k]=cfg[k]
env.update(AEROTEST_HOST='127.0.0.1',AEROTEST_PORT='5051',PYTHON_DOTENV_DISABLED='1',LANGSMITH_TRACING='false',PYTHONDONTWRITEBYTECODE='1',AEROTEST_ALLOW_INTERACTIVE_TERMINAL='false',AEROTEST_PERSONAL_SERVICES='1')
for port in (5051,8000,8001):
    with socket.socket() as check:
        check.bind(('127.0.0.1',port))
proc=subprocess.Popen([sys.executable,'-B','local_host.py'],cwd=base,env=env,creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
for _ in range(180):
    if (base/'data/launcher.json').exists():
        print('Ready at http://127.0.0.1:5051/live with local Jira and Outlook MCP.')
        break
    if proc.poll() is not None:raise SystemExit('Startup failed. Check the local ports and installed environment.')
    time.sleep(.4)
else:raise SystemExit('Startup still pending. Check launcher status before retrying.')
