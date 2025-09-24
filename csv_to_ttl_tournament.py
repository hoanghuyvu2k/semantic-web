#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Import tournaments from CSV to TTL
----------------------------------
- Reuses ontology classes/properties for Tournament.
- Handles inception date, country, organizer if available.
- Skips malformed dates gracefully.
"""

import argparse
import re
import sys
import pandas as pd
from rdflib import Graph, URIRef, Literal, Namespace
from rdflib.namespace import RDF, RDFS, OWL, XSD

def slugify(text):
    t = (text or "").strip().lower()
    t = re.sub(r"[^a-z0-9]+", "-", t)
    t = re.sub(r"-+", "-", t).strip("-")
    return t or "item"

def normalize_base(base):
    return base if base.endswith(("#", "/")) else base + "#"

def localname(iri: URIRef) -> str:
    s = str(iri)
    if "#" in s: return s.rsplit("#", 1)[1]
    return s.rstrip("/").rsplit("/", 1)[-1]

def find_terms(ont_path):
    g = Graph()
    g.parse(ont_path, format="turtle")
    out = {}
    for s in g.subjects(RDF.type, None):
        out.setdefault(localname(s), s)
    return out

def as_wikidata_uri(val):
    if isinstance(val, str) and val.strip().startswith("http"):
        return val.strip()
    if isinstance(val, str) and re.match(r"Q\d+", val.strip()):
        return f"http://www.wikidata.org/entity/{val.strip()}"
    return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--ontology", required=True)
    ap.add_argument("--out", default="merged_output.ttl")
    ap.add_argument("--base", required=True)
    ap.add_argument("--id-column", default="")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    base = normalize_base(args.base)
    EX = Namespace(base)

    terms = find_terms(args.ontology)
    def must(name):
        iri = terms.get(name)
        if not iri:
            msg = f"[error] Missing term: {name}"
            if args.strict: raise SystemExit(msg)
            print(msg, file=sys.stderr)
        return iri

    C_Tournament = must("Tournament")
    P_inception = terms.get("inception")
    P_country = terms.get("country")
    P_organizer = terms.get("organizer")

    g = Graph()
    g.parse(args.ontology, format="turtle")
    g.bind("owl", OWL)
    g.bind("rdfs", RDFS)
    g.bind("xsd", XSD)
    g.bind("ex", EX)

    df = pd.read_csv(args.csv, dtype=str).fillna("")
    for i, row in df.iterrows():
        label = row.get("tournamentLabel", "").strip()
        uri = URIRef(EX["tournament/" + slugify(label or f"t{i+1}")])
        g.add((uri, RDF.type, C_Tournament))
        g.add((uri, RDFS.label, Literal(label)))

        inception = row.get("inception", "").strip()
        if inception and P_inception:
            match = re.match(r"(\d{4}-\d{2}-\d{2})", inception)
            if match:
                g.add((uri, P_inception, Literal(match.group(1), datatype=XSD.date)))

        country = row.get("countryLabel", "").strip()
        if country and P_country:
            g.add((uri, P_country, Literal(country)))

        organizer = row.get("organizerLabel", "").strip()
        if organizer and P_organizer:
            g.add((uri, P_organizer, Literal(organizer)))

        wikidata = as_wikidata_uri(row.get("tournament", "").strip())
        if wikidata:
            g.add((uri, OWL.sameAs, URIRef(wikidata)))

    g.serialize(destination=args.out, format="turtle")
    print(f"[done] wrote: {args.out}")

if __name__ == "__main__":
    main()
