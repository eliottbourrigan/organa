"""Leia : boucle de discussion avec Azure OpenAI (Chat Completions + function calling), exécution locale des outils.

Flux d'un tour :
  page → POST /api/leia {messages} → Azure (messages + outils) → appels d'outils ?
    lecture   → exécutée ici avec les droits de l'utilisateur → résultat renvoyé à Azure → …
    écriture  → arrêt : la page affiche une confirmation → POST /api/leia/confirmer → exécutée → Azure → …
L'historique n'est pas stocké : la page le renvoie à chaque tour. Seule la partie « system » est ajoutée ici.
"""

import json
import logging

import httpx

from app import config, dates, db, leia_tools, people

log = logging.getLogger(__name__)
MAX_STEPS = 6  # tours d'outils maximum par message
MAX_MESSAGES = 60


class Unavailable(Exception):
    pass


def _system(user) -> dict:
    return {
        "role": "system",
        "content": (
            "Tu es Leia, l'assistante d'Organa, l'outil de planning et de staffing du cabinet de conseil IODA. "
            f"Tu parles à {user['first_name']} {user['last_name']} ({user['trigram']}"
            f"{', leader' if user['is_leader'] else ''}). Nous sommes le {dates.today().isoformat()}. "
            "Réponds en français, en tutoyant, en peu de mots, sans markdown. Utilise les outils pour lire les "
            "données, ne devine jamais un chiffre. Les dates sont au format AAAA-MM-JJ, les demi-journées AM "
            "(matin) et PM (après-midi). Pour une écriture, appelle directement l'outil : l'application demande "
            "elle-même la confirmation à l'utilisateur. Si un outil refuse, explique le refus simplement."
        ),
    }


def complete(messages: list[dict]) -> dict:
    """Un appel Chat Completions ; renvoie le message de l'assistant (texte et/ou tool_calls)."""
    if not (config.AZURE_ENDPOINT and config.AZURE_KEY and config.AZURE_DEPLOYMENT):
        raise Unavailable("Leia n'est pas disponible pour le moment.")
    url = (
        f"{config.AZURE_ENDPOINT}/openai/deployments/{config.AZURE_DEPLOYMENT}/chat/completions"
        f"?api-version={config.AZURE_API_VERSION}"
    )
    try:
        r = httpx.post(
            url,
            headers={"api-key": config.AZURE_KEY},
            json={"messages": messages, "tools": leia_tools.SPECS, "tool_choice": "auto"},
            timeout=60,
        )
        r.raise_for_status()
    except httpx.HTTPError as e:
        log.warning("Azure OpenAI : %s", e.__class__.__name__)
        raise Unavailable("Leia ne répond pas. Réessaie dans un instant.") from None
    message = r.json()["choices"][0]["message"]
    return {k: message[k] for k in ("role", "content", "tool_calls") if message.get(k) is not None}


def clean(messages) -> list[dict]:
    """Ne garde de l'historique envoyé par la page que les rôles et champs attendus."""
    if not isinstance(messages, list) or len(messages) > MAX_MESSAGES:
        raise people.Forbidden("Conversation trop longue : ferme et rouvre Leia.")
    out = []
    for m in messages:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant", "tool"):
            continue
        keep = {k: m[k] for k in ("role", "content", "tool_calls", "tool_call_id") if m.get(k) is not None}
        if isinstance(keep.get("content"), str):
            keep["content"] = keep["content"][:4000]
        out.append(keep)
    return out


def _unanswered(messages: list[dict]) -> list[dict]:
    """Appels d'outils du dernier message de l'assistant qui n'ont pas encore de réponse."""
    answered = {m.get("tool_call_id") for m in messages if m["role"] == "tool"}
    for m in reversed(messages):
        if m["role"] == "assistant":
            return [c for c in m.get("tool_calls") or [] if c["id"] not in answered]
    return []


def close_stale(messages: list[dict]) -> None:
    """Nouveau message alors qu'une écriture attendait : elle est annulée (réponse insérée avant ce message)."""
    if messages and messages[-1]["role"] == "user":
        last = messages.pop()
        for c in _unanswered(messages):
            _answer(messages, c, leia_tools.result_json({"refus": "L'utilisateur a annulé."}))
        messages.append(last)


def _execute(conn, user, call: dict) -> tuple[str, bool]:
    """Exécute un appel ; renvoie (résultat JSON, écriture faite). Un refus devient un résultat lisible par Leia."""
    name = call["function"]["name"]
    try:
        args = json.loads(call["function"].get("arguments") or "{}")
        with db.transaction(conn):
            result = leia_tools.run(conn, user, name, args)
        return leia_tools.result_json(result), name in leia_tools.WRITES
    except people.Forbidden as e:
        return leia_tools.result_json({"refus": str(e)}), False
    except (ValueError, KeyError, TypeError):
        return leia_tools.result_json({"refus": "Arguments invalides."}), False


def _answer(messages, call, content: str) -> None:
    messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})


def step(conn, user, messages: list[dict], decision: bool | None = None) -> dict:
    """Fait avancer la conversation jusqu'à une réponse texte ou une écriture à confirmer.

    decision : True/False quand l'utilisateur confirme ou refuse les écritures en attente.
    """
    wrote = False
    for _ in range(MAX_STEPS):
        calls = _unanswered(messages)
        writes = [c for c in calls if c["function"]["name"] in leia_tools.WRITES]
        if writes and decision is None:
            for c in calls:  # les lectures du même tour sont faites tout de suite
                if c not in writes:
                    _answer(messages, c, _execute(conn, user, c)[0])
            pending = [
                leia_tools.summary(c["function"]["name"], json.loads(c["function"].get("arguments") or "{}"))
                for c in writes
            ]
            return {"messages": messages, "pending": {"summary": " ; ".join(pending)}, "wrote": wrote}
        for c in calls:
            if c in writes and decision is False:
                _answer(messages, c, leia_tools.result_json({"refus": "L'utilisateur a annulé."}))
                continue
            content, did_write = _execute(conn, user, c)
            wrote = wrote or did_write
            _answer(messages, c, content)
        decision = None
        reply = complete([_system(user), *messages])
        messages.append(reply)
        if not reply.get("tool_calls"):
            return {"messages": messages, "pending": None, "wrote": wrote}
    messages.append({"role": "assistant", "content": "Je n'y arrive pas en une fois : peux-tu préciser ?"})
    return {"messages": messages, "pending": None, "wrote": wrote}
