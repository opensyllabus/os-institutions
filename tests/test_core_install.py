"""The matcher must work without pandas and numpy (the `dataset` extra)."""

import subprocess
import sys
import textwrap


def test_matcher_does_not_import_pandas_or_numpy():
    code = textwrap.dedent(
        """
        import sys

        sys.modules['pandas'] = None
        sys.modules['numpy'] = None

        import os_institutions
        from os_institutions.matcher import InstitutionMatcher

        matcher = InstitutionMatcher(
            {'lookup': {'harvard.edu': 0}, 'institutions': [{'name': 'H'}]}
        )
        assert matcher.lookup('harvard.edu') == {'name': 'H'}
        assert matcher.lookup('facebook.com') is None
        """
    )
    subprocess.run([sys.executable, '-I', '-c', code], check=True)
