"""The lab's network rule on real Docker: a container that lost its default route answers on its published port, reaches
nothing outside and cannot undo it. Uses its own container and port; the lab's app is not touched."""
import subprocess
import time
import urllib.request
import uuid

import pytest

from pipeline import deploy, sandbox

INSIDE = r"""
ip route | grep -q '^default' && echo DEFAULT_ROUTE
ip route add default via "$(ip route | sed 's/.*src \([0-9]*\.[0-9]*\.[0-9]*\)\..*/\1.1/')" 2>/dev/null && echo ROUTE_ADDED
for target in 1.1.1.1:443 host.docker.internal:80; do
  nc -w 3 "${target%:*}" "${target#*:}" </dev/null >/dev/null 2>&1 && echo "REACHED $target"
done
nslookup -timeout=2 example.com >/dev/null 2>&1 && echo NAME_RESOLVED
echo done
"""


def docker(*args, timeout=60):
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)


@pytest.mark.docker
def test_a_cut_off_container_answers_on_its_port_and_reaches_nothing_else():
    name = f"autoimmune-nettest-{uuid.uuid4().hex[:8]}"
    started = docker("run", "-d", "--rm", "--pull=never", "--name", name, "-p", f"{deploy.BIND_HOST}::8080", *deploy.LAB_LIMITS,
                     "--entrypoint", "python3", sandbox.SEMGREP_IMAGE, "-m", "http.server", "8080", "--directory", "/etc")
    assert started.returncode == 0, started.stderr
    try:
        before = docker("exec", name, "ip", "route").stdout
        assert "default via" in before                                     # otherwise this test would prove nothing
        assert deploy._cut_off(name) is None
        inside = docker("exec", name, "sh", "-c", INSIDE)
        assert inside.stdout.split() == ["done"], inside.stdout + inside.stderr
        url = "http://" + docker("port", name, "8080").stdout.strip().splitlines()[0] + "/alpine-release"
        for attempt in range(20):
            try:
                assert urllib.request.urlopen(url, timeout=5).status == 200
                break
            except OSError:
                if attempt == 19:
                    raise
                time.sleep(0.5)
    finally:
        docker("rm", "-f", name)
