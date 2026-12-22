"""The guided "easy test builder": a question-led flow that asks what you want to test in plain
terms and resolves it to a real script + subcommand + options, which the UI then runs through the
ordinary /api/run path (so the result is a normal run with a normal report).

Server-driven: the frontend POSTs the answers it has so far to /api/guided/next and gets back either
the next question or the final plan. The questions belong to the plugins (GUIDED in their plugin.py,
by signal path); only the UPL's own selftest is here.
"""
import plugin_host
from plugin_host import plan, question

SELF = {"label": "The UPL itself", "hint": "R&S factory selftest, a few minutes", "answers": {"domain": "self"}}


def tiles():
    """The start page's tiles: each opens the flow with the answers that device implies."""
    return plugin_host.merged("TILES") + [SELF]


def nxt(answers):
    """Return the next question, or the final plan, given the answers so far."""
    a = answers or {}
    if a.get("domain") == "self":
        return plan("upl_selftest.py", None, {"preserve": True},
                    "UPL factory selftest: every reading against R&S's limits. Your current setup is "
                    "put back afterwards.", "selftest",
                    wiring="Remove all cables from the UPL's front-panel generator and analyzer connectors.")
    ask = plugin_host.merged("GUIDED") or {}
    if a.get("domain") in ask:
        return ask[a["domain"]](a)
    return question("domain", "What do you want to test?", "Pick the DUT's signal path.", "choice",
                    plugin_host.merged("DOMAINS"))


def handle_post(h, path, body):
    if path == "/api/guided/next":
        h._send(200, nxt(body.get("answers") or {}))
        return True
    return False
