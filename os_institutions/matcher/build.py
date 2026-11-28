from collections import Counter
from functools import partial
from operator import is_not
from pathlib import Path

import pandas as pd
import typer
from loguru import logger
from os_normalizer.institution import normalize_school_name
from tqdm import tqdm

from os_institutions import loader, runs
from os_institutions.matcher import format
from os_institutions.matcher.denylist import is_shared_host
from os_institutions.matcher.site_url import SiteUrl
from os_institutions.paths import artifact_path

STAGE = "matcher"

not_na = partial(is_not, pd.NA)
not_none = partial(is_not, None)
not_empty = partial(is_not, "")


def read(path: Path | None = None):
    path = path or artifact_path(STAGE)
    logger.info(f"Loading {path}")

    return format.load(path)


def normalize_names(names):
    names = map(normalize_school_name, names)
    names = filter(not_empty, names)
    return list(names)


def mode(xs):
    if xs:
        xs = filter(pd.notna, xs)
        xs = (tuple(x) if isinstance(x, list) else x for x in xs)

        if counts := Counter(xs).most_common():
            return counts[0][0]


def as_list(values):
    """A parquet list column holds numpy arrays, and missing values."""
    if values is None or values is pd.NA:
        return []
    return list(values)


def as_references(pairs):
    """`(idx, ref)` pairs as a references frame."""
    refs = pd.DataFrame(list(pairs), columns=["idx", "ref"])
    refs["idx"] = refs["idx"].astype("Int64")
    return refs


def institution_sites(df):
    """`(idx, SiteUrl)` of every institution URL."""
    return [
        (idx, SiteUrl(url))
        for idx, urls in zip(df.index, df["urls"])
        for url in as_list(urls)
        if isinstance(url, str) and url
    ]


def unambiguous(claims):
    """`{key: idx}` for the keys that one institution alone claims.

    `claims` maps a key to the institution of each URL that registers it. A
    key claimed by two institutions would send one institution's links to
    the other, so it is left out: no match is better than a wrong one.
    """
    return {k: v[0] for k, v in claims.items() if len(set(v)) == 1}


def keys_as_references(keys):
    """A `{key: idx}` mapping as references, without shared-host keys."""
    # Keys on shared hosts (facebook.com, ...) would match every page there
    return as_references(
        (idx, key) for key, idx in keys.items() if not is_shared_host(key)
    )


def build_domain_keys(sites):
    """Map each domain to an institution: the one whose URL is the bare
    domain, else the only institution with a URL on it.

    `sites` is a list of `(idx, SiteUrl)` of valid URLs.
    """
    domains = {}  # domain -> [idx], one per URL
    bare = {}  # domain -> [idx] for URLs that are the bare domain
    for idx, site in sites:
        domains.setdefault(site.domain, []).append(idx)
        if site.is_bare:
            bare.setdefault(site.domain, []).append(idx)
    return unambiguous({d: bare.get(d) or v for d, v in domains.items()})


def build_path_keys(sites):
    """Map `domain/seg1/../segN`, the full path of a URL, to the institution
    that alone registers it."""
    paths = {}  # domain/seg1/../segN -> [idx]
    for idx, site in sites:
        if not site.is_bare:
            paths.setdefault(site.key, []).append(idx)
    return unambiguous(paths)


def build_domain_references(sites):
    """`dal.ca`: the domain of every institution URL."""
    return keys_as_references(build_domain_keys(sites))


def build_path_references(sites):
    """`purdue.edu/campuses/indianapolis`: the full path of every URL."""
    return keys_as_references(build_path_keys(sites))


def build_google_site_references(sites):
    """One Google Site is one owner's, see `google_site_key`."""
    return as_references(
        (idx, key) for idx, site in sites if (key := site.google_site_key)
    )


def build_url_references(df):
    """Build canonical URL references for institutions.

    A key is a bare domain (`dal.ca`) or a domain plus the full normalized
    path of an institution URL (`purdue.edu/campuses/indianapolis`), as
    `SiteUrl` reads it. Only schools are kept (see data/blacklists/units.csv),
    so a path means a different school or campus sharing the domain, never a
    department of the domain's owner.

    * every institution URL registers its full path, never a shorter prefix
      of it;
    * the bare domain belongs to the institution whose URL is that domain,
      else to its only claimant;
    * a domain or path that several institutions claim has no key: a link on
      it is left unmatched rather than given to the wrong institution;
    * at query time the longest registered path prefix wins, and a link that
      matches no path falls through to the domain (`www.dal.ca/faculty/x` is
      Dalhousie).

    A key found by more than one source goes to the first source listed.
    """
    sites = institution_sites(df)
    valid = [(idx, site) for idx, site in sites if site.is_valid]
    refs = pd.concat(
        [
            build_domain_references(valid),
            build_path_references(valid),
            build_google_site_references(sites),
        ]
    )
    return refs.drop_duplicates(subset="ref", keep="first").reset_index(
        drop=True
    )


def build_name_references(df):
    """Build canonical name references for institutions."""
    tqdm.pandas(desc="Normalize names")
    refs = df.names.progress_apply(normalize_names)

    # Explode and groupby ie) name: [idx, idx, idx]
    refs = (
        refs.explode()
        .reset_index()
        .groupby(by="names")
        .agg({"index": list})
        .reset_index()
    ).rename(columns={"index": "idxs", "names": "ref"})

    tqdm.pandas(desc="Modal name index")
    refs["idx"] = refs["idxs"].progress_apply(mode).astype("Int64")
    refs = refs[["idx", "ref"]]

    return refs


def build_id_references(df, id_column):
    """Build references for institution IDs.
    (wikidata_id, ror_id, grid_id, unitid).
    """
    refs = df[df[id_column].notna()][id_column]
    refs = refs.reset_index()
    refs = refs.rename(columns={"index": "idx", id_column: "ref"})

    # For unitid, convert to string for the lookup table
    if id_column == 'unitid':
        refs['ref'] = refs['ref'].astype(str)

    refs = refs[["idx", "ref"]]

    # Drop both rows if there's a conflict
    refs = refs.drop_duplicates(subset=["ref"], keep=False)

    return refs


def build_table(df):
    """Build a key-value mapping of a variety of references
    to an institution index."""
    # Create references for all ID types and other attributes
    refs_list = [
        build_url_references(df),
        build_name_references(df),
    ]

    # Add all available ID columns for lookup
    for id_col in ['wikidata_id', 'ror_id', 'grid_id', 'unitid']:
        if id_col in df.columns:
            refs_list.append(build_id_references(df, id_col))

    refs = pd.concat(refs_list)

    # Create an array of institution data
    institutions = (
        df.drop(columns=["urls", "names"])
        .replace({pd.NA: None})
        .to_dict(orient="index")
    )

    # Convert to list for indexed access
    institutions_array = []
    for idx in sorted(institutions.keys()):
        institutions_array.append(institutions[idx])

    # Build a lookup table that maps references to indices in the array
    lookup_table = {}
    for _, row in tqdm(refs.iterrows(), desc="Build lookup table"):
        lookup_table[row.ref] = int(row.idx)

    return {"institutions": institutions_array, "lookup": lookup_table}


def main(
    input: Path | None = typer.Option(
        None, help="Institutions parquet (default: the dataset output)."
    ),
):
    input = input or artifact_path("dataset")
    with runs.start(STAGE) as run:
        run.add_input(input)
        df = loader.load(input)

        logger.info("Building institution lookup table")
        table = build_table(df)
        run.summarize(
            institutions=len(table["institutions"]),
            references=len(table["lookup"]),
        )

        output = artifact_path(STAGE)
        output.parent.mkdir(parents=True, exist_ok=True)
        format.save(table, output)
        logger.info(f"Wrote matcher to {output}")
        run.add_output(output)


if __name__ == "__main__":
    typer.run(main)
