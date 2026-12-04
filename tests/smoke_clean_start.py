"""Exercise the destructive workflow using synthetic data on an isolated CI host."""
import json
import os
import subprocess
import urllib.error
import urllib.request
import uuid


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


project = os.environ.get("COMPOSE_PROJECT_NAME", "psmrbin")
compose = ("compose", "--project-name", project)
token = uuid.uuid4().hex[:12]
sentinel = f"timebin-unrelated-{token}"
request = urllib.request.Request(
    "http://localhost:8080/api/v1/pastes",
    data=b"Synthetic paste to verify clean-start purge",
    headers={"Content-Type": "text/plain"},
)
with urllib.request.urlopen(request, timeout=10) as response:
    slug = json.load(response)["slug"]
old_web = docker(*compose, "ps", "-q", "web")
old_redis = docker(*compose, "ps", "-q", "redis")
network = f"{project}_frontend"
old_network = docker("network", "inspect", network, "--format", "{{.Id}}")
try:
    docker("network", "create", "--label", f"com.docker.compose.project={sentinel}", sentinel)
    docker("volume", "create", "--label", f"com.docker.compose.project={sentinel}", sentinel)
    subprocess.run(["bash", "scripts/docker-clean-start.sh", "--purge", "-p", project], check=True)
    assert old_web != docker(*compose, "ps", "-q", "web")
    assert old_redis != docker(*compose, "ps", "-q", "redis")
    assert old_network != docker("network", "inspect", network, "--format", "{{.Id}}")
    assert docker(*compose, "exec", "-T", "redis", "redis-cli", "DBSIZE") == "0"
    try:
        urllib.request.urlopen(f"http://localhost:8080/raw/{slug}", timeout=10)
        raise AssertionError("Previous paste survived the purge")
    except urllib.error.HTTPError as error:
        assert error.code == 404
    docker("network", "inspect", sentinel, "--format", "{{.Id}}")
    docker("volume", "inspect", sentinel, "--format", "{{.Name}}")
    print("Clean start passed: data purged, containers/networks recreated, unrelated resources preserved.")
finally:
    subprocess.run(["docker", "network", "rm", sentinel], check=False)
    subprocess.run(["docker", "volume", "rm", sentinel], check=False)
