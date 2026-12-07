"""CLI de prod : `uv run organa serve|init`. stack-deploy appelle `init` à chaque déploiement, systemd `serve`."""

import argparse

from app import config, db, people, seed


def main() -> None:
    parser = argparse.ArgumentParser(prog="organa")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="lance le serveur")
    serve.add_argument("--host", default=config.HOST)
    serve.add_argument("--port", type=int, default=config.PORT)
    sub.add_parser("init", help="crée ou met à jour la base (idempotent)")
    sub.add_parser("seed", help="remplit une base vide avec les données de démo")
    add = sub.add_parser("consultant", help="crée un compte (mot de passe choisi à la 1re connexion)")
    add.add_argument("prenom")
    add.add_argument("nom")
    add.add_argument("--manager", help="trigramme du manager")
    add.add_argument("--leader", action="store_true")
    reset = sub.add_parser("reset", help="efface le mot de passe : le consultant le rechoisit à sa connexion")
    reset.add_argument("trigramme")
    args = parser.parse_args()

    if args.cmd == "init":
        db.init()
        print(f"✔ Base prête : {config.DB_PATH}")
    elif args.cmd == "seed":
        db.init()
        print(seed.run())
    elif args.cmd == "consultant":
        _add_consultant(args)
    elif args.cmd == "reset":
        conn = db.connect()
        n = conn.execute("UPDATE consultant SET password_hash = NULL WHERE trigram = ?", (args.trigramme.upper(),))
        print("✔ Mot de passe effacé." if n.rowcount else "✖ Trigramme inconnu.")
    elif args.cmd == "serve":
        import uvicorn

        uvicorn.run("app.main:app", host=args.host, port=args.port, proxy_headers=True, forwarded_allow_ips="127.0.0.1")


def _add_consultant(args) -> None:
    db.init()
    conn = db.connect()
    manager = people.by_trigram(conn, args.manager) if args.manager else None
    if args.manager and manager is None:
        raise SystemExit(f"✖ Manager inconnu : {args.manager}")
    cid = people.create(conn, args.prenom, args.nom, manager["id"] if manager else None, args.leader)
    print(f"✔ {people.get(conn, cid)['trigram']} créé. Mot de passe choisi à la première connexion.")
