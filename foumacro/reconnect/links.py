"""Roblox links: which ones are a private server, and how to open them."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit


SOLS_RNG = "15532962292"            # the game's place id, as in its address


class BadLink(ValueError):
    """The message is written for the person who pasted the link."""


@dataclass(frozen=True)
class ServerLink:
    kind: str               # share, or place
    code: str
    place: str = ""

    @property
    def web(self) -> str:
        """The page your browser opens. Rebuilt from the parts, so nothing else in a pasted link is carried along."""
        if self.kind == "share":
            return f"https://www.roblox.com/share?code={self.code}&type=Server"
        return f"https://www.roblox.com/games/{self.place}?privateServerLinkCode={self.code}"

    @property
    def app(self) -> str:
        """The same server as a link the Roblox app opens itself."""
        if self.kind == "share":
            return f"roblox://navigation/share_links?code={self.code}&type=Server"
        return f"roblox://placeId={self.place}&linkCode={self.code}"

    @property
    def short(self) -> str:
        return f"{'Share link' if self.kind == 'share' else 'Server link'} ending in {self.code[-4:]}"


def find_all(text: str) -> list[ServerLink]:
    """Every private server link in a text that can be Sol's RNG. A share link doesn't say which game it is for."""
    out = []
    for m in re.finditer(r"https://[^\s<>\[\]()\"'`|]+", text or ""):
        try:
            link = parse(m.group(0))
        except BadLink:
            continue
        if link not in out and (link.kind == "share" or link.place == SOLS_RNG):
            out.append(link)
    return out


def parse(text: str) -> ServerLink:
    """A private server link out of whatever was pasted. Raises BadLink; a public game link is refused, because
    rejoining with it would drop you in a random server."""
    m = re.search(r"https?://\S+", text or "")
    if not m:
        raise BadLink("Paste the full link, starting with https://www.roblox.com/")
    parts = urlsplit(m.group(0))
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not (host == "roblox.com" or host.endswith(".roblox.com")):
        raise BadLink("That is not a roblox.com link")
    query = {k.lower(): v[0] for k, v in parse_qs(parts.query).items()}
    path = [p.lower() for p in parts.path.split("/") if p]
    if path and re.fullmatch(r"[a-z]{2}(-[a-z]{2})?", path[0]):         # /id/games/... on a translated site
        path = path[1:]
    if path and path[0] in ("share", "share-links", "share_links"):
        code = re.match(r"[a-fA-F0-9]{32}", query.get("code", ""))      # a word stuck on the end is cut off
        if query.get("type", "").lower() != "server":
            raise BadLink("This share link is not for a private server. Its address should end in type=Server")
        if not code:
            raise BadLink("The share link's code is cut short. Copy it again from Roblox")
        return ServerLink("share", code.group(0).lower())
    if len(path) >= 2 and path[0] in ("games", "game-places") and path[1].isdigit():
        raw = query.get("privateserverlinkcode")
        if raw is None:
            raise BadLink("This is the public game page. Use the link from your private server's settings")
        code = re.match(r"\d{6,}|[A-Za-z0-9_-]{6,}", raw)
        if not code:
            raise BadLink("The link's private server code is cut short. Copy it again from Roblox")
        return ServerLink("place", code.group(0), path[1])
    raise BadLink("That page is not a private server. It should be a /share or /games/... link")
