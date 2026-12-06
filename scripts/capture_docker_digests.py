"""Capture immutable image identities for the running compose deployment."""

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILE = PROJECT_ROOT / "deployment" / "docker-compose.yaml"
OUTPUT_FILE = PROJECT_ROOT / "deployment" / "docker_container_digests.json"


def main():
    result = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "ps", "-q"],
        capture_output=True,
        text=True,
        check=True,
    )
    container_ids = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not container_ids:
        raise RuntimeError("No running compose containers; digest evidence was not written")

    inspected = subprocess.run(
        ["docker", "inspect", *container_ids],
        capture_output=True,
        text=True,
        check=True,
    )
    containers = {}
    for container in json.loads(inspected.stdout):
        image_id = container.get("Image")
        configured_image = container.get("Config", {}).get("Image")
        repo_digests = container.get("RepoDigests") or []
        if not repo_digests and image_id:
            img_inspected = subprocess.run(
                ["docker", "image", "inspect", image_id],
                capture_output=True,
                text=True,
                check=True,
            )
            img_data = json.loads(img_inspected.stdout)
            if img_data:
                repo_digests = img_data[0].get("RepoDigests") or []
        name = container.get("Name", "").lstrip("/")
        if not image_id or not configured_image or not repo_digests:
            raise RuntimeError(f"Container {name or '<unknown>'} has incomplete image identity")
        containers[name] = {
            "configured_image": configured_image,
            "image_id": image_id,
            "repo_digests": repo_digests,
        }

    evidence = {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "compose_file": str(COMPOSE_FILE.relative_to(PROJECT_ROOT)),
        "containers": containers,
    }
    OUTPUT_FILE.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"Captured image digests for {len(containers)} containers in {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
