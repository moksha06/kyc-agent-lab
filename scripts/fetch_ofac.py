"""Download the current OFAC SDN list (names and aliases) into data/raw/. Public data from the US Treasury."""
import os, subprocess
os.makedirs("data/raw", exist_ok=True)
for f in ("sdn.csv", "alt.csv"):
    subprocess.run(["curl", "-sL", "--retry", "3", "-o", f"data/raw/{f}", f"https://www.treasury.gov/ofac/downloads/{f}"], check=True)
    print("saved data/raw/" + f)
