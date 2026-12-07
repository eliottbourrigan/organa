"""Leia : boucle de discussion avec Azure OpenAI (Chat Completions + function calling), exécution locale des outils.

Flux d'un tour :
  page → POST /api/leia {messages} → Azure (messages + outils) → appels d'outils ?
    → exécutés ici avec les droits de l'utilisateur (sans confirmation) → résultats renvoyés à Azure → …
    → réponse texte → page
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
            "(matin) et PM (après-midi). Quand on te demande une modification, fais-la directement avec l'outil, "
            "puis dis ce que tu as fait. Si un outil refuse, explique le refus simplement."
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


def step(conn, user, messages: list[dict]) -> dict:
    """Fait avancer la conversation jusqu'à une réponse texte, en exécutant les outils demandés par le modèle."""
    wrote = False
    for _ in range(MAX_STEPS):
        reply = complete([_system(user), *messages])
        messages.append(reply)
        if not reply.get("tool_calls"):
            return {"messages": messages, "wrote": wrote}
        for call in reply["tool_calls"]:
            content, did_write = _execute(conn, user, call)
            wrote = wrote or did_write
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
    messages.append({"role": "assistant", "content": "Je n'y arrive pas en une fois : peux-tu préciser ?"})
    return {"messages": messages, "wrote": wrote}
