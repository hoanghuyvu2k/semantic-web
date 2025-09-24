#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CSV -> TTL (ALL-in-one): Club & Stadium (with --mode both)
----------------------------------------------------------
- Reuses IRIs from your ontology; DOES NOT mint new classes/properties.
- Modes:
    --mode club     + --csv <clubs.csv>
    --mode stadium  + --csv <stadium.csv>
    --mode both     + --csv-club <clubs.csv> --csv-stadium <stadium.csv>
- Instances are minted under --base:
    club/<slug>, stadium/<slug>, city/<slug>, country/<slug>, match/<slug>
- Adds owl:sameAs when CSV has a Wikidata ID/URL (columns like: wikidata, wikidataURI, wikidataId, wd, ...).
"""
import argparse
import re
import sys
from typing import Optional, Dict
import pandas as pd
from rdflib import Graph, URIRef, Literal, Namespace
from rdflib.namespace import RDF, RDFS, OWL, XSD

WD_ALIASES = ["wikidata", "wikidataURI", "wikidataId", "wikidataID", "wd", "entity", "wikidata_entity"]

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

def build_graph_with_ontology(ontology_path: str, base: str) -> (Graph, Namespace):
    EX = Namespace(base)
    g = Graph()
    g.parse(ontology_path, format="turtle")
    g.bind("owl", OWL); g.bind("rdfs", RDFS); g.bind("xsd", XSD); g.bind("ex", EX)
    return g, EX

def load_terms(ontology_path: str):
    term_index = find_terms_from_ontology(ontology_path)
    # Common classes
    C = {
        "Club":      term_index.get("Club"),
        "Stadium":   term_index.get("Stadium"),
        "City":      term_index.get("City"),
        "Country":   term_index.get("Country") or term_index.get("FootballOntology#Country"),
        "Match":     term_index.get("Match"),
    }
    # Common object properties
    OP = {
        "homeVenue": term_index.get("homeVenue"),
        "hosts":     term_index.get("hosts"),
        "locatedIn": term_index.get("locatedIn"),
        "inCountry": term_index.get("inCountry"),
    }
    # Datatype properties
    DP = {
        # club
        "clubName":     term_index.get("clubName"),
        "foundedYear":  term_index.get("foundedYear"),
        "clubColors":   term_index.get("clubColors"),
        "sponsor":      term_index.get("sponsor"),
        "budget":       term_index.get("budget"),
        "numTitles":    term_index.get("numTitles"),
        "rival":        term_index.get("rival"),
        # stadium (optional)
        "capacity":     term_index.get("capacity"),
    }
    return C, OP, DP

def ensure_city(g: Graph, EX: Namespace, C_City, label: str) -> Optional[URIRef]:
    if not label or not C_City:
        return None
    city = URIRef(EX[f"city/{slugify(label)}"])
    g.add((city, RDF.type, C_City))
    g.add((city, RDFS.label, Literal(label)))
    return city

def ensure_country(g: Graph, EX: Namespace, C_Country, label: str) -> Optional[URIRef]:
    if not label or not C_Country:
        return None
    country = URIRef(EX[f"country/{slugify(label)}"])
    g.add((country, RDF.type, C_Country))
    g.add((country, RDFS.label, Literal(label)))
    return country

def ensure_match(g: Graph, EX: Namespace, C_Match, label: str) -> Optional[URIRef]:
    if not label or not C_Match:
        return None
    m = URIRef(EX[f"match/{slugify(label)}"])
    g.add((m, RDF.type, C_Match))
    g.add((m, RDFS.label, Literal(label)))
    return m

def ensure_club(g: Graph, EX: Namespace, C_Club, label: str) -> Optional[URIRef]:
    if not label or not C_Club:
        return None
    c = URIRef(EX[f"club/{slugify(label)}"])
    g.add((c, RDF.type, C_Club))
    g.add((c, RDFS.label, Literal(label)))
    return c

def process_stadium_df(g: Graph, EX: Namespace, C, OP, DP, df: pd.DataFrame, id_column: str):
    C_Stadium, C_City, C_Country, C_Match, C_Club = C["Stadium"], C["City"], C["Country"], C["Match"], C["Club"]
    P_locatedIn, P_inCountry, P_homeVenue, P_hosts = OP["locatedIn"], OP["inCountry"], OP["homeVenue"], OP["hosts"]
    P_capacity = DP["capacity"]

    cols = set(df.columns)
    for i, row in df.iterrows():
        stad_label = row.get("stadiumLabel", "").strip() or row.get("label", "").strip()
        local_id_val = row.get(id_column, "").strip() if id_column else ""
        local_id = slugify(local_id_val or stad_label or f"stadium-{i+1}")
        stadium = URIRef(EX[f"stadium/{local_id}"])
        if C_Stadium: g.add((stadium, RDF.type, C_Stadium))
        if stad_label: g.add((stadium, RDFS.label, Literal(stad_label)))

        # City / Country
        city_label = row.get("cityLabel", "").strip() or row.get("locationLabel", "").strip()
        if P_locatedIn and city_label:
            city = ensure_city(g, EX, C_City, city_label)
            if city: g.add((stadium, P_locatedIn, city))

        country_label = row.get("countryLabel", "").strip()
        if P_inCountry and country_label:
            country = ensure_country(g, EX, C_Country, country_label)
            if country: g.add((stadium, P_inCountry, country))

        # Capacity (if ontology supports)
        cap_val = row.get("capacity", "").strip()
        if P_capacity and cap_val:
            try:
                cap_num = int(re.sub(r"[^0-9]", "", cap_val))
                g.add((stadium, P_capacity, Literal(cap_num, datatype=XSD.integer)))
            except Exception:
                pass

        # hosts & homeVenue (optional columns)
        match_label = row.get("matchLabel", "").strip()
        if P_hosts and match_label:
            m = ensure_match(g, EX, C_Match, match_label)
            if m: g.add((stadium, P_hosts, m))

        club_label = row.get("clubLabel", "").strip()
        if P_homeVenue and club_label:
            c = ensure_club(g, EX, C_Club, club_label)
            if c: g.add((c, P_homeVenue, stadium))

        # owl:sameAs to Wikidata
        for alias in WD_ALIASES:
            if alias in cols and row.get(alias, "").strip():
                wd = as_wikidata_uri(row.get(alias))
                if wd:
                    g.add((stadium, OWL.sameAs, URIRef(wd)))
                    break

def process_club_df(g: Graph, EX: Namespace, C, OP, DP, df: pd.DataFrame, id_column: str):
    C_Club, C_Stadium, C_City, C_Country = C["Club"], C["Stadium"], C["City"], C["Country"]
    P_homeVenue, P_locatedIn, P_inCountry = OP["homeVenue"], OP["locatedIn"], OP["inCountry"]
    P_clubName, P_foundedYear, P_clubColors, P_sponsor, P_budget, P_numTitles, P_rival = (
        DP["clubName"], DP["foundedYear"], DP["clubColors"], DP["sponsor"], DP["budget"], DP["numTitles"], DP["rival"]
    )

    cols = set(df.columns)

    def parse_gYear_any(text: str) -> Optional[Literal]:
        s = (text or "").strip()
        if not s: return None
        m = re.search(r"(\\d{3,4})", s)
        if not m: return None
        try:
            year = int(m.group(1))
            return Literal(year, datatype=XSD.gYear)
        except Exception:
            return None

    for i, row in df.iterrows():
        name = row.get("clubName", "").strip() or row.get("label", "").strip()
        local_id_val = row.get(id_column, "").strip() if id_column else ""
        local_id = slugify(local_id_val or name or f"club-{i+1}")
        club = URIRef(EX[f"club/{local_id}"])
        if C_Club: g.add((club, RDF.type, C_Club))
        if name: g.add((club, RDFS.label, Literal(name)))

        # Stadium link via homeVenue if stadium name present
        stad_label = row.get("stadiumLabel", "").strip()
        if P_homeVenue and stad_label:
            stad = URIRef(EX[f"stadium/{slugify(stad_label)}"])
            if C_Stadium: g.add((stad, RDF.type, C_Stadium))
            g.add((stad, RDFS.label, Literal(stad_label)))
            g.add((club, P_homeVenue, stad))

        # Country/City if present
        city_label = row.get("cityLabel", "").strip()
        if P_locatedIn and city_label:
            city = ensure_city(g, EX, C_City, city_label)
            if city: g.add((club, P_locatedIn, city))

        country_label = row.get("countryLabel", "").strip()
        if P_inCountry and country_label:
            country = ensure_country(g, EX, C_Country, country_label)
            if country: g.add((club, P_inCountry, country))

        # Data props for club
        if P_clubName and name:
            g.add((club, P_clubName, Literal(name)))

        # foundedYear from multiple possible columns
        FOUNDED_ALIASES = ["foundedYear", "founded", "foundingYear", "yearFounded"]
        for alias in FOUNDED_ALIASES:
            if alias in cols and row.get(alias, "").strip():
                fy = parse_gYear_any(row.get(alias))
                if fy is not None and P_foundedYear:
                    g.add((club, P_foundedYear, fy))
                    break

        def add_str(col, prop):
            if prop and col in cols:
                v = row.get(col, "").strip()
                if v: g.add((club, prop, Literal(v)))

        def add_dec(col, prop):
            if prop and col in cols:
                v = row.get(col, "").strip()
                if v:
                    try:
                        num = float(re.sub(r"[^0-9.]", "", v))
                        g.add((club, prop, Literal(num, datatype=XSD.decimal)))
                    except Exception:
                        pass

        add_str("clubColors", P_clubColors)
        add_str("sponsor", P_sponsor)
        add_dec("budget", P_budget)
        add_dec("numTitles", P_numTitles)
        add_str("rival", P_rival)

        # owl:sameAs to Wikidata
        for alias in WD_ALIASES:
            if alias in cols and row.get(alias, "").strip():
                wd = as_wikidata_uri(row.get(alias))
                if wd:
                    g.add((club, OWL.sameAs, URIRef(wd)))
                    break

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["club", "stadium", "both"], help="Converter mode.")
    ap.add_argument("--csv", help="CSV for single-mode (club or stadium).")
    ap.add_argument("--csv-club", help="CSV for clubs (required in --mode both).")
    ap.add_argument("--csv-stadium", help="CSV for stadiums (required in --mode both).")
    ap.add_argument("--ontology", required=True, help="Ontology TTL to read classes/properties from")
    ap.add_argument("--out", default="merged_output.ttl")
    ap.add_argument("--base", required=True, help="Base IRI, e.g. http://example.org/football#")
    ap.add_argument("--id-column", default="")
    args = ap.parse_args()

    base = normalize_base(args.base)
    g, EX = build_graph_with_ontology(args.ontology, base)
    C, OP, DP = load_terms(args.ontology)

    if args.mode in ("club", "stadium"):
        if not args.csv:
            raise SystemExit("--csv is required for --mode club or --mode stadium")
        df = pd.read_csv(args.csv, dtype=str, keep_default_na=False).fillna("")
        if args.mode == "club":
            process_club_df(g, EX, C, OP, DP, df, args.id_column)
        else:
            process_stadium_df(g, EX, C, OP, DP, df, args.id_column)
    else:  # both
        if not (args.csv_club and args.csv_stadium):
            raise SystemExit("--csv-club and --csv-stadium are both required for --mode both")
        dfc = pd.read_csv(args.csv_club, dtype=str, keep_default_na=False).fillna("")
        dfs = pd.read_csv(args.csv_stadium, dtype=str, keep_default_na=False).fillna("")
        # Clubs first (so homeVenue stadium IRIs may be created), then stadiums add enrichments
        process_club_df(g, EX, C, OP, DP, dfc, args.id_column)
        process_stadium_df(g, EX, C, OP, DP, dfs, args.id_column)

    g.serialize(destination=args.out, format="turtle")
    print(f"[done] wrote: {args.out}", file=sys.stderr)

if __name__ == "__main__":
    main()
