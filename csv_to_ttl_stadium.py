#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CSV -> TTL for Stadiums (v1): Reuse classes/properties from ontology
--------------------------------------------------------------------
- Reads your ontology (.ttl) and reuses *existing* IRIs for:
  Classes:   Stadium, Club, Match, City, Country
  Objects:   locatedIn, inCountry, homeVenue, hosts
  Datatypes: (none required; will skip unknown like 'capacity' if not found)
- Mints only local instances under --base:
    ex:stadium/<slug>, ex:city/<slug>, ex:match/<slug>, ex:club/<slug>
- NEVER creates new classes/properties. If a term is not found, it is skipped
  (optional --strict to error out).

- Adds owl:sameAs to Wikidata when a Wikidata URI/ID is present in CSV
  (columns: wikidata, wikidataURI, wikidataId, wikidataID, wd, stadium).

Minimum CSV columns expected:
  stadiumLabel
Optional CSV columns (auto-detected if present):
  locationLabel, cityLabel, countryLabel, capacity,
  matchLabel, clubLabel, wikidata*

Usage:
  python csv_to_ttl_stadium.py --csv stadium.csv --ontology football_ontology_enriched_fixed.ttl --out merged_output.ttl --base http://example.org/football#
"""
import argparse
import re
import sys
from typing import Optional, Dict
import pandas as pd
from rdflib import Graph, URIRef, Literal, Namespace
from rdflib.namespace import RDF, RDFS, OWL, XSD

WD_ALIASES = ["wikidata", "wikidataURI", "wikidataId", "wikidataID", "wd", "stadium"]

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
            msg = f"[warn] Missing term '{term_name}' in ontology (class/property with that localname)"
            if args.strict:
                raise SystemExit(msg)
            else:
                print(msg, file=sys.stderr)
        return iri

    # Classes
    C_Stadium   = must("Stadium")
    C_Club      = term_index.get("Club")
    C_Match     = term_index.get("Match")
    C_City      = term_index.get("City")
    C_Country   = term_index.get("Country") or term_index.get("FootballOntology#Country")  # fallback seen in ontology

    # Object properties
    P_locatedIn = term_index.get("locatedIn")
    P_inCountry = term_index.get("inCountry")
    P_homeVenue = term_index.get("homeVenue")
    P_hosts     = term_index.get("hosts")

    # Potential data properties (capacity not found in given ontology; we will skip gracefully)
    P_capacity  = term_index.get("capacity")  # likely None; script will ignore if missing

    # 2) Build output graph and merge ontology content
    g = Graph()
    g.parse(args.ontology, format="turtle")  # preserve ontology for convenience

    g.bind("owl", OWL); g.bind("rdfs", RDFS); g.bind("xsd", XSD)
    g.bind("ex", EX)

    # 3) Read CSV
    df = pd.read_csv(args.csv, dtype=str, keep_default_na=False).fillna("")
    cols = set(df.columns)

    # Helper adders
    def add_label(s, label: str):
        if label:
            g.add((s, RDFS.label, Literal(label)))

    def ensure_city(city_label: str) -> Optional[URIRef]:
        if not city_label or not C_City:
            return None
        city = URIRef(EX[f"city/{slugify(city_label)}"])
        g.add((city, RDF.type, C_City))
        add_label(city, city_label)
        return city

    def ensure_country(country_label: str) -> Optional[URIRef]:
        if not country_label or not C_Country:
            return None
        country = URIRef(EX[f"country/{slugify(country_label)}"])
        g.add((country, RDF.type, C_Country))
        add_label(country, country_label)
        return country

    def ensure_match(match_label: str) -> Optional[URIRef]:
        if not match_label or not C_Match:
            return None
        m = URIRef(EX[f"match/{slugify(match_label)}"])
        g.add((m, RDF.type, C_Match))
        add_label(m, match_label)
        return m

    def ensure_club(club_label: str) -> Optional[URIRef]:
        if not club_label or not C_Club:
            return None
        c = URIRef(EX[f"club/{slugify(club_label)}"])
        g.add((c, RDF.type, C_Club))
        add_label(c, club_label)
        return c

    for i, row in df.iterrows():
        stad_label = row.get("stadiumLabel", "").strip() or row.get("label", "").strip()
        local_id_val = row.get(args.id_column, "").strip() if args.id_column else ""
        local_id = slugify(local_id_val or stad_label or f"stadium-{i+1}")
        stadium = URIRef(EX[f"stadium/{local_id}"])
        if C_Stadium: g.add((stadium, RDF.type, C_Stadium))
        add_label(stadium, stad_label)

        # Link to City / Country if present
        city_label = row.get("cityLabel", "").strip() or row.get("locationLabel", "").strip()
        if P_locatedIn and city_label:
            city = ensure_city(city_label)
            if city:
                g.add((stadium, P_locatedIn, city))

        country_label = row.get("countryLabel", "").strip()
        if P_inCountry and country_label:
            country = ensure_country(country_label)
            if country:
                g.add((stadium, P_inCountry, country))

        # capacity (skips if property not in ontology)
        cap_val = row.get("capacity", "").strip()
        if P_capacity and cap_val:
            try:
                cap_num = int(re.sub(r"[^0-9]", "", cap_val))
                g.add((stadium, P_capacity, Literal(cap_num, datatype=XSD.integer)))
            except Exception:
                pass

        # Optional links if CSV provides them:
        # - hosts: matchLabel -> stadium hosts match
        match_label = row.get("matchLabel", "").strip()
        if P_hosts and match_label:
            m = ensure_match(match_label)
            if m:
                g.add((stadium, P_hosts, m))

        # - homeVenue inverse direction: make a club whose home venue is this stadium
        club_label = row.get("clubLabel", "").strip()
        if P_homeVenue and club_label:
            c = ensure_club(club_label)
            if c:
                g.add((c, P_homeVenue, stadium))

        # Add owl:sameAs to Wikidata when present
        for alias in WD_ALIASES:
            if alias in cols and row.get(alias, "").strip():
                wd = as_wikidata_uri(row.get(alias))
                if wd:
                    g.add((stadium, OWL.sameAs, URIRef(wd)))
                    break

    g.serialize(destination=args.out, format="turtle")
    print(f"[done] wrote: {args.out}", file=sys.stderr)

if __name__ == "__main__":
    main()
