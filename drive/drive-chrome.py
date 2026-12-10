#!/usr/bin/env python3
"""Google Drive via la session ouverte dans Chrome. Lecture par défaut ; écriture seulement avec --ecriture et un « oui » au clavier."""

import argparse
import base64
import errno
import fcntl
import importlib.util
import json
import mimetypes
import os
from pathlib import Path
import re
import select
import shlex
import struct
import sys
import time
import uuid

# Réutilise les briques du pont Slack (trames, tubes nommés, réponse).
_spec = importlib.util.spec_from_file_location("slackbridge", Path(__file__).resolve().parent.parent / "slack" / "slack-chrome.py")
sb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sb)

HOST_NAME = "local.drive_chrome"
sb.RUNTIME_DIR = Path(f"/tmp/drive-chrome-{os.getuid()}")
sb.MAX_FRAME_BYTES = 48 * 1024 * 1024
CACHE = Path.home() / ".cache" / "drive-chrome"
LOG = CACHE / "ecritures.log"

READ_COMMANDS = {"search", "meta", "ls", "read", "download", "probe"}
# Liste fixe des écritures. Pas de suppression définitive, pas de partage, pas de permissions.
WRITE_COMMANDS = {"mkdir", "newdoc", "upload", "rename", "move", "copy", "trash", "replace"}

KINDS = {"/document/": "doc", "/spreadsheets/": "sheet", "/presentation/": "slides", "/file/": "file"}
GDOC_KIND = {
    "application/vnd.google-apps.document": "doc",
    "application/vnd.google-apps.spreadsheet": "sheet",
    "application/vnd.google-apps.presentation": "slides",
}


def exact(fd, size, deadline):
    data = bytearray()
    while len(data) < size:
        ready, _, _ = select.select([fd], [], [], max(0, deadline - time.monotonic()))
        if not ready:
            raise TimeoutError
        try:
            chunk = os.read(fd, size - len(data))
        except BlockingIOError:
            continue
        data.extend(chunk)
    return bytes(data)


def serve_chrome(browser_input, browser_output):
    """Comme le pont Slack, mais lit les demandes en plusieurs morceaux (contenus de fichiers)."""
    path = sb.request_path()
    with (sb.RUNTIME_DIR / "bridge.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path.unlink(missing_ok=True)
        os.mkfifo(path, 0o600)
        try:
            fd = sb.open_fifo(path, os.O_RDWR)
            try:
                while True:
                    ready, _, _ = select.select([fd, browser_input], [], [])
                    if browser_input in ready:
                        return
                    try:
                        deadline = time.monotonic() + 60
                        (size,) = sb.FRAME_SIZE.unpack(exact(fd, sb.FRAME_SIZE.size, deadline))
                        if not 0 < size <= sb.MAX_FRAME_BYTES:
                            continue
                        request = json.loads(exact(fd, size, deadline))
                    except (OSError, ValueError, TimeoutError, struct.error):
                        continue
                    request_id = request.pop("id", "") if isinstance(request, dict) else ""
                    if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_id):
                        continue
                    response_path = sb.RUNTIME_DIR / f"reply-{request_id}"
                    if not response_path.exists():
                        continue
                    browser_output.write(sb.frame(request))
                    browser_output.flush()
                    ready, _, _ = select.select([browser_input], [], [], 85)
                    result = sb.read_message(browser_input.read) if ready else {
                        "error": "Chrome n’a pas répondu. Clique sur l’extension pour reconnecter le pont."}
                    sb.reply(response_path, result)
                    if not ready:
                        return
            finally:
                os.close(fd)
        finally:
            path.unlink(missing_ok=True)


def call(op, params, confirmed=False):
    path = sb.request_path()
    request_id = uuid.uuid4().hex
    response_path = sb.RUNTIME_DIR / f"reply-{request_id}"
    os.mkfifo(response_path, 0o600)
    try:
        with os.fdopen(sb.open_fifo(response_path, os.O_RDWR), "rb", buffering=0) as response:
            payload = {"id": request_id, "op": op, "params": params}
            if confirmed:
                payload["confirmed"] = True
            data = memoryview(sb.frame(payload))
            fd = sb.open_fifo(path, os.O_WRONLY)
            try:
                deadline = time.monotonic() + 60
                while data:
                    _, writable, _ = select.select([], [fd], [], max(0, deadline - time.monotonic()))
                    if not writable:
                        raise TimeoutError
                    try:
                        n = os.write(fd, data[:65536])
                    except BlockingIOError:
                        continue
                    data = data[n:]
            finally:
                os.close(fd)
            deadline = time.monotonic() + 120
            rfd = response.fileno()
            (size,) = sb.FRAME_SIZE.unpack(exact(rfd, sb.FRAME_SIZE.size, deadline))
            return json.loads(exact(rfd, size, deadline))
    except OSError as error:
        if error.errno not in {errno.ENOENT, errno.ENXIO}:
            raise
        raise ValueError("Pont Chrome indisponible. Clique sur l’extension dans ton onglet Drive.") from error
    finally:
        response_path.unlink(missing_ok=True)


def install_host(extension_id, browsers="chrome", remove=False):
    done = sb.register_host(HOST_NAME, "Pont local Google Drive pour Chrome", __file__, extension_id, browsers, remove)
    if remove:
        print("Pont retiré pour : " + (", ".join(done) or "aucun navigateur"))
    else:
        print("Pont installé pour : " + (", ".join(done) or "aucun navigateur trouvé"))
        print("Ouvre drive.google.com dans le navigateur et clique sur l’icône de l’extension.")


def parse_id(ref):
    """ID ou lien Drive/Docs -> (id, type deviné ou None, gid ou None)."""
    ref = ref.strip()
    kind = next((k for frag, k in KINDS.items() if frag in ref), None)
    if "/folders/" in ref:
        kind = "folder"
    match = re.search(r"/(?:d|folders)/([A-Za-z0-9_-]{10,100})", ref) or re.search(r"[?&]id=([A-Za-z0-9_-]{10,100})", ref)
    if match:
        gid = re.search(r"[#?&]gid=(\d+)", ref)
        return match.group(1), kind, gid.group(1) if gid else None
    if re.fullmatch(r"[A-Za-z0-9_-]{10,100}", ref):
        return ref, None, None
    raise ValueError("Identifiant ou lien Drive non reconnu.")


def check(result):
    if result.get("ok") is not True:
        hint = result.get("hint") or result.get("detail")
        raise ValueError(f"Erreur Drive : {result.get('error', 'inconnue')}" + (f" ({hint})" if hint else ""))
    return result


def simple(item):
    keep = {"id": "id", "title": "name", "mimeType": "type", "modifiedDate": "modified", "fileSize": "size",
            "alternateLink": "link", "trashed": "trashed"}
    out = {new: item[old] for old, new in keep.items() if item.get(old) is not None}
    out["parents"] = [p.get("id") for p in item.get("parents") or []]
    if item.get("ownerNames"):
        out["owners"] = item["ownerNames"]
    return out


def out_dir(out):
    folder = Path(out).expanduser() if out else CACHE / "files"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder


def do_read(ref, fmt, gid, out, force_file=False):
    file_id, kind, link_gid = parse_id(ref)
    gid = gid or link_gid
    meta = None
    if force_file:
        kind = "file"
    elif kind not in {"doc", "sheet", "slides", "file"}:
        meta = check(call("meta", {"id": file_id}))["data"]
        kind = GDOC_KIND.get(meta.get("mimeType"), "file")
    params = {"id": file_id, "kind": kind}
    if fmt:
        params["format"] = fmt
    if gid:
        params["gid"] = gid
    result = check(call("export", params))
    raw = base64.b64decode(result["base64"])
    ext = {"doc": ".txt", "sheet": ".csv", "slides": ".txt"}.get(kind, "")
    ext = f".{fmt}" if fmt else ext
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", (meta or {}).get("title") or file_id)
    path = out_dir(out) / f"{file_id}_{name}{ext}"
    path.write_bytes(raw)
    path.chmod(0o600)
    summary = {"id": file_id, "kind": kind, "content_type": result.get("content_type"), "bytes": len(raw), "path": str(path)}
    if kind in {"doc", "sheet", "slides"} and fmt in {None, "txt", "csv", "html", "md"}:
        summary["text"] = raw.decode("utf-8", errors="replace")
    return summary


def confirm_write(action, target):
    """Affiche l'action et attend « oui » sur le terminal. Sans terminal : refus."""
    try:
        tty = open("/dev/tty", "r+")
    except OSError:
        raise ValueError("Écriture refusée : aucun terminal pour la confirmation. Lance la commande toi-même dans un terminal.")
    with tty:
        tty.write(f"\nÉCRITURE GOOGLE DRIVE\n  action : {action}\n  cible  : {target}\nConfirmer ? Tape « oui » : ")
        tty.flush()
        if tty.readline().strip().lower() != "oui":
            raise ValueError("Écriture annulée.")


def log_write(action, target, ok):
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{action}\t{target}\t{'ok' if ok else 'echec'}\n")
    LOG.chmod(0o600)


def write_op(args):
    """Prépare et exécute une écriture, après drapeau --ecriture et confirmation."""
    if not args.ecriture:
        raise ValueError("Écriture désactivée. Ajoute --ecriture pour la demander (une confirmation « oui » sera exigée).")
    cmd = args.command
    p, target = {}, ""
    if cmd in {"mkdir", "newdoc", "upload"}:
        if getattr(args, "parent", None):
            p["parent"] = parse_id(args.parent)[0]
    if cmd == "mkdir":
        p["name"] = args.name
        target = f"dossier « {args.name} »"
    elif cmd == "newdoc":
        p.update(name=args.name, kind=args.kind)
        target = f"{args.kind} « {args.name} »"
    elif cmd == "upload":
        path = Path(args.file).expanduser()
        data = path.read_bytes()
        if len(data) > 700_000:
            raise ValueError("Fichier trop gros pour l’écriture (700 Ko maximum, limite de Chrome sur les messages vers l’extension).")
        p.update(name=args.name or path.name, mime=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                 base64=base64.b64encode(data).decode())
        target = f"fichier « {p['name']} » ({len(data)} octets)"
    elif cmd == "rename":
        p.update(id=parse_id(args.ref)[0], name=args.name)
        target = f"{p['id']} -> « {args.name} »"
    elif cmd == "move":
        p.update(id=parse_id(args.ref)[0], to=parse_id(args.to)[0])
        if args.depuis:
            p["from"] = parse_id(args.depuis)[0]
        target = f"{p['id']} vers le dossier {p['to']}"
    elif cmd == "copy":
        p["id"] = parse_id(args.ref)[0]
        if args.name:
            p["name"] = args.name
        if args.parent:
            p["parent"] = parse_id(args.parent)[0]
        target = f"copie de {p['id']}"
    elif cmd == "trash":
        p["id"] = parse_id(args.ref)[0]
        target = f"{p['id']} vers la corbeille (réversible)"
    elif cmd == "replace":
        file_id, kind, _ = parse_id(args.ref)
        if kind not in {"doc", "sheet"}:
            kind = {"doc": "doc", "sheet": "sheet"}.get(args.kind)
        if not kind:
            raise ValueError("Précise --kind doc ou sheet (ou donne le lien complet).")
        data = Path(args.file).expanduser().read_bytes()
        if len(data) > 700_000:
            raise ValueError("Contenu trop gros pour l’écriture (700 Ko maximum).")
        p.update(id=file_id, kind=kind, base64=base64.b64encode(data).decode())
        target = f"REMPLACE tout le contenu de {file_id} ({kind}) par {args.file} ({len(data)} octets), mise en forme perdue"
    confirm_write(cmd, target)
    try:
        result = call(cmd, p, confirmed=True)
        log_write(cmd, re.sub(r"\s+", " ", target)[:120], result.get("ok") is True)
    except Exception:
        log_write(cmd, target[:120], False)
        raise
    check(result)
    data = result.get("data") or {}
    return simple(data) if isinstance(data, dict) and data.get("id") else {"ok": True}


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
    sub = parser.add_subparsers(dest="command", required=True)
    ins = sub.add_parser("install", help="Enregistrer le pont dans le navigateur")
    ins.add_argument("extension_id")
    ins.add_argument("--browsers", default="chrome", help="chrome (défaut), chromium, edge, brave, arc, vivaldi, all ou une liste séparée par des virgules")
    sub.add_parser("uninstall", help="Retirer le pont du navigateur").add_argument("--browsers", default="all")
    pr = sub.add_parser("probe", help="Tester quels appels passent avec la session de l'onglet")
    pr.add_argument("ref", nargs="?", help="Lien ou ID d'un Doc/Sheet à lire pour tester l'export (facultatif)")
    s = sub.add_parser("search", help="Chercher des fichiers")
    s.add_argument("query", help="Texte libre, ou requête Drive brute préfixée par raw: (ex: \"raw:mimeType='application/pdf' and trashed=false\")")
    s.add_argument("--count", type=int, default=20)
    s.add_argument("--page-token")
    for name in ("meta",):
        sub.add_parser(name, help="Métadonnées d'un fichier").add_argument("ref")
    l = sub.add_parser("ls", help="Contenu d'un dossier")
    l.add_argument("ref")
    l.add_argument("--count", type=int, default=100)
    l.add_argument("--page-token")
    r = sub.add_parser("read", help="Texte d'un Doc (txt), Sheet (csv), Slides (txt)")
    r.add_argument("ref")
    r.add_argument("--format", choices=["txt", "csv", "html", "md", "pdf"])
    r.add_argument("--gid", help="Onglet d'un Sheet")
    r.add_argument("--out")
    d = sub.add_parser("download", help="Télécharger un fichier tel quel")
    d.add_argument("ref")
    d.add_argument("--out")
    for name in sorted(WRITE_COMMANDS):
        w = sub.add_parser(name, help=f"ÉCRITURE : {name}")
        w.add_argument("--ecriture", action="store_true", help="Obligatoire : demande une écriture (confirmation « oui » exigée)")
        if name in {"mkdir", "newdoc"}:
            w.add_argument("name")
        if name == "newdoc":
            w.add_argument("--kind", choices=["doc", "sheet", "slides"], default="doc")
        if name == "upload":
            w.add_argument("file")
            w.add_argument("--name")
        if name in {"mkdir", "newdoc", "upload", "copy"}:
            w.add_argument("--parent", help="Dossier de destination (ID ou lien)")
        if name == "rename":
            w.add_argument("ref")
            w.add_argument("name")
        if name == "move":
            w.add_argument("ref")
            w.add_argument("to", help="Dossier de destination")
            w.add_argument("--depuis", help="Dossier d'origine à quitter")
        if name == "copy":
            w.add_argument("ref")
            w.add_argument("--name")
        if name == "trash":
            w.add_argument("ref")
        if name == "replace":
            w.add_argument("ref")
            w.add_argument("file", help="Fichier texte (Doc) ou csv (Sheet) qui remplace TOUT le contenu")
            w.add_argument("--kind", choices=["doc", "sheet"])
    args = parser.parse_args()

    try:
        sb.RUNTIME_DIR.mkdir(mode=0o700, exist_ok=True)
        if args.command == "install":
            install_host(args.extension_id, args.browsers)
            return 0
        if args.command == "uninstall":
            install_host(None, args.browsers, remove=True)
            return 0
        if args.command in WRITE_COMMANDS:
            print(json.dumps(write_op(args), ensure_ascii=False, indent=2))
        elif args.command == "probe":
            params = {}
            if args.ref:
                fid, kind, gid = parse_id(args.ref)
                if kind not in {"doc", "sheet", "slides", "file"}:
                    kind = "doc"
                params["ref"] = {"id": fid, "kind": kind, **({"gid": gid} if gid else {})}
            print(json.dumps(check(call("probe", params))["report"], ensure_ascii=False, indent=2))
        elif args.command == "search":
            q = args.query.strip()
            if q.startswith("raw:"):
                q = q[4:].strip()
            else:
                q = f"fullText contains '{q.replace(chr(92), '').replace(chr(39), ' ')}' and trashed=false"
            params = {"q": q, "count": args.count}
            if args.page_token:
                params["pageToken"] = args.page_token
            data = check(call("search", params))["data"]
            print(json.dumps({"files": [simple(i) for i in data.get("items", [])],
                              "next_page_token": data.get("nextPageToken")}, ensure_ascii=False, indent=2))
        elif args.command == "meta":
            print(json.dumps(simple(check(call("meta", {"id": parse_id(args.ref)[0]}))["data"]), ensure_ascii=False, indent=2))
        elif args.command == "ls":
            params = {"id": parse_id(args.ref)[0], "count": args.count}
            if args.page_token:
                params["pageToken"] = args.page_token
            data = check(call("ls", params))["data"]
            print(json.dumps({"files": [simple(i) for i in data.get("items", [])],
                              "next_page_token": data.get("nextPageToken")}, ensure_ascii=False, indent=2))
        elif args.command == "read":
            print(json.dumps(do_read(args.ref, args.format, args.gid, args.out), ensure_ascii=False, indent=2))
        elif args.command == "download":
            print(json.dumps(do_read(args.ref, None, None, args.out, force_file=True), ensure_ascii=False, indent=2))
    except (EOFError, TimeoutError):
        parser.exit(1, "Le pont Chrome n’a pas répondu. Clique sur l’extension et réessaie.\n")
    except (OSError, ValueError, struct.error) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
