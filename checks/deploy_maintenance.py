"""Maintenance commands must not consume the rest of the SSH bash script."""
import subprocess
from pathlib import Path
text=(Path(__file__).resolve().parents[1]/'.github/workflows/deploy.yml').read_text()
commands=[line.strip() for line in text.splitlines() if 'docker compose' in line and 'exec -T app python' in line]
assert len(commands)==2
# An attached command reads stdin like docker compose exec. The following
# commands must still reach bash, including the final deployment marker.
script='docker() { cat >/dev/null; printf "maintenance completed\\n"; }\n'+'\n'.join(commands)+'\nprintf "deployment completed\\n"\n'
result=subprocess.run(['bash','-s'],input=script,text=True,capture_output=True,timeout=10)
assert result.returncode==0,result.stderr
assert result.stdout.splitlines()==['maintenance completed','maintenance completed','deployment completed'],result.stdout
print('PASS both maintenance commands and final deployment marker survive SSH stdin attachment')
