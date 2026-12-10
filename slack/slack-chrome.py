#!/usr/bin/env python3
"""Recherche et lecture de messages Slack (lecture seule) via la session ouverte dans Chrome. Sortie JSON."""

import argparse
import errno
import fcntl
import json
import os
from pathlib import Path
import re
import select
import shlex
import stat
import struct
import sys
import time
import uuid


HOST_NAME = "local.slack_search_chrome"
RUNTIME_DIR = Path(f"/tmp/slack-search-chrome-{os.getuid()}")
FRAME_SIZE = struct.Struct("=I")
MAX_FRAME_BYTES = 48 * 1024 * 1024  # un fichier Slack encodé en base64 peut dépasser 1 Mo


def read_message(read):
    header = read(FRAME_SIZE.size)
    if not header or len(header) != FRAME_SIZE.size:
        raise EOFError
    (size,) = FRAME_SIZE.unpack(header)
    if not 0 < size <= MAX_FRAME_BYTES:
        raise ValueError("Taille du message local invalide.")
    data = read(size)
    if not data or len(data) != size:
        raise EOFError
    message = json.loads(data)
    if not isinstance(message, dict):
        raise ValueError("Message local invalide.")
    return message


def frame(message):
    data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_FRAME_BYTES:
        raise ValueError("Le message dépasse la taille maximale du pont local.")
    return FRAME_SIZE.pack(len(data)) + data


def request_path():
    RUNTIME_DIR.mkdir(mode=0o700, exist_ok=True)
    info = RUNTIME_DIR.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Le dossier du pont local doit être réservé à ton compte macOS.")
    return RUNTIME_DIR / "requests"


def open_fifo(path, mode):
    fd = os.open(path, mode | os.O_NONBLOCK | os.O_NOFOLLOW)
    if not stat.S_ISFIFO(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError("Le canal de communication local a un format inattendu.")
    return fd


def reply(path, result):
    try:
        with os.fdopen(open_fifo(path, os.O_WRONLY), "wb", buffering=0) as output:
            pending = memoryview(frame(result))
            deadline = time.monotonic() + 30
            while pending:
                _, writable, _ = select.select([], [output], [], max(0, deadline - time.monotonic()))
                if not writable:
                    return
                written = output.write(pending)
                if written:
                    pending = pending[written:]
    except (OSError, ValueError):
        pass  # La commande a pu être interrompue pendant la recherche.


def serve_chrome(browser_input, browser_output):
    path = request_path()
    with (RUNTIME_DIR / "bridge.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path.unlink(missing_ok=True)
        os.mkfifo(path, 0o600)
        try:
            with os.fdopen(open_fifo(path, os.O_RDWR), "rb", buffering=0) as requests:
                while True:
                    ready, _, _ = select.select([requests, browser_input], [], [])
                    if browser_input in ready:
                        # Chrome parle seulement en réponse à une demande du terminal.
                        return

                    try:
                        request = read_message(requests.read)
                    except (OSError, EOFError, ValueError, struct.error):
                        continue

                    request_id = request.pop("id", "")
                    if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_id):
                        continue
                    response_path = RUNTIME_DIR / f"reply-{request_id}"
                    if not response_path.exists():
                        continue

                    browser_output.write(frame(request))
                    browser_output.flush()
                    ready, _, _ = select.select([browser_input], [], [], 75)
                    result = read_message(browser_input.read) if ready else {
                        "error": "Chrome n’a pas répondu. Clique sur l’extension pour reconnecter le pont."
                    }
                    reply(response_path, result)
                    if not ready:
                        return
        finally:
            path.unlink(missing_ok=True)


# Dossiers Native Messaging par navigateur (chemins relatifs au dossier personnel).
NM_DIRS = {
    "darwin": {
        "chrome": "Library/Application Support/Google/Chrome/NativeMessagingHosts",
        "chromium": "Library/Application Support/Chromium/NativeMessagingHosts",
        "edge": "Library/Application Support/Microsoft Edge/NativeMessagingHosts",
        "brave": "Library/Application Support/BraveSoftware/Brave-Browser/NativeMessagingHosts",
        "arc": "Library/Application Support/Arc/User Data/NativeMessagingHosts",
        "vivaldi": "Library/Application Support/Vivaldi/NativeMessagingHosts",
    },
    "linux": {
        "chrome": ".config/google-chrome/NativeMessagingHosts",
        "chromium": ".config/chromium/NativeMessagingHosts",
        "edge": ".config/microsoft-edge/NativeMessagingHosts",
        "brave": ".config/BraveSoftware/Brave-Browser/NativeMessagingHosts",
        "vivaldi": ".config/vivaldi/NativeMessagingHosts",
    },
}


def host_directories(browsers):
    platform = "darwin" if sys.platform == "darwin" else "linux" if sys.platform.startswith("linux") else None
    if platform is None:
        raise ValueError("Systèmes pris en charge : macOS et Linux. Windows n'est pas pris en charge.")
    known = NM_DIRS[platform]
    names = list(known) if browsers == "all" else [b.strip() for b in browsers.split(",") if b.strip()]
    for name in names:
        if name not in known:
            raise ValueError(f"Navigateur inconnu : {name}. Choix : {', '.join(known)}, all.")
    return [(name, Path.home() / known[name]) for name in names]


def register_host(host_name, description, script, extension_id, browsers="chrome", remove=False):
    """Écrit (ou supprime) le manifeste Native Messaging et son lanceur pour chaque navigateur demandé."""
    if not remove and not re.fullmatch(r"[a-p]{32}", extension_id or ""):
        raise ValueError("Identifiant d’extension invalide. Copie l’identifiant depuis chrome://extensions.")
    done = []
    for name, directory in host_directories(browsers):
        launcher = directory / f"{host_name}.sh"
        manifest_path = directory / f"{host_name}.json"
        if remove:
            if launcher.exists() or manifest_path.exists():
                launcher.unlink(missing_ok=True)
                manifest_path.unlink(missing_ok=True)
                done.append(name)
            continue
        if browsers == "all" and not directory.parent.exists():
            continue  # navigateur absent de cet ordinateur
        directory.mkdir(parents=True, exist_ok=True)
        executable = shlex.join([sys.executable, str(Path(script).resolve()), "_native"])
        manifest = {
            "name": host_name,
            "description": description,
            "path": str(launcher),
            "type": "stdio",
            "allowed_origins": [f"chrome-extension://{extension_id}/"],
        }
        launcher.write_text(f'#!/bin/sh\nexec {executable} "$@"\n', encoding="utf-8")
        launcher.chmod(0o700)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        done.append(name)
    return done


def install_host(extension_id, browsers="chrome", remove=False):
    done = register_host(HOST_NAME, "Pont local Slack lecture seule pour Chrome", __file__, extension_id, browsers, remove)
    if remove:
        print("Pont retiré pour : " + (", ".join(done) or "aucun navigateur"))
    else:
        print("Pont installé pour : " + (", ".join(done) or "aucun navigateur trouvé"))
        print("Ouvre ton espace Slack dans le navigateur et clique sur l’icône de l’extension.")


def call(op, params):
    path = request_path()
    request_id = uuid.uuid4().hex
    response_path = RUNTIME_DIR / f"reply-{request_id}"
    os.mkfifo(response_path, 0o600)
    try:
        with os.fdopen(open_fifo(response_path, os.O_RDWR), "rb", buffering=0) as response:
            request = frame({"id": request_id, "op": op, "params": params})
            with os.fdopen(open_fifo(path, os.O_WRONLY), "wb", buffering=0) as requests:
                if len(request) > os.fpathconf(requests.fileno(), "PC_PIPE_BUF"):
                    raise ValueError("La requête est trop longue pour le pont local. Raccourcis-la.")
                if requests.write(request) != len(request):
                    raise ValueError("Le pont local est occupé. Réessaie dans quelques secondes.")

            deadline = time.monotonic() + 90

            def read_exact(size):
                data = bytearray()
                while len(data) < size:
                    ready, _, _ = select.select([response], [], [], max(0, deadline - time.monotonic()))
                    if not ready:
                        raise TimeoutError
                    chunk = response.read(size - len(data))
                    if chunk:
                        data.extend(chunk)
                return data

            return read_message(read_exact)
    except OSError as error:
        if error.errno not in {errno.ENOENT, errno.ENXIO}:
            raise
        raise ValueError("Pont Chrome indisponible. Clique sur l’extension dans ton onglet Slack.") from error
    finally:
        response_path.unlink(missing_ok=True)


def parse_permalink(url):
    """https://<espace>.slack.com/archives/C123/p1731000000123456?thread_ts=... -> (canal, ts du parent)."""
    match = re.search(r"/archives/([A-Z0-9]+)/p(\d{10})(\d{6})", url)
    if not match:
        raise ValueError("Permalien Slack non reconnu.")
    thread_ts = re.search(r"[?&]thread_ts=(\d{10}\.\d{6})", url)
    return match.group(1), thread_ts.group(1) if thread_ts else f"{match.group(2)}.{match.group(3)}"


def _block_texts(node):
    """Texte lisible d'un block Slack (header, section, context, rich_text...), boutons exclus."""
    if not isinstance(node, dict) or node.get("type") in {"button", "image", "divider", "actions"}:
        return []
    out = []
    text = node.get("text")
    if isinstance(text, dict):
        out.append(text.get("text") or "")
    elif isinstance(text, str) and node.get("type") in {"text", "mrkdwn", "plain_text", "link"}:
        out.append(text)
    if node.get("type") == "link" and node.get("url") and not text:
        out.append(node["url"])
    for field in node.get("fields") or []:
        out.extend(_block_texts(field) if field.get("type") not in {"mrkdwn", "plain_text"} else [field.get("text") or ""])
    for child in node.get("elements") or []:
        out.extend(_block_texts(child))
    return out


def _full_text(m):
    """Texte du message, plus celui de ses blocks et pièces jointes (messages de bots, alertes)."""
    parts = [m.get("text") or ""]
    blocks = list(m.get("blocks") or [])
    for attachment in m.get("attachments") or []:
        if not isinstance(attachment, dict):
            continue
        parts += [attachment.get("pretext") or "", attachment.get("title") or "", attachment.get("text") or ""]
        parts += [f"{f.get('title', '')}: {f.get('value', '')}" for f in attachment.get("fields") or [] if isinstance(f, dict)]
        blocks += attachment.get("blocks") or []
    for block in blocks:
        line = " ".join(t.strip() for t in _block_texts(block) if t and t.strip())
        if line:
            parts.append(line)
    seen, lines = set(), []
    for part in parts:
        part = part.strip()
        if part and part not in seen:
            seen.add(part)
            lines.append(part)
    return "\n".join(lines)


def _message(m, channel=None):
    out = {
        "ts": m.get("ts"),
        "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(float(m["ts"]))) if m.get("ts") else None,
        "user": m.get("username") or m.get("user") or (m.get("bot_profile") or {}).get("name"),
        "text": _full_text(m),
    }
    if channel:
        out["channel"] = channel
    for key in ("permalink", "thread_ts", "reply_count"):
        if m.get(key):
            out[key] = m[key]
    if m.get("files"):
        out["files"] = [
            {"id": f.get("id"), "name": f.get("name") or f.get("title"), "type": f.get("filetype"),
             "link": f.get("permalink")}
            for f in m["files"] if isinstance(f, dict)
        ]
    return out


USER_CACHE = Path.home() / ".cache" / "slack-chrome" / "users.json"
MENTION = re.compile(r"<@([UW][A-Z0-9]{6,})(?:\|[^>]*)?>")


def _load_cache():
    try:
        return json.loads(USER_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(cache):
    USER_CACHE.parent.mkdir(parents=True, exist_ok=True)
    USER_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    USER_CACHE.chmod(0o600)


def resolve_names(result):
    """Remplace les identifiants Slack (auteurs et mentions) par les noms. Cache local : noms seulement."""
    messages = result.get("messages") or []
    ids = set()
    for m in messages:
        if re.fullmatch(r"[UW][A-Z0-9]{6,}", str(m.get("user") or "")):
            ids.add(m["user"])
        ids.update(MENTION.findall(m.get("text") or ""))
    cache = _load_cache()
    changed = False
    for uid in sorted(ids - cache.keys()):
        try:
            data = call("user", {"user": uid})
        except (OSError, ValueError, EOFError, TimeoutError):
            continue
        user = data.get("user") or {}
        if data.get("ok") is True and user:
            profile = user.get("profile") or {}
            cache[uid] = profile.get("real_name") or user.get("real_name") or user.get("name") or uid
            changed = True
        time.sleep(0.3)
    if changed:
        _save_cache(cache)
    for m in messages:
        if m.get("user") in cache:
            m["user"] = cache[m["user"]]
        if m.get("text"):
            m["text"] = MENTION.sub(lambda g: "@" + cache.get(g.group(1), g.group(1)), m["text"])
    return result


def simplify(op, data):
    """Réponse compacte : seuls les champs utiles à la lecture."""
    if op == "search":
        block = data.get("messages") or {}
        return {
            "total": block.get("total"),
            "page": (block.get("paging") or {}).get("page"),
            "pages": (block.get("paging") or {}).get("pages"),
            "messages": [
                _message(m, (m.get("channel") or {}).get("name"))
                for m in block.get("matches") or []
            ],
        }
    return {
        "messages": [_message(m) for m in data.get("messages") or []],
        "has_more": data.get("has_more"),
        "next_cursor": (data.get("response_metadata") or {}).get("next_cursor") or None,
    }


FILES_DIR = Path.home() / ".cache" / "slack-chrome" / "files"


def download_file(ref, out=None):
    """Télécharge un fichier Slack via l'onglet (session Chrome) et l'enregistre localement."""
    import base64
    match = re.search(r"\b(F[A-Z0-9]{8,14})\b", ref)
    if not match:
        raise ValueError("Identifiant de fichier Slack non reconnu (attendu : F... ou un lien /files/...).")
    result = call("file", {"file": match.group(1)})
    if result.get("ok") is not True:
        hint = f" ({result['hint']})" if result.get("hint") else ""
        raise ValueError(f"Erreur Slack : {result.get('error', 'inconnue')}{hint}")
    meta = result.get("file") or {}
    folder = Path(out).expanduser() if out else FILES_DIR
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not out:
        folder.chmod(0o700)
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", meta.get("name") or meta.get("id") or "fichier").strip() or "fichier"
    path = folder / f"{meta.get('id')}_{name}"
    path.write_bytes(base64.b64decode(result["base64"]))
    path.chmod(0o600)
    summary = {"file": meta, "path": str(path), "bytes": path.stat().st_size}
    text = extract_text(path, meta.get("filetype") or "")
    if text is not None:
        summary["text_path"] = str(path) + ".txt"
        Path(summary["text_path"]).write_text(text, encoding="utf-8")
        Path(summary["text_path"]).chmod(0o600)
        summary["text_preview"] = text[:1500]
    return summary


def extract_text(path, filetype):
    """Texte lisible du fichier quand c'est possible (PDF via pdftotext, sinon texte brut)."""
    import shutil
    import subprocess
    if filetype == "pdf" or path.suffix.lower() == ".pdf":
        tool = shutil.which("pdftotext")
        if not tool:
            return None
        out = subprocess.run([tool, "-layout", str(path), "-"], capture_output=True, timeout=60)
        return out.stdout.decode("utf-8", errors="replace") if out.returncode == 0 else None
    if filetype in {"text", "csv", "markdown", "json", "python", "sql", "yaml", "javascript", "shell"} or path.suffix.lower() in {
        ".txt", ".csv", ".md", ".json", ".py", ".sql", ".yml", ".yaml", ".log"}:
        return path.read_text(encoding="utf-8", errors="replace")
    return None


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "_native":
        try:
            serve_chrome(sys.stdin.buffer, sys.stdout.buffer)
        except EOFError:
            pass
        except (OSError, ValueError, struct.error) as error:
            print(error, file=sys.stderr)
            return 1
        return 0

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    install = commands.add_parser("install", help="Enregistrer le pont local dans le navigateur")
    install.add_argument("extension_id")
    install.add_argument("--browsers", default="chrome", help="chrome (défaut), chromium, edge, brave, arc, vivaldi, all ou une liste séparée par des virgules")
    uninstall = commands.add_parser("uninstall", help="Retirer le pont local du navigateur")
    uninstall.add_argument("--browsers", default="all")

    lookup = commands.add_parser("search", help="Chercher des messages (filtres Slack acceptés)")
    lookup.add_argument("query", metavar="REQUÊTE")
    lookup.add_argument("--count", type=int, default=20, help="Résultats par page, 1 à 100")
    lookup.add_argument("--page", type=int, default=1)
    lookup.add_argument("--sort", choices=["score", "timestamp"], default="timestamp")
    lookup.add_argument("--raw", action="store_true", help="Réponse brute de l'API")

    thread = commands.add_parser("thread", help="Lire un thread (ID de canal et ts du message parent)")
    thread.add_argument("channel")
    thread.add_argument("ts")
    thread.add_argument("--limit", type=int, default=200)
    thread.add_argument("--raw", action="store_true")

    history = commands.add_parser("history", help="Lire l'historique d'un canal")
    history.add_argument("channel")
    history.add_argument("--oldest", help="Timestamp Unix de début")
    history.add_argument("--latest", help="Timestamp Unix de fin")
    history.add_argument("--limit", type=int, default=100)
    history.add_argument("--raw", action="store_true")

    link = commands.add_parser("link", help="Lire le thread d'un permalien Slack")
    link.add_argument("url")
    link.add_argument("--raw", action="store_true")

    fichier = commands.add_parser("file", help="Télécharger un fichier Slack (ID F... ou lien /files/...)")
    fichier.add_argument("file", help="ID du fichier (F0123ABCDEF) ou son lien Slack")
    fichier.add_argument("--out", help="Dossier de destination (défaut : ~/.cache/slack-chrome/files)")
    args = parser.parse_args()

    try:
        if args.command == "install":
            install_host(args.extension_id, args.browsers)
            return 0
        if args.command == "uninstall":
            install_host(None, args.browsers, remove=True)
            return 0
        if args.command == "file":
            print(json.dumps(download_file(args.file, args.out), ensure_ascii=False, indent=2))
            return 0
        if args.command == "search":
            op, params = "search", {"query": args.query.strip(), "count": args.count, "page": args.page,
                                    "sort": args.sort, "sort_dir": "desc"}
        elif args.command == "thread":
            op, params = "thread", {"channel": args.channel, "ts": args.ts, "limit": args.limit}
        elif args.command == "history":
            params = {"channel": args.channel, "limit": args.limit}
            for key in ("oldest", "latest"):
                if getattr(args, key):
                    params[key] = getattr(args, key)
            op = "history"
        else:
            channel, ts = parse_permalink(args.url)
            op, params = "thread", {"channel": channel, "ts": ts, "limit": 200}
        result = call(op, params)
        if result.get("ok") is not True:
            hint = f" ({result['hint']})" if result.get("hint") else ""
            parser.exit(1, f"Erreur Slack : {result.get('error', 'inconnue')}{hint}\n")
        print(json.dumps(result if args.raw else resolve_names(simplify(op, result)), ensure_ascii=False, indent=2))
    except (EOFError, TimeoutError):
        parser.exit(1, "Le pont Chrome n’a pas répondu. Clique sur l’extension et réessaie.\n")
    except (OSError, ValueError, struct.error) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
