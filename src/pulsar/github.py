# Escrito por Matías Hernán
"""Cliente mínimo de la API REST de GitHub: solo lo que usa Pulsar en la nube.

Lo usan el servidor (GitHub Actions, con el token automático del flujo de trabajo) y el comando
``pulsar nube`` en tu PC (con la sesión de la herramienta ``gh``). El token nunca se imprime.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://api.github.com"
API_VERSION = "2022-11-28"
RAW = "application/vnd.github.raw"
USER_AGENT = "Pulsar (Escrito por Matías Hernán)"
RETRY_STATUS = frozenset({500, 502, 503, 504})


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8")) if self.body else None


# (método, url, cabeceras, cuerpo) -> respuesta. Los tests lo reemplazan por un GitHub falso.
Transport = Callable[[str, str, Mapping[str, str], bytes | None], Response]


class GitHubError(RuntimeError):
    def __init__(self, status: int, message: str, *, what: str = "") -> None:
        super().__init__(f"GitHub respondió {status} en {what}: {message}" if what else message)
        self.status = status
        self.message = message


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001 - firma de urllib
        return None  # las descargas de archivos se siguen a mano, sin mandar el token a otro sitio


_opener = build_opener(_NoRedirect)


def urllib_transport(method: str, url: str, headers: Mapping[str, str], data: bytes | None) -> Response:
    request = Request(url, data=data, method=method, headers=dict(headers))
    try:
        with _opener.open(request, timeout=120) as response:
            return Response(response.status, {k.lower(): v for k, v in response.headers.items()}, response.read())
    except HTTPError as exc:
        return Response(exc.code, {k.lower(): v for k, v in (exc.headers or {}).items()}, exc.read() or b"")


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def git_sha(data: bytes) -> str:
    """El nombre que GitHub le da a un archivo, según lo que tiene dentro."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class GitHub:
    def __init__(
        self,
        token: str,
        repo: str = "",
        *,
        api: str = API,
        transport: Transport = urllib_transport,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._token = token
        self.repo = repo
        self.api = api.rstrip("/")
        self._transport = transport
        self._sleep = sleep

    def __repr__(self) -> str:  # que el token no aparezca nunca en un registro
        return f"GitHub(repo={self.repo!r})"

    def for_repo(self, repo: str) -> GitHub:
        return GitHub(self._token, repo, api=self.api, transport=self._transport, sleep=self._sleep)

    # ------------------------------------------------------------ pedidos

    def request(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        data: bytes | None = None,
        query: Mapping[str, Any] | None = None,
        accept: str = "application/vnd.github+json",
        content_type: str | None = None,
        auth: bool = True,
        ok: tuple[int, ...] = (200, 201, 202, 204),
    ) -> Response:
        url = path if path.startswith("http") else self.api + path
        if query:
            url += ("&" if "?" in url else "?") + urlencode(query)
        headers = {"Accept": accept, "User-Agent": USER_AGENT, "X-GitHub-Api-Version": API_VERSION}
        if auth and self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif data is not None:
            headers["Content-Type"] = content_type or "application/octet-stream"
        what = f"{method} {urlsplit(url).path}"
        for attempt in range(4):
            try:
                response = self._transport(method, url, headers, data)
            except (URLError, TimeoutError, ConnectionError) as exc:
                if attempt == 3:
                    raise GitHubError(0, f"sin conexión ({type(exc).__name__})", what=what) from exc
                self._sleep(2 ** attempt)
                continue
            if response.status in RETRY_STATUS and attempt < 3:
                self._sleep(2 ** attempt)
                continue
            if response.status in ok:
                return response
            raise GitHubError(response.status, _message(response), what=what)
        raise AssertionError("inalcanzable")

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        return self.request(method, path, **kwargs).json()

    def maybe(self, method: str, path: str, **kwargs: Any) -> Any:
        """Como ``call``, pero devuelve None si GitHub responde 404."""
        try:
            return self.call(method, path, **kwargs)
        except GitHubError as exc:
            if exc.status == 404:
                return None
            raise

    def _r(self, suffix: str) -> str:
        return f"/repos/{self.repo}{suffix}"

    # ----------------------------------------------------- usuario y repos

    def user(self) -> tuple[dict[str, Any], set[str]]:
        response = self.request("GET", "/user")
        scopes = {s.strip() for s in response.headers.get("x-oauth-scopes", "").split(",") if s.strip()}
        return response.json(), scopes

    def repo_info(self) -> dict[str, Any] | None:
        return self.maybe("GET", self._r(""))

    def create_repo(self, name: str, *, private: bool, description: str) -> dict[str, Any]:
        return self.call("POST", "/user/repos", body={
            "name": name, "private": private, "description": description, "auto_init": True,
            "has_issues": False, "has_projects": False, "has_wiki": False,
        })

    # ----------------------------------------------------------- archivos

    def read_file(self, path: str, ref: str) -> bytes | None:
        try:
            return self.request("GET", self._r(f"/contents/{quote(path)}"), query={"ref": ref}, accept=RAW).body
        except GitHubError as exc:
            if exc.status == 404:
                return None
            raise

    def file_meta(self, path: str, ref: str) -> dict[str, Any] | None:
        meta = self.maybe("GET", self._r(f"/contents/{quote(path)}"), query={"ref": ref})
        return meta if isinstance(meta, dict) else None

    def list_dir(self, path: str, ref: str) -> list[dict[str, Any]]:
        listing = self.maybe("GET", self._r(f"/contents/{quote(path)}"), query={"ref": ref})
        return listing if isinstance(listing, list) else []

    def put_file(self, path: str, content: bytes, *, message: str, branch: str, sha: str | None = None,
                 author: Mapping[str, str] | None = None) -> str:
        body: dict[str, Any] = {"message": message, "content": b64(content), "branch": branch}
        if sha:
            body["sha"] = sha
        if author:
            body["committer"] = dict(author)
        return self.call("PUT", self._r(f"/contents/{quote(path)}"), body=body)["content"]["sha"]

    def delete_file(self, path: str, *, sha: str, message: str, branch: str) -> None:
        self.request("DELETE", self._r(f"/contents/{quote(path)}"),
                     body={"message": message, "sha": sha, "branch": branch})

    # -------------------------------------------------- ramas y commits

    def branch_head(self, branch: str) -> str | None:
        ref = self.maybe("GET", self._r(f"/git/ref/heads/{quote(branch)}"))
        return ref["object"]["sha"] if ref else None

    def files_of(self, branch: str) -> dict[str, str]:
        """Ruta -> sha de cada archivo de la rama. Vacío si no existe o GitHub no la entrega completa."""
        tree = self.maybe("GET", self._r(f"/git/trees/{quote(branch)}"), query={"recursive": 1})
        if not tree or tree.get("truncated"):
            return {}
        return {item["path"]: item["sha"] for item in tree.get("tree", []) if item.get("type") == "blob"}

    def has_exactly(self, branch: str, files: Mapping[str, bytes]) -> bool:
        """Si la rama ya tiene justo esos archivos, iguales byte a byte."""
        there = self.files_of(branch)
        return bool(there) and there == {path: git_sha(data) for path, data in files.items()}

    def commit_files(
        self,
        branch: str,
        files: Mapping[str, bytes],
        *,
        message: str,
        author: Mapping[str, str],
        keep_history: bool = True,
        executable: frozenset[str] = frozenset(),
        kept: Mapping[str, str] | None = None,
    ) -> str:
        """Deja la rama con exactamente estos archivos, en un solo commit. ``kept``: los que no cambiaron (ruta -> su sha), que
        ya están en GitHub y no se suben de nuevo.

        Con ``keep_history=False`` la rama queda con un único commit sin historia (así la rama de
        datos no crece con cada actualización).
        """
        entries = [{"path": path, "mode": "100644", "type": "blob", "sha": sha} for path, sha in sorted((kept or {}).items()) if path not in files]
        there = self.files_of(branch) if len(files) > 20 else {}  # con muchos archivos, los que ya están iguales no se suben de nuevo
        for path, content in sorted(files.items()):
            same = there.get(path) == git_sha(content) if there else False
            blob = {"sha": there[path]} if same else self.call("POST", self._r("/git/blobs"), body={"content": b64(content), "encoding": "base64"})
            entries.append({"path": path, "mode": "100755" if path in executable else "100644",
                            "type": "blob", "sha": blob["sha"]})
        tree = self.call("POST", self._r("/git/trees"), body={"tree": entries})["sha"]
        head = self.branch_head(branch)
        parents = [head] if head and keep_history else []
        commit = self.call("POST", self._r("/git/commits"), body={
            "message": message, "tree": tree, "parents": parents, "author": dict(author), "committer": dict(author),
        })["sha"]
        if head:
            self.call("PATCH", self._r(f"/git/refs/heads/{quote(branch)}"), body={"sha": commit, "force": True})
        else:
            self.call("POST", self._r("/git/refs"), body={"ref": f"refs/heads/{branch}", "sha": commit})
        return commit

    # ------------------------------------------------------------ releases

    def release(self, tag: str) -> dict[str, Any] | None:
        return self.maybe("GET", self._r(f"/releases/tags/{quote(tag)}"))

    def create_release(self, tag: str, *, name: str, body: str, target: str = "main") -> dict[str, Any]:
        return self.call("POST", self._r("/releases"), body={
            "tag_name": tag, "target_commitish": target, "name": name, "body": body, "prerelease": True,
        })

    def assets(self, release_id: int) -> list[dict[str, Any]]:
        return self.call("GET", self._r(f"/releases/{release_id}/assets"), query={"per_page": 100}) or []

    def download_asset(self, asset_id: int) -> bytes:
        response = self.request("GET", self._r(f"/releases/assets/{asset_id}"),
                                accept="application/octet-stream", ok=(200, 301, 302, 303, 307, 308))
        if response.status == 200:
            return response.body
        location = response.headers.get("location")
        if not location:
            raise GitHubError(response.status, "la descarga no indicó dónde está el archivo")
        return self.request("GET", location, accept="application/octet-stream", auth=False).body

    def upload_asset(self, release: Mapping[str, Any], name: str, data: bytes) -> dict[str, Any]:
        upload_url = str(release["upload_url"]).split("{", 1)[0]
        return self.call("POST", upload_url, data=data, query={"name": name})

    def delete_asset(self, asset_id: int) -> None:
        self.request("DELETE", self._r(f"/releases/assets/{asset_id}"))

    def rename_asset(self, asset_id: int, name: str) -> None:
        self.request("PATCH", self._r(f"/releases/assets/{asset_id}"), body={"name": name})

    # ------------------------------------------------------------- Actions

    def dispatch(self, workflow: str, *, ref: str, inputs: Mapping[str, str]) -> None:
        self.request("POST", self._r(f"/actions/workflows/{quote(workflow)}/dispatches"),
                     body={"ref": ref, "inputs": dict(inputs)})

    def runs(self, workflow: str, *, per_page: int = 20) -> list[dict[str, Any]]:
        found = self.maybe("GET", self._r(f"/actions/workflows/{quote(workflow)}/runs"),
                           query={"per_page": per_page})
        return (found or {}).get("workflow_runs", [])

    def run(self, run_id: int) -> dict[str, Any]:
        return self.call("GET", self._r(f"/actions/runs/{run_id}"))

    def set_variable(self, name: str, value: str) -> None:
        try:
            self.request("PATCH", self._r(f"/actions/variables/{quote(name)}"), body={"name": name, "value": value})
        except GitHubError as exc:
            if exc.status != 404:
                raise
            self.request("POST", self._r("/actions/variables"), body={"name": name, "value": value})

    # --------------------------------------------------------------- Pages

    def pages(self) -> dict[str, Any] | None:
        return self.maybe("GET", self._r("/pages"))

    def enable_pages(self, branch: str = "main") -> dict[str, Any]:
        try:
            self.request("POST", self._r("/pages"), body={"build_type": "legacy",
                                                          "source": {"branch": branch, "path": "/"}})
        except GitHubError as exc:
            if exc.status != 409:  # 409: ya estaba activado
                raise
        return self.pages() or {}

    def rebuild_pages(self) -> None:
        self.request("POST", self._r("/pages/builds"))


def _message(response: Response) -> str:
    try:
        data = response.json()
    except ValueError:
        return response.body[:200].decode("utf-8", "replace")
    if isinstance(data, dict):
        return str(data.get("message") or data)[:300]
    return str(data)[:300]
