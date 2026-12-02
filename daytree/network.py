"""The network adapter for homepage lookups (Weather, and the Background photo through the homepage): one place for the
short timeout. A lookup is a callable `fetch(url, headers=None)` that returns the decoded JSON answer or raises; the
caller treats any error as "no answer" and fails quietly, without logging. Tests pass a fake callable instead of
`get_json`. These lookups never use Bonjourr's own backend. No Flask."""
import json
import urllib.request

TIMEOUT = 8          # seconds: the homepage keeps its last values if a service is unreachable


def get_json(url, headers=None):
    """The real adapter: one GET with a short timeout, the answer decoded as JSON."""
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=TIMEOUT) as response:
        return json.loads(response.read())
