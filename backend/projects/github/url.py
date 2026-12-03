"""Strict GitHub repository URL validation.

Only plain public-style HTTPS URLs on github.com are accepted. Everything
else is rejected: other hosts, http, ssh/scp-style, file://, git transport
helpers (ext::), embedded credentials, ports, query strings, fragments and
extra path segments. This keeps the server from being pointed at internal
hosts or local paths, and keeps option-like strings out of the git command.
"""
import re
from dataclasses import dataclass

_PATTERN = re.compile(
    r'^https://github\.com/'
    r'(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/'
    r'(?P<repo>[A-Za-z0-9._][A-Za-z0-9._-]{0,99}?)'
    r'(?:\.git)?/?$'
)


class InvalidRepositoryURL(ValueError):
    pass


@dataclass(frozen=True)
class GitHubRepo:
    owner: str
    name: str

    @property
    def clone_url(self) -> str:
        return f'https://github.com/{self.owner}/{self.name}'


def parse_github_url(url: str) -> GitHubRepo:
    m = _PATTERN.match(url.strip()) if isinstance(url, str) else None
    if not m or m['repo'] in ('.', '..', '.git'):
        raise InvalidRepositoryURL(
            'Enter a public GitHub repository URL like https://github.com/owner/repo.'
        )
    return GitHubRepo(owner=m['owner'], name=m['repo'])
