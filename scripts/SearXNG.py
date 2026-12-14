import subprocess
import time

COMPOSE_CONTENT = """services:
  searxng:
    image: searxng/searxng
    container_name: searxng
    ports:
      - "8080:8080"
    environment:
      - BASE_URL=http://localhost:8080/
    restart: unless-stopped
"""

def main():
    print("Updating Homebrew and installing Docker...")
    subprocess.run("brew update && brew install --cask docker", shell=True, check=True)

    print("Opening Docker Desktop...")
    subprocess.run(["open", "-a", "Docker"], check=True)

    print("Waiting for Docker to start...")
    while True:
        result = subprocess.run(
            ["docker", "system", "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if result.returncode == 0:
            break
        time.sleep(2)

    print("Docker is running!")

    with open("docker-compose.yml", "w", encoding="utf-8") as f:
        f.write(COMPOSE_CONTENT)
    print("Created docker-compose.yml")

    subprocess.run(["docker", "compose", "up", "-d"], check=True)
    subprocess.run(["docker", "ps"], check=True)
    print("SearXNG is starting at http://localhost:8080")

if __name__ == "__main__":
    main()

