"""No evaluation, command interpolation, or access to run inputs."""
import importlib.metadata
import platform
import sys
import textwrap

width=100

print("\033[32mLocal Python diagnostics\033[0m · help | runtime | platform | packages | exit")
for line in sys.stdin:
    command=line.strip()
    if command.startswith(":size "):
        _,columns,rows=command.split()
        width=int(columns)
        print("Console resized",columns,"x",rows)
        continue
    if command=="exit":
        break
    if command=="runtime":
        print("Python",platform.python_version())
    elif command=="platform":
        print(platform.system(),platform.machine())
    elif command=="packages":
        for name in ("flask","langgraph","playwright","pytest"):
            print(name,importlib.metadata.version(name))
    else:
        print(textwrap.fill("Available commands: runtime, platform, packages, exit",width),file=sys.stderr)
