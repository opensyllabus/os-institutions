import pytest

from os_institutions.matcher.site_url import SiteUrl


def test_properties():
    u = SiteUrl('https://www.Dal.ca/Faculty/Law.html')
    assert u.url == 'https://www.Dal.ca/Faculty/Law.html'
    assert u.domain == 'dal.ca'
    assert u.base_domain == 'dal.ca'
    assert u.segments == ('faculty', 'law')
    assert u.path == 'faculty/law'
    assert u.key == 'dal.ca/faculty/law'
    assert u.is_valid
    assert not u.is_bare
    assert not u.is_shared_host
    assert u.google_site_key is None


def test_base_domain_drops_subdomain():
    u = SiteUrl('https://www.cs.mit.edu/x')
    assert u.domain == 'cs.mit.edu'
    assert u.base_domain == 'mit.edu'


@pytest.mark.parametrize('raw', [None, '', 'not a url'])
def test_invalid(raw):
    u = SiteUrl(raw)
    assert not u.is_valid
    assert u.domain is None
    assert u.segments == ()
    assert u.key is None
    assert u.prefix_keys == []
    assert not u.is_shared_host


@pytest.mark.parametrize(
    'raw, segments',
    [
        ('https://x.edu/A/B/index.html', ('a', 'b')),
        ('https://x.edu/a/b.PHP', ('a', 'b')),
        ('https://x.edu/a/default.aspx', ('a',)),
        ('https://x.edu/a/Home.aspx', ('a',)),
        ('https://x.edu/home', ()),
        ('https://x.edu/Home.aspx', ()),
        ('https://x.edu/', ()),
        ('https://x.edu', ()),
    ],
)
def test_segments(raw, segments):
    u = SiteUrl(raw)
    assert u.segments == segments
    assert u.is_bare == (not segments)
    assert u.key == ('x.edu/' + '/'.join(segments) if segments else 'x.edu')


def test_landing_page_is_bare():
    u = SiteUrl('https://x.edu/Home.aspx')
    assert u.is_bare
    assert u.path == ''
    assert u.key == 'x.edu'
    assert u.prefix_keys == ['x.edu']


def test_excluded_prefix_is_bare_only_when_alone():
    assert SiteUrl('https://www.cpsu.edu.ph/content').is_bare
    deep = SiteUrl('https://www.cpsu.edu.ph/content/71')
    assert not deep.is_bare
    assert deep.key == 'cpsu.edu.ph/content/71'


def test_prefix_keys_longest_first():
    assert SiteUrl('https://www.dal.ca/a/b/c.html').prefix_keys == [
        'dal.ca/a/b/c',
        'dal.ca/a/b',
        'dal.ca/a',
    ]
    assert SiteUrl('https://www.dal.ca/').prefix_keys == ['dal.ca']


def test_google_sites_domain_repair():
    raw = 'https://sites.google.com/a/g.clemson.edu/cpsc-8810/'
    u = SiteUrl(raw)
    assert u.url == 'https://g.clemson.edu/cpsc-8810/'
    assert u.domain == 'g.clemson.edu'
    assert u.key == 'g.clemson.edu/cpsc-8810'
    assert u.google_site_key is None


def test_google_site_key_reads_the_raw_url():
    u = SiteUrl('https://sites.google.com/view/s/home')
    assert u.google_site_key == 'sites.google.com/view/s'
    # The repair drops a Google Site, so it has no domain or path key
    assert u.url is None
    assert not u.is_valid
    assert u.key is None


def test_shared_host():
    assert SiteUrl('https://www.facebook.com/dal').is_shared_host
    assert SiteUrl('https://www.facebook.com').is_shared_host


def test_repair_adds_a_missing_scheme():
    assert SiteUrl('www.dal.ca/a').prefix_keys == ['dal.ca/a']
    # Not the junk key `shef.ac.uk/shef.ac.uk`, which a host read as a path
    # gave a URL stored without a scheme
    site = SiteUrl('shef.ac.uk')
    assert site.domain == 'shef.ac.uk'
    assert site.is_bare
    assert site.key == 'shef.ac.uk'
