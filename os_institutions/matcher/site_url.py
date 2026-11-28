"""One URL and everything the matcher derives from it.

`SiteUrl(raw)` parses lazily and only once: the costly steps (`url`,
`domain`, `segments`) are cached on first use, the rest is cheap string work
on them. The build and the matcher read like this.

    site = SiteUrl('https://www.dal.ca/Faculty/Law.html')
    site.domain  # 'dal.ca'
    site.path  # 'faculty/law'
    site.key  # 'dal.ca/faculty/law'

This module only depends on os-normalizer's public domain/URL helpers so it
can be used by both the build and the matcher.
"""

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from os_normalizer.uri import (
    EXCLUDED_PATH_PREFIX,
    get_base_domain_url,
    get_domain_url,
    repair_google_sites_url,
    repair_url,
)

from os_institutions.matcher.denylist import google_site_key, is_shared_host


class cached_property:
    """`functools.cached_property` without its lock, which costs ~10% of
    the build (it is called once per URL and property)."""

    def __init__(self, func):
        self.func = func
        self.name = func.__name__

    def __get__(self, obj, owner=None):
        value = obj.__dict__[self.name] = self.func(obj)
        return value


_EXTENSION = re.compile(r'\.(html?|php|aspx?|jsp|cfm|shtml)$')
_INDEX = {'index', 'default'}
# A landing page is its folder: `/florida/home` is `/florida`, and a lone
# `/home` is the bare domain.
_LANDING = {'home', 'main'}


@dataclass(frozen=True)
class SiteUrl:
    """A raw URL, as stored on an institution or as queried.

    `at_query` repairs the URL like the matcher does (`repair_url`); the
    build only repairs Google Sites `/a/<domain>` URLs.
    """

    raw: str | None
    at_query: bool = False

    @cached_property
    def url(self) -> str | None:
        """The repaired URL, or None if it is not one worth keying."""
        if self.at_query:
            return repair_url(self.raw)
        # `sites.google.com/a/<domain>/x` is a site of `<domain>`
        if self.raw and 'sites.google.com/a/' in self.raw.lower():
            return repair_google_sites_url(self.raw.lower())
        return self.raw

    @cached_property
    def domain(self) -> str | None:
        return get_domain_url(self.url)

    @property
    def base_domain(self) -> str | None:
        return get_base_domain_url(self.url)

    @property
    def is_valid(self) -> bool:
        return bool(self.domain)

    @cached_property
    def segments(self) -> tuple[str, ...]:
        """Normalized path segments (lowercase, no extension or index page).
        Empty for a bare domain, a URL without a valid domain, or a path that
        is only an os-normalizer excluded prefix (`/content`). A longer path
        under one (`/content/71`) is kept whole: it can be a campus."""
        if not self.is_valid:
            return ()
        path = urlparse(self.url.lower()).path
        segments = (_EXTENSION.sub('', s) for s in path.split('/') if s)
        segments = [s for s in segments if s and s not in _INDEX]
        if segments and segments[-1] in _LANDING:
            segments.pop()
        if len(segments) == 1 and segments[0] in EXCLUDED_PATH_PREFIX:
            segments = []
        return tuple(segments)

    @property
    def path(self) -> str:
        return '/'.join(self.segments)

    @property
    def is_bare(self) -> bool:
        """Whether the URL has no usable path, so it is its domain."""
        return not self.segments

    @property
    def key(self) -> str | None:
        """The key the URL registers: its domain, or domain and full path
        (`purdue.edu/campuses/indianapolis`). None without a valid domain."""
        if not self.is_valid:
            return None
        return self.domain if self.is_bare else f'{self.domain}/{self.path}'

    @property
    def prefix_keys(self) -> list[str]:
        """Keys to try for a query URL, longest path prefix first. The bare
        domain is included only for URLs without a usable path; otherwise it
        is left to the later domain lookups."""
        if not self.is_valid:
            return []
        if self.is_bare:
            return [self.domain]
        return [
            f'{self.domain}/' + '/'.join(self.segments[:i])
            for i in range(len(self.segments), 0, -1)
        ]

    @property
    def is_shared_host(self) -> bool:
        return is_shared_host(self.key)

    @property
    def google_site_key(self) -> str | None:
        """One Google Site's key, read before any repair drops it."""
        return google_site_key(self.raw)
