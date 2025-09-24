
#!/usr/bin/env python3
# -*- coding: utf-8 -*-


"""
CSV -> TTL (v3): Reuse classes/properties from ontology (no new 'Club' class)
-----------------------------------------------------------------------------
- Reads your ontology (.ttl) and reuses *existing* IRIs for:
  Class:    Club, Stadium
  Object:   homeVenue
  Datatype: clubName, foundedYear, clubColors, sponsor, budget, numTitles, rival
- Mints *only* local instances (ex:club/<slug>, ex:stadium/<slug>) under --base
  but NEVER creates new classes/properties. If a term is not found, it is skipped
  (optional --strict to error out).

- Adds owl:sameAs to Wikidata when a Wikidata URI/ID is present in CSV.

Usage (Windows, one line):
  python csv_to_ttl_local_then_link_v3.py --csv clb.csv --ontology football_ontology_enriched_fixed.ttl --out merged_output.ttl --base http://example.org/football#
"""

import argparse
import re
import sys
from typing import Optional, Dict
import pandas as pd
from rdflib import Graph, URIRef, Literal, Namespace
from rdflib.namespace import RDF, RDFS, OWL, XSD

FOUNDED_ALIASES = ["foundedYear", "founded", "inception", "P571", "founded_year"]
WD_ALIASES = ["wikidata", "wikidataURI", "wikidataId", "wikidataID", "wd", "club"]

TERMS = [
    ("class", "Club"),
    ("class", "Stadium"),
    ("object", "homeVenue"),
    ("data", "clubName"),
    ("data", "foundedYear"),
    ("data", "clubColors"),
    ("data", "sponsor"),
    ("data", "budget"),
    ("data", "numTitles"),
    ("data", "rival"),
]

def normalize_base(base: str) -> str:
    base = base.strip()
    if not base.endswith(("#", "/")):
        base += "#"
    return base

def localname(iri: URIRef) -> str:
    s = str(iri)
    if "#" in s: return s.rsplit("#", 1)[1]
    return s.rstrip("/").rsplit("/", 1)[-1]

def find_terms_from_ontology(ont_path: str) -> Dict[str, URIRef]:
    g = Graph()
    g.parse(ont_path, format="turtle")
    out: Dict[str, URIRef] = {}

    # Index by localname for classes and properties
    for s in g.subjects(RDF.type, OWL.Class):
        out.setdefault(localname(s), s)
    for s in g.subjects(RDF.type, RDFS.Class):
        out.setdefault(localname(s), s)

    for s in g.subjects(RDF.type, OWL.ObjectProperty):
        out.setdefault(localname(s), s)
    for s in g.subjects(RDF.type, OWL.DatatypeProperty):
        out.setdefault(localname(s), s)
    for s in g.subjects(RDF.type, RDF.Property):
        out.setdefault(localname(s), s)

    return out

def is_uri(val: str) -> bool:
    return isinstance(val, str) and val.startswith(("http://", "https://"))

def as_wikidata_uri(val: str) -> Optional[str]:
    if not val:
        return None
    s = str(val).strip()
    if is_uri(s):
        if "wikidata.org/entity/" in s:
            return s
        return None
    m = re.fullmatch(r"Q\\d+", s, flags=re.IGNORECASE)
    if m:
        return f"http://www.wikidata.org/entity/{m.group(0)}"
    return None

def parse_gYear_any(x) -> Optional[Literal]:
    if x is None:
        return None
    s = str(x).strip()
    if not s or s.lower() in {"null", "none", "nan"}:
        return None
    m = re.fullmatch(r"-?\\d{1,4}", s)
    if m:
        return Literal(m.group(0), datatype=XSD.gYear)
    m2 = re.match(r"^(-?\\d{4})", s)
    if m2:
        return Literal(m2.group(1), datatype=XSD.gYear)
    m3 = re.search(r"(-?\\d{4})", s)
    if m3:
        return Literal(m3.group(1), datatype=XSD.gYear)
    return None

def slugify(text: str) -> str:
    t = (text or "").strip().lower()
    t = re.sub(r"[^a-z0-9]+", "-", t)
    t = re.sub(r"-+", "-", t).strip("-")
    return t or "item"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--ontology", required=True, help="Ontology TTL to read classes/properties from")
    ap.add_argument("--out", default="merged_output.ttl")
    ap.add_argument("--base", required=True, help="Base for minting local instance IRIs, e.g. http://example.org/football#")
    ap.add_argument("--id-column", default="")
    ap.add_argument("--strict", action="store_true", help="Error if a required term is missing in the ontology")
    args = ap.parse_args()

    base = normalize_base(args.base)
    EX = Namespace(base)

    # 1) Read ontology for term IRIs (DO NOT mint new classes/properties)
    term_index = find_terms_from_ontology(args.ontology)

    def must(term_name: str) -> URIRef:
        iri = term_index.get(term_name)
        if not iri:
            msg = f"[error] Missing term '{term_name}' in ontology (class/property with that localname)"
            if args.strict:
                raise SystemExit(msg)
            else:
                print(msg, file=sys.stderr)
        return iri

    C_Club = must("Club")
    C_Stadium = must("Stadium")
    P_homeVenue = must("homeVenue")
    P_clubName = must("clubName")
    P_foundedYear = must("foundedYear")
    P_clubColors = must("clubColors")
    P_sponsor = must("sponsor")
    P_budget = must("budget")
    P_numTitles = must("numTitles")
    P_rival = must("rival")

    # 2) Build output graph and merge ontology content
    g = Graph()
    # preserve ontology content (for convenience)
    g.parse(args.ontology, format="turtle")

    # bind commonly used prefixes
    g.bind("owl", OWL); g.bind("rdfs", RDFS); g.bind("xsd", XSD)
    # bind a helpful 'ex' pointing at your instance base
    g.bind("ex", EX)

    # 3) Read CSV
    df = pd.read_csv(args.csv, dtype=str, keep_default_na=False).fillna("")
    cols = set(df.columns)

    for i, row in df.iterrows():
        label = row.get("clubLabel", "").strip()
        local_id_val = row.get(args.id_column, "").strip() if args.id_column else ""
        local_id = slugify(local_id_val or label or f"club-{i+1}")
        club = URIRef(EX[f"club/{local_id}"])

        # Type + label + clubName
        if C_Club: g.add((club, RDF.type, C_Club))
        if label:
            g.add((club, RDFS.label, Literal(label)))
            if P_clubName: g.add((club, P_clubName, Literal(label)))

        # foundedYear
        if P_foundedYear:
            for alias in FOUNDED_ALIASES:
                if alias in cols and row.get(alias, "").strip():
                    fy = parse_gYear_any(row.get(alias))
                    if fy is not None:
                        g.add((club, P_foundedYear, fy))
                        break

        # other data props
        def add_str(col, prop):
            if prop and col in cols:
                v = row.get(col, "").strip()
                if v: g.add((club, prop, Literal(v)))

        def add_dec(col, prop):
            if prop and col in cols:
                v = row.get(col, "").strip()
                if v: g.add((club, prop, Literal(v, datatype=XSD.decimal)))

        def add_int(col, prop):
            if prop and col in cols:
                v = row.get(col, "").strip()
                if v:
                    try: g.add((club, prop, Literal(int(v), datatype=XSD.integer)))
                    except Exception: pass

        add_str("clubColors", P_clubColors)
        add_str("sponsor", P_sponsor)
        add_dec("budget", P_budget)
        add_int("numTitles", P_numTitles)
        add_str("rival", P_rival)

        # Stadium individual + link (if label present)
        if "stadiumLabel" in cols and row.get("stadiumLabel", "").strip():
            stad_label = row["stadiumLabel"].strip()
            stad = URIRef(EX[f"stadium/{slugify(stad_label)}"])
            if C_Stadium: g.add((stad, RDF.type, C_Stadium))
            g.add((stad, RDFS.label, Literal(stad_label)))
            if P_homeVenue: g.add((club, P_homeVenue, stad))

        # Link out to Wikidata
        for alias in WD_ALIASES:
            if alias in cols and row.get(alias, "").strip():
                wd = as_wikidata_uri(row.get(alias))
                if wd:
                    g.add((club, OWL.sameAs, URIRef(wd)))
                    break

    g.serialize(destination=args.out, format="turtle")
    print(f"[done] wrote: {args.out}", file=sys.stderr)

if __name__ == "__main__":
    main()
