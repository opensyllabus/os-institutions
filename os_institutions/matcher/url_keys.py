"""Lookup keys derived from institution URLs.

A key is a bare domain (`dal.ca`) or a domain plus the full normalized path of
an institution URL (`purdue.edu/campuses/indianapolis`). Only schools are
kept (see data/blacklists/units.csv), so a path means a different school or
campus sharing the domain, never a department of the domain's owner.

* every institution URL registers its full path (extension and index page
  stripped), never a shorter prefix of it;
* the bare domain belongs to the institution whose URL is that domain, else
  to its only claimant;
* a domain or path that several institutions claim has no key: a link on it
  is left unmatched rather than given to the wrong institution;
* at query time the longest registered path prefix wins, and a link that
  matches no path falls through to the domain (`www.dal.ca/faculty/x` is
  Dalhousie).

The URL parsing itself is `SiteUrl`.
"""


def _unambiguous(claims):
    """`{key: idx}` for the keys that one institution alone claims.

    `claims` maps a key to the institution of each URL that registers it. A
    key claimed by two institutions would send one institution's links to
    the other, so it is left out: no match is better than a wrong one.
    """
    return {k: v[0] for k, v in claims.items() if len(set(v)) == 1}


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
    return _unambiguous({d: bare.get(d) or v for d, v in domains.items()})


def build_path_keys(sites):
    """Map `domain/seg1/../segN`, the full path of a URL, to the institution
    that alone registers it."""
    paths = {}  # domain/seg1/../segN -> [idx]
    for idx, site in sites:
        if not site.is_bare:
            paths.setdefault(site.key, []).append(idx)
    return _unambiguous(paths)
