"""Downloads the sources of sources.py into data/raw/<id>/, with a MANIFEST.json per source.

  python download.py --list          what would be downloaded, and what is already there
  python download.py                 every source that is not marked long
  python download.py esco arbeitnow-jobs
  python download.py esco-relations  the long one (about 25 minutes)

Rules: one folder per source; a file that is already there with the expected size is skipped;
the paged APIs are read slowly; nothing that was downloaded is ever executed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python -I does not add it
from sources import SOURCES, File, Source  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
HEADERS = {"User-Agent": "gethired-exploration/0.1 (data analysis, low rate)"}

ESCO_API = "https://ec.europa.eu/esco/api"
ESCO_VERSION = "v1.2.1"
ESCO_EXPECTED = {"skill": 13939, "occupation": 3039}  # read from the API on 06/12/2026
ESCO_LANGUAGES = ("en", "fr", "ar")
ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"
ARBEITNOW_MAX_PAGES = 20


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def client() -> httpx.Client:
    return httpx.Client(headers=HEADERS, follow_redirects=True, timeout=httpx.Timeout(60, read=300))


def folder(source: Source) -> Path:
    path = RAW / source.id
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_manifest(source: Source) -> dict[str, Any]:
    path = folder(source) / "MANIFEST.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "id": source.id,
        "title": source.title,
        "licence": source.licence,
        "provenance": source.provenance,
        "use": source.use,
        "files": {},
    }


def write_manifest(source: Source, manifest: dict[str, Any]) -> None:
    text = json.dumps(manifest, ensure_ascii=False, indent=2)
    (folder(source) / "MANIFEST.json").write_text(text + "\n", encoding="utf-8")


def is_complete(path: Path, expected: int | None) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    return expected is None or abs(path.stat().st_size - expected) <= max(2000, expected * 0.03)


def fetch_file(http: httpx.Client, file: File, target: Path) -> dict[str, Any]:
    part = target.with_name(target.name + ".part")
    for attempt in range(3):
        try:
            digest = hashlib.sha256()
            with http.stream("GET", file.url) as response:
                response.raise_for_status()
                with part.open("wb") as out:
                    for chunk in response.iter_bytes(1 << 20):
                        digest.update(chunk)
                        out.write(chunk)
            part.replace(target)
            return {
                "url": file.url,
                "bytes": target.stat().st_size,
                "sha256": digest.hexdigest(),
                "fetched_at": now(),
            }
        except httpx.HTTPError as error:
            print(f"    attempt {attempt + 1} failed: {error}", file=sys.stderr)
            time.sleep(3 * (attempt + 1))
    raise SystemExit(f"could not download {file.url}")


def fetch_plain(source: Source, http: httpx.Client) -> None:
    manifest = read_manifest(source)
    for file in source.files:
        target = folder(source) / file.name
        if is_complete(target, file.size):
            print(f"  = {file.name} (already there, {target.stat().st_size / 1e6:.1f} MB)")
            continue
        print(f"  + {file.name} {'' if file.size is None else f'(about {file.size / 1e6:.1f} MB)'}")
        manifest["files"][file.name] = fetch_file(http, file, target)
        write_manifest(source, manifest)
    write_manifest(source, manifest)


def get_json(http: httpx.Client, url: str, params: dict[str, Any] | None = None) -> Any:
    for attempt in range(4):
        response = http.get(url, params=params)
        if response.status_code in (429, 503):
            time.sleep(10 * (attempt + 1))
            continue
        response.raise_for_status()
        return response.json()
    raise SystemExit(f"rate limited too long: {url}")


def fetch_arbeitnow(source: Source, http: httpx.Client) -> None:
    manifest = read_manifest(source)
    for page in range(1, ARBEITNOW_MAX_PAGES + 1):
        target = folder(source) / f"page_{page:03d}.json"
        if is_complete(target, None):
            continue
        data = get_json(http, ARBEITNOW_URL, {"page": page})
        if not data.get("data"):
            break
        text = json.dumps(data, ensure_ascii=False)
        target.write_text(text, encoding="utf-8")
        manifest["files"][target.name] = {
            "url": f"{ARBEITNOW_URL}?page={page}",
            "bytes": target.stat().st_size,
            "jobs": len(data["data"]),
            "fetched_at": now(),
        }
        if page == 1:
            manifest["terms_in_reply"] = data.get("meta", {}).get("terms")
        print(f"  + page {page}: {len(data['data'])} offers")
        write_manifest(source, manifest)
        if not data.get("links", {}).get("next"):
            break
        time.sleep(2)
    write_manifest(source, manifest)


def esco_page(http: httpx.Client, kind: str, offset: int, limit: int, full: bool) -> dict[str, Any]:
    params = {
        "language": "en",
        "type": kind,
        "text": "",
        "limit": limit,
        "offset": offset,
        "selectedVersion": ESCO_VERSION,
        "full": "true" if full else "false",
    }
    return get_json(http, f"{ESCO_API}/search", params)


def keep_languages(value: dict[str, Any] | None) -> dict[str, Any]:
    return {lang: value[lang] for lang in ESCO_LANGUAGES if value and lang in value}


def last(values: list[str] | None) -> str | None:
    """The last part of the first URI of a list: .../skill-type/knowledge gives knowledge."""
    return values[0].rsplit("/", 1)[-1] if values else None


def fetch_esco(source: Source, http: httpx.Client) -> None:
    manifest = read_manifest(source)
    for kind in ("skill", "occupation"):
        target = folder(source) / f"{kind}s.jsonl"
        if is_complete(target, None):
            print(f"  = {target.name} (already there)")
            continue
        total = ESCO_EXPECTED[kind]
        rows: dict[str, dict[str, Any]] = {}
        # In this API `offset` is a page number: the position is offset * limit.
        for number in range(-(-total // 1000)):  # the short form: type, level, schemes
            page = esco_page(http, kind, number, 1000, full=False)
            if page["total"] != total:
                raise SystemExit(f"ESCO {kind}: total {page['total']} instead of {total}")
            for item in page["_embedded"]["results"]:
                rows[item["uri"]] = {
                    "uri": item["uri"],
                    "title": item.get("title"),
                    "skillType": last(item.get("hasSkillType")),
                    "reuseLevel": last(item.get("hasReuseLevel")),
                    "schemes": item.get("isInScheme", []),
                    "broader": [b.rsplit("/", 1)[-1] for b in item.get("broaderHierarchyConcept", [])],
                }
            time.sleep(1)
        # The full form returns at most 100 items per page whatever `limit` says.
        for number in range(-(-total // 100)):  # labels, synonyms and descriptions, 28 languages
            page = esco_page(http, kind, number, 100, full=True)
            for item in page["_embedded"]["results"]:
                row = rows.setdefault(item["uri"], {"uri": item["uri"], "title": item.get("title")})
                row["labels"] = keep_languages(item.get("preferredLabel"))
                row["alt"] = keep_languages(item.get("alternativeLabel"))
                descriptions = keep_languages(item.get("description"))
                row["desc"] = {lang: d.get("literal") for lang, d in descriptions.items()}
            if number % 10 == 9:
                print(f"  {kind}: {min((number + 1) * 100, total)} / {total}")
            time.sleep(1)
        no_labels = [r["uri"] for r in rows.values() if "labels" not in r]
        if no_labels:
            raise SystemExit(f"ESCO {kind}: {len(no_labels)} rows without labels")
        if len(rows) != total:
            raise SystemExit(f"ESCO {kind}: {len(rows)} rows instead of {total}")
        lines = (json.dumps(row, ensure_ascii=False) for row in rows.values())
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        manifest["files"][target.name] = {
            "url": f"{ESCO_API}/search?type={kind}&selectedVersion={ESCO_VERSION}",
            "bytes": target.stat().st_size,
            "rows": len(rows),
            "fetched_at": now(),
        }
        write_manifest(source, manifest)
    write_manifest(source, manifest)


def fetch_esco_relations(source: Source, http: httpx.Client) -> None:
    occupations = RAW / "esco" / "occupations.jsonl"
    if not occupations.exists():
        raise SystemExit("run `python download.py esco` first")
    uris = [json.loads(line)["uri"] for line in occupations.read_text(encoding="utf-8").splitlines()]
    target = folder(source) / "occupation_skills.jsonl"
    done = set()
    if target.exists():
        done = {json.loads(line)["uri"] for line in target.read_text(encoding="utf-8").splitlines()}
    todo = [uri for uri in uris if uri not in done]
    print(f"  {len(done)} done, {len(todo)} to do")
    manifest = read_manifest(source)

    def one(uri: str) -> dict[str, Any]:
        time.sleep(0.4)
        params = {"uri": uri, "language": "en", "selectedVersion": ESCO_VERSION}
        data = get_json(http, f"{ESCO_API}/resource/occupation", params)
        links = data.get("_links", {})
        return {
            "uri": uri,
            "essential": [x.get("uri") for x in links.get("hasEssentialSkill", [])],
            "optional": [x.get("uri") for x in links.get("hasOptionalSkill", [])],
        }

    # Three requests at a time: a single one takes about 2.5 s each (about 2 hours in all).
    with target.open("a", encoding="utf-8") as out, ThreadPoolExecutor(max_workers=3) as pool:
        for number, row in enumerate(pool.map(one, todo), 1):
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            if number % 200 == 0:
                print(f"  {len(done) + number} / {len(uris)}")
    manifest["files"][target.name] = {
        "url": f"{ESCO_API}/resource/occupation?selectedVersion={ESCO_VERSION}",
        "bytes": target.stat().st_size,
        "rows": len(uris),
        "fetched_at": now(),
    }
    write_manifest(source, manifest)


def fetch_github_tree(source: Source, http: httpx.Client) -> None:
    """Every file of a repository at one commit, checked against the commit's own fingerprints."""
    api = f"https://api.github.com/repos/{source.repo}/git/trees/{source.commit}"
    tree = get_json(http, api, {"recursive": "1"})
    if tree.get("truncated"):
        raise SystemExit("the list of files is incomplete")
    manifest = read_manifest(source)
    root = folder(source).resolve()
    files = [item for item in tree["tree"] if item["type"] == "blob"]
    for item in files:
        target = (root / item["path"]).resolve()
        if not target.is_relative_to(root):
            raise SystemExit(f"a file would land outside its folder: {item['path']}")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not is_complete(target, item["size"]):
            url = f"https://raw.githubusercontent.com/{source.repo}/{source.commit}/{quote(item['path'])}"
            manifest["files"][item["path"]] = fetch_file(http, File(url, item["path"]), target)
            write_manifest(source, manifest)
        content = target.read_bytes()
        if hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest() != item["sha"]:
            raise SystemExit(f"{item['path']} is not the file of the repository")
    write_manifest(source, manifest)
    print(f"  {len(files)} files, all identical to commit {source.commit[:7]}")


FETCHERS = {"arbeitnow": fetch_arbeitnow, "esco": fetch_esco, "esco_relations": fetch_esco_relations,
            "github_tree": fetch_github_tree}


def status(source: Source) -> str:
    path = RAW / source.id
    count = len(list(path.glob("*"))) - (1 if (path / "MANIFEST.json").exists() else 0) if path.exists() else 0
    return f"{count} file(s) present" if count else "not downloaded"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("ids", nargs="*", help="source ids (default: every source that is not long)")
    parser.add_argument("--list", action="store_true", help="list the sources and stop")
    args = parser.parse_args()
    known = {source.id: source for source in SOURCES}
    unknown = [i for i in args.ids if i not in known]
    if unknown:
        raise SystemExit(f"unknown source(s): {', '.join(unknown)}")
    chosen = [known[i] for i in args.ids] if args.ids else [s for s in SOURCES if not s.long]
    if args.list:
        for source in SOURCES:
            flag = " [long]" if source.long else ""
            print(f"{source.id:28} {status(source):22}{flag}  {source.title}")
        return
    with client() as http:
        for source in chosen:
            print(f"{source.id}: {source.title}")
            if source.fetcher:
                FETCHERS[source.fetcher](source, http)
            else:
                fetch_plain(source, http)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    main()
