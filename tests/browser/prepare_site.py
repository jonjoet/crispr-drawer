"""Write reproducible synthetic inputs for site.mjs; process them with real engines."""

import argparse
import hashlib
import json
import random
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
args = parser.parse_args()
assert (args.output / "RUN.txt").is_file(), "Write RUN.txt first"


def dna(seed, length):
    rng = random.Random(seed)
    return "".join(rng.choice("ACGT") for _ in range(length))


# Literal both-strand Cas12a sites from the real-engine geometry test, plus a third site.
forward = "TTTAACGTCAGATCGTACGATCAGT"
reverse = "ACTGATCGTACGATCTGACGTTAAA"
alpha = "G" * 20 + forward + "G" * 30 + reverse + "G" * 30 + forward + "G" * 20
beta = "G" * 20 + forward + "G" * 30 + forward + "G" * 30 + forward + "G" * 20
left, right, payload = dna(1, 300), dna(2, 300), dna(3, 3000)
genome = dna(10, 2000) + left + right + dna(11, 2000) + alpha + "N" * 50 + beta
files = {
    "genome.fa": f">chr\n{genome}\n",
    "targets.fa": f">alpha\n{alpha}\n>beta\n{beta}\n",
    "annotation.gff3": f"##gff-version 3\nalpha\tsynthetic\tgene\t1\t{len(alpha)}"
    f"\t.\t+\t.\tID=alpha\nbeta\tsynthetic\tgene\t1\t{len(beta)}\t.\t+\t.\tID=beta\n",
    "donors.fa": f">complete-donor\n{left}{payload}{right}\n",
}
hashes = {}
for name, content in files.items():
    data = content.encode()
    (args.output / name).write_bytes(data)
    hashes[name] = hashlib.sha256(data).hexdigest()
(args.output / "inputs.json").write_text(
    json.dumps({"origin": "synthetic", "sha256": hashes}, indent=2)
)
