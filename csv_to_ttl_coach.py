#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Import coaches from CSV to TTL
------------------------------
- Reuses ontology classes/properties for Coach.
- Handles birthDate, team coached (as playsFor or hasCoach).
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

    C_Coach = must("Coach")
    C_Club = terms.get("Club") or terms.get("Team")
    P_birthDate = terms.get("birthDate")
    P_playsFor = terms.get("playsFor")
    P_hasCoach = terms.get("hasCoach")

    g = Graph()
    g.parse(args.ontology, format="turtle")
    g.bind("owl", OWL)
    g.bind("rdfs", RDFS)
    g.bind("xsd", XSD)
    g.bind("ex", EX)

    df = pd.read_csv(args.csv, dtype=str).fillna("")
    for i, row in df.iterrows():
        label = row.get("coachLabel", "").strip()
        uri = URIRef(EX["coach/" + slugify(label or f"c{i+1}")])
        g.add((uri, RDF.type, C_Coach))
        g.add((uri, RDFS.label, Literal(label)))

        dob = row.get("dob", "").strip()
        if dob and P_birthDate:
            dob_clean = dob[:10]
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", dob_clean):
                g.add((uri, P_birthDate, Literal(dob_clean, datatype=XSD.date)))

        team = row.get("teamLabel", "").strip()
        if team and C_Club:
            club_uri = URIRef(EX["club/" + slugify(team)])
            g.add((club_uri, RDF.type, C_Club))
            g.add((club_uri, RDFS.label, Literal(team)))
            # Prefer hasCoach (team has coach), fallback to playsFor (coach works for team)
            if P_hasCoach:
                g.add((club_uri, P_hasCoach, uri))
            elif P_playsFor:
                g.add((uri, P_playsFor, club_uri))

        wikidata = as_wikidata_uri(row.get("coach", "").strip())
        if wikidata:
            g.add((uri, OWL.sameAs, URIRef(wikidata)))

    g.serialize(destination=args.out, format="turtle")
    print(f"[done] wrote: {args.out}")

if __name__ == "__main__":
    main()
