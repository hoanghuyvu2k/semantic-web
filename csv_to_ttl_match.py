#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Import matches from CSV to TTL
-----------------------------
- Reuses ontology classes/properties for Match.
- If properties like homeTeam, awayTeam, score, and date do not exist, they are created.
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

def create_property_if_missing(g, property_name, domain, range, namespace):
    """
    Create property in the ontology if it doesn't already exist.
    """
    prop_iri = URIRef(namespace[property_name])
    if (prop_iri, RDF.type, OWL.ObjectProperty) not in g:
        g.add((prop_iri, RDF.type, OWL.ObjectProperty))
        g.add((prop_iri, RDFS.domain, domain))
        g.add((prop_iri, RDFS.range, range))
    return prop_iri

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

    C_Match = must("Match")
    C_Club = terms.get("Club") or terms.get("Team")
    P_competition = terms.get("competition")
    P_homeTeam = terms.get("homeTeam")
    P_awayTeam = terms.get("awayTeam")
    P_score = terms.get("score")
    P_date = terms.get("date")
    P_status = terms.get("status")

    g = Graph()
    g.parse(args.ontology, format="turtle")
    g.bind("owl", OWL)
    g.bind("rdfs", RDFS)
    g.bind("xsd", XSD)
    g.bind("ex", EX)

    # Create properties if they don't exist in the ontology
    if P_homeTeam is None:
        P_homeTeam = create_property_if_missing(g, "homeTeam", C_Match, C_Club, EX)
    if P_awayTeam is None:
        P_awayTeam = create_property_if_missing(g, "awayTeam", C_Match, C_Club, EX)
    if P_score is None:
        P_score = create_property_if_missing(g, "score", C_Match, XSD.string, EX)
    if P_date is None:
        P_date = create_property_if_missing(g, "date", C_Match, XSD.dateTime, EX)
    if P_status is None:
        P_status = create_property_if_missing(g, "status", C_Match, XSD.string, EX)

    df = pd.read_csv(args.csv, dtype=str).fillna("")
    for i, row in df.iterrows():
        label = row.get("match_id", "").strip()
        uri = URIRef(EX["match/" + slugify(label or f"m{i+1}")])
        g.add((uri, RDF.type, C_Match))
        g.add((uri, RDFS.label, Literal(label)))

        # Tournament
        competition = row.get("competition", "").strip()
        if competition and P_competition:
            g.add((uri, P_competition, Literal(competition)))

        # Teams
        home_team = row.get("homeTeam", "").strip()
        away_team = row.get("awayTeam", "").strip()
        if home_team and away_team and C_Club:
            # Create home team club instance
            home_club_uri = URIRef(EX["club/" + slugify(home_team)])
            g.add((home_club_uri, RDF.type, C_Club))
            g.add((home_club_uri, RDFS.label, Literal(home_team)))
            g.add((uri, P_homeTeam, home_club_uri))
            
            # Create away team club instance
            away_club_uri = URIRef(EX["club/" + slugify(away_team)])
            g.add((away_club_uri, RDF.type, C_Club))
            g.add((away_club_uri, RDFS.label, Literal(away_team)))
            g.add((uri, P_awayTeam, away_club_uri))

        # Score
        home_score = row.get("homeScore", "").strip()
        away_score = row.get("awayScore", "").strip()
        if home_score and away_score and P_score:
            g.add((uri, P_score, Literal(f"{home_score} - {away_score}")))

        # Match date
        match_date = row.get("utcDate", "").strip()
        if match_date and P_date:
            g.add((uri, P_date, Literal(match_date[:10], datatype=XSD.dateTime)))

        # Status
        status = row.get("status", "").strip()
        if status and P_status:
            g.add((uri, P_status, Literal(status)))

        # Wikidata link
        wikidata = as_wikidata_uri(row.get("tournament", "").strip())
        if wikidata:
            g.add((uri, OWL.sameAs, URIRef(wikidata)))

    g.serialize(destination=args.out, format="turtle")
    print(f"[done] wrote: {args.out}")

if __name__ == "__main__":
    main()
