#!/usr/bin/env python3
"""Sample gene-oriented targets from a genome FASTA and NCBI GFF3.

Run with python3 -I; assembly provenance comes from #!genome-build-accession.
--all-biotypes includes every biotype of `gene` features, not `pseudogene` features.
"""

import argparse
from pathlib import Path
import random
import re
import sys
from urllib.parse import unquote


def read_fasta(path):
    records = {}
    seqid = None
    with path.open(encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line:
                continue
            if line.startswith(">"):
                seqid = line[1:].split()[0]
                if seqid in records:
                    raise ValueError(f"duplicate genome FASTA ID: {seqid}")
                records[seqid] = []
            elif seqid is None:
                raise ValueError("genome sequence before first FASTA header")
            else:
                records[seqid].append(line.upper())
    sequences = {key: "".join(chunks) for key, chunks in records.items()}
    if not sequences or any(not s or set(s) - set("ACGTRYSWKMBDHVN")
                            for s in sequences.values()):
        raise ValueError("genome must contain nonempty IUPAC DNA records")
    return sequences


def read_genes(path, genome, all_biotypes):
    assembly = None
    genes = []
    seen = set()
    with path.open(encoding="utf-8") as handle:
        for raw in handle:
            if raw.startswith("#!genome-build-accession "):
                assembly = raw.strip().split()[-1].removeprefix("NCBI_Assembly:")
            if raw.startswith("##FASTA"):
                break
            if raw.startswith("#") or not raw.strip():
                continue
            fields = raw.rstrip("\n").split("\t")
            if len(fields) != 9:
                raise ValueError("GFF3 feature must have nine tab-separated fields")
            seqid, _, kind, start, end, _, strand, _, attributes = fields
            if kind != "gene":
                continue
            attrs = {key: unquote(value) for key, value in
                     (item.split("=", 1) for item in attributes.split(";") if "=" in item)}
            if not all_biotypes and attrs.get("gene_biotype") != "protein_coding":
                continue
            start, end = int(start), int(end)
            if (seqid not in genome or not 1 <= start <= end <= len(genome[seqid])
                    or strand not in {"+", "-"}):
                continue
            locus = attrs.get("locus_tag", "")
            # Match crispr_drawer.guides._TARGET_ID; preserve locus tags verbatim.
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", locus):
                raise ValueError(f"missing or unsafe locus_tag: {locus!r}")
            if locus in seen:
                raise ValueError(f"duplicate locus_tag: {locus}")
            seen.add(locus)
            genes.append((locus, attrs.get("gene", ""), seqid, start, end, strand))
    if not assembly:
        raise ValueError("GFF3 lacks #!genome-build-accession assembly provenance")
    return assembly, genes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fasta", type=Path, required=True)
    parser.add_argument("--gff", type=Path, required=True)
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--all-biotypes", action="store_true")
    args = parser.parse_args()
    try:
        if args.out.resolve() in {args.fasta.resolve(), args.gff.resolve()}:
            raise ValueError("output must differ from the genome FASTA and GFF3")
        genome = read_fasta(args.fasta)
        assembly, genes = read_genes(args.gff, genome, args.all_biotypes)
        if not 1 <= args.count <= len(genes):
            raise ValueError(f"count must be between 1 and {len(genes)} eligible genes")
        chosen = random.Random(args.seed).sample(genes, args.count)
        complement = str.maketrans("ACGTRYSWKMBDHVN", "TGCAYRSWMKVHDBN")
        output = []
        print(f"seed: {args.seed}", file=sys.stderr)
        for locus, name, seqid, start, end, strand in chosen:
            sequence = genome[seqid][start - 1:end]
            if strand == "-":
                sequence = sequence.translate(complement)[::-1]
            location = f"{seqid}:{start}-{end}({strand})"
            description = f"{location} assembly={assembly}"
            if name:
                description += f" gene={name}"
            output.append(f">{locus} {description}\n")
            output.extend(sequence[i:i + 60] + "\n" for i in range(0, len(sequence), 60))
            print(f"{locus}\t{name or '-'}\t{location}\t{len(sequence)}", file=sys.stderr)
        args.out.write_text("".join(output), encoding="utf-8")
    except (OSError, ValueError, IndexError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
